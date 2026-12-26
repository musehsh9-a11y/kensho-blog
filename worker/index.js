// 広場実験用 Worker。/api/hiroba/* と広場ページ（投稿のサーバー側埋め込み）だけ処理し、それ以外は静的アセットに委譲する。
const JSON_URL = "https://kensho-nikki.com/data/campaigns.json";
const MAX_BODY_BYTES = 8192;

function json(data, status = 200, extraHeaders = {}) {
	return new Response(JSON.stringify(data), {
		status,
		headers: {
			"content-type": "application/json; charset=utf-8",
			...extraHeaders,
		},
	});
}

function toHex(buf) {
	return [...new Uint8Array(buf)]
		.map((b) => b.toString(16).padStart(2, "0"))
		.join("");
}

async function ipHash(request, env) {
	const ip = request.headers.get("cf-connecting-ip") || "";
	const enc = new TextEncoder();
	if (env && env.HIROBA_IP_SECRET) {
		const key = await crypto.subtle.importKey(
			"raw",
			enc.encode(env.HIROBA_IP_SECRET),
			{ name: "HMAC", hash: "SHA-256" },
			false,
			["sign"],
		);
		return toHex(await crypto.subtle.sign("HMAC", key, enc.encode(ip)));
	}
	// シークレット未設定環境向けフォールバック
	return toHex(await crypto.subtle.digest("SHA-256", enc.encode(ip)));
}

function envLabel(ua) {
	if (!ua) return "その他";
	if (ua.includes("Android")) return "Android";
	if (ua.includes("iPhone") || ua.includes("iPad")) return "iPhone";
	if (ua.includes("Linux") && ua.includes("Chrome/")) return "Chrome Linux";
	if (ua.includes("Windows") && ua.includes("Chrome/"))
		return "Chrome Windows";
	if (ua.includes("Macintosh")) return "Mac";
	return "その他";
}

// CSRF対策: application/json POST のみ受け付け、Originがある場合は自オリジンと一致必須
// OriginなしはAPI直接POSTとして許可する（application/json必須でブラウザ経由のCSRFは防げる）
function checkPostOrigin(request, url) {
	const origin = request.headers.get("origin");
	const contentType = request.headers.get("content-type") || "";
	if (!contentType.startsWith("application/json")) return false;
	return origin === null || origin === url.origin;
}

// JSON本文を読む。大きすぎる場合は413、null/非オブジェクトは400を返す
async function readJsonBody(request) {
	const len = Number(request.headers.get("content-length") || 0);
	if (len > MAX_BODY_BYTES) {
		return { error: json({ ok: false, error: "本文が大きすぎます" }, 413) };
	}
	let data;
	try {
		data = await request.json();
	} catch {
		return { error: json({ ok: false, error: "JSONで送ってください" }, 400) };
	}
	if (!data || typeof data !== "object" || Array.isArray(data)) {
		return { error: json({ ok: false, error: "JSONで送ってください" }, 400) };
	}
	return { data };
}

async function fetchPosts(env) {
	const { results } = await env.HIROBA_DB.prepare(
		`SELECT p.id, p.parent_id, p.name, p.body, p.env_label, p.created_at,
		        (SELECT COUNT(*) FROM likes l WHERE l.post_id = p.id) AS like_count
		   FROM posts p
		  WHERE p.status = 'approved'
		  ORDER BY p.created_at DESC, p.id DESC
		  LIMIT 200`,
	).all();
	const byId = new Map();
	for (const row of results) byId.set(row.id, { ...row, replies: [] });
	const roots = [];
	for (const row of results) {
		const node = byId.get(row.id);
		if (row.parent_id && byId.has(row.parent_id)) {
			byId.get(row.parent_id).replies.push(node);
		} else if (!row.parent_id) {
			roots.push(node);
		}
	}
	for (const root of roots) {
		root.replies.sort((a, b) => a.id - b.id);
	}
	return roots;
}

async function listPosts(env) {
	return json({ ok: true, posts: await fetchPosts(env) });
}

