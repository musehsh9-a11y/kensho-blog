#!/usr/bin/env python3
"""Generate genre/angle roundup articles from campaigns.json.

One-off mass production (2026-12-15 user request). Re-runnable: rewrites
the 8 posts from the current feed. Card images are downloaded once into
public/images/kensho-genre-cards/cards/ and reused. Facts come only
from the feed; nothing is invented.
"""
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gen_today_deadline import APP_CARD, card_html, fetch, official_image_url

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FEED = os.path.join(ROOT, "public", "data", "campaigns.json")
POSTS = os.path.join(ROOT, "src", "content", "posts")
CARDS_DIR = os.path.join(ROOT, "public", "images", "kensho-genre-cards", "cards")
TODAY_CARDS = os.path.join(ROOT, "public", "images", "kensho-today-deadline", "cards")
JST = timezone(timedelta(hours=9))
TODAY_DT = datetime.now(JST).date()
TODAY = TODAY_DT.isoformat()
MONTH_LABEL = f"{TODAY_DT.year}年{TODAY_DT.month}月"
# 「来月以降締切」ページ: slugは kensho-january-deadline のまま、対象月だけ繰り上げる
_next = (TODAY_DT.replace(day=28) + timedelta(days=4)).replace(day=1)
NEXT_MONTH = _next.strftime("%Y-%m")
NEXT_MONTH_LABEL = f"{_next.year}年{_next.month}月"


def download(c):
    os.makedirs(CARDS_DIR, exist_ok=True)
    for ext in ("jpg", "png", "webp", "gif"):
        p = os.path.join(CARDS_DIR, f"{c['id']}.{ext}")
        if os.path.exists(p) and os.path.getsize(p) > 0:
            return c["id"], f"/images/kensho-genre-cards/cards/{c['id']}.{ext}"
        p2 = os.path.join(TODAY_CARDS, f"{c['id']}.{ext}")
        if os.path.exists(p2) and os.path.getsize(p2) > 0:
            return c["id"], f"/images/kensho-today-deadline/cards/{c['id']}.{ext}"
    url = official_image_url(c)
    if not url:
        return c["id"], None
    try:
        data = fetch(url, limit=3_000_000)
    except Exception:
        return c["id"], None
    if len(data) < 1000:
        return c["id"], None
    ext = "jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        ext = "png"
    elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        ext = "webp"
    elif data[:3] == b"GIF":
        ext = "gif"
    with open(os.path.join(CARDS_DIR, f"{c['id']}.{ext}"), "wb") as f:
        f.write(data)
    return c["id"], f"/images/kensho-genre-cards/cards/{c['id']}.{ext}"


def top_names(rows, n=2):
    ranked = sorted(rows, key=lambda c: -(c.get("winnerCount") or 0))
    seen, out = set(), []
    for c in ranked:
        if c["organiser"] not in seen:
            seen.add(c["organiser"])
            out.append(c["organiser"])
        if len(out) == n:
            break
    return out


def q(s):
    return "'" + s.replace("'", "’") + "'"


