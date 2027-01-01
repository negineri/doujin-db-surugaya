#!/usr/bin/env python3
"""JSONL を Parquet に変換する(Hugging Face Dataset 用の正データ)。

使い方:
    python3 scripts/to_parquet.py data/doujin.jsonl data/doujin.parquet
"""

import json
import sys
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

# Hugging Face / datasets で扱いやすいよう型を固定する
SCHEMA = pa.schema([
    ("product_code", pa.string()),
    ("category", pa.string()),
    ("title", pa.string()),
    ("author", pa.string()),
    ("circle", pa.string()),
    ("model_number", pa.string()),
    ("release_date", pa.string()),  # YYYY-MM-DD(欠損 null)。日付型は運用決定まで string とする
    ("url", pa.string()),
    ("first_seen_at", pa.string()),  # ISO8601(JST)。初回確認日時
    ("last_seen_at", pa.string()),   # ISO8601(JST)。最終確認日時
])


def main() -> None:
    if len(sys.argv) != 3:
        print(__doc__, file=sys.stderr)
        sys.exit(1)
    src, dst = Path(sys.argv[1]), Path(sys.argv[2])

    rows = [json.loads(line) for line in src.read_text(encoding="utf-8").splitlines() if line.strip()]
    table = pa.Table.from_pylist(rows, schema=SCHEMA)
    pq.write_table(table, dst, compression="zstd")
    print(f"{src} -> {dst}: {table.num_rows} 行", file=sys.stderr)


if __name__ == "__main__":
    main()
