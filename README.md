# CFTC-COT — 自社CFTC建玉フィード

CFTC公式のCOT（Commitments of Traders）レポートから、対象12銘柄の
**非商業（投機筋）・先物限定・スプレッド除く**ポジションを毎週自動取得し、
GitHub Pages上で機械可読フィードとして公開するリポジトリです。

- データの一次ソースは **CFTC公式のみ**（週次: `dea/newcot/deafut.txt`、履歴: 公式年次ZIP）
- 既存Googleスプレッドシート「CFTC」の `-data` シートと**同一スキーマ・同一符号規則**
  （USD/JPYは2026-07-21行でCFTC公式との照合一致を確認済み）

## 公開URL（GitHub Pages有効化後）

| 用途 | URL |
|---|---|
| ダッシュボード | `https://<org>.github.io/CFTC-COT/` |
| 統合フィード（JSON） | `https://<org>.github.io/CFTC-COT/data/cot-feed.json` |
| 銘柄別CSV | `https://<org>.github.io/CFTC-COT/data/csv/usdjpy.csv` 等 |

銘柄slug: `usdjpy` `eurjpy` `gbpusd` `eurusd` `audusd` `sp500` `nikkei225` `nydow` `wti` `gold` `copper` `us10y`

## 初回セットアップ手順

1. **リポジトリ作成**：GitHubで新規リポジトリ `CFTC-COT` を作成（Public推奨。
   Pages公開するため実質公開データになる点に留意）し、本フォルダの内容をpush
2. **Actions権限**：Settings → Actions → General → Workflow permissions を
   **Read and write permissions** に設定（ワークフローがdata/をcommitするため）
3. **履歴バックフィル**：Actionsタブ → `backfill-history` → Run workflow
   （start_year 既定 2005。公式ZIPは1986年まで遡及可能）
   実行ログ末尾の coverage で各銘柄の開始週を確認する
4. **Pages有効化**：Settings → Pages → Source: Deploy from a branch →
   `main` / `/ (root)` を選択
5. 翌週以降は `weekly-cot-update` が自動実行（下記スケジュール）

## 更新スケジュール

COT公表は通常 **米国時間 金曜 15:30 ET**（データは同週火曜締め）＝ JST土曜早朝。
米国の連邦祝日がある週は、公表が **月曜 15:30 ET（＝JST 火曜 4:30/5:30）** に延びます。

cron は次の4本です（時刻は UTC。JST は +9時間）。

| cron | JST | 役割 |
|---|---|---|
| `30 0 * * 6` | 土 9:30 | 通常週の本命 |
| `37 21 * * 1` | 火 6:37 | 祝日で公表が月曜に延びた週の1回目（冬時間の公表の約1時間後） |
| `7 23 * * 1` | 火 8:07 | 同・予備（1回目が遅れた／CDNが古い週を返したとき） |
| `30 0 * * 2` | 火 9:30 | 同・最後の回収（取りこぼしていれば run を赤くする） |

火曜系の3本は、朝の分析（平日 JST 9:52）に祝日の週の分を間に合わせるためのものです。
スクリプトはファイル内の as-of 日付で判定する冪等設計のため、祝日でない週に増えた回が動いても
「変更なし」で終わり、重複実行しても二重登録は発生しません。手動実行はActionsタブから可能です。

> ⚠ **予約実行は予定時刻には始まりません。** GitHub の予約実行は混雑で遅れ、実測（2026-07〜11月・36回）で
> 予定より **1.4〜9.8時間（中央値4.8時間）遅れて**始まり、近年は悪化しています（11月は 5.8〜9.8時間）。
> 「JST 9:30 に更新」ではなく「その後のどこかで更新」と読んでください。反映されたかどうかは
> `data/cot-feed.json` の `generated_at` と `report_date_latest` で確認します（詳細は
> [docs/SPEC.md](docs/SPEC.md) §11-4）。実際の遅れは各回のログの `=== health ===` の `trigger` 行に出ます。

## データ仕様

詳細は [docs/SPEC.md](docs/SPEC.md) を参照。要点:

- CSV列: `date,all,long,short,net`（既存シート `-data` 互換。`price` 列は廃止）
- `date` は火曜締め日（YYYY-MM-DD）
- **USD/JPYのみ符号変換あり**：円先物ショート＝`long`（USD/JPY買い方向）、
  net プラス＝投機筋の円ショート優勢
