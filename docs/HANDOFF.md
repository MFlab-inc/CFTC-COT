# CFTC-COT 引き継ぎ仕様書（Claude Code 移行用）

作成日: 2026-07-27 / 最終更新: 2026-12-19 / 対象リポジトリ: `MFlab-inc/CFTC-COT`（Public）
本書は Claude Code セッションでの作業再開に必要な全情報をまとめたもの。
**本書に書かれていない仕様は「未確定」であり、推測で実装しないこと。**

> **2026-08-09 更新**: Claude Code へ移行。収集精度に関わる不具合1件（§6-6）を修正し、
> 「失敗が緑✅で通る」問題に機械判定を入れた（§7-3）。検証記録は `docs/SPEC.md` §10-11。

---

## 0. プロジェクト概要

CFTC公式のCOT（Commitments of Traders）レポートから対象12銘柄の建玉を
毎週自動取得し、GitHub Pages上で機械可読フィードとして公開するシステム。
**稼働中・全機能検収済み（2026-07-27時点）**。

| 項目 | 値 |
|---|---|
| リポジトリ | https://github.com/MFlab-inc/CFTC-COT （Public） |
| ダッシュボード | https://mflab-inc.github.io/CFTC-COT/ |
| 統合フィード | https://mflab-inc.github.io/CFTC-COT/data/cot-feed.json |
| 銘柄別CSV | `/data/csv/{slug}.csv`（Legacy）、`/data/csv/{slug}_tff.csv`（TFF） |
| 現行スキーマ | `schema_version: "1.3"` |
| 依存ライブラリ | **なし**（Python 3.10+ 標準ライブラリのみ） |
| ホスティング | GitHub Pages（Branch: `main` / フォルダ: `/(root)`） |

### 目的
FX市況レポート（週次）およびスイング戦略の環境認識材料として、
投機筋・機関投資家・ヘッジファンドの建玉ポジションを参照する。

---

## 1. リポジトリ構成（2026-08-09時点）

※ 下記の行数は目安。正確な値は `wc -l` で都度確認すること（更新漏れが起きやすいため）。

```
CFTC-COT/
├── .github/workflows/
│   ├── weekly.yml          # 週次自動更新（cron 4本 + workflow_dispatch）
│   └── backfill.yml        # 履歴再構築（workflow_dispatch のみ）47行
├── scripts/
│   ├── symbols.py          # 銘柄マスタ（145行）
│   ├── cot_common.py       # 共通処理（469行）★中核
│   ├── release_schedule.py # CFTC公表予定表（公式の転記）と「水曜時点だけ取り込む」判定（2026-12-19追加）
│   ├── weekly_update.py    # 週次更新エントリポイント（173行）
│   └── backfill.py         # 履歴バックフィル エントリポイント（225行）
├── tests/
│   └── test_parse.py       # 検証テスト（258行・標準ライブラリのみ）
├── data/
│   ├── cot-feed.json       # ★統合フィード（自動生成・commit対象）
│   └── csv/
│       ├── {slug}.csv      # Legacy 12銘柄
│       └── {slug}_tff.csv  # TFF 9銘柄
├── index.html              # ダッシュボード（321行・単一ファイル・CSS/JS内包）
├── docs/
│   ├── SPEC.md             # データ仕様書（312行）※検証記録はここに追記する
│   └── HANDOFF.md          # 本書
├── .gitignore              # __pycache__ 等の生成物を除外
└── README.md               # セットアップ手順（85行）
```

### ローカル実行コマンド
```bash
export PYTHONPATH=scripts
python scripts/backfill.py --start-year 2005   # 履歴再構築（全銘柄・Legacy+TFF）
python scripts/weekly_update.py                # 最新週の取り込み
python tests/test_parse.py                     # 全テスト（全ブロック合格が正常。ブロック数は増減するので数えない）
                                               # ※CIでも自動実行される
```

---

## 2. データソース（すべて検証済み・推測なし）

| 区分 | URL | 備考 |
|---|---|---|
| Legacy 週次 | `https://www.cftc.gov/dea/newcot/deafut.txt` | ヘッダなし・ISO日付・整数 |
| Legacy 履歴 | `https://www.cftc.gov/files/dea/history/deacot{YYYY}.zip` | 1986〜当年 |
| TFF 週次 | `https://www.cftc.gov/dea/newcot/FinFutWk.txt` | ヘッダなし・ISO日付・整数 |
| TFF 履歴（2006-2016） | `https://www.cftc.gov/files/dea/history/fin_fut_txt_2006_2016.zip` | **特殊形式・§6参照** |
| TFF 履歴（2017〜） | `https://www.cftc.gov/files/dea/history/fut_fin_txt_{YYYY}.zip` | ヘッダあり・ISO日付 |
| 公式ページ（照合用） | `https://www.cftc.gov/MarketReports/CommitmentsofTraders/index.htm` | |

