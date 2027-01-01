---
pretty_name: 駿河屋 同人メタデータDB
tags:
  - japanese
  - metadata
  - doujinshi
  - commerce
source_datasets:
  - name: 駿河屋 買取検索
    url: https://www.suruga-ya.jp/kaitori/search_buy?category=11
dataset_info:
  features:
    - name: product_code
      dtype: string
    - name: category
      dtype: string
    - name: title
      dtype: string
    - name: author
      dtype: string
    - name: circle
      dtype: string
    - name: model_number
      dtype: string
    - name: release_date
      dtype: string
    - name: url
      dtype: string
    - name: first_seen_at
      dtype: string
    - name: last_seen_at
      dtype: string
  config_name: default
  splits:
    - name: train
      dataset_name: data/doujin.parquet
---

# doujin-db

駿河屋の買取検索(https://www.suruga-ya.jp/kaitori/search_buy)を情報源とする、
同人誌(同人カテゴリ)のメタデータデータベース。Hugging Face Dataset として継続更新することを目指す。

## 調査結果(2027-01-01 時点)

### 成年向け表示と adult_s パラメータ(検証済み)

- 既定の検索は「成年向け商品を除いて表示」(セーフサーチ中)。`p_hyoji` / `adult_s=0,1,2` はすべて既定と同じ。
- **`adult_s=3` を付けると成年向けのみが表示される**(男性向18禁同人誌 / 女性向けアダルト同人誌 など)。
  逆に **一般商品は adult_s=3 の結果に含まれない**(実測: 一般商品が 4 件中に不在)。
- 両モードは重複しない別集合のため、**全件 = 既定パス + `adult_s=3` パスの和集合**として取得する。
- 参考件数(search_word=同人、カテゴリ=11): 既定 1,877,236 件 / adult_s=3 1,309,188 件 → 合計約 319 万件。
  ページ送りは 20 件/ページのため 2 パス合計 約 159,000 リクエスト(Crawl-delay 30 で約 55 日)。
- 設定画面(Cookie / SSESS 経由、年齢認証あり)も存在するが、クロールには URL パラメータ `adult_s=3` のみで足りる(Cookie 不要)。

### エンドポイントと取得方式

- 買取検索は AJAX ではなく**サーバーサイドレンダリングの HTML**。`curl` + パースで取得可能。
- 検索結果は 1 ページ 20 件。`page=N` でページ送りで、35,090 件(1,755 ページ)の検索で 1,700 ページ目まで確認済み(上限は未到達)。
- **search_word 空では 0 件**になる(総ざらい不可)。`*` などのワイルドカードも不可。
  全件取得には検索語の分割列挙、または `restrict[]` ファセット + ページ送りの併用が必要。
- 並び替え: `sort=modificationTime:descending`(更新の新しい順)等が指定可能 → **継続更新はこれで新着/価格変動を追える**。
- robots.txt: `/kaitori/` は禁止でない。`Crawl-delay: 30` 指定あり(本プロジェクトでは 10 秒間隔で運用)。

### URL パラメータ

| パラメータ | 意味 | 例 |
|---|---|---|
| `category` | カテゴリ。同人は `11`、子カテゴリ `1100`(同人誌)/`1101`(同人ソフト)/雑貨・小物 | `category=1100` |
| `search_word` | 検索語(必須) | `search_word=少女` |
| `page` | ページ番号(1 から) | `page=2` |
| `sort` | 並び替え | `sort=modificationTime:descending` |
| `restrict[]` | ファセット絞り込み | `restrict[]=release_year=%5B2022%2C%2A%5D` |
| `p_hyoji` | 成年向け表示設定(未確認・要調査) | `p_hyoji=0` |

確認済みファセット: `release_year`(発売年)、カテゴリ、元ネタ、メーカー、`expensive_purchase`(高価買取)、メール見積、リスト変動(価格上昇中/新規追加)。

### 取得可能なフィールド

**検索結果一覧(1 レコードにつき)**: 商品コード、カテゴリ名、タイトル / 作者 / サークル(` / ` 区切り)、発売日、型番、買取価格。
価格は hidden input `kakaku` に数値で埋め込まれており、`-1` は「メールにてお見積」(価格未定)を意味する。

**詳細ページ(`/kaitori/kaitori_detail/<商品コード>`)で追加取得可能**: JAN、定価、メーカー、カテゴリ階層(同人 ≫ 同人ソフト ≫ 音楽CD ≫ ドラマ)、備考(メディア情報等)、販売ページへのリンク。

### ページ送りの壁とスライス列挙(2027-01-02 検証)

- **1 クエリにつき page 1,000(約 20,000 件)までしかページ送りできない**。
  それ以降は同じページが返る(同人誌 × 2024 年 61,028 件で page 1000/2000/3000/3051 が同一内容であることを確認)。
  「更新の新しい順」で 94,000 ページを walk しても 1 万件程度で新規が増えなくなったのはこのため。
- 2 万件未満のスライスは取りこぼしなく列挙できる: 同人ソフト × 2024 年(2,560 件)を 128 ページで
  **カバレッジ 100.0%**(重複 0)で巡回完了。
- **発売日が null の商品は年範囲 `[a,b]` に含まれない**(同人カテゴリで 271,926 件 = 約 14.5%)。
  `[*,*]` は年制限なしと同一(全件)で、null を直接指す範囲指定はない。
- `sort` 参数は不安定(発売日昇順でも単調でない)。ただし列挙には並びの正しさより
  「同じクエリを端まで歩けるか」が重要で、それは成立する。

### 全件取得の設計(スライス方式、crawl_slices.py)

```
2 モード(既定 = 一般 / adult_s=3 = 成年向け)
  × 発売年スライス release_year=[Y,Y](該当が 2 万件を超える年は元ネタ subgenre で再分割)
  × 発売日 null バケット(年を付けないスライス)
```

- 各スライスは端まで walk し、`slices` テーブルに該当件数・取得件数・ページ数・状態を記録。
  取得 < 該当 のスライスは一覧の打ち切り分として約 1〜2% 残るため、`status` で監査する。
- 実測(1993 年): 親スライス 3,719/4,154 + 元ネタ 20 分割で DB 4,073 件 = **カバレッジ 98.1%**。
- 処理時間: 1 年あたり数十〜数百リクエスト。全体で数週間〜1 ヶ月弱の見込み(10 秒間隔)。

## スキーマ案(SQLite / Parquet 共通)

| カラム | 型 | 説明 |
|---|---|---|
| `product_code` | string | 駿河屋商品コード(主キー)。`ZHORE...` 形式と数字のみ形式がある |
| `category` | string | 一覧表示のカテゴリ名(例: 男性向一般同人誌)。詳細ページ取得時は階層も追加可 |
| `title` | string | タイトル |
| `author` | string? | 作者(3 要素以上のタイトル時のみ) |
| `circle` | string? | サークル名 |
| `model_number` | string? | 型番(JAN は詳細ページのみ) |
| `release_date` | date? | 発売日 `YYYY-MM-DD` |
| `url` | string | 詳細ページ URL |
| `first_seen_at` | datetime | 初回確認日時(JST)。upsert 時に維持される |
| `last_seen_at` | datetime | 最終確認日時(JST)。鮮度管理・long 期間未確認(カタログ脱落候補)の判定に使う |

`sample/sample.jsonl` に実データ 20 件のサンプルあり(search_word=少女、1 ページ目)。

## データセット運用案(Hugging Face)

- **形式**: 真実源は **SQLite**(`data/doujin.sqlite`、gitignore 済み)。HF へは Parquet とデータセットカード(README)のみ公開する。
- **バックアップ**: 専用のバックアップ cron は持たず、**定期 HF 書き出し(`ops/snapshot_hf.sh`)が backup を兼ねる**。
  VM 消失時は HF の最新 Parquet から SQLite へ復元し、前回の書き出し以降の差分を再取得する(完全再取得は HF 公開前の損失のみ)。
- **更新方式**: スナップショット方式(定期再生成 + 上書きコミット、revisions で履歴管理)を基本に、
  価格推移を重視するなら日付パーティション(`data/YYYY-MM/*.parquet`)も検討。
- **更新戦略**: 駿河屋に「登録日時順」のソートは無い(選択肢は関連順 / 更新の新しい順 / 発売日 / 価格のみ)。
  新規登録も既存更新も `modificationTime` が動くため、日常の差分取得は `sort=modificationTime:descending`
  の上位 N ページで新着と更新をまとめて拾える。`product_code` をキーに upsert し、
  `first_seen_at` / `last_seen_at` で鮮度とカタログ脱落候補を判定する。
- **ソート・ファセット**: 一覧のソートは `sort` パラメータ。ファセット `restrict[]=purchase_hendou=新規追加`
  で「新規追加」の絞り込みも可能。
- **脱落対応方針**: フル再クロールは行わず、`scripts/audit_stale.py` による標本調査で担保する。
  `last_seen_at` が 90 日以上前のレコードから抜き取り、詳細ページの生存確認から脱落率を外挿する。
  脱落率が有意に高い場合のみ対象スライスの再取得を検討する。
- 詳細ページの取得は 1 件 = 1 リクエストのため、初回バックフィルでは全件詳細取得を避け、
  一覧ページで取れる範囲を基本とし、必要に応じ新着分のみの詳細取得を推奨。

## スクリプトの使い方

```bash
# 全件バックフィル(スライス方式)。既定モードの年巡回 → null → adult の順で実行
python3 scripts/crawl_slices.py --start-year 2027 --end-year 1970
python3 scripts/crawl_slices.py --null-years
python3 scripts/crawl_slices.py --adult --start-year 2027 --end-year 1970
python3 scripts/crawl_slices.py --adult --null-years

# 差分更新(最新更新順で N ページを upsert。日常 cron 用)
python3 scripts/crawl.py --pages 5 --db data/doujin.sqlite

# 成年向けのみ差分取得
python3 scripts/crawl.py --pages 5 --adult-s 3

# 取得前に URL 確認のみ
python3 scripts/crawl.py --pages 5 --dry-run

# HTML 1 ファイルをパースして JSONL 出力
python3 scripts/parse_search.py page.html > out.jsonl

# SQLite → Parquet(HF 用正データ)
python3 scripts/to_parquet.py data/doujin.sqlite data/doujin.parquet

# 定期 HF 書き出し(公開 + バックアップ。要 HF_TOKEN)
HF_TOKEN=hf_xxx ops/snapshot_hf.sh

# 脱落の標本調査(詳細ページを再取得して生存確認。30 件で約 15 分)
python3 scripts/audit_stale.py --sample 30

# スライス網羅性の検証(同人ソフト × 2024 を全ページ巡回)
python3 scripts/verify_slice.py
```

差分更新は cron で「crawl.py(差分)→ snapshot_hf.sh」を実行する。
HF の revisions がそのまま履歴になる。
スライス完了後のカバレッジ監査は `slices` テーブル(`status != 'complete'`)で行う。

注意: 現行の `crawl.py` は検索語に「同人」を使っている(空検索が不可のため)。
全件バックフィル時は検索語の選択(アルファベット・ひらがな・カテゴリ名列挙など)でカバー範囲が決まるため、要検討。
シード 500 件の内訳: 男性向一般同人誌 257 / 女性向け一般同人誌 181 / その他ソフト 62。
発売日は 1995〜2026 年が混在。買取価格(`buy_price` / `price_type`)はスキーマから除外済み。

## ディレクトリ構成

```
scripts/crawl_slices.py   # 全件バックフィル本体(発売年 × 元ネタのスライス分割、slices テーブルに監査情報)
scripts/crawl.py          # 差分クローラ(更新順 N ページ、SQLite へページ単位 upsert)
scripts/parse_search.py   # 検索結果 HTML → レコード変換(JSONL 出力)
scripts/to_parquet.py     # SQLite/JSONL → Parquet 変換(zstd)
scripts/upload_hf.py      # HF Dataset へのアップロード
scripts/audit_stale.py    # カタログ脱落の標本調査(SQLite クエリで候補抽出)
scripts/verify_slice.py   # スライス網羅性の検証(同人ソフト × 2024)
ops/snapshot_hf.sh        # 定期 HF 書き出し(公開 + バックアップ)
data/doujin.sqlite        # マスター DB + slices テーブル(gitignore。ローカル管理)
data/seed.jsonl           # シードデータ 500 件(テスト用フィクスチャとして保持)
data/seed.parquet         # 同上 Parquet 版(32KB)
sample/sample.jsonl       # 開発用サンプル(20 件)
requirements.txt          # pyarrow / huggingface_hub
```

## 注意事項

- データの利用・再配布は駿河屋の利用規約を確認のうえ判断する(買取価格は常に変動する参考価格)。
- クロールは Crawl-delay: 30 を尊重し、深夜帯など負荷の少ない時間帯で実行する。
- 検索結果は既定で成年向け商品が除外表示される。成年向けのみは `adult_s=3` で取得(検証済み。Cookie 不要)。
