#!/usr/bin/env python3
"""Regenerate the fixed 「今日締切の懸賞まとめ」 page from campaigns.json.

Run after the daily feed regeneration. Keeps the slug/URL fixed, updates
title/description date+count+organiser names, and rewrites the body as
cards (official image + prize + deadline) for today's and tomorrow's
deadlines. Card images come from each campaign's official page
(og:image / twitter:image, or the feed's imageURL) and are downloaded
into public/images/kensho-today-deadline/cards/; stale ones are pruned.
`published` stays at first-publication date; `updated` is today (JST).
"""
import html
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

JST = timezone(timedelta(hours=9))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FEED = os.path.join(ROOT, "public", "data", "campaigns.json")
POST = os.path.join(ROOT, "src", "content", "posts", "kensho-today-deadline.md")
CARDS_DIR = os.path.join(ROOT, "public", "images", "kensho-today-deadline", "cards")
FIRST_PUBLISHED = "2026-12-13"
METHOD_LABEL = {"form": "フォーム", "x": "X", "line": "LINE",
                "receipt": "レシート", "postcard": "はがき", "other": "その他"}
UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
      "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")


APP_CARD = (
    '<a href="https://apps.apple.com/jp/app/id6838990413" target="_blank" rel="noopener" '
    'style="display:flex;gap:14px;align-items:center;border:1px solid rgba(128,128,128,.35);'
    'border-radius:12px;padding:14px;text-decoration:none;color:inherit;margin:0 0 20px;">'
    '<span role="img" aria-label="懸賞カレンダー アプリアイコン" '
    'style="display:block;width:72px;height:72px;border-radius:22%;flex-shrink:0;'
    "background-image:url('/images/kensho-calendar/icon.png');"
    'background-size:cover;background-position:center;"></span>'
    '<span>'
    '<strong style="display:block;font-size:1.05em;">懸賞カレンダー｜締切管理アプリ</strong>'
    '<span style="display:block;opacity:.75;font-size:.9em;margin-top:4px;">'
    '締切前日に通知が来るから取りこぼしなし。毎朝おすすめ3件、応募記録もワンタップ。無料・iPhone対応</span>'
    '<span style="display:block;margin-top:6px;font-weight:700;">App Storeでダウンロード →</span>'
    "</span></a>"
)

def fmt_deadline(iso: str) -> str:
    dt = datetime.fromisoformat(iso)
    if dt.hour == 23 and dt.minute >= 59:
        return f"{dt.month}月{dt.day}日 23:59"
    if dt.hour == 0 and dt.minute == 0:
        return f"{dt.month}月{dt.day}日"
    return f"{dt.month}月{dt.day}日 {dt.hour}:{dt.minute:02d}"


def fetch(url: str, limit: int = 600_000) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read(limit)


def official_image_url(c: dict) -> str | None:
    if c.get("imageURL"):
        return c["imageURL"]
    if not c.get("entryURL"):
        return None
    try:
        page = fetch(c["entryURL"]).decode("utf-8", "ignore")
    except Exception as e:
        print(f"  image fetch failed {c['organiser']}: {e}")
        return None
    og = None
    for pat in (r'property=["\']og:image["\'][^>]*content=["\']([^"\']+)',
                r'content=["\']([^"\']+)["\'][^>]*property=["\']og:image',
                r'name=["\']twitter:image["\'][^>]*content=["\']([^"\']+)',
                r'content=["\']([^"\']+)["\'][^>]*name=["\']twitter:image'):
        m = re.search(pat, page)
        if m:
            og = urllib.parse.urljoin(c["entryURL"], html.unescape(m.group(1)))
            break
    # First content image on the official page (skip logos/icons/nav).
    skip = ("logo", "icon", "menu", "btn", "button", "sns", "header",
            "footer", "nav", "banner_small", ".svg", ".gif")
    content_img = None
    for src in re.findall(r'<img[^>]+src=["\']([^"\']+)', page):
        low = src.lower()
        if any(s in low for s in skip):
            continue
        if not re.search(r'\.(jpe?g|png|webp)(\?|$)', low):
            continue
        content_img = urllib.parse.urljoin(c["entryURL"], html.unescape(src))
        break
    if og and not any(s in og.lower() for s in ("logo", "icon")):
        return og
    return content_img or og


