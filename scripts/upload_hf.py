#!/usr/bin/env python3
"""データ(Parquet / JSONL)を Hugging Face Dataset リポジトリへアップロードする。

使い方:
    export HF_TOKEN=hf_xxx
    python3 scripts/upload_hf.py --repo negineri/doujin-db --data-dir data

アップロード対象: data/ 直下の *.parquet と *.jsonl。
コミットメッセージは取得日時を自動付与する(revisions がスナップショット履歴になる)。
"""

import argparse
import os
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

JST = timezone(timedelta(hours=9))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True, help="HF Dataset repo id(例: negineri/doujin-db)")
    ap.add_argument("--data-dir", default="data")
    ap.add_argument("--private", action="store_true")
    args = ap.parse_args()

    try:
        from huggingface_hub import HfApi
    except ImportError:
        print("huggingface_hub が必要です: python3 -m pip install --user huggingface_hub", file=sys.stderr)
        sys.exit(1)

    data_dir = Path(args.data_dir)
    files = sorted(p for p in data_dir.iterdir() if p.suffix in (".parquet", ".jsonl"))
    if not files:
        print(f"{data_dir} にアップロード対象がありません", file=sys.stderr)
        sys.exit(1)

    api = HfApi(token=os.environ.get("HF_TOKEN"))
    api.create_repo(args.repo, repo_type="dataset", private=args.private, exist_ok=True)

    ts = datetime.now(JST).isoformat(timespec="seconds")
    # JSONL マスターはローカル管理とし、HF へは Parquet とデータセットカードのみ置く
    # (スナップショット上書き方式ではファイル数を減らすほど履歴の肥大化を抑えられるため)
    allow = ["*.parquet", "data/*.parquet", "README.md"]
    if Path("README.md").exists():  # データセットカード
        allow.append("README.md")
    api.upload_folder(
        folder_path=".",
        repo_id=args.repo,
        repo_type="dataset",
        allow_patterns=allow,
        commit_message=f"update: {ts}",
    )
    print(f"アップロード完了: {args.repo} ({len(files)} ファイル, {ts})", file=sys.stderr)


if __name__ == "__main__":
    main()
