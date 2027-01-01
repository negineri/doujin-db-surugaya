#!/usr/bin/env python3
"""SQLite / JSONL を Parquet に変換する(Hugging Face Dataset 用の正データ)。

入力拡張子で判定する(.sqlite → SQLite、.jsonl → JSONL)。

使い方:
    python3 scripts/to_parquet.py data/doujin.sqlite data/doujin.parquet
"""

import json
import sqlite3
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

COLUMNS = [f.name for f in SCHEMA]


def load_rows(src: Path) -> list[dict]:
    if src.suffix in (".sqlite", ".sqlite3", ".db"):
        conn = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
        try:
            query = f"SELECT {', '.join(COLUMNS)} FROM items ORDER BY product_code"
            return [dict(zip(COLUMNS, row)) for row in conn.execute(query)]
        finally:
            conn.close()
    return [json.loads(line) for line in src.read_text(encoding="utf-8").splitlines() if line.strip()]


def main() -> None:
    if len(sys.argv) != 3:
        print(__doc__, file=sys.stderr)
        sys.exit(1)
    src, dst = Path(sys.argv[1]), Path(sys.argv[2])

    rows = load_rows(src)
    table = pa.Table.from_pylist(rows, schema=SCHEMA)
    pq.write_table(table, dst, compression="zstd")
    print(f"{src} -> {dst}: {table.num_rows} 行", file=sys.stderr)


if __name__ == "__main__":
    main()
