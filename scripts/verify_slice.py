#!/usr/bin/env python3
"""スライス網羅性検証: 同人ソフト(1101) × 発売年2024(2,560 件)を全ページ巡回し、
個別コード数が該当件数に一致するか(=ページ送りで取りこぼしがないか)を確認する。

使い方:
    python3 scripts/verify_slice.py
"""

import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from parse_search import parse  # noqa: E402

BASE = "https://www.suruga-ya.jp/kaitori/search_buy"
UA = "Mozilla/5.0 (compatible; doujin-db-bot; contact: negineri)"
COUNT_RE = re.compile(r"該当件数：([0-9,]+)件")


def build(page: int) -> str:
    params = {
        "category": 1101,
        "search_word": "同人",
        "restrict[]": "release_year=[2024,2024]",
        "page": page,
    }
    return f"{BASE}?{urllib.parse.urlencode(params)}"


def fetch(url: str, delay: float) -> str:
    time.sleep(delay)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as res:
        return res.read().decode("utf-8", errors="replace")


def main() -> None:
    delay = 10.0
    seen: dict[str, int] = {}
    total = None

    page = 1
    while True:
        html = fetch(build(page), delay)
        if total is None:
            m = COUNT_RE.search(html)
            total = int(m.group(1).replace(",", "")) if m else 0
            print(f"該当件数: {total}", flush=True)
        recs = parse(html, "verify")
        if not recs:
            print(f"page={page}: 0 件。巡回終了", flush=True)
            break
        for r in recs:
            seen.setdefault(r["product_code"], page)
        if page % 20 == 0:
            print(f"page={page}: 個別 {len(seen)} 件", flush=True)
        if len(seen) >= total:
            print(f"page={page}: 該当件数に到達。巡回終了", flush=True)
            break
        page += 1

    dup_pages = page  # 巡回したページ数
    print(f"結果: 巡回 {dup_pages} ページ / 個別 {len(seen)} 件 / 該当 {total} 件"
          f" / カバレッジ {len(seen)/total:.1%}", flush=True)


if __name__ == "__main__":
    main()