**公表タイミング**: **2026-12-16 から週2回**（どちらも米国時間 15:30 ET）。水曜公表＝前の月曜時点の分、
金曜公表（＝JST土曜早朝）＝前の水曜時点の分。**このフィードは金曜公表の水曜時点の分だけを使う**（§7-5）。
それ以前は、データは火曜締め・公表は金曜 15:30 ET の週1回。米祝日週は公表が繰り下がる（* 印の予定表あり）。

### フィールド位置（0起点・ヘッダなし前提）

**Legacy Futures-Only**（実ファイルで検証済み）
| index | 内容 |
|---|---|
| 0 | Market and Exchange Names（引用符付き・内部カンマあり） |
| 2 | As of Date（YYYY-MM-DD） |
| 3 | CFTC Contract Market Code |
| 7 | Open Interest (All) |
| 8 | Noncommercial Long (All) ※スプレッド除く |
| 9 | Noncommercial Short (All) ※スプレッド除く |

検証記録: WHEAT-SRW 行で
`NC Long(115,711) + NC Spreading(117,851) + Commercial Long(184,410) = Total Long(417,972)`
の恒等式成立を確認してフィールド位置を確定した。

**TFF**（CFTC公式の列定義ページと一致確認済み）
| index | 内容 |
|---|---|
| 7 | Open Interest (All) |
| 8/9/10 | Dealer Long / Short / Spread |
| **11/12** | **Asset Manager Long / Short**（13=Spread・不使用） |
| **14/15** | **Leveraged Funds Long / Short**（16=Spread・不使用） |
| 17-19 | Other Reportables L/S/Spread |

検証記録: JAPANESE YEN 2026-07-07 行で
「Σ各区分L＋Σスプレッド＋非報告L ＝ Tot Rept L(354,660)＋非報告L(43,443) ＝ OI(398,103)」
の恒等式成立を確認。同行のOIはLegacyフィードの同週OIとも完全一致。

---

## 3. 銘柄マスタ（`scripts/symbols.py`）

| slug | 銘柄 | CFTCコード | sign_invert | tff | 取得実績（検収済み） |
|---|---|---|---|---|---|
| usdjpy | USD/JPY | 097741 | **True** | ○ | Legacy 2005-01-04〜1,125週 / TFF 2006-06-13〜1,050週 |
| eurjpy | EUR/JPY | 399741 | False | ○ | **2026-08-09追加**。Legacy 2017-08-01〜238週 / TFF 240週（下記注） |
| gbpusd | GBP/USD | 096742 | False | ○ | 同上 |
| eurusd | EUR/USD | 099741 | False | ○ | 同上 |
| audusd | AUD/USD | 232741 | False | ○ | 同上 |
| sp500 | S&P500 | 13874+ | False | ○ | **Legacy/TFF とも 2010-06-15〜841週** |
| nikkei225 | NIKKEI225 | 240743 | False | ○ | **Legacy 1,108週**（下記注） / TFF 1,050週 |
| nydow | NYダウ | 12460+ | False | ○ | **Legacy/TFF とも 2010-06-15〜841週** |
| wti | WTI原油 | 067651 | False | × | Legacy 1,125週 |
| gold | GOLD | 088691 | False | × | Legacy 1,125週 |
| copper | 銅 | 085692 | False | × | Legacy 1,125週 |
| us10y | 米10年債 | 043602 | False | ○ | Legacy 1,125週 / TFF 1,050週 |

※ 上表の週数は 2026-07-27 時点。週次更新で毎週1週ずつ増える
（2026-08-04 週時点で Legacy 1,127 / TFF 1,052 / sp500・nydow 843 / nikkei225 Legacy 1,110）。

**欠測はすべて仕様であり不具合ではない**:
- `sp500` / `nydow`: Consolidatedコード（13874+ / 12460+）の集計開始が2010-06-15のため
- `nikkei225` Legacy が他より17週少ない件: CFTC公式ルール「報告対象トレーダーが
  20者未満の週はレポートから除外」と矛盾しない。
  **2026-08-09の実測（SPEC §10-2）**: 欠測17週は**すべて 2005-01-11〜2005-07-26 に集中**し、
  **2005-08-02以降は現在まで欠測ゼロ**。2006-06-13以降は Legacy と TFF の日付集合が完全一致
  （1,052 = 1,052・差分0件）。旧記述の「時折閾値を割る」は誤解を招くため訂正した
  （散発的に起きるのではなく、2005年前半に限られた現象）。
  ※ 除外理由そのものはCFTC公式で未確認
