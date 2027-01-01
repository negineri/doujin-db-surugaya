#!/usr/bin/env python3
"""駿河屋 買取検索のクローラ。最新更新順でページ取得し、JSONL に追記する。

Crawl-delay: 30 を尊重してリクエスト間に待挿入する。
同一 product_code は最新スナップショットで上書き(upsert)する。

使い方:
    python3 scripts/crawl.py --pages 5 --out data/doujin.jsonl
    python3 scripts/crawl.py --dry-run          # 取得せず URL 表示のみ
"""

import argparse
import json
import os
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


def load_existing(path: Path) -> dict[str, dict]:
    store: dict[str, dict] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                store[rec["product_code"]] = rec
    return store


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--category", type=int, default=11, help="カテゴリ ID(同人=11)")
    ap.add_argument("--pages", type=int, default=5, help="取得するページ数")
    ap.add_argument("--start-page", type=int, default=1)
    ap.add_argument("--sort", default="modificationTime:descending")
    ap.add_argument("--adult-s", default=None, help="3 = 成年向けのみ取得(既定は成年向けを除く)")
    ap.add_argument("--delay", type=float, default=31.0, help="リクエスト間隔(秒)。Crawl-delay: 30")
    ap.add_argument("--out", default="data/doujin.jsonl")
    ap.add_argument("--save-every", type=int, default=100, help="N ページごとに中間保存(長時間バックフィル用)")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    out = Path(args.out)
    if args.dry_run:
        for p in range(args.start_page, args.start_page + args.pages):
            print(build_url(args.category, p, args.sort, args.adult_s))
        return

    out.parent.mkdir(parents=True, exist_ok=True)
    store = load_existing(out)
    before = len(store)

    def save(store: dict) -> None:
        # 一時ファイルへ書いてから rename。書き出し中のクラッシュでマスターを壊さない
        tmp = out.with_name(out.name + ".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            for rec in store.values():
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        os.replace(tmp, out)

    for p in range(args.start_page, args.start_page + args.pages):
        url = build_url(args.category, p, args.sort, args.adult_s)
        crawled_at = datetime.now(JST).isoformat(timespec="seconds")
        try:
            html = fetch(url, args.delay)
        except Exception as e:  # ネットワークエラーは中断せずログ
            print(f"[warn] page={p} 取得失敗: {e}", file=sys.stderr)
            continue
        records = parse(html, crawled_at)
        for r in records:
            code = r["product_code"]
            prev = store.get(code)
            # 初回確認時は last_seen_at をそのまま初回日時とする
            r["first_seen_at"] = (prev or {}).get("first_seen_at") or r["last_seen_at"]
            store[code] = r
        print(f"[ok] page={p} {len(records)} 件 (累計 {len(store)} 件)", file=sys.stderr)
        if not records:
            print("[info] 0 件のため以降のページ取得を打ち切る", file=sys.stderr)
            break
        if args.save_every and (p - args.start_page + 1) % args.save_every == 0:
            save(store)

    save(store)
    print(f"完了: {before} -> {len(store)} 件 を {out} に保存", file=sys.stderr)


if __name__ == "__main__":
    main()
