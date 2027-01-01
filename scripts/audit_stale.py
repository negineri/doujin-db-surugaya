#!/usr/bin/env python3
"""カタログ脱落の標本調査。

long 期間 last_seen_at が更新されていないレコードからランダムに抜き出し、
詳細ページを再取得してまだ掲載されているかを確認する。
脱落率を標本から母集団へ外挿して報告する(フル再クロールの代替)。

使い方:
    python3 scripts/audit_stale.py --db data/seed.jsonl --sample 30
    python3 scripts/audit_stale.py --older-than-days 0 --sample 3   # 動作確認用
"""

import argparse
import json
import random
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
    ap.add_argument("--db", default="data/seed.jsonl")
    ap.add_argument("--sample", type=int, default=30, help="標本数。Crawl-delay 30 なら 30 件で約 15 分")
    ap.add_argument("--older-than-days", type=float, default=90, help="last_seen_at が N 日以上前のレコードを候補にする")
    ap.add_argument("--delay", type=float, default=31.0)
    ap.add_argument("--random-seed", type=int, default=None)
    args = ap.parse_args()

    rows = [json.loads(l) for l in Path(args.db).read_text(encoding="utf-8").splitlines() if l.strip()]
    cutoff = datetime.now(JST) - timedelta(days=args.older_than_days)
    pool = [r for r in rows if datetime.fromisoformat(r["last_seen_at"]) < cutoff]
    print(f"総レコード {len(rows)} 件、候補プール(last_seen_at > {args.older_than_days}日前) {len(pool)} 件", file=sys.stderr)
    if not pool:
        print("候補がありません。--older-than-days を下げて確認してください", file=sys.stderr)
        return

    rng = random.Random(args.random_seed)
    sample = rng.sample(pool, min(args.sample, len(pool)))

    alive = stale = unknown = 0
    for i, r in enumerate(sample, 1):
        verdict = is_alive(r["url"], args.delay)
        if verdict is True:
            alive += 1
        elif verdict is False:
            stale += 1
        else:
            unknown += 1
        mark = {True: "生存", False: "脱落", None: "判定不能"}[verdict]
        print(f"[{i}/{len(sample)}] {r['product_code']} -> {mark}", file=sys.stderr)

    judged = alive + stale
    print(
        f"標本 {len(sample)} 件: 生存 {alive} / 脱落 {stale} / 判定不能 {unknown}",
        file=sys.stderr,
    )
    if judged:
        rate = stale / judged
        est = rate * len(pool)
        print(f"脱落率(判定分のみ): {rate:.1%} → 候補プール {len(pool)} 件への外挿: 約 {est:.0f} 件", file=sys.stderr)


if __name__ == "__main__":
    main()