- `wti` / `gold` / `copper`: TFFは金融先物のみが対象のため構造的に存在しない（JSONで `tff: null`）
- **`eurjpy` は欠測が非常に多い（在席率約51%）**。2017-08-01〜2026-08-04 の471週のうち
  Legacy 238週・TFF 240週しか存在せず、**最長61週の連続欠測**がある（SPEC §12-2）。
  建玉がUSD/JPYの約5%（OI 約2万枚 vs 約42万枚）と薄く、報告者20者未満で除外されるため。
  直近1年は53週中47週あり改善しているが、**連続系列として扱ってはいけない**。
  JSONの `coverage.present_ratio` / `coverage.contiguous` で機械的に判定できる

---

## 4. 符号規則（★最重要・変更時は必ず検証すること）

| slug | sign_convention | 規則 |
|---|---|---|
| usdjpy | `usdjpy_direction(inverted)` | `long` = 円先物の非商業**ショート**（＝USD/JPY買い方向）<br>`short` = −（円先物の非商業ロング）<br>**net プラス＝投機筋の円ショート優勢** |
| 上記以外（eurjpy含む） | `raw` | `long` = 非商業ロング、`short` = −非商業ショート |

TFF側（`am_*` / `lev_*`）も**同一の符号規則**を適用する（`to_tff_row(rec, sign_invert)`）。

### ★ USD/JPY と EUR/JPY で扱いが違う理由（混同注意）
どちらも「円が絡むペア」だが、**先物の建て方が逆**なので反転の要否が異なる。

| 先物 | 建て方 | ロングの意味 | sign_invert |
|---|---|---|---|
| 日本円先物 097741 | 1円 = 何ドル | 円買い ＝ **USD/JPY下落**方向 | **True**（反転が必要） |
| ユーロ円クロス 399741 | 1ユーロ = 何円 | ユーロ買い円売り ＝ **EUR/JPY上昇**方向 | **False**（既にペア方向） |

つまり `eurjpy` は **net プラス＝投機筋のユーロロング／円ショート優勢**で、
ペア表記とそのまま同じ向きになる。ここを反転させると符号が逆になるので触らないこと。
**2026-08-09に所有者により「現在の符号設定で正しい・反転不要」と確認済み**（SPEC §12-4）。
`tests/test_parse.py::test_symbols_and_dashboard_in_sync` が
「sign_invert=True は usdjpy のみ」を機械的に固定している。

**検証記録（変更時の回帰基準・tests に固定化済み）**:
- CFTC公式 2026-07-21付 JAPANESE YEN Code-097741
  （OI=423,796 / 非商業L=107,590 / 非商業S=259,715）
  → フィード出力 `all=423796, long=259715, short=-107590, net=152125` が完全一致
- TFF 2026-07-07 usdjpy → `am_net=+48,653`, `lev_net=+90,083`
- Legacy非商業とTFF(AM+LevF)は**分類体系が異なる別レポート**であり合計は一致しない
  （実測: 2026-07-07 Legacy net=+123,778 vs AM+Lev=+138,736）。併記時は出典を区別すること

---

## 5. 出力仕様

### 5-1. CSV
- Legacy: `data/csv/{slug}.csv` 列 = `date,all,long,short,net`
- TFF: `data/csv/{slug}_tff.csv` 列 = `date,all,am_long,am_short,am_net,lev_long,lev_short,lev_net`
- `date` は締め日（YYYY-MM-DD）。〜2026-12-08 は火曜締め、**2026-12-16 以降は金曜公表の水曜時点の分だけ**（§7-5）。日付昇順でソートして書き出す

### 5-2. cot-feed.json（`build_feed_json()`）
```
meta:
  schema_version "1.3" / name / generated_at (JST文字列) / report_date_latest
  source{weekly, historical, note} / schema{各列の説明} / state_thresholds / weekly_move_thresholds / notes
symbols.{slug}:
  label / cftc_code / sign_convention / note
  coverage{first_date, last_date, weeks, span_weeks, present_ratio, max_gap_days, contiguous}
    # weeks は「保存されている行数」であって連続週数ではない。
    # span_weeks=初回〜最新の暦週数 / present_ratio=weeks÷span_weeks
    # max_gap_days=隣接2週の最大間隔 / contiguous = 最大の穴が10日以下
    #   （2026-12-16 以降は、公表予定表の上で説明できる穴（水曜時点の分の公表予定が無かった週）は数えない。SPEC §15-4）
    # contiguous=false の銘柄（eurjpy: max_gap_days=434）は連続系列として扱わないこと
  change_1w  # 直前の行が暦で1週前でなければ null（前週比として出さない）
  weeks_52   # 直近52**週（暦）**の行。件数ではないので欠測銘柄では52件未満になる
  latest / prev / change_1w{all,long,short,net}
  weeks_52[]                      # 直近52週の行
  state{...}                      # §5-3
  weekly_move: null（対象外） | {date, prev_date, net_change, oi, net_change_pct_of_oi, threshold_pct,
                                currency, judgment, direction, reason, rule}   # v1.3。SPEC §14
                                # usdjpy・eurusd・gbpusd・audusd のみ。usdjpy は net の増加＝円売り方向
  tff: null（対象外） | {available, source_report, coverage, latest, prev,
                        change_1w{am_net,lev_net}, weeks_52[{date,am_net,lev_net}], state{...}}
```

