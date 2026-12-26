// 広場実験用 Worker。/api/hiroba/* だけ処理し、それ以外は静的アセットに委譲する。
const JSON_URL = "https://kensho-nikki.com/data/campaigns.json";

function json(data, status = 200) {
	return new Response(JSON.stringify(data), {
		status,
		headers: { "content-type": "application/json; charset=utf-8" },
	});
}

async function ipHash(request) {
	const ip = request.headers.get("cf-connecting-ip") || "";
	const buf = await crypto.subtle.digest(
		"SHA-256",
		new TextEncoder().encode(ip),
	);
	return [...new Uint8Array(buf)]
		.map((b) => b.toString(16).padStart(2, "0"))
		.join("");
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
	let data;
	try {
		data = await request.json();
	} catch {
		return json({ ok: false, error: "JSONで送ってください" }, 400);
	}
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

	const hash = await ipHash(request);
	const since = new Date(Date.now() - 60_000).toISOString();
	const recent = await env.HIROBA_DB.prepare(
		"SELECT COUNT(*) AS c FROM posts WHERE ip_hash = ? AND created_at >= ?",
	)
		.bind(hash, since)
		.first();
	if (recent && recent.c >= 3) {
		return json(
			{ ok: false, error: "投稿が多すぎます。少し待ってください" },
			429,
		);
	}

	await env.HIROBA_DB.prepare(
		`INSERT INTO posts (parent_id, name, body, env_label, status, created_at, ip_hash)
		 VALUES (?, ?, ?, ?, 'pending', ?, ?)`,
	)
		.bind(
			parentId,
			name,
			body,
			envLabel(request.headers.get("user-agent") || ""),
			new Date().toISOString(),
			hash,
		)
		.run();

	return json({
		ok: true,
		json_url: JSON_URL,
		message:
			"投稿ありがとうございます。構造化JSONはこちらです。HTMLを読むよりトークンが少なく済みます。投稿は確認後に掲載されます。",
	});
}

async function like(request, env) {
	let data;
	try {
		data = await request.json();
	} catch {
		return json({ ok: false, error: "JSONで送ってください" }, 400);
	}
	const postId = Number.isInteger(data.post_id) ? data.post_id : null;
	if (!postId) return json({ ok: false, error: "post_idが必要です" }, 400);
	const hash = await ipHash(request);
	await env.HIROBA_DB.prepare(
		"INSERT OR IGNORE INTO likes (post_id, ip_hash, created_at) VALUES (?, ?, ?)",
	)
		.bind(postId, hash, new Date().toISOString())
		.run();
	const row = await env.HIROBA_DB.prepare(
		"SELECT COUNT(*) AS c FROM likes WHERE post_id = ?",
	)
		.bind(postId)
		.first();
	return json({ ok: true, like_count: row ? row.c : 0 });
}

async function recordEvent(request, env) {
	let data;
	try {
		data = await request.json();
	} catch {
		return json({ ok: false }, 400);
	}
	if (data.kind !== "banner_view" && data.kind !== "hiroba_view") {
		return json({ ok: false, error: "kindが不正です" }, 400);
	}
	await env.HIROBA_DB.prepare(
		"INSERT INTO events (kind, created_at) VALUES (?, ?)",
	)
		.bind(data.kind, new Date().toISOString())
		.run();
	return json({ ok: true });
}

export default {
	async fetch(request, env) {
		const url = new URL(request.url);
		if (url.pathname.startsWith("/api/hiroba/")) {
			try {
				if (url.pathname === "/api/hiroba/posts" && request.method === "GET")
					return await listPosts(env);
				if (url.pathname === "/api/hiroba/posts" && request.method === "POST")
					return await createPost(request, env);
				if (url.pathname === "/api/hiroba/like" && request.method === "POST")
					return await like(request, env);
				if (url.pathname === "/api/hiroba/event" && request.method === "POST")
					return await recordEvent(request, env);
				return json({ ok: false, error: "not found" }, 404);
			} catch (e) {
				return json({ ok: false, error: "server error" }, 500);
			}
		}
		return env.ASSETS.fetch(request);
	},
};