def download_card_image(c: dict) -> str | None:
    """Return site-relative image path, downloading the official image."""
    os.makedirs(CARDS_DIR, exist_ok=True)
    for ext in ("jpg", "png", "webp", "gif"):
        p = os.path.join(CARDS_DIR, f"{c['id']}.{ext}")
        if os.path.exists(p) and os.path.getsize(p) > 0:
            return f"/images/kensho-today-deadline/cards/{c['id']}.{ext}"
    url = official_image_url(c)
    if not url:
        return None
    try:
        data = fetch(url, limit=3_000_000)
    except Exception as e:
        print(f"  image download failed {c['organiser']}: {e}")
        return None
    if len(data) < 1000:
        return None
    ext = "jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        ext = "png"
    elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        ext = "webp"
    elif data[:3] == b"GIF":
        ext = "gif"
    path = os.path.join(CARDS_DIR, f"{c['id']}.{ext}")
    with open(path, "wb") as f:
        f.write(data)
    print(f"  image {c['organiser']}: {url[:80]} -> {path}")
    return f"/images/kensho-today-deadline/cards/{c['id']}.{ext}"


def card_html(c: dict, img: str | None) -> list[str]:
    winners = f"{c['winnerCount']}名" if c.get("winnerCount") else "人数未公表"
    esc = html.escape
    # background-image on a div, not <img>: the theme's markdown pipeline
    # rewrites <img> (zoom wrapper) and breaks the flex card layout.
    img_html = (
        '<div role="img" '
        f'aria-label="{esc(c["organiser"])} {esc(c["name"])}" '
        'style="width:112px;height:112px;border-radius:8px;flex-shrink:0;'
        f"background-image:url('{img}');background-size:cover;background-position:center;\"></div>"
        if img else
        '<div style="width:112px;height:112px;border-radius:8px;flex-shrink:0;'
        'background:#f7efe8;display:flex;align-items:center;justify-content:center;">'
        '<svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="#c0392b" '
        'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">'
        '<rect x="3" y="8" width="18" height="4" rx="1"/>'
        '<path d="M12 8v13"/><path d="M19 12v7a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2v-7"/>'
        '<path d="M7.5 8a2.5 2.5 0 0 1 0-5C11 3 12 8 12 8s1-5 4.5-5a2.5 2.5 0 0 1 0 5"/>'
        "</svg></div>"
    )
    inner = (
        '<div style="display:flex;gap:12px;align-items:flex-start;'
        'border:1px solid rgba(128,128,128,.35);border-radius:12px;padding:12px;margin:0 0 12px;">'
        f"{img_html}"
        '<div style="min-width:0;">'
        f'<div style="font-size:.85em;opacity:.75;">{esc(c["organiser"])}'
        f'｜{METHOD_LABEL.get(c.get("entryMethod", "form"), "フォーム")}応募</div>'
        f'<div style="font-weight:700;line-height:1.4;">{esc(c["name"])}</div>'
        f'<div style="line-height:1.5;">賞品：{esc(c["prize"])}（{winners}）</div>'
        f'<div style="font-weight:700;color:#c0392b;">締切：{fmt_deadline(c["deadline"])}</div>'
        "</div></div>"
    )
    if c.get("entryURL"):
        return [f'<a href="{esc(c["entryURL"], quote=True)}" '
                f'style="text-decoration:none;color:inherit;display:block;">{inner}</a>', ""]
    return [inner, ""]


