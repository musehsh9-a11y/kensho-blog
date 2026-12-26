// 広場実験用 Worker。/api/hiroba/* だけ処理し、それ以外は静的アセットに委譲する。
const JSON_URL = "https://kensho-nikki.com/data/campaigns.json";
const MAX_BODY_BYTES = 8192;

function json(data, status = 200) {
	return new Response(JSON.stringify(data), {
		status,
		headers: { "content-type": "application/json; charset=utf-8" },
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

async function listPosts(env) {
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
	return json({ ok: true, posts: roots });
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
				return json({ ok: false, error: "not found" }, 404);
			} catch (e) {
				console.error(e);
				return json({ ok: false, error: "server error" }, 500);
			}
		}
		return env.ASSETS.fetch(request);
	},
};
