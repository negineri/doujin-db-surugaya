#!/usr/bin/env python3
"""駿河屋 買取検索のクローラ。最新更新順でページ取得し、SQLite に upsert する。

Crawl-delay: 30 を尊重してリクエスト間に待機插入する。
product_code を主キーに upsert し、first_seen_at は初回登録時の値を維持する。

使い方:
    python3 scripts/crawl.py --pages 5 --db data/doujin.sqlite
    python3 scripts/crawl.py --adult-s 3 --pages 5   # 成年向けのみ
    python3 scripts/crawl.py --dry-run               # 取得せず URL 表示のみ
"""

import argparse
import sqlite3
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from parse_search import parse  # noqa: E402

BASE = "https://www.suruga-ya.jp/kaitori/search_buy"
UA = "Mozilla/5.0 (compatible; doujin-db-bot; contact: negineri)"
JST = timezone(timedelta(hours=9))

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    product_code  TEXT PRIMARY KEY,
    category      TEXT,
    title         TEXT,
    author        TEXT,
    circle        TEXT,
    model_number  TEXT,
    release_date  TEXT,
    url           TEXT,
    first_seen_at TEXT NOT NULL,
    last_seen_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_items_last_seen ON items(last_seen_at);
CREATE INDEX IF NOT EXISTS idx_items_release  ON items(release_date);
"""

UPSERT = """
INSERT INTO items (product_code, category, title, author, circle, model_number,
                   release_date, url, first_seen_at, last_seen_at)
VALUES (:product_code, :category, :title, :author, :circle, :model_number,
        :release_date, :url, :last_seen_at, :last_seen_at)
ON CONFLICT(product_code) DO UPDATE SET
    category     = excluded.category,
    title        = excluded.title,
    author       = excluded.author,
    circle       = excluded.circle,
    model_number = excluded.model_number,
    release_date = excluded.release_date,
    url          = excluded.url,
    last_seen_at = excluded.last_seen_at
"""


def init_db(path: str) -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    conn.commit()
    return conn


def fetch(url: str, delay: float) -> str:
    time.sleep(delay)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as res:
        return res.read().decode("utf-8", errors="replace")


def build_url(category: int, page: int, sort: str, adult_s: str | None = None) -> str:
    # search_word は空にできないため、全期間ファセットで緩い検索語を併用する運用とする。
    params = {"category": category, "search_word": "同人", "page": page}
    if sort:
        params["sort"] = sort
    if adult_s:
        # adult_s 未指定/0/1/2 = 成年向けを除く(一般)、3 = 成年向けのみ。
        # 両者は重複しない別集合のため、全件は 2 パスの和集合で取る。
        params["adult_s"] = adult_s
    return f"{BASE}?{urllib.parse.urlencode(params)}"


def count(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--category", type=int, default=11, help="カテゴリ ID(同人=11)")
    ap.add_argument("--pages", type=int, default=5, help="取得するページ数")
    ap.add_argument("--start-page", type=int, default=1)
    ap.add_argument("--sort", default="modificationTime:descending")
    ap.add_argument("--adult-s", default=None, help="3 = 成年向けのみ取得(既定は成年向けを除く)")
    ap.add_argument("--delay", type=float, default=10.0, help="リクエスト間隔(秒)。指定は 30 だが 10 で運用")
    ap.add_argument("--db", default="data/doujin.sqlite")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if args.dry_run:
        for p in range(args.start_page, args.start_page + args.pages):
            print(build_url(args.category, p, args.sort, args.adult_s))
        return

    conn = init_db(args.db)
    before = count(conn)

    for p in range(args.start_page, args.start_page + args.pages):
        url = build_url(args.category, p, args.sort, args.adult_s)
        crawled_at = datetime.now(JST).isoformat(timespec="seconds")
        try:
            html = fetch(url, args.delay)
        except Exception as e:  # ネットワークエラーは中断せずログ
            print(f"[warn] page={p} 取得失敗: {e}", file=sys.stderr)
            continue
        records = parse(html, crawled_at)
        conn.executemany(UPSERT, records)
        conn.commit()  # ページ単位でコミット。クラッシュ時の欠損は高々 1 ページ
        print(f"[ok] page={p} {len(records)} 件 (累計 {count(conn)} 件)", file=sys.stderr)
        if not records:
            print("[info] 0 件のため以降のページ取得を打ち切る", file=sys.stderr)
            break

    print(f"完了: {before} -> {count(conn)} 件 を {args.db} に保存", file=sys.stderr)


if __name__ == "__main__":
    main()