### 5-3. 状態表示（v1.2・**売買助言ではない**）

`STATE_THRESHOLDS`（`cot_common.py` 冒頭・**すべて仮置き**。JSONのmetaに転記され検証可能）
```python
percentile_extreme = [10, 90]   # p<=10 or p>=90 → extreme
percentile_biased  = [25, 75]   # p<=25 or p>=75 → biased
momentum_weeks = 4              # net の4週差分
levf_zerocross_weeks = 8        # LevF直近ゼロクロス判定の遡り週数
```

**Legacy `state`**（`legacy_state()`）
| キー | 定義 |
|---|---|
| percentile_all | 現在netの**全履歴**パーセンタイル（当該値以下の割合×100） |
| bias | extreme / biased / neutral（境界は外側に割当て＝保守側） |
| side | long / short / flat |
| momentum_4w / momentum_label | net の4週差分と方向ラベル（積み増し/縮小/横ばい）。<br>**欠測をまたぐ場合は null**（「4件前」が暦で4週前でないときは数値を出さない） |

**TFF `tff.state`**（`tff_alignment()`）
| キー | 定義 |
|---|---|
| alignment | `aligned`（AM・LevF符号一致＝持続性高）/ `divergence_warning`（不一致かつLevFが直近8週内にゼロクロス＝転換警戒）/ `mixed`（不一致・直近クロスなし） |
| levf_zerocross_weeks_ago | LevF直近ゼロクロスが何週前か（8週超は null）。<br>**暦の週数**で数える。クロスを挟む2点が2週以上離れていて反転時期を特定できない場合は null（＝`mixed` 扱い） |
| lev_percentile_all / lev_bias | LevF net の全履歴パーセンタイルと偏り度 |

---

## 6. ★既知の落とし穴（過去に実際に踏んだもの・再発防止必須）

### 6-1. TFF統合ZIP（2006-2016）だけ形式が違う
`fin_fut_txt_2006_2016.zip` のみ以下の点で他ファイルと異なる。**この対応を外すと
2006-2016のTFF履歴が丸ごと0件になる**（実際に発生し、原因特定に数往復を要した）。
- 日付が `MM/DD/YYYY HH:MM:SS AM/PM` 形式（例: `12/27/2016 12:00:00 AM`）。
  ヘッダーのラベルは他と同じ `Report_Date_as_YYYY-MM-DD` なのに**実データが一致していない**
- 数値が小数表記（例: `93212.000000`）
- ヘッダー行が存在する（週次ファイルには無い）

→ 対応: `_normalize_date()`（ISO / MM-DD-YYYY 両対応）と `_to_int()`（float フォールバック）。
`tests/test_parse.py::test_tff_legacy_bulk_format` に実データパターンを固定化済み。

### 6-2. `import io` の消し忘れ（自戒）
診断コード除去時に `backfill.py` の `import io` を巻き込み削除し、
`fetch_zip_text()` の `io.BytesIO` が `NameError` で全URL失敗した事例あり。
**エラー時は前回値を保持してスキップする設計のため、データが変わらないだけで
ワークフローは緑✅のまま**になり発見が遅れる。編集後は必ず
`python -m py_compile scripts/*.py` と実行ログの `WARN` 行を確認すること。

### 6-3. 失敗が緑✅で通る設計 → **2026-08-09に機械判定を追加（§7-3）**
（従来）バックフィルは1URLの失敗をスキップして継続する。
判定はログ末尾の `=== coverage ===` / `=== tff coverage ===` の週数で行う。

（現在）上記の目視判定は残しつつ、**取得失敗・マッチ0件・週数減少があれば
ワークフローが赤くなる**ようにした。ログ末尾に `=== health ===` が出て
`RESULT: OK` / `DEGRADED` / `FAILED` を明示する。
**ただし health を過信せず、coverage の週数は引き続き必ず目視すること。**

> ### ⚠️ 旧ルール「実行時間が短ければ失敗を疑う」は使えない（2026-08-09 訂正）
> 本書は従来「**実行時間が異常に短い（例: 全年で18秒）場合は取得失敗を疑う**」と
> していたが、**この判定基準は誤り**であることが実測で判明した。
>
> 2026-08-09 のフルバックフィル（2005-2026・全33URL）は
> **293.4 MB を 6.1秒で取得して完全に成功**した（run 31322502500）。
> GitHub Actions ランナーの回線が非常に速いため、成功時のほうが18秒より短い。
> 旧ルールのままだと**成功を失敗と誤判定する**。
>
> 正しい判定材料は health ブロックの以下2つ:
> - `fetch failures : 0` であること
> - `downloaded : 293.4 MB` のように**ダウンロード量がMB単位で出ている**こと
>   （全失敗時は `0.0 MB` になる。実測で確認済み）
>
> 実行時間は成否の判断に使わない。

