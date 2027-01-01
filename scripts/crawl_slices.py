#!/usr/bin/env python3
"""スライス分割クローラ(全件バックフィル本体)。

検索の後端は 1 クエリあたり約 20,000 件(page 1,000)までしかページ送りできない。
そのため「発売年範囲 × 元ネタファセット」で再帰分割し、
各リーフ(スライス)を端まで巡回して SQLite に upsert する。

- 発売日 null の商品は年範囲 [a,b] に含まれない(実測で約 14.5%)。
  年を付けないスライス(null バケット)を別途巡回する。
- 各スライスの「該当件数 vs 実取得件数」を slices テーブルに記録し、
  カバレッジを機械的に検証できるようにする。

使い方:
    python3 scripts/crawl_slices.py --start-year 2027 --end-year 2020      # 年範囲指定
    python3 scripts/crawl_slices.py --null-years                           # 発売日 null バケット
    python3 scripts/crawl_slices.py --adult                                # adult_s=3 モード
    python3 scripts/crawl_slices.py --max-per-query 15000 --delay 10
"""

import argparse
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from parse_search import parse  # noqa: E402
from crawl import init_db, UPSERT, UA, JST  # noqa: E402

BASE = "https://www.suruga-ya.jp/kaitori/search_buy"
COUNT_RE = re.compile(r"該当件数：([0-9,]+)件")
# 元ネタファセットのリンク(restrict[]=subgenre=...)を抽出する
SUBGENRE_RE = re.compile(r'restrict\[\]=subgenre=([^\'"&<]+)')

PAGE_LIMIT = 1000  # 1 クエリのページ送り上限(実測 20,000 件)


def fetch(url: str, delay: float) -> str:
    time.sleep(delay)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    return urllib.request.urlopen(req, timeout=60).read().decode("utf-8", errors="replace")


def build(category: int, page: int, year_range: str | None, subgenre: str | None, adult_s: str | None) -> str:
    params: dict = {"category": category, "search_word": "同人", "page": page}
    restricts = []
    if year_range:
        restricts.append(f"release_year={year_range}")
    if subgenre:
        restricts.append(f"subgenre={subgenre}")
    if restricts:
        params["restrict[]"] = restricts
    if adult_s:
        params["adult_s"] = adult_s
    return f"{BASE}?{urllib.parse.urlencode(params, doseq=True)}"


def get_count(html: str) -> int:
    m = COUNT_RE.search(html)
    return int(m.group(1).replace(",", "")) if m else 0


def extract_subgenres(html: str) -> list[str]:
    """元ネタファセットの値を重複なしで返す(URL デコード済み)。"""
    seen, out = set(), []
    for raw in SUBGENRE_RE.findall(html):
        v = urllib.parse.unquote(raw)
        if v not in seen:
            seen.add(v)
            out.append(v)
    return out


def walk_slice(conn, category: int, year_range: str | None, subgenre: str | None,
               adult_s: str | None, delay: float, label: str) -> dict:
    """スライスを端まで巡回して upsert し、統計を返す。"""
    seen: set[str] = set()
    total = None
    page = 1
    subgenres: list[str] = []
    while page <= PAGE_LIMIT:
        url = build(category, page, year_range, subgenre, adult_s)
        try:
            html = fetch(url, delay)
        except Exception as e:
            print(f"[warn] {label} page={page} 取得失敗: {e}", file=sys.stderr, flush=True)
            page += 1
            continue
        if total is None:
            total = get_count(html)
            if total == 0:
                break
            subgenres = extract_subgenres(html)
        recs = parse(html, datetime.now(JST).isoformat(timespec="seconds"))
        if not recs:
            break
        conn.executemany(UPSERT, recs)
        conn.commit()
        seen.update(r["product_code"] for r in recs)
        if len(seen) >= total or len(seen) >= PAGE_LIMIT * 20:
            break
        page += 1

    stats = {
        "label": label, "total": total or 0, "got": len(seen),
        "pages": page, "subgenres": len(subgenres),
    }
    print(f"[slice] {label}: 該当 {stats['total']:,} / 取得 {stats['got']:,}"
          f" ({stats['pages']} ページ, 元ネタ {len(subgenres)})"
          f"{' 分割要' if stats['got'] < stats['total'] else ''}", file=sys.stderr, flush=True)
    return stats


def record_slice(conn, stats: dict, status: str) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS slices ("
        " label TEXT PRIMARY KEY, total INTEGER, got INTEGER,"
        " pages INTEGER, status TEXT, updated_at TEXT)"
    )
    conn.execute(
        "INSERT INTO slices VALUES (?, ?, ?, ?, ?, ?)"
        " ON CONFLICT(label) DO UPDATE SET total=excluded.total, got=excluded.got,"
        " pages=excluded.pages, status=excluded.status, updated_at=excluded.updated_at",
        (stats["label"], stats["total"], stats["got"], stats["pages"], status,
         datetime.now(JST).isoformat(timespec="seconds")),
    )
    conn.commit()


def crawl_year_leaf(conn, year_range, subgenres, args, prefix: str) -> None:
    """年スライスを巡回し、取りこぼす場合は元ネタで再分割する。"""
    label = f"{prefix}{year_range}"
    stats = walk_slice(conn, args.category, year_range, None, args.adult_s, args.delay, label)
    if stats["got"] >= stats["total"]:
        record_slice(conn, stats, "complete")
        return
    # 元ネタで分割
    if not subgenres:
        # page=1 を再度取得してファセット値を得る
        html = fetch(build(args.category, 1, year_range, None, args.adult_s), args.delay)
        subgenres = extract_subgenres(html)
    for sg in subgenres:
        sub_label = f"{prefix}{year_range}/{sg}"
        st = walk_slice(conn, args.category, year_range, sg, args.adult_s, args.delay, sub_label)
        record_slice(conn, st, "complete" if st["got"] >= st["total"] else "incomplete")
    record_slice(conn, stats, "split")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--category", type=int, default=11)
    ap.add_argument("--db", default="data/doujin.sqlite")
    ap.add_argument("--delay", type=float, default=10.0)
    ap.add_argument("--adult", action="store_true", help="adult_s=3 モードで取得")
    ap.add_argument("--null-years", action="store_true", help="年範囲を付けないバケットのみ")
    ap.add_argument("--start-year", type=int, default=2027)
    ap.add_argument("--end-year", type=int, default=1970)
    args = ap.parse_args()

    adult_s = "3" if args.adult else None
    args.adult_s = adult_s  # crawl_year_leaf 側からも参照する
    prefix = f"adult3:" if args.adult else ""
    conn = init_db(args.db)

    if args.null_years:
        label = f"{prefix}no-year"
        st = walk_slice(conn, args.category, None, None, adult_s, args.delay, label)
        record_slice(conn, st, "null_probe")
        return

    y = args.start_year
    while y >= args.end_year:
        rng = f"[{y},{y}]"
        crawl_year_leaf(conn, rng, [], args, prefix)
        y -= 1


if __name__ == "__main__":
    main()