def main() -> int:
    today = datetime.now(JST).date()
    tomorrow = today + timedelta(days=1)
    with open(FEED, encoding="utf-8") as f:
        campaigns = json.load(f)["campaigns"]

    def on(day):
        rows = [c for c in campaigns
                if datetime.fromisoformat(c["deadline"]).date() == day]
        return sorted(rows, key=lambda c: c["deadline"])

    todays, tomorrows = on(today), on(tomorrow)
    date_jp = f"{today.month}月{today.day}日"
    names = "、".join(c["organiser"] for c in todays[:3])

    images = {c["id"]: download_card_image(c) for c in todays + tomorrows}
    keep = {os.path.basename(p) for p in images.values() if p}
    if os.path.isdir(CARDS_DIR):
        for fn in os.listdir(CARDS_DIR):
            if fn not in keep:
                os.remove(os.path.join(CARDS_DIR, fn))

    title = f"今日締切の懸賞まとめ｜{date_jp}締切{len(todays)}件"
    if names:
        desc = (f"{names}など、{date_jp}が締切の懸賞{len(todays)}件と、"
                f"明日締切{len(tomorrows)}件をまとめたよ。"
                "全部公式のキャンペーンだよ。毎日更新中。")
    else:
        desc = (f"{date_jp}が締切の懸賞と、明日締切{len(tomorrows)}件をまとめたよ。"
                "全部公式のキャンペーンだよ。毎日更新中。")

    lines = [
        "---",
        f"title: '{title}'",
        f"published: {FIRST_PUBLISHED}",
        f"updated: {today.isoformat()}",
        f"description: '{desc}'",
        "image: '/images/kensho-today-deadline/hero.jpg'",
        "tags: ['懸賞', '今日締切', '締切']",
        "category: '懸賞解説'",
        "draft: false",
        "---",
        "",
        f"{date_jp}が締切の懸賞は**{len(todays)}件**、明日締切は**{len(tomorrows)}件**だよ。"
        "全部、公式のキャンペーンだけを載せてる。カードをタップすると公式の応募ページに飛ぶよ。"
        "締切が近い順に並べたから、気になるものから先に応募してね。このページは毎日更新してるよ。",
        "",
        APP_CARD,
        "",
        f"## 今日（{date_jp}）締切",
        "",
    ]
    if todays:
        for c in todays:
            lines += card_html(c, images[c["id"]])
    else:
        lines.append("今日締切のものは今のところ見つかってないよ。明日締切をチェックしてね。")
    lines += ["", f"## 明日（{tomorrow.month}月{tomorrow.day}日）締切", ""]
    if tomorrows:
        for c in tomorrows:
            lines += card_html(c, images[c["id"]])
    else:
        lines.append("明日締切のものは今のところ見つかってないよ。")
    lines += [
        "",
        "## 締切を逃さないコツ",
        "",
        "懸賞は締切日がバラバラで、気づいたら終わってたってことが多いんだよね。"
        "うちは応募したものを全部記録して、締切順に並べて管理してるよ。"
        "その仕組みをそのままアプリにしたのが「懸賞カレンダー」で、締切前日に通知が来るから取りこぼしが減るよ。",
        "",
        "- [今月締切の懸賞まとめ](/blog/kensho-monthly-deadline/)",
        "- [12月締切の懸賞まとめ](/blog/kensho-december-deadline/)",
        "- [現金・Amazonギフトカード・JCBギフトカードが当たる懸賞まとめ30件](/blog/kensho-giftcard-cash/)",
        "- [食品・お酒の懸賞まとめ](/blog/kensho-food/)",
        "- [チケット・招待券の懸賞まとめ](/blog/kensho-ticket/)",
        "- [日用品・生活雑貨の懸賞まとめ](/blog/kensho-daily-goods/)",
        "- [サンプル・モニター・その他の懸賞まとめ](/blog/kensho-sample-other/)",
        "- [来月締切の懸賞まとめ（フォーム応募のみ厳選）](/blog/kensho-january-deadline/)",
        "- [今週締切×フォーム応募のみの懸賞まとめ](/blog/kensho-this-week-form/)",
        "- [フォーム応募のみ×当選100名以上の懸賞まとめ](/blog/kensho-form-many-winners/)",
        "- [当選人数100名以上の懸賞まとめ](/blog/kensho-many-winners/)",
        "- [高額賞品の懸賞まとめ](/blog/kensho-high-value/)",
        "- [X・LINEで応募できる懸賞まとめ](/blog/kensho-x-line/)",
        "",
    ]

    with open(POST, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    got = sum(1 for p in images.values() if p)
    print(f"wrote {POST}: today={len(todays)} tomorrow={len(tomorrows)} images={got}/{len(images)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