### 6-4. GitHub Web UIでは `.github/` がアップロードできない
ブラウザのフォルダドラッグはドット始まりディレクトリを除外する。
ワークフロー編集は「Add file → Create new file」でフルパス直接入力するか、
Claude Code なら通常の git push で解決する（**移行後はこの制約が消える**）。

### 6-5. Consolidatedコードの `+` 記号
`13874+` / `12460+` はコード文字列にプラス記号を含む。文字列比較で扱っており
数値変換してはいけない。

### 6-6. ★backfill の `start_year` がTFF履歴を消していた（2026-08-09 修正済み）
`backfill.py` にTFF側だけ「`start_year` より前の行を捨てる」処理があり、
**`backfill-history` の start_year に2005以外を入れるとTFF履歴が消える**状態だった。
Legacy側には同じ処理が無く非対称。しかもワークフローは差分を自動commit&pushするため
消失がリポジトリに確定し、run は緑✅で終わる（§6-3 と同じ形の事故）。

実測: start_year=2017 で TFF 1,052→501週（−551）、2020 で −708週、2026 で **−1,021週**。
Legacy は 1,127週のまま。ワークフロー入力の説明が「1986年まで遡及可能」なので、
別の年を入れる動機は実際にある。

→ 修正: フィルタを削除し、TFFもLegacyと同じ「**既存行は常に保持・同じ日付のみ上書き**」に統一。
`start_year`/`end_year` は「どの年のZIPを取りに行くか」だけを決める。
加えて**書き込み前に週数の減少を検査し、減る場合はCSVを一切書かずに異常終了**する。
`tests/test_parse.py::test_merge_preserves_history` で固定化済み。

### 6-7. Claude Code の実行環境から cftc.gov / github.io に出られない
組織のegressポリシーにより、Claude Codeセッションからは `www.cftc.gov` も
`mflab-inc.github.io` も **HTTP 403** で遮断される（2026-08-09確認）。
**迂回は禁止**（プロキシのREADMEに明記）。

実務上の影響は小さい: **GitHub Actions のランナーはこの制限を受けない**。
したがって公式データでの裏取りは以下で行う。

| やりたいこと | 方法 |
|---|---|
| 公式データでパーサを検証 | Actions の `backfill-history` を実行し `=== health ===` と coverage を読む |
| 最新週の取得を確認 | Actions の `weekly-cot-update` を手動実行しログを読む |
| 公開ページの表示確認 | しょうさんのブラウザで開く |

ローカル（セッション内）でできるのは `python tests/test_parse.py` と、
保存済みCSVからの `cot-feed.json` 再生成までに限られる。

---

## 7. 自動更新の仕組み

### weekly.yml
```yaml
cron: "30 0 * * 6"    # JST 土 9:30  通常週の本命
cron: "37 21 * * 1"   # JST 火 6:37  金曜公表が月曜(米国)に繰り下がった週の1回目
cron: "7 23 * * 1"    # JST 火 8:07  同・予備
cron: "30 0 * * 2"    # JST 火 9:30  同・最後の回収（取りこぼしならここで赤くする）
workflow_dispatch: {}
permissions: contents: write
```
火曜系の3本の目的は、朝の分析（平日 JST 9:52）に「月曜に繰り下がった金曜公表」の分を間に合わせること（2026-12-01追加。
2026-12-19 の週2回公表への対応後も、繰り下がるのは金曜公表だけ・予定表では必ず月曜なので変えていない）。
**cron を変えたら `scripts/weekly_update.py` の `RUN_KINDS` も合わせる**（食い違いは
`tests/test_parse.py::test_weekly_schedule_kinds` が検出する）。
Legacy → TFF の順に取得し、変更があった場合のみ `data/` をcommit&push。
ファイル内の as-of 日付で判定する**冪等設計**のため重複実行しても安全。
**取り込むのは締め日が水曜の行だけ**（2026-12-14 以降。§7-5）。月曜時点のファイルは取り込まず成功で終わる。
TFF取得が失敗してもLegacy側は影響を受けない（try/exceptで分離済み）。

### backfill.yml
`workflow_dispatch` のみ。入力 `start_year`（既定 2005）と `allow_partial`（既定 false）。
Legacy年次ZIP → TFF統合ZIP → TFF年次ZIP の順に取得し全CSVを再構築、
末尾に `=== coverage ===` `=== tff coverage ===` `=== health ===` を出力する。
**新銘柄追加・パーサ修正後は必ずこれを再実行する。**

