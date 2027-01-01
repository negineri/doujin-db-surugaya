#!/usr/bin/env python3
"""カタログ脱落の標本調査。

long 期間 last_seen_at が更新されていないレコードからランダムに抜き出し、
詳細ページを再取得してまだ掲載されているかを確認する。
脱落率を標本から母集団へ外挿して報告する(フル再クロールの代替)。
生存が確認できたレコードは last_seen_at を更新する。

使い方:
    python3 scripts/audit_stale.py --sample 30
    python3 scripts/audit_stale.py --older-than-days 0 --sample 3   # 動作確認用
"""

import argparse
import random
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

UA = "Mozilla/5.0 (compatible; doujin-db-bot; contact: negineri)"
JST = timezone(timedelta(hours=9))

# 生存ページの目印(詳細ページの買取価格セクション)
ALIVE_MARKERS = ("買取価格", "商品の詳細")


def is_alive(url: str, delay: float) -> bool | None:
    """True: 掲載中 / False: 脱落 / None: 判定不能(HTTP エラー等)。"""
    time.sleep(delay)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=60) as res:
            html = res.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return False
        return None
    except Exception:
        return None
    if any(m in html for m in ALIVE_MARKERS):
        return True
    # 「該当なし」系ページには 0 件メッセージが出る
    if "検索結果は０件" in html or "見つかりません" in html:
        return False
    return None  # 判定できない体裁。脱落と断定しない


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="data/doujin.sqlite")
    ap.add_argument("--sample", type=int, default=30, help="標本数。Crawl-delay 30 なら 30 件で約 15 分")
    ap.add_argument("--older-than-days", type=float, default=90, help="last_seen_at が N 日以上前のレコードを候補にする")
    ap.add_argument("--delay", type=float, default=31.0)
    ap.add_argument("--random-seed", type=int, default=None)
    args = ap.parse_args()

    conn = sqlite3.connect(args.db)
    conn.row_factory = sqlite3.Row
    total = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
    cutoff = (datetime.now(JST) - timedelta(days=args.older_than_days)).isoformat(timespec="seconds")
    pool = conn.execute("SELECT COUNT(*) FROM items WHERE last_seen_at < ?", (cutoff,)).fetchone()[0]
    print(f"総レコード {total} 件、候補プール(last_seen_at < {args.older_than_days}日前) {pool} 件", file=sys.stderr)
    if pool == 0:
        print("候補がありません。--older-than-days を下げて確認してください", file=sys.stderr)
        return

    sql = """
        SELECT product_code, url FROM items
        WHERE last_seen_at < ?
        ORDER BY RANDOM() LIMIT ?
    """
    sample = conn.execute(sql, (cutoff, args.sample)).fetchall()

    alive = stale = unknown = 0
    now = datetime.now(JST).isoformat(timespec="seconds")
    for i, row in enumerate(sample, 1):
        verdict = is_alive(row["url"], args.delay)
        if verdict is True:
            alive += 1
            conn.execute("UPDATE items SET last_seen_at = ? WHERE product_code = ?", (now, row["product_code"]))
            conn.commit()
        elif verdict is False:
            stale += 1
        else:
            unknown += 1
        mark = {True: "生存", False: "脱落", None: "判定不能"}[verdict]
        print(f"[{i}/{len(sample)}] {row['product_code']} -> {mark}", file=sys.stderr)

    judged = alive + stale
    print(f"標本 {len(sample)} 件: 生存 {alive} / 脱落 {stale} / 判定不能 {unknown}", file=sys.stderr)
    if judged:
        rate = stale / judged
        est = rate * pool
        print(f"脱落率(判定分のみ): {rate:.1%} → 候補プール {pool} 件への外挿: 約 {est:.0f} 件", file=sys.stderr)


if __name__ == "__main__":
    main()