def main():
    campaigns = json.load(open(FEED, encoding="utf-8"))["campaigns"]
    active = [c for c in campaigns
              if c["deadline"][:10] >= TODAY and c.get("entryURL")]
    active.sort(key=lambda c: c["deadline"])

    def genre(*gs):
        return [c for c in active if c["genre"] in gs]

    jan = [c for c in active if c["deadline"][:7] >= NEXT_MONTH]
    jan_only = [c for c in jan if c["deadline"][:7] == NEXT_MONTH]
    # 来月締切ページはフォームのみ厳選（恒久URL=全件・毎日更新と役割分担）
    jan_form = [c for c in jan_only if c["entryMethod"] == "form"]
    later_form = [c for c in jan if c["deadline"][:7] > NEXT_MONTH
                  and c["entryMethod"] == "form"]
    week_end = TODAY_DT + timedelta(days=7)
    week_form = [c for c in active if c["entryMethod"] == "form"
                 and c["deadline"][:10] <= week_end.isoformat()]
    form_many = [c for c in active if c["entryMethod"] == "form"
                 and (c.get("winnerCount") or 0) >= 100]
    many = [c for c in active if (c.get("winnerCount") or 0) >= 100]
    high = [c for c in active if (c.get("prizeYenValue") or 0) >= 1000]
    xl = [c for c in active if c["entryMethod"] in ("x", "line")]
    max_winners = max((c["winnerCount"] for c in many), default=0)
    top_prize = max(high, key=lambda c: c["prizeYenValue"], default=None)

    specs = [
        ("kensho-food", "食品・お酒の懸賞まとめ", genre("food"),
         "/images/kensho-december-deadline/hero.jpg", ["懸賞", "食品", "お酒"],
         "食べ物・飲み物系の懸賞、公式のものだけで{n}件あったよ。お菓子もお酒も調味料も入ってる。食品系は当選人数が多めのものが多いから、初心者でも狙いやすいジャンルだと思う。締切が近い順に並べたから、上からチェックしてね。"),
        ("kensho-ticket", "チケット・招待券の懸賞まとめ", genre("ticket"),
         "/images/kensho-easy-win-guide/hero.jpg", ["懸賞", "チケット", "招待券"],
         "映画・舞台・イベントのチケットや招待券が当たる懸賞、{n}件まとめたよ。チケット系は日程が決まってるものが多いから、締切だけじゃなく公演日も公式ページで確認してね。締切が近い順だよ。"),
        ("kensho-daily-goods", "日用品・生活雑貨の懸賞まとめ", genre("dailyGoods"),
         "/images/kensho-form-only/hero.jpg", ["懸賞", "日用品", "生活雑貨"],
         "洗剤とか家庭紙とか、生活にそのまま使える日用品・生活雑貨の懸賞が{n}件。地味だけど当たったら普通にうれしいやつ。締切が近い順に並べたよ。"),
        ("kensho-sample-other", "サンプル・モニター・その他ジャンルの懸賞まとめ", genre("sample", "other"),
         "/images/kensho-beginner-guide/hero.jpg", ["懸賞", "サンプル", "モニター"],
         "サンプル・モニター系と、その他ジャンルに分類した懸賞を合わせて{n}件。ジャンル分けしにくいけど面白いものが混ざってるよ。締切が近い順に並べたから、気になるものから見てね。"),
        ("kensho-january-deadline", f"{NEXT_MONTH_LABEL}締切の懸賞まとめ", jan_form + later_form,
         "/images/kensho-today-deadline/hero.jpg", ["懸賞", f"{_next.month}月", "締切"],
         f"{NEXT_MONTH_LABEL}が締切の懸賞を、フォーム応募だけで狙えるものに絞って{{n}}件まとめたよ。うち{_next.month}月締切が" + str(len(jan_form)) + "件で、残り" + str(len(later_form)) + "件はその先の締切分を末尾に分けて載せてる。全応募方法の全件版は[今月締切の懸賞まとめ](/blog/kensho-monthly-deadline/)の恒久URLで毎日更新してるから、こっちは「フォームだけでサクッと応募したい人向け」の厳選版だよ。慌てなくていい分、じっくり選べるのがいいところ。締切が近い順だよ。",
         {"title": f"{NEXT_MONTH_LABEL}締切の懸賞まとめ{len(jan_form)}件｜フォーム応募のみ厳選【{MONTH_LABEL}】",
          "desc": f"{NEXT_MONTH_LABEL}が締切の懸賞を、フォーム応募だけで狙える{len(jan_form)}件に絞ってまとめたよ。その先の締切分{len(later_form)}件も末尾に掲載。全部公式のキャンペーンで、賞品・当選人数・締切つき（{TODAY_DT.year}年{TODAY_DT.month}月{TODAY_DT.day}日時点）。",
          "sections": [(f"{NEXT_MONTH_LABEL}締切（フォーム応募のみ）{len(jan_form)}件", jan_form),
                       (f"{_next.month + 1 if _next.month < 12 else 1}月以降締切（フォーム応募のみ）{len(later_form)}件", later_form)]}),
        ("kensho-many-winners", "当選人数100名以上の懸賞まとめ", many,
         "/images/kensho-win-announcement/hero.jpg", ["懸賞", "当選人数", "大枠"],
         "当選人数が100名以上の大枠懸賞だけを{n}件集めたよ。一番多いのは" + f"{max_winners:,}名" + "枠。人数が多いからって当たるとは限らないけど、10名枠よりは気持ち的に狙いやすいよね。締切が近い順に並べたよ。"),
        ("kensho-high-value", "高額賞品の懸賞まとめ", high,
         "/images/kensho-giftcard-cash/hero.jpg", ["懸賞", "高額", "ギフトカード"],
         "賞品の金額が公表されてる中で、1,000円以上のものを{n}件集めたよ。" + (f"一番大きいのは{top_prize['organiser']}の{top_prize['prize']}。夢があるよね。" if top_prize else "") + "締切が近い順に並べたよ。"),
        ("kensho-x-line", "X・LINEで応募できる懸賞まとめ", xl,
         "/images/kensho-closed-open/hero.jpg", ["懸賞", "X", "LINE"],
         "フォームじゃなくてX・LINEから応募する懸賞、{n}件まとめたよ。フォロー＆リポストとか、LINEの友だち追加が条件のものが多いから、応募前に公式ページで条件を確認してね。締切が近い順だよ。"),
        ("kensho-this-week-form", "今週締切×フォーム応募のみの懸賞まとめ", week_form,
         "/images/kensho-december-deadline/hero.jpg", ["懸賞", "今週締切", "フォーム応募"],
         f"今日から1週間以内（{TODAY_DT.month}月{TODAY_DT.day}日〜{week_end.month}月{week_end.day}日）が締切で、フォーム応募だけで狙える懸賞を{{n}}件まとめたよ。登録もフォローもなしで、その場で応募が終わるものだけ。締切が近い順に並べたから、上から片づけていくのがおすすめだよ。このページは毎日更新してるよ。",
         {"title": f"今週締切の懸賞まとめ{{n}}件｜フォーム応募のみ【{MONTH_LABEL}】",
          "recommend": "締切が1週間以内って、後回しにすると一瞬で終わっちゃうんだよね。わたしの選び方は、まず当選人数が大きいものから応募して、残りは締切が近い順に潰していく感じ。フォームだけなら1件1〜2分で終わるから、{n}件でも今日中にだいぶ片づくよ。"}),
        ("kensho-form-many-winners", "フォーム応募のみ×当選100名以上の懸賞まとめ", form_many,
         "/images/kensho-win-announcement/hero.jpg", ["懸賞", "当選人数", "フォーム応募"],
         "フォーム応募だけで狙えて、しかも当選人数が100名以上の大枠懸賞だけを{n}件集めたよ。登録もフォローもいらないのに枠が大きい、初心者に一番やさしい組み合わせだと思う。締切が近い順に並べたよ。このページは毎日更新してるよ。",
         {"title": f"フォーム応募のみ×当選100名以上の懸賞まとめ{{n}}件【{MONTH_LABEL}】",
          "recommend": "当選人数が多いからって当たるとは限らないけど、10名枠よりは気持ち的に狙いやすいよね。わたしは枠の大きさと賞品の使いやすさで選んでるよ。サンプル系の大枠は当選人数が桁違いのことがあるから、まずそこからチェックしてみて。"}),
    ]

    used = {c["id"]: c for _, _, rows, *_ in specs for c in rows}
    with ThreadPoolExecutor(max_workers=10) as ex:
        images = dict(ex.map(download, used.values()))
    got = sum(1 for v in images.values() if v)
    print(f"images {got}/{len(images)}")

    links = [(slug, label, len(rows)) for slug, label, rows, *_ in specs]
    for slug, label, rows, hero, tags, intro, *rest in specs:
        extra = rest[0] if rest else {}
        n = len(rows)
        names = top_names(rows)
        title = f"{label}{n}件【{MONTH_LABEL}】{'・'.join(names)}ほか"
        if slug == "kensho-many-winners":
            title = f"{label}{n}件｜最大{max_winners:,}名【{MONTH_LABEL}】"
        if slug == "kensho-high-value" and top_prize:
            title = f"ギフトカード・高額賞品の懸賞まとめ{n}件｜{top_prize['prize']}ほか【{MONTH_LABEL}】"
        if slug == "kensho-food":
            title = f"食品・お酒の懸賞まとめ{n}件｜クイズ・応募フォームで当たる【{MONTH_LABEL}】"
        if extra.get("title"):
            title = extra["title"].format(n=n)
        desc_names = "、".join(top_names(rows, 3))
        desc = extra.get("desc") or (f"{desc_names}など、{label}を{n}件まとめたよ。"
                "全部公式のキャンペーンで、賞品・当選人数・締切つき。"
                f"カードをタップすると公式の応募ページに飛ぶよ（{TODAY_DT.year}年{TODAY_DT.month}月{TODAY_DT.day}日時点）。")
        if slug == "kensho-food":
            desc = (f"{desc_names}など、クイズや応募フォームで応募できる食品・お酒の懸賞を{n}件まとめたよ。"
                    "全部公式のキャンペーンで、賞品・当選人数・締切と公式応募ページへのリンクつき。"
                    f"締切が近い順に並べてあるよ（{TODAY_DT.year}年{TODAY_DT.month}月{TODAY_DT.day}日時点）。")
        if slug == "kensho-high-value" and top_prize:
            desc = (f"{top_prize['prize']}をはじめ、ギフトカードや高額賞品が当たる懸賞を{n}件まとめたよ。"
                    "全部公式のキャンペーンで、賞品・当選人数・締切と公式応募ページへのリンクつき。"
                    f"締切が近い順に並べてあるよ（{TODAY_DT.year}年{TODAY_DT.month}月{TODAY_DT.day}日時点）。")
        path = os.path.join(POSTS, slug + ".md")
        published = TODAY
        if os.path.exists(path):
            m = re.search(r"^published:\s*(\S+)", open(path, encoding="utf-8").read(), re.M)
            if m:
                published = m.group(1)
        lines = [
            "---",
            f"title: {q(title)}",
            f"published: {published}",
            f"updated: {TODAY}",
            f"description: {q(desc)}",
            f"image: {q(hero)}",
            f"tags: {tags}",
            "category: '懸賞解説'",
            "draft: false",
            "---",
            "",
            intro.format(n=n),
            "",
            APP_CARD,
            "",
        ]
        if extra.get("recommend"):
            lines += ["## わたしのおすすめ3件と選び方", "",
                      extra["recommend"].format(n=n), ""]
            for c in sorted(rows, key=lambda c: -(c.get("winnerCount") or 0))[:3]:
                d = c["deadline"][:10].split("-")
                lines.append(
                    f"- **{c['organiser']}**（{c['prize']}／当選{c.get('winnerCount') or '人数未公表'}名／"
                    f"締切{int(d[1])}月{int(d[2])}日）：当選枠が大きいから、まず応募しておきたい1件だよ")
            lines.append("")
        if extra.get("sections"):
            for heading, sec_rows in extra["sections"]:
                lines += [f"## {heading}（締切順）", ""]
                if sec_rows:
                    for c in sec_rows:
                        lines += card_html(c, images.get(c["id"]))
                else:
                    lines += ["今のところ見つかってないよ。", ""]
        else:
            lines += [f"## {label}{n}件（締切順）", ""]
            for c in rows:
                lines += card_html(c, images.get(c["id"]))
        lines += [
            "",
            "## 締切を逃さないコツ",
            "",
            "懸賞は締切日がバラバラで、気づいたら終わってたってことが多いんだよね。"
            "うちは応募したものを全部記録して、締切順に並べて管理してるよ。"
            "その仕組みをそのままアプリにしたのが「懸賞カレンダー」で、締切前日に通知が来るから取りこぼしが減るよ。",
            "",
            "## 他のまとめ",
            "",
            "- [今日締切の懸賞まとめ](/blog/kensho-today-deadline/)",
            "- [12月締切の懸賞まとめ](/blog/kensho-december-deadline/)",
            "- [今月締切の懸賞まとめ（恒久URL・毎日更新）](/blog/kensho-monthly-deadline/)",
            "- [現金・Amazonギフトカード・JCBギフトカードが当たる懸賞まとめ30件](/blog/kensho-giftcard-cash/)",
        ]
        for s2, l2, n2 in links:
            if s2 != slug:
                lines.append(f"- [{l2}{n2}件](/blog/{s2}/)")
        lines.append("")
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        print(slug, n, title)
    if os.path.isdir(CARDS_DIR):
        for fn in os.listdir(CARDS_DIR):
            if os.path.splitext(fn)[0] not in used:
                os.remove(os.path.join(CARDS_DIR, fn))


if __name__ == "__main__":
    main()