`start_year` は「どの年のZIPを取りに行くか」だけを決める（既存データは削られない・§6-6）。
TFF統合ZIP(2006-2016)は期間が掛かるときだけ取得する。
`allow_partial` は**公式から恒久的に削除された年がある場合にだけ** true にする。

### 7-3. 失敗検知（2026-08-09追加）
**backfill**: 取得失敗／マッチ0件／Legacy 0週／週数減少 のいずれかで **exit 1**。
python が異常終了するとワークフローの commit ステップが飛ぶため、
**取得漏れのあるデータはリポジトリに入らない**。週数減少時はCSVを一切書かない。

**weekly**: Legacy取得の失敗はその場で失敗させる。TFF失敗・鮮度異常は
**exit 0 のまま**にして（ここで落とすと取れたLegacyの最新週まで捨ててしまう）、
`GITHUB_OUTPUT` に `degraded=1` を出し、**commitを済ませた後の別ステップで** run を赤くする。
鮮度判定は「その週に居たか」ではなく「保存済みデータが14日以上古びていないか」で行う
（20者未満ルールによる1週の欠席でオオカミ少年にならないため・§3）。

**火曜系の回の取りこぼし判定**（2026-12-01追加 → **2026-12-19 に基準を置き換え**）: 保存済みの最新の締め日が、
**公表予定表（`scripts/release_schedule.py`）で「公表済みのはずの水曜時点の分」の締め日より古い**ときに取りこぼしとみなす。
**最後の回（火 00:30 UTC）だけ** degraded（run を赤く）、途中の2回（月 21:37 / 23:07 UTC）は `::warning` の注釈のみ。
土曜の回と手動実行は共通の14日基準のみ。共通の14日基準も同じ表を基準にする（公表済みのはずの水曜時点の分が
**2回分以上**未取得で赤。金曜公表の無い週は数えない）。取りこぼし判定は Legacy と TFF の両方を見る。
旧基準（実行日(UTC)との差が9日以上）は、火曜締め・金曜公表の週1回の時代のもの（SPEC §11-3 に記録として残す）。

詳細な条件表は `docs/SPEC.md` §11。

### 7-4. ★ 予約実行は予定時刻に始まらない（2026-12-01 実測）
GitHub の予約実行（schedule）は、予定時刻（00:30 UTC）より **1.4〜9.8時間遅れて**始まる
（36回の実測・中央値4.8時間・近年は悪化・**JST 9:52 までに始まった回は0回**。SPEC §11-4）。
したがって **cron の時刻は「その時刻に動く」保証ではない**。「JST 火 9:00 までに2回」という
火曜系の設計は、新しい時刻（月 21:37 / 23:07 UTC）の遅れが小さい場合にだけ成り立つ。
**2026-12-19 に実測した**: 新しい枠（月 21:37 / 23:07 UTC）は 9.0〜9.7時間（12/8 の週）・17.5〜18.1時間（12/15 の週）、
火 00:30 の枠は 10.6時間・19.3時間遅れ、
**どの回も JST 火曜の朝の分析（9:52）には間に合わなかった**。一方、リポジトリの外から月・金の 21:07 / 23:07 UTC に
`workflow_dispatch` が毎週入っていて（actor は MFlab-inc）、実際に間に合わせているのはこちら。cron は予備（SPEC §11-4 の追記）。

### 7-5. ★ 週2回公表（2026-12-16〜）— 水曜時点の分だけを使う（2026-12-19）
CFTC は **水曜に月曜時点の分・金曜に水曜時点の分**を公表する（どちらも 15:30 ET）。オーナー決定により、
記事の「建玉の週の動き」には**金曜公表の水曜時点の分だけ**を使う。実装の要点（詳細は SPEC §15）:
- **取り込み**: 締め日が水曜だけ。月曜は取り込まず成功で終わり、ログ・注釈に理由と「最新は前の水曜のまま」を残す。
  水曜でも月曜でもない曜日は取り込まず警告。2026-12-14 より前は従来どおり全部取り込む。
  `release_schedule.classify_asof()` を週次更新・バックフィルの両方が通す（年次ZIPには月曜分も入っている）。
- **鮮度**: 公表予定表（公式を転記）を基準にする。公表予定の無い週（2026-12-25 の週）で赤くならない。
- **予定表は2027-12-29まで**。残り60日を切ると health に注意が出る。2028年分は公式ページに載ったら追記する
  （表の書き間違い〈読めない行・日付・重複〉は飛ばして health が警告する。止まりはしないが、飛ばした分は判定に
  使われないので、警告が出たら公式ページと見比べて直す。書式は1行1か月 `2028-01  03* 05 07 …`。SPEC §15-4）。