- **TFF拡張（v1.1）**：金融9銘柄（商品3銘柄を除く）にアセットマネジャー／
  レバレッジド・ファンドの建玉を追加（`data/csv/{slug}_tff.csv`・JSONの`tff`ブロック）。
  週次・バックフィルとも自動取得
- **状態表示（v1.2）**：偏り度（全履歴パーセンタイル）・勢い（4週差分）・AM×LevF整合状態を
  JSONの`state`ブロックとダッシュボードのバッジで表示。仮置き閾値による参考情報で売買助言ではない
- **週次の動きの判定（v1.3）**：usdjpy・eurusd・gbpusd・audusd について、最新週のネットの前週比が
  総建玉の何%か（`weekly_move.net_change_pct_of_oi`）と、±2%以上（境界を含む）なら
  「（通貨名）買い方向／売り方向」、その間は「目立った動きなし」の判定を JSON に出す。
  **usdjpy はネットが USD/JPY 方向に符号変換済みのため、増加＝円売り方向・減少＝円買い方向**。
  参考情報で売買助言ではない（[docs/SPEC.md](docs/SPEC.md) §14）
- その他銘柄は生値（`long`=非商業ロング、`short`=−非商業ショート）

## source_policy との関係

1. 本フィードは**参照・集計用**。レポートに数値を記載する場合の確定ソースは
   従来どおり **CFTC公式（cftc.gov）のみ**（本フィードは公式ファイルの機械的
   写像だが、乖離が疑われる場合は公式ビューアブル版を優先）
2. レポート記載時は**対象週（火曜締め日）を必ず明記**
3. 「ネットロング○週連続」等の期間表現の自前計算禁止ルールは従来どおり適用

## 失敗検知

このリポジトリで過去に起きた事故はいずれも「取得に失敗しているのにワークフローが
緑✅で終わる」形だったため、機械判定を入れてあります（詳細は
[docs/SPEC.md](docs/SPEC.md) §11）。

- 両ワークフローともログ末尾に `=== health ===` を出力し `RESULT: OK / DEGRADED / FAILED` を明示
- `backfill-history` は取得失敗・マッチ0件・**週数の減少**があると異常終了し、
  commitステップごと飛ばす（＝中途半端なデータはリポジトリに入らない）
- `weekly-cot-update` はLegacyを必ずcommitしたうえで、TFF失敗や鮮度異常があれば
  runを赤くする（取れたデータを捨てないため、この順序が重要）
- 火曜系の回は「先週の火曜締めを取れているか」も見る。最新の締め日が実行日（**UTC の日付**）の
  9日以上前なら取りこぼしとみなし、**最後の回（火 00:30 UTC）だけ** run を赤くする
  （途中の2回は CDN が遅れているだけのことがあるため注釈のみ）。土曜の回と手動実行は14日基準のまま
- **health が OK でも coverage の週数は目視すること**

`backfill-history` の `start_year` は「どの年のZIPを取りに行くか」だけを決めます。
範囲外の既存データが削られることはありません。

## 既知の制約

- `sp500`（13874+）と `nydow`（12460+）はConsolidatedコードのため、
  コード導入前の期間は欠測になる（バックフィルのcoverage出力で確認可能）
- 週次ファイル `deafut.txt` はCDNキャッシュで稀に旧週が返ることがある。
  その場合も次回以降の予約実行で自動回収される
- 公式FAQのとおり、報告対象トレーダーが20者未満になった銘柄はその週の
  レポートから除外される（欠測週が生じ得る）。
  実測では `nikkei225` の欠測17週がこれに該当し、**すべて2005年前半に集中**、
  2005-08-02以降は欠測なし（docs/SPEC.md §10-2）
- **`eurjpy`（EUR/JPY）は欠測が非常に多い**：2017-08-01以降の471週中238週のみ、
  在席率約51%・最長61週の連続欠測。建玉がUSD/JPYの約5%と薄く20者未満に該当しやすいため。
  **連続系列として扱わないこと**。JSONの `coverage.present_ratio` / `coverage.contiguous`
  で判定できる（docs/SPEC.md §12-2）

## ローカル実行

```bash
export PYTHONPATH=scripts
python scripts/backfill.py --start-year 2005   # 履歴再構築
python scripts/weekly_update.py                # 最新週の取り込み
python tests/test_parse.py                     # パーサ・符号規則テスト（全14ブロック）
python -m py_compile scripts/*.py tests/*.py   # 編集後の構文チェック
```

依存ライブラリなし（Python 3.10+ 標準ライブラリのみ）。
