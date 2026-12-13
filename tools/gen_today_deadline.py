#!/usr/bin/env python3
"""Regenerate the fixed 「今日締切の懸賞まとめ」 page from campaigns.json.

Run after the daily feed regeneration. Keeps the slug/URL fixed, updates
title/description date+count+organiser names, and rewrites the body with
today's and tomorrow's deadlines. `published` stays at first-publication
date; `updated` is set to today (JST).
"""
import json
import os
import sys
from datetime import datetime, timedelta, timezone

JST = timezone(timedelta(hours=9))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FEED = os.path.join(ROOT, "public", "data", "campaigns.json")
POST = os.path.join(ROOT, "src", "content", "posts", "kensho-today-deadline.md")
FIRST_PUBLISHED = "2026-12-13"


def fmt_deadline(iso: str) -> str:
    dt = datetime.fromisoformat(iso)
    if dt.hour == 23 and dt.minute >= 59:
        return f"{dt.month}月{dt.day}日 23:59"
    if dt.hour == 0 and dt.minute == 0:
        return f"{dt.month}月{dt.day}日"
    return f"{dt.month}月{dt.day}日 {dt.hour}:{dt.minute:02d}"


def item_lines(c: dict) -> list[str]:
    winners = f"{c['winnerCount']}名" if c.get("winnerCount") else "人数未公表"
    lines = [
        f"- **{c['organiser']}「{c['name']}」**",
        f"  - 賞品：{c['prize']}（{winners}）",
        f"  - 締切：{fmt_deadline(c['deadline'])}",
    ]
    if c.get("entryURL"):
        lines.append(f"  - 応募先：{c['entryURL']}")
    return lines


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

    title = f"今日締切の懸賞まとめ｜{date_jp}締切{len(todays)}件"
    if names:
        desc = (f"{names}など、{date_jp}が締切の懸賞{len(todays)}件と、"
                f"明日締切{len(tomorrows)}件をまとめたよ。"
                "全部公式ページのフォーム応募だけで狙えるものだよ。毎日更新中。")
    else:
        desc = (f"{date_jp}が締切の懸賞と、明日締切{len(tomorrows)}件をまとめたよ。"
                "全部公式ページのフォーム応募だけで狙えるものだよ。毎日更新中。")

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
        "全部、公式ページのフォームから応募できるものだけを載せてる。締切が近い順に並べたから、"
        "気になるものから先に応募してね。このページは毎日更新してるよ。",
        "",
        f"## 今日（{date_jp}）締切",
        "",
    ]
    if todays:
        for c in todays:
            lines += item_lines(c)
    else:
        lines.append("今日締切のものは今のところ見つかってないよ。明日締切をチェックしてね。")
    lines += ["", f"## 明日（{tomorrow.month}月{tomorrow.day}日）締切", ""]
    if tomorrows:
        for c in tomorrows:
            lines += item_lines(c)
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
        "- [懸賞カレンダーをApp Storeで見る](https://apps.apple.com/jp/app/id6838990413)",
        "- [12月締切の懸賞まとめ52件](/blog/kensho-december-deadline/)",
        "- [現金・Amazonギフトカード・JCBギフトカードが当たる懸賞まとめ30件](/blog/kensho-giftcard-cash/)",
        "",
    ]

    with open(POST, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"wrote {POST}: today={len(todays)} tomorrow={len(tomorrows)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