- **cron は変えていない**（既存の cron は消さない決まり）。
- 12/16 → 12/30 のように前の週の水曜が無い週は `weekly_move` が「判定できません」になる（正常）。

### リトライ
`http_get(url, timeout=180, retries=3, backoff=5)` に指数バックオフ実装済み。
ZIP取得は `fetch_zip_text()` が `timeout=300, retries=3, backoff=8` で呼ぶ。

---

## 8. ダッシュボード（`index.html`）

単一ファイル・外部依存はGoogle Fontsのみ。`data/cot-feed.json` を fetch して描画。

- **2タブ構成**: 「投機筋（Legacy）」/「AM／ヘッジファンド（TFF）」
- 折りたたみ式の**読み方ガイド**を常設（Legacy=極端度判定 / AM=中期バイアス /
  LevF=スクイーズ先行指標 / 乖離の読み方 / 「単独の売買シグナルではない」注意）
- 状態バッジ（中立・偏り・極端 / 整合・乖離・不一致）を色分け表示
- 52週推移スパークライン: Legacyは net 1本、TFFは AM(青)・LevF(橙) の2本重ね描き。
  **グレー横線は net=±0 ライン**、netバー中央の縦線も0軸
- 銘柄表示順は JS内の `ORDER` 配列でハードコード（**銘柄追加時はここへの追記が必須**）
- 免責を注記とガイドの両方に明記

---

## 9. 運用ルール（source_policy との整合・遵守必須）

1. 本フィードはCFTC公式ファイルの機械的写像だが、**レポートに数値を記載する際の
   確定ソースはCFTC公式のみ**。乖離疑義時は公式ビューアブル版を優先
2. レポート記載時は**対象週（締め日。2026-12-16 以降は水曜）を必ず明記**
3. 「ネットロング○週連続」等の期間表現は**自前計算・記載しない**（品質基準文書 4-2 準拠）
4. 利用時は `meta.generated_at` と `report_date_latest` を確認し取得時刻を記録
5. 米祝日週は公表順延により土曜時点で前週データの場合がある
6. **状態表示は仮置き閾値による機械的な参考情報であり、売買助言として提示しない**

---

## 10. 未着手・今後の候補（未確定・実装前に要相談）

- 閾値の実測確定（現在すべて仮置き。EA-Risk-Monitor Phase 3 と同じ2段階方式を想定）
- 商品3銘柄（WTI/GOLD/銅）へのDisaggregatedレポート「Managed Money」区分の追加
  — TFFの代替として検討可能だが**未検証・未合意**
- 旧Googleスプレッドシート「CFTC」
  （`1R_v6V8aTzS9nuUjkfKNGMHJ6oUaQkinDu4PA9hij7qU`）はチャート閲覧用として併存中。
  シート側には「更新漏れ週が前週値で埋まる」問題が確認されているため、
  **データ参照には本フィードを使う**
- EA-Risk-Monitor（別リポジトリ）との連携は未着手

---

## 11. 作業分担の前提（重要）

これまでは「Claudeが全実装・検証 → しょうさんがGitHub Web UIで手動アップロード」
という分担だったため、**変更のたびにZIP納品＋手動アップロードが発生**していた。

**Claude Code移行後は git push が使えるため、この制約は解消された（2026-08-09 移行完了）。**
ただし以下は維持すること:
- コミット前に `python tests/test_parse.py` **全ブロック合格**（`ALL TESTS PASSED`）を確認
  （2026-08-09より両ワークフローの先頭でも自動実行されるようになった）
  （あわせて `python -m py_compile scripts/*.py tests/*.py`・§6-2の教訓）
- パーサ・符号規則の変更時は `backfill-history` を再実行し coverage で検証
- 公式データ形式に関する新しい発見は `docs/SPEC.md` に検証記録として追記
- **数値・URL・仕様は必ず公式で裏取りし、推測で埋めない**
  — ただしClaude Codeセッションから cftc.gov には出られない（§6-7）。
    裏取りは Actions 経由で行い、できなかった項目は「未確認」と明記する
- **出力パス・ファイル名・`schema_version` は変更しない**（レポート生成が参照しているため。
  変更が必要な場合は必ず事前に相談する）

---

## 12. 検証履歴（サマリー）