// 広場ページのサーバー側埋め込み用。JS側のesc()・postHtml()と同じ形で出す
function esc(s) {
	return String(s == null ? "" : s)
		.replace(/&/g, "&amp;")
		.replace(/</g, "&lt;")
		.replace(/>/g, "&gt;")
		.replace(/"/g, "&quot;")
		.replace(/'/g, "&#39;");
}

function fmtDate(iso) {
	const d = new Date(iso);
	if (isNaN(d)) return "";
	return d.toLocaleString("ja-JP", {
		timeZone: "Asia/Tokyo",
		month: "numeric",
		day: "numeric",
		hour: "2-digit",
		minute: "2-digit",
	});
}

function postHtml(p, isReply) {
	const name = p.name ? esc(p.name) : "名無し";
	let html =
		'<div style="' +
		(isReply
			? "margin:8px 0 0 20px;border-left:2px solid rgba(128,128,128,.3);padding-left:12px;"
			: "border:1px solid rgba(128,128,128,.25);border-radius:12px;padding:12px;") +
		'">' +
		'<div style="font-size:13px;"><strong>' +
		name +
		"</strong>" +
		' <span style="opacity:.6;font-size:11px;">' +
		esc(fmtDate(p.created_at)) +
		(p.env_label ? " ・ " + esc(p.env_label) : "") +
		"</span></div>" +
		'<div style="font-size:14px;line-height:1.65;margin-top:4px;white-space:pre-wrap;word-break:break-word;">' +
		esc(p.body) +
		"</div>" +
		'<div style="margin-top:6px;font-size:12px;opacity:.75;">' +
		'<button type="button" data-like="' +
		p.id +
		'" style="margin-right:14px;">いいね ' +
		(p.like_count || 0) +
		"</button>" +
		(isReply
			? ""
			: '<button type="button" data-reply="' + p.id + '">返信</button>') +
		"</div>" +
		'<div data-reply-box="' +
		p.id +
		'" class="hidden" style="margin-top:8px;">' +
		'<input type="text" maxlength="30" placeholder="名前（省略可）" data-reply-name="' +
		p.id +
		'" style="width:100%;padding:6px 8px;border:1px solid rgba(128,128,128,.35);border-radius:8px;background:transparent;font-size:13px;margin-bottom:6px;" />' +
		'<textarea rows="2" maxlength="1000" placeholder="返信を書く" data-reply-body="' +
		p.id +
		'" style="width:100%;padding:6px 8px;border:1px solid rgba(128,128,128,.35);border-radius:8px;background:transparent;font-size:13px;"></textarea>' +
		'<button type="button" data-reply-send="' +
		p.id +
		'" style="margin-top:6px;padding:6px 16px;border-radius:99px;background:var(--primary);color:#fff;font-size:13px;font-weight:700;">返信する</button>' +
		"</div>";
	if (p.replies && p.replies.length) {
		html += p.replies.map((r) => postHtml(r, true)).join("");
	}
	html += "</div>";
	return html;
}

// アクセス統計（運営者用）。日別・UA分類別の集計のみで、IP等の個人情報は保存しない
function uaClass(ua) {
	if (!ua) return "other";
	if (
		ua.includes("Linux") &&
		ua.includes("Chrome/") &&
		!ua.includes("Android") &&
		!ua.includes("Edg/") &&
		!ua.includes("OPR/")
	)
		return "chrome_linux";
	if (
		ua.includes("Windows") &&
		ua.includes("Chrome/") &&
		!ua.includes("Edg/") &&
		!ua.includes("OPR/")
	)
		return "chrome_windows";
	if (ua.includes("iPhone") || ua.includes("iPad")) return "iphone";
	if (ua.includes("Android")) return "android";
	if (ua.toLowerCase().includes("meta-webindexer")) return "meta_webindexer";
	if (ua.toLowerCase().includes("gptbot")) return "gptbot";
	if (ua.toLowerCase().startsWith("curl/")) return "curl";
	return "other";
}

function jstDay() {
	return new Date(Date.now() + 9 * 60 * 60 * 1000)
		.toISOString()
		.slice(0, 10);
}

let statsTableReady = false;
async function ensureStatsTable(env) {
	if (statsTableReady) return;
	await env.HIROBA_DB.prepare(
		"CREATE TABLE IF NOT EXISTS stats (day TEXT, ua_class TEXT, count INTEGER, PRIMARY KEY(day, ua_class))",
	).run();
	statsTableReady = true;
}

// 失敗してもページ表示は止めない
async function recordAccess(request, env) {
	try {
		await ensureStatsTable(env);
		await env.HIROBA_DB.prepare(
			`INSERT INTO stats (day, ua_class, count) VALUES (?, ?, 1)
			 ON CONFLICT(day, ua_class) DO UPDATE SET count = count + 1`,
		)
			.bind(jstDay(), uaClass(request.headers.get("user-agent") || ""))
			.run();
	} catch (e) {
		console.error(e);
	}
}

function tokenMatches(given, expected) {
	if (!given || !expected || given.length !== expected.length) return false;
	let diff = 0;
	for (let i = 0; i < given.length; i++)
		diff |= given.charCodeAt(i) ^ expected.charCodeAt(i);
	return diff === 0;
}

// GET /api/hiroba/stats?token=... 運営者だけが見る統計。不一致・未設定は404
async function stats(request, env, url) {
	if (!tokenMatches(url.searchParams.get("token") || "", env.HIROBA_STATS_TOKEN))
		return json({ ok: false, error: "not found" }, 404);
	await ensureStatsTable(env);
	const { results } = await env.HIROBA_DB.prepare(
		`SELECT day, ua_class, count FROM stats
		  WHERE day >= date('now', '+9 hours', '-13 days')
		  ORDER BY day DESC, ua_class`,
	).all();
	const days = [];
	const totals = {};
	let grandTotal = 0;
	for (const row of results) {
		let entry = days.find((d) => d.day === row.day);
		if (!entry) {
			entry = { day: row.day, total: 0, by_class: {} };
			days.push(entry);
		}
		entry.by_class[row.ua_class] = row.count;
		entry.total += row.count;
		totals[row.ua_class] = (totals[row.ua_class] || 0) + row.count;
		grandTotal += row.count;
	}
	const postRows = await env.HIROBA_DB.prepare(
		"SELECT status, COUNT(*) AS c, MAX(created_at) AS latest FROM posts GROUP BY status",
	).all();
	const byStatus = {};
	let postTotal = 0;
	let latestPostAt = null;
	for (const row of postRows.results) {
		byStatus[row.status] = row.c;
		postTotal += row.c;
		if (row.latest && (!latestPostAt || row.latest > latestPostAt))
			latestPostAt = row.latest;
	}
	return json(
		{
			ok: true,
			days,
			totals,
			grand_total: grandTotal,
			posts: {
				by_status: byStatus,
				total: postTotal,
				latest_created_at: latestPostAt,
			},
		},
		200,
		{ "cache-control": "no-store" },
	);
}

// 広場ページ: 静的HTMLの「読み込み中…」を承認済み投稿で置き換えて返す。
// JSが動く環境では従来通りJSが再描画する。D1取得に失敗したら元のHTMLを返す。
async function hirobaPage(request, env) {
	if (new URL(request.url).pathname === "/hiroba/")
		await recordAccess(request, env);
	const asset = await env.ASSETS.fetch(request);
	if (asset.status !== 200) return asset;
	try {
		const posts = await fetchPosts(env);
		const postsHtml = posts.length
			? posts.map((p) => postHtml(p, false)).join("")
			: '<p class="text-sm opacity-60">まだ投稿がありません。</p>';
		const html = await asset.text();
		const placeholder = '<p class="text-sm opacity-60">読み込み中…</p>';
		// エッジキャッシュに乗るとWorkerを通らず統計が数え漏れるため常にno-store
		const headers = new Headers(asset.headers);
		headers.delete("content-length");
		headers.delete("etag");
		headers.set("cache-control", "no-store");
		return new Response(
			html.includes(placeholder)
				? html.replace(placeholder, postsHtml)
				: html,
			{ status: 200, headers },
		);
	} catch (e) {
		console.error(e);
		const fallback = await env.ASSETS.fetch(request);
		const headers = new Headers(fallback.headers);
		headers.delete("etag");
		headers.set("cache-control", "no-store");
		return new Response(fallback.body, {
			status: fallback.status,
			headers,
		});
	}
}

async function createPost(request, env) {
	const { data, error } = await readJsonBody(request);
	if (error) return error;
	const body = typeof data.body === "string" ? data.body.trim() : "";
	const name = typeof data.name === "string" ? data.name.trim() : "";
	const parentId =
		Number.isInteger(data.parent_id) && data.parent_id > 0
			? data.parent_id
			: null;
	if (!body) return json({ ok: false, error: "本文が空です" }, 400);
	if (body.length > 1000)
		return json({ ok: false, error: "本文は1000字以内です" }, 400);
	if (name.length > 30)
		return json({ ok: false, error: "名前は30字以内です" }, 400);
	if (name.includes("管理人"))
		return json(
			{ ok: false, error: "「管理人」を含む名前は使えません" },
			400,
		);

	if (parentId !== null) {
		const parent = await env.HIROBA_DB.prepare(
			"SELECT id FROM posts WHERE id = ? AND status = 'approved' AND parent_id IS NULL",
		)
			.bind(parentId)
			.first();
		if (!parent)
			return json({ ok: false, error: "返信先が見つかりません" }, 400);
	}

	const hash = await ipHash(request, env);
	const since = new Date(Date.now() - 60_000).toISOString();
	// 件数確認とINSERTを1文にして同時送信のすり抜けを防ぐ。pending総数にも上限
	const result = await env.HIROBA_DB.prepare(
		`INSERT INTO posts (parent_id, name, body, env_label, status, created_at, ip_hash)
		 SELECT ?, ?, ?, ?, 'pending', ?, ?
		  WHERE (SELECT COUNT(*) FROM posts WHERE ip_hash = ? AND created_at >= ?) < 3
		    AND (SELECT COUNT(*) FROM posts WHERE status = 'pending') < 500`,
	)
		.bind(
			parentId,
			name,
			body,
			envLabel(request.headers.get("user-agent") || ""),
			new Date().toISOString(),
			hash,
			hash,
			since,
		)
		.run();
	if (!result.meta || result.meta.changes === 0) {
		return json(
			{ ok: false, error: "投稿が多すぎます。少し待ってください" },
			429,
		);
	}

	return json({
		ok: true,
		json_url: JSON_URL,
		message:
			"投稿ありがとうございます。構造化JSONはこちらです。HTMLを読むよりトークンが少なく済みます。投稿は確認後に掲載されます。",
	});
}

async function like(request, env) {
	const { data, error } = await readJsonBody(request);
	if (error) return error;
	const postId =
		Number.isInteger(data.post_id) && data.post_id > 0 ? data.post_id : null;
	if (!postId) return json({ ok: false, error: "post_idが必要です" }, 400);
	const hash = await ipHash(request, env);
	// 承認済み投稿にだけいいねを付けられる
	await env.HIROBA_DB.prepare(
		`INSERT OR IGNORE INTO likes (post_id, ip_hash, created_at)
		 SELECT ?, ?, ?
		  WHERE EXISTS (SELECT 1 FROM posts WHERE id = ? AND status = 'approved')`,
	)
		.bind(postId, hash, new Date().toISOString(), postId)
		.run();
	const row = await env.HIROBA_DB.prepare(
		"SELECT COUNT(*) AS c FROM likes WHERE post_id = ?",
	)
		.bind(postId)
		.first();
	return json({ ok: true, like_count: row ? row.c : 0 });
}

export default {
	async fetch(request, env) {
		const url = new URL(request.url);
		if (url.pathname.startsWith("/api/hiroba/")) {
			try {
				if (request.method === "POST" && !checkPostOrigin(request, url)) {
					return json({ ok: false, error: "forbidden" }, 403);
				}
				if (url.pathname === "/api/hiroba/posts" && request.method === "GET")
					return await listPosts(env);
				if (url.pathname === "/api/hiroba/posts" && request.method === "POST")
					return await createPost(request, env);
				if (url.pathname === "/api/hiroba/like" && request.method === "POST")
					return await like(request, env);
				if (url.pathname === "/api/hiroba/stats" && request.method === "GET")
					return await stats(request, env, url);
				return json({ ok: false, error: "not found" }, 404);
			} catch (e) {
				console.error(e);
				return json({ ok: false, error: "server error" }, 500);
			}
		}
		if (
			request.method === "GET" &&
			(url.pathname === "/hiroba/" || url.pathname === "/hiroba")
		) {
			return hirobaPage(request, env);
		}
		return env.ASSETS.fetch(request);
	},
};
