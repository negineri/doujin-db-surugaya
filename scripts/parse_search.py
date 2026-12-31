#!/usr/bin/env python3
"""駿河屋 買取検索ページ (/kaitori/search_buy) の HTML を解析し JSONL を出力する。

使い方:
    python3 scripts/parse_search.py input.html > out.jsonl
    python3 scripts/parse_search.py input.html --crawled-at 2027-01-01T00:00:00+09:00
"""

import argparse
import json
import re
import sys
from datetime import datetime, timezone, timedelta

JST = timezone(timedelta(hours=9))

ROW_RE = re.compile(r'<tr class="listap[^"]*">(.*?)</tr>', re.S)
CATEGORY_RE = re.compile(r'<div class="category">\s*(.*?)\s*</div>', re.S)
TITLE_RE = re.compile(r'<h3 class="product-name">(.*?)</h3>', re.S)
DETAIL_RE = re.compile(r'href="/kaitori/kaitori_detail/([^"]+)"')
INFO_RE = re.compile(
    r"</td>\s*<td>\s*([0-9/]+)?<br>\s*([^<]*)<br>\s*([A-Z0-9-]+)\s*</td>", re.S
)
PRICE_RE = re.compile(r'<div class="price-grade">\s*<span>([0-9,]+)円</span>', re.S)
# カート用 hidden input の方が機械可読性が高い。-1 は「メールにてお見積」(価格未定)
KAKAKU_RE = re.compile(r'name="kakaku(?:=[A-Z0-9-]+)?"\s+value="(-?[0-9]+)"')
COUNT_RE = re.compile(r"該当件数：([0-9,]+)件")


def clean(s: str) -> str:
    s = re.sub(r"<[^>]+>", "", s)
    for entity, rep in (("&amp;", "&"), ("&quot;", '"'), ("&#039;", "'"), ("&lt;", "<"), ("&gt;", ">")):
        s = s.replace(entity, rep)
    return re.sub(r"\s+", " ", s).strip()


def parse_title(raw: str) -> dict:
    """「タイトル / サークル」または「タイトル / 作者 / サークル」形式を分割する。"""
    parts = [clean(p) for p in raw.split(" / ")]
    if len(parts) >= 3:
        return {"title": parts[0], "author": " / ".join(parts[1:-1]), "circle": parts[-1]}
    if len(parts) == 2:
        return {"title": parts[0], "author": None, "circle": parts[1]}
    return {"title": parts[0], "author": None, "circle": None}


def parse(html: str, crawled_at: str) -> list[dict]:
    records = []
    for row in ROW_RE.finditer(html):
        block = row.group(0)
        m_title = TITLE_RE.search(block)
        if not m_title:
            continue
        m_detail = DETAIL_RE.search(block)
        code = m_detail.group(1) if m_detail else None
        m_cat = CATEGORY_RE.search(block)
        m_info = INFO_RE.search(block)
        m_kakaku = KAKAKU_RE.search(block)
        m_price = PRICE_RE.search(block)

        release_date = clean(m_info.group(1)).replace("/", "-") if m_info and m_info.group(1) else None
        model = clean(m_info.group(2)) if m_info else None

        if m_kakaku and int(m_kakaku.group(1)) >= 0:
            buy_price, price_type = int(m_kakaku.group(1)), "fixed"
        elif m_kakaku:
            buy_price, price_type = None, "mail_estimate"  # メールにてお見積
        elif m_price:
            buy_price, price_type = int(m_price.group(1).replace(",", "")), "fixed"
        else:
            buy_price, price_type = None, "unknown"

        record = {
            "product_code": code,
            "category": clean(m_cat.group(1)) if m_cat else None,
            **parse_title(m_title.group(1)),
            "model_number": model or None,
            "release_date": release_date or None,
            "buy_price": buy_price,
            "price_type": price_type,
            "url": f"https://www.suruga-ya.jp/kaitori/kaitori_detail/{code}" if code else None,
            "crawled_at": crawled_at,
        }
        records.append(record)
    return records


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("html", help="取得済みの検索結果 HTML")
    ap.add_argument("--crawled-at", default=None)
    args = ap.parse_args()

    html = open(args.html, encoding="utf-8", errors="replace").read()
    crawled_at = args.crawled_at or datetime.now(JST).isoformat(timespec="seconds")

    total = COUNT_RE.search(html)
    if total:
        print(f"# 該当件数: {total.group(1)}", file=sys.stderr)
    records = parse(html, crawled_at)
    print(f"# {len(records)} 件解析", file=sys.stderr)
    for r in records:
        print(json.dumps(r, ensure_ascii=False))


if __name__ == "__main__":
    main()