| 日付 | 内容 |
|---|---|
| 2026-07-27 | 初版構築・Legacy 11銘柄バックフィル成功（2005〜1,125週） |
| 2026-07-27 | v1.1: TFF追加（AM/LevF）。公式実データで恒等式検証 |
| 2026-07-27 | v1.2: Legacy/TFFタブ分離・読み方ガイド・状態表示3層を実装 |
| 2026-07-27 | TFF統合ZIPの日付形式問題を特定・修正（§6-1） |
| 2026-07-27 | `import io` 欠落を修正（§6-2）→ **TFF全期間取得成功・最終検収完了** |
| 2026-08-09 | Claude Code へ移行。`.gitignore` 追加（`__pycache__` の混入防止） |
| 2026-08-09 | **backfill の start_year がTFF履歴を削る不具合を修正（§6-6）**＋週数減少ガード追加 |
| 2026-08-09 | 失敗検知を機械判定化（§7-3）。backfillは exit 1、weeklyは commit後に run を赤く |
| 2026-08-09 | Legacyパーサも `_normalize_date()` に統一（§6-1 の再発防止）。出力不変を確認 |
| 2026-08-09 | nikkei225 の欠測17週が2005年前半に集中している事実を実測・§3を訂正 |
| 2026-08-09 | `docs/SPEC.md` 冒頭の混入行を削除、検証記録 §10・§11 を追記 |
| 2026-08-09 | **フルバックフィル実行（run 31322502500）→ 全33URL成功・CSV19本が byte-identical** |
| 2026-08-09 | 失敗経路も実測（exit 1・0.0MB）。旧ルール「18秒より短ければ失敗」を**誤りとして撤回**（§6-3） |
| 2026-08-09 | **EUR/JPY（399741）を12銘柄目として追加**。公式週次でLegacy/TFF両方に実在を確認（SPEC §12-1） |
| 2026-08-09 | eurjpy の欠測を実測（在席率51%・最大434日）。状態計算を暦ベースに修正（SPEC §12-2/12-3） |
| 2026-08-09 | 多視点レビューで自作コードの欠陥10件を検出・修正。**テストがCIで未実行だった問題**も是正 |
| 2026-08-09 | `market_hint` が未使用だったため、契約名の照合をbackfillのhealthに追加 |
| 2026-08-09 | 照合初回で wti の名称不一致を検出→**データは正常**（建玉189万枚で主要WTI契約と確認）、hintを実名に更新（SPEC §13-3） |
| 2026-08-09 | **eurjpy の符号規則を所有者が確認・確定**（sign_invert=False で正しい） |
| 2026-12-01 | 11/24 締め（感謝祭で公表が月曜 11/30 に延びた週）が朝の分析（JST 9:52）に間に合わなかった。予約実行（00:30 UTC）は 01:16 UTC の時点でも未開始 → 手動実行で取り込み（SPEC §11-4） |
| 2026-12-01 | 火曜系の cron を2本追加・火曜系の回の取りこぼし判定（9日以上・最後の回だけ赤）を追加。予約実行の遅れを実測（SPEC §11-3/11-4） |
| 2026-12-19 | **COT が週2回公表になった**（12/16〜）。水曜時点の分だけを取り込む規則・公表予定表（公式を転記）基準の鮮度判定・バックフィルの月曜除外を追加（SPEC §15）。実データ（12/16 締め）で `data/` 不変を確認 |
| 2026-12-19 | 上の対応のマージ後に独立した多観点の再レビュー。表の書き間違い・壊れた日付で落ちない／薄い銘柄の日数基準を併用／文書とテストの穴を修正（SPEC §15-8） |

現在のテスト構成（`tests/test_parse.py`・**全ブロック合格が正常**）:
`main()`（Legacy符号規則）/ `test_tff()` / `test_state()` / `test_tff_legacy_bulk_format()` /
`test_legacy_date_formats()` / `test_merge_preserves_history()` /
`test_symbols_and_dashboard_in_sync()` / `test_gappy_series_state()` /
`test_weeks_52_and_change_1w_are_calendar_based()` / `test_min_samples_for_bias()` /
`test_weekly_move()` / `test_weekly_schedule_kinds()`（cron と RUN_KINDS の食い違い）/
`test_release_schedule_table()` / `test_wednesday_only_intake_rules()` /
`test_coverage_contiguous_uses_release_schedule()` / `test_missed_week_check()` /
`test_weekly_update_freshness_end_to_end()`

**2026-08-09より両ワークフローの先頭で自動実行される**（従来はローカル実行のみで、
テストを追加しても実際には誰も回していない状態だった）。

### 2026-08-09 の変更が既存データに影響しないことの確認
既存CSVから `cot-feed.json` を再生成して変更前と全文比較した結果、
**差分は `meta.generated_at` の1行のみ**。11銘柄すべての値・coverage・state が完全一致。
出力パス・ファイル名・`schema_version`（1.2）はいずれも変更していないため、
**公開URLとレポート側の参照はそのまま使える**（SPEC §10-3 / §10-7）。

さらに、CFTC公式ZIPからの**フルバックフィル（2005-2026・33URL・293.4MB）で
19本のCSVすべてが byte-identical に再現された**（SPEC §10-5）。
保存済みデータが現在の公式公表値と完全に一致していることの実証にあたる。
