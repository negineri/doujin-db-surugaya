#!/usr/bin/env bash
# 定期 HF 書き出し:SQLite → Parquet → HF Dataset
# 公開であると同時に「VM が壊れてもやり直せないデータ」のバックアップを兼ねる。
# cron 例(日次): 10 4 * * * /path/to/doujin-db-surugaya/ops/snapshot_hf.sh >> /path/to/doujin-db-surugaya/snapshot.log 2>&1
set -euo pipefail
cd "$(dirname "$0")/.."

: "${HF_REPO:=negineri/doujin-db}"
: "${HF_TOKEN:?HF_TOKEN を設定してください}"

python3 scripts/to_parquet.py data/doujin.sqlite data/doujin.parquet
python3 scripts/upload_hf.py --repo "$HF_REPO"
