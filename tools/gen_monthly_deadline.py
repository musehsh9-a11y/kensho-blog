#!/usr/bin/env python3
"""Regenerate the fixed 「今月締切の懸賞まとめ」 page from campaigns.json.

Permanent URL /blog/kensho-monthly-deadline/. Title/description carry the
current month (JST) and count; body lists this month's remaining deadlines
as official-image cards, soonest first. Card helpers are shared with
gen_today_deadline.py; card images live under
public/images/kensho-monthly-deadline/cards/ and stale ones are pruned.
`published` stays at first-publication date; `updated` is today (JST).
Hero image is reused from the December-deadline article (no new generation).
"""
import json
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gen_today_deadline import APP_CARD, card_html, fetch, official_image_url

JST = timezone(timedelta(hours=9))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FEED = os.path.join(ROOT, "public", "data", "campaigns.json")
POST = os.path.join(ROOT, "src", "content", "posts", "kensho-monthly-deadline.md")
CARDS_DIR = os.path.join(ROOT, "public", "images", "kensho-monthly-deadline", "cards")
FIRST_PUBLISHED = "2026-12-15"


def download_card_image(c: dict) -> str | None:
    os.makedirs(CARDS_DIR, exist_ok=True)
    for ext in ("jpg", "png", "webp", "gif"):
        p = os.path.join(CARDS_DIR, f"{c['id']}.{ext}")
        if os.path.exists(p) and os.path.getsize(p) > 0:
            return f"/images/kensho-monthly-deadline/cards/{c['id']}.{ext}"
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
    return f"/images/kensho-monthly-deadline/cards/{c['id']}.{ext}"


def main() -> int:
    now = datetime.now(JST)
    today = now.date()
    with open(FEED, encoding="utf-8") as f:
        campaigns = json.load(f)["campaigns"]

    rows = [c for c in campaigns
            if (d := datetime.fromisoformat(c["deadline"])).year == now.year
            and d.month == now.month and d.date() >= today]
    rows.sort(key=lambda c: c["deadline"])
    week_end = today + timedelta(days=6)
    this_week = [c for c in rows if datetime.fromisoformat(c["deadline"]).date() <= week_end]
    later = [c for c in rows if c not in this_week]
    winners = sum(c["winnerCount"] for c in rows if c.get("winnerCount"))
    names = "、".join(c["organiser"] for c in rows[:3])
    ym = f"{now.year}年{now.month}月"

    images = {c["id"]: download_card_image(c) for c in rows}
    keep = {os.path.basename(p) for p in images.values() if p}
    if os.path.isdir(CARDS_DIR):
        for fn in os.listdir(CARDS_DIR):
            if fn not in keep:
                os.remove(os.path.join(CARDS_DIR, fn))

    title = f"{ym}締切の懸賞まとめ{len(rows)}件｜今月締切の公式キャンペーン"
    if names:
        desc = (f"{names}など、{ym}が締切の懸賞{len(rows)}件を締切日順にまとめたよ。"
                "全部公式のキャンペーンで、毎日更新してるから締切を逃さずチェックしてね。")
    else:
        desc = (f"{ym}が締切の懸賞を締切日順にまとめたよ。"
                "全部公式のキャンペーンで、毎日更新中。")

    lines = [
        "---",
        f"title: '{title}'",
        f"published: {FIRST_PUBLISHED}",
        f"updated: {today.isoformat()}",
        f"description: '{desc}'",
        "image: '/images/kensho-monthly-deadline/hero.jpg'",
        f"tags: ['懸賞', '{now.month}月', '締切']",
        "category: '懸賞解説'",
        "draft: false",
        "---",
        "",
        f"{ym}が締切の懸賞は、まだ**{len(rows)}件**残ってるよ（当選枠は合計{winners:,}名分）。"
        "全部、公式のキャンペーンだけを締切が近い順に並べたよ。"
        "カードをタップすると公式の応募ページに飛ぶから、気になるものから先に応募してね。"
        "このページは毎日更新してるから、ブックマークしておくと締切を逃さないよ。",
        "",
        APP_CARD,
        "",
        f"## 今週締切（{today.month}月{today.day}日〜{week_end.month}月{week_end.day}日）：{len(this_week)}件",
        "",
    ]
    if this_week:
        for c in this_week:
            lines += card_html(c, images[c["id"]])
    else:
        lines.append("今週締切のものは今のところ見つかってないよ。")
    lines += ["", f"## {now.month}月末まで締切：{len(later)}件", ""]
    if later:
        for c in later:
            lines += card_html(c, images[c["id"]])
    else:
        lines.append("今月後半締切のものは今のところ見つかってないよ。")
    lines += [
        "",
        "## 締切を逃さないコツ",
        "",
        "懸賞は締切日がバラバラで、気づいたら終わってたってことが多いんだよね。"
        "うちは応募したものを全部記録して、締切順に並べて管理してるよ。"
        "その仕組みをそのままアプリにしたのが「懸賞カレンダー」で、締切前日に通知が来るから取りこぼしが減るよ。",
        "",
        "- [今日締切の懸賞まとめ](/blog/kensho-today-deadline/)",
        "- [12月締切の懸賞まとめ](/blog/kensho-december-deadline/)",
        "- [現金・Amazonギフトカード・JCBギフトカードが当たる懸賞まとめ](/blog/kensho-giftcard-cash/)",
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
    print(f"wrote {POST}: month={ym} rows={len(rows)} this_week={len(this_week)} "
          f"later={len(later)} images={got}/{len(images)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
