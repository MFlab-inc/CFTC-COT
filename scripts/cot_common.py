# -*- coding: utf-8 -*-
"""CFTC Legacy Futures-Only COT 共通処理

対象フォーマット（ヘッダなしカンマ区切り・2026-07-27 実ファイルで検証済み）:
  field[0]  Market and Exchange Names（引用符付き、内部にカンマを含み得る）
  field[1]  As of Date YYMMDD
  field[2]  As of Date YYYY-MM-DD
  field[3]  CFTC Contract Market Code
  field[7]  Open Interest (All)
  field[8]  Noncommercial Positions - Long (All)   ※スプレッド除く
  field[9]  Noncommercial Positions - Short (All)  ※スプレッド除く
検証例: WHEAT-SRW 2026-06-09 行で
  NC Long + NC Spreading + Commercial Long = Total Long が成立することを確認。

出力スキーマ（既存スプレッドシート「CFTC」-data 互換）:
  date  : 締め日 YYYY-MM-DD（〜2026-12-08 は火曜締め。週2回公表になった 2026-12-16 以降は
          金曜公表の「水曜時点」の分だけ。月曜時点の分は収録しない。docs/SPEC.md §15）
  all   : 総建玉（Open Interest, 全区分合計）
  long  : 非商業ポジション（符号規則は symbols.py 参照）
  short : 非商業ポジション（負値で記録）
  net   : long + short
"""

import csv
import re
import io
import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone, timedelta
from decimal import Decimal, ROUND_HALF_UP

from release_schedule import gap_explained_by_schedule, classify_asof, USE

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
CSV_DIR = os.path.join(DATA_DIR, "csv")
FEED_JSON = os.path.join(DATA_DIR, "cot-feed.json")

WEEKLY_URL = "https://www.cftc.gov/dea/newcot/deafut.txt"
HISTORY_ZIP_URL = "https://www.cftc.gov/files/dea/history/deacot{year}.zip"
HISTORY_PAGE = "https://www.cftc.gov/MarketReports/CommitmentsofTraders/HistoricalCompressed/index.htm"

USER_AGENT = "Mozilla/5.0 (compatible; MFLab-CFTC-COT-feed)"

CSV_HEADER = ["date", "all", "long", "short", "net"]

JST = timezone(timedelta(hours=9))


def http_get(url, timeout=180, retries=3, backoff=5):
    """HTTP GET with retry (指数バックオフ)。cftc.govの一時的な混雑・瞬断対策。"""
    last_err = None
    for attempt in range(1, retries + 1):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            last_err = e
            print("  http_get attempt %d/%d failed: HTTP %s %s (%s)"
                  % (attempt, retries, e.code, e.reason, url))
        except Exception as e:  # noqa: BLE001  (URLError, timeout, etc.)
            last_err = e
            print("  http_get attempt %d/%d failed: %s: %s (%s)"
                  % (attempt, retries, type(e).__name__, e, url))
        if attempt < retries:
            time.sleep(backoff * attempt)
    raise last_err


def _to_int(s):
    """整数文字列を int 化。TFF統合ZIP(2006-2016)は "93212.000000" のような
    小数表記で数値を格納しているため、int() 失敗時は float() 経由でフォールバックする。
    """
    s = s.strip().replace(",", "")
    if s in ("", "."):
        return None
    try:
        return int(s)
    except ValueError:
        return int(round(float(s)))


_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_MDY_DATE_RE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})")


def _normalize_date(raw):
    """日付文字列を "YYYY-MM-DD" に正規化する。未知形式は None（=ヘッダー等としてスキップ）。

    対応形式:
      - ISO "YYYY-MM-DD"（週次ファイル・2017年以降の年次ZIP・Legacy年次ZIP）
      - "MM/DD/YYYY[ HH:MM:SS AM|PM]"（TFF統合ZIP 2006-2016。ヘッダー上は
        "Report_Date_as_YYYY-MM-DD" と表記されているが実データはこの形式で
        格納されている＝2026-07-27に実データで確認済みの既知の不一致）
    """
    raw = raw.strip().strip('"')
    if _ISO_DATE_RE.match(raw):
        return raw
    m = _MDY_DATE_RE.match(raw)
    if m:
        mm, dd, yyyy = m.groups()
        return "%s-%02d-%02d" % (yyyy, int(mm), int(dd))
    return None


def parse_legacy_lines(text, wanted_codes):
    """Legacy Futures-Only テキストをパースし、対象コードの行だけ返す。

    戻り値: list of dict {code, date, oi, nc_long, nc_short, market_name}
    ヘッダ行（annual ファイルに存在し得る）は date 欄が日付として解釈できないため
    自動スキップされる。

    日付は TFF 側と同じ _normalize_date() を通す。現行のLegacyファイルは週次・
    年次ZIPともISO日付だが、TFF統合ZIPで実際に起きた「ヘッダのラベルはISOなのに
    実データはMM/DD/YYYY」という不一致（§6-1）がLegacy側で発生した場合、
    ISO決め打ちだと全行スキップ＝0件になり、しかも例外が出ないため
    ワークフローは緑のまま通ってしまう。両形式を受けることで同種の再発を防ぐ。
    """
    out = []
    reader = csv.reader(io.StringIO(text))
    for fields in reader:
        if len(fields) < 10:
            continue
        code = fields[3].strip().strip('"')
        if code not in wanted_codes:
            continue
        date_iso = _normalize_date(fields[2])
        if date_iso is None:
            continue  # ヘッダ行、または未知の日付形式
        try:
            oi = _to_int(fields[7])
            nc_long = _to_int(fields[8])
            nc_short = _to_int(fields[9])
        except ValueError:
            continue
        if oi is None or nc_long is None or nc_short is None:
            continue
        out.append({
            "code": code,
            "date": date_iso,
            "oi": oi,
            "nc_long": nc_long,
            "nc_short": nc_short,
            "market_name": fields[0].strip().strip('"'),
        })
    return out


def to_feed_row(rec, sign_invert):
    """公式レポートの生値 -> フィード行（既存シート互換スキーマ）"""
    if sign_invert:
        long_v = rec["nc_short"]      # 外貨先物ショート = ペア買い方向
        short_v = -rec["nc_long"]     # 外貨先物ロング  = ペア売り方向（負値）
    else:
        long_v = rec["nc_long"]
        short_v = -rec["nc_short"]
    return {
        "date": rec["date"],
        "all": rec["oi"],
        "long": long_v,
        "short": short_v,
        "net": long_v + short_v,
    }


def csv_path(slug):
    return os.path.join(CSV_DIR, "%s.csv" % slug)


def read_symbol_csv(slug):
    path = csv_path(slug)
    rows = {}
    if not os.path.exists(path):
        return rows
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            rows[r["date"]] = {
                "date": r["date"],
                "all": int(r["all"]),
                "long": int(r["long"]),
                "short": int(r["short"]),
                "net": int(r["net"]),
            }
    return rows


def usable_rows(rows):
    """取り込み対象の締め日（release_schedule.classify_asof が USE）の行だけにする。

    週2回公表の時代（2026-12-14〜）の月曜などの行は、取り込み側が入れないので通常は1行も除かれない。
    手編集や古い処理でCSVに紛れ込んでも、フィード（latest / prev / weekly_move / coverage）には
    使わない多層防御。CSV そのものは書き換えない（既存の行は常に保持する決まり）。
    """
    return {d: r for d, r in rows.items() if classify_asof(d)[0] == USE}


def write_symbol_csv(slug, rows_by_date):
    os.makedirs(CSV_DIR, exist_ok=True)
    path = csv_path(slug)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CSV_HEADER)
        w.writeheader()
        for d in sorted(rows_by_date):
            w.writerow(rows_by_date[d])
    return path


# 連続とみなす最大の間隔（日）。COTは週次なので通常7日、祝日ずれで6/8日になる。
MAX_CONTIGUOUS_GAP_DAYS = 10
# weeks_52 / change_1w を「暦の」窓で切るための許容幅
WEEKS_52_DAYS = 52 * 7
CHANGE_1W_MAX_DAYS = 10


def rows_last_52_weeks(rows, dates):
    """直近52**週（暦）**の行を返す。

    従来は dates[-52:]（直近52**件**）だった。欠測のある銘柄では
    52件が暦で119週分になり、「52週推移」というラベルと実態が食い違う
    （eurjpy 実測: 52件 = 833日 = 119週）。欠測のない銘柄では従来と同じ結果になる。
    """
    if not dates:
        return []
    cutoff = datetime.strptime(dates[-1], "%Y-%m-%d") - timedelta(days=WEEKS_52_DAYS - 7)
    return [rows[d] for d in dates
            if datetime.strptime(d, "%Y-%m-%d") >= cutoff]


def change_vs_prev(latest, prev, keys):
    """前週比。prev が暦で直前の週でない場合は None を返す。

    prev は「直前の**行**」であって「直前の**週**」とは限らない。eurjpy は
    隣接行が7日でない割合が17%あり、最大434日離れている。それを「前週比」として
    出すのは誤りなので、暦で1週相当でなければ出さない。
    """
    if not latest or not prev:
        return None
    gap = (datetime.strptime(latest["date"], "%Y-%m-%d")
           - datetime.strptime(prev["date"], "%Y-%m-%d")).days
    if gap > CHANGE_1W_MAX_DAYS:
        return None
    return {k: latest[k] - prev[k] for k in keys}


# ============================================================
# 週次の動きの判定（v1.3 / 2026-10-07）— 機械的な基準による参考情報。売買助言ではない。
#   最新週のネットの前週比 ÷ 最新週の総建玉（all）。その大きさが WEEKLY_MOVE_THRESHOLD_PCT（%）以上
#   （境界を含む）なら、ネットの増減の向きで「（通貨名）買い方向／売り方向」、未満なら「目立った動きなし」。
#   向き：net は sign_invert=False（EUR/USD・GBP/USD・AUD/USD）では「非商業ロング−ショート」で、増加＝その通貨の
#   買い方向。sign_invert=True（USD/JPY）では円先物をUSD/JPY方向に符号変換してあるため、増加＝USD/JPY買い＝
#   円売り方向、減少＝円買い方向（注意：円は逆向き）。
#   判定は丸め前の厳密な比（整数どうしの比較）で行う。表示用の割合は小数第2位に丸めるため、例えば 1.996% は
#   2.00 と表示されても「目立った動きなし」になる。
#   週2回公表（2026-12-16〜）: 行は金曜公表の「水曜時点」の分だけ（月曜時点の分は取り込まない。
#   release_schedule.classify_asof）なので、prev は前の週の水曜。切替の1回目（2026-12-16）だけ前の行が
#   火曜締めの 2026-12-08（8日差。10日以内なので比較できる）。前の週の行が無ければ「判定できません」。
# ============================================================

WEEKLY_MOVE_THRESHOLD_PCT = 2
WEEKLY_MOVE_NONE = "目立った動きなし"
WEEKLY_MOVE_UNAVAILABLE = "判定できません"


def weekly_move_entry(sym, latest, prev, change):
    """週次の動きの判定ブロック（対象外の銘柄は None）。

    sym: symbols.py の銘柄定義（weekly_move_currency があるものだけ対象）
    latest / prev: 最新週・前週の行、change: change_vs_prev() の結果（暦で1週相当でなければ None）
    """
    currency = sym.get("weekly_move_currency")
    if not currency:
        return None
    net_up_is_buy = not sym["sign_invert"]
    out = {
        "date": latest["date"] if latest else None,
        "prev_date": prev["date"] if prev else None,
        "net_change": None,
        "oi": latest["all"] if latest else None,
        "net_change_pct_of_oi": None,
        "threshold_pct": WEEKLY_MOVE_THRESHOLD_PCT,
        "currency": currency,
        "judgment": WEEKLY_MOVE_UNAVAILABLE,
        "direction": None,
        "reason": None,
        "rule": ("最新週のネットの前週比 ÷ 最新週の総建玉 が +%d%% 以上なら「%s%s方向」、-%d%% 以下なら「%s%s方向」、"
                 "その間は「%s」（境界を含む）。%s"
                 % (WEEKLY_MOVE_THRESHOLD_PCT, currency, "買い" if net_up_is_buy else "売り",
                    WEEKLY_MOVE_THRESHOLD_PCT, currency, "売り" if net_up_is_buy else "買い",
                    WEEKLY_MOVE_NONE,
                    "ネットはUSD/JPY方向に符号変換済みのため、増加＝円売り方向、減少＝円買い方向"
                    if sym["sign_invert"] else "ネットの増加＝買い方向、減少＝売り方向")),
    }
    if not latest or not prev or not change:
        out["reason"] = "暦で1週相当の前週の行が無いため、前週比を出せません"
        return out
    oi = latest["all"]
    if not oi or oi <= 0:
        out["reason"] = "最新週の総建玉が0以下のため、割合を出せません"
        return out
    net_change = change["net"]
    out["net_change"] = net_change
    out["net_change_pct_of_oi"] = float(
        (Decimal(net_change) * 100 / Decimal(oi)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    if abs(net_change) * 100 < WEEKLY_MOVE_THRESHOLD_PCT * oi:
        out["judgment"], out["direction"] = WEEKLY_MOVE_NONE, "none"
        return out
    buy = (net_change > 0) == net_up_is_buy
    out["judgment"] = "%s%s方向" % (currency, "買い" if buy else "売り")
    out["direction"] = "buy" if buy else "sell"
    return out


def coverage_block(dates):
    """coverage ブロックを作る。

    weeks は「保存されている行数」であって「初回から連続して存在する週数」では
    ない点に注意。eurjpy のように報告者20者未満で除外される週が多い銘柄では
    両者が大きく食い違うため、期間内の在席率を contiguous / present_ratio として
    明示し、利用側が連続系列と誤解しないようにする。
    """
    if not dates:
        return {"first_date": None, "last_date": None, "weeks": 0,
                "span_weeks": 0, "present_ratio": None,
                "max_gap_days": None, "contiguous": None}
    span = int(_weeks_between(dates[0], dates[-1])) + 1
    ratio = round(len(dates) / span, 3) if span else None
    gaps = [((datetime.strptime(b, "%Y-%m-%d") - datetime.strptime(a, "%Y-%m-%d")).days, a, b)
            for a, b in zip(dates, dates[1:])]
    max_gap = max(g for g, _, _ in gaps) if gaps else 0
    # 週2回公表の時代（2026-12-16〜）は、公表予定表に「水曜時点の分」の予定が無い週がある
    # （例: 12/25・1/1 が金曜の祝日 → 12/16 の次が 12/30 で14日の穴）。それは欠測ではないので
    # 「連続か」の判定には数えない。max_gap_days は事実のまま（14）で、判定だけが変わる。
    unexplained = max((g for g, a, b in gaps if not gap_explained_by_schedule(a, b)), default=0)
    return {
        "first_date": dates[0],
        "last_date": dates[-1],
        "weeks": len(dates),
        "span_weeks": span,
        "present_ratio": ratio,
        "max_gap_days": max_gap,
        # 「行数 vs 期間」の比ではなく**最大の穴**で判定する。比だけだと
        # 1箇所に大穴があっても全体では高い比率になり得るため。
        # 祝日ずれ（6日/8日）は正常なので許容幅を持たせる。
        # 公表予定表で説明のつく穴（上記）は数えない。
        "contiguous": unexplained <= MAX_CONTIGUOUS_GAP_DAYS,
    }


def build_feed_json(symbols, generated_note=""):
    """全銘柄CSVから cot-feed.json を再生成する。"""
    now_jst = datetime.now(JST).strftime("%Y-%m-%d %H:%M:%S JST")
    feed = {
        "meta": {
            "schema_version": "1.3",
            "name": "MFLab CFTC COT Feed",
            "generated_at": now_jst,
            "source": {
                "weekly": WEEKLY_URL,
                "historical": HISTORY_PAGE,
                "note": "CFTC Legacy Futures-Only（非商業・スプレッド除く）。"
                        "数値の一次ソースは CFTC 公式のみ。",
            },
            "schema": {
                "date": "COT締め日（YYYY-MM-DD）。〜2026-12-08 は火曜締め。週2回公表になった 2026-12-16 以降は金曜公表の「水曜時点」の分だけを収録（月曜時点の分は収録しない）",
                "all": "総建玉（Open Interest, 全区分合計）",
                "long": "非商業ポジション（usdjpy は円先物ショートを USD/JPY 買い方向として記録）",
                "short": "非商業ポジション（負値）",
                "net": "long + short",
                "tff": "TFF(金融先物のみ): am_*=アセットマネジャー(機関投資家等), lev_*=レバレッジド・ファンド(ヘッジファンド等)。符号規則はlong/shortと同一",
                "weekly_move": "週次の動き（usdjpy・eurusd・gbpusd・audusd のみ）: net_change=ネットの前週比（前の週の行との差。2026-12-16 以降は水曜時点どうし）, oi=最新週の総建玉, net_change_pct_of_oi=net_change÷oi(%, 小数第2位), judgment=判定",
            },
            "state_thresholds": STATE_THRESHOLDS,
            "weekly_move_thresholds": {
                "net_change_pct_of_oi": WEEKLY_MOVE_THRESHOLD_PCT,
                "note": "最新週のネットの前週比 ÷ 最新週の総建玉。この%以上（境界を含む）で動きありと判定。"
                        "週2回公表になった 2026-12-16 以降は、金曜公表の水曜時点どうしを比べる（月曜時点の分は使わない）。"
                        "前の週の水曜の行が無い週（公表予定が無かった週の次など）は「判定できません」。"
                        "対象は usdjpy・eurusd・gbpusd・audusd。usdjpy はネットがUSD/JPY方向に符号変換済みのため、"
                        "増加＝円売り方向。機械的な参考情報で売買助言ではない",
            },
            "notes": generated_note,
        },
        "symbols": {},
    }
    latest_dates = []
    for s in symbols:
        rows = usable_rows(read_symbol_csv(s["slug"]))
        dates = sorted(rows)
        entry = {
            "label": s["label"],
            "cftc_code": s["code"],
            "sign_convention": "usdjpy_direction(inverted)" if s["sign_invert"] else "raw",
            "note": s.get("note", ""),
            "coverage": coverage_block(dates),
            "latest": rows[dates[-1]] if dates else None,
            "prev": rows[dates[-2]] if len(dates) >= 2 else None,
            "change_1w": None,
            "weeks_52": rows_last_52_weeks(rows, dates),
            "state": (legacy_state([rows[d]["net"] for d in dates], dates) if dates else None),
        }
        entry["change_1w"] = change_vs_prev(entry["latest"], entry["prev"],
                                            ("all", "long", "short", "net"))
        entry["weekly_move"] = weekly_move_entry(s, entry["latest"], entry["prev"], entry["change_1w"])
        entry["tff"] = tff_feed_entry(s)
        if dates:
            latest_dates.append(dates[-1])
        feed["symbols"][s["slug"]] = entry
    feed["meta"]["report_date_latest"] = max(latest_dates) if latest_dates else None
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(FEED_JSON, "w", encoding="utf-8") as f:
        json.dump(feed, f, ensure_ascii=False, indent=1)
    return FEED_JSON


# ============================================================
# TFF (Traders in Financial Futures) — v1.1 追加
# 対象フォーマット（ヘッダなしカンマ区切り・2026-07-27 実ファイルで検証済み）:
#   field[2]  As of Date YYYY-MM-DD / field[3] コード / field[7] Open Interest
#   field[8..10]  Dealer L / S / Spread
#   field[11..13] Asset Manager L / S / Spread
#   field[14..16] Leveraged Funds L / S / Spread
#   field[17..19] Other Reportables L / S / Spread
# 検証: JAPANESE YEN 2026-07-07 行で
#   ΣL(各区分)+ΣSpread+NonRept L = Tot Rept L + NonRept L = OI(398,103) が成立。
# ============================================================

TFF_WEEKLY_URL = "https://www.cftc.gov/dea/newcot/FinFutWk.txt"
TFF_HIST_COMBINED_URL = "https://www.cftc.gov/files/dea/history/fin_fut_txt_2006_2016.zip"
TFF_HIST_YEAR_URL = "https://www.cftc.gov/files/dea/history/fut_fin_txt_{year}.zip"

TFF_CSV_HEADER = ["date", "all", "am_long", "am_short", "am_net",
                  "lev_long", "lev_short", "lev_net"]


def parse_tff_lines(text, wanted_codes):
    """TFFテキストをパースし、対象コードの行だけ返す。"""
    out = []
    reader = csv.reader(io.StringIO(text))
    for fields in reader:
        if len(fields) < 20:
            continue
        code = fields[3].strip().strip('"')
        if code not in wanted_codes:
            continue
        date_iso = _normalize_date(fields[2])
        if date_iso is None:
            continue  # ヘッダー行、または未知の日付形式
        try:
            oi = _to_int(fields[7])
            am_l = _to_int(fields[11])
            am_s = _to_int(fields[12])
            lev_l = _to_int(fields[14])
            lev_s = _to_int(fields[15])
        except ValueError:
            continue
        if None in (oi, am_l, am_s, lev_l, lev_s):
            continue
        out.append({"code": code, "date": date_iso, "oi": oi,
                    "am_l": am_l, "am_s": am_s,
                    "lev_l": lev_l, "lev_s": lev_s})
    return out


def to_tff_row(rec, sign_invert):
    """TFF生値 -> フィード行。符号規則はLegacy側（to_feed_row）と同一。"""
    if sign_invert:
        am_long, am_short = rec["am_s"], -rec["am_l"]
        lev_long, lev_short = rec["lev_s"], -rec["lev_l"]
    else:
        am_long, am_short = rec["am_l"], -rec["am_s"]
        lev_long, lev_short = rec["lev_l"], -rec["lev_s"]
    return {"date": rec["date"], "all": rec["oi"],
            "am_long": am_long, "am_short": am_short,
            "am_net": am_long + am_short,
            "lev_long": lev_long, "lev_short": lev_short,
            "lev_net": lev_long + lev_short}


def tff_csv_path(slug):
    return os.path.join(CSV_DIR, "%s_tff.csv" % slug)


def read_tff_csv(slug):
    path = tff_csv_path(slug)
    rows = {}
    if not os.path.exists(path):
        return rows
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            rows[r["date"]] = {k: (r[k] if k == "date" else int(r[k]))
                               for k in TFF_CSV_HEADER}
    return rows


def write_tff_csv(slug, rows_by_date):
    os.makedirs(CSV_DIR, exist_ok=True)
    path = tff_csv_path(slug)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=TFF_CSV_HEADER)
        w.writeheader()
        for d in sorted(rows_by_date):
            w.writerow(rows_by_date[d])
    return path


def tff_feed_entry(sym):
    """build_feed_json 用: 1銘柄分のTFFブロックを生成（非対象銘柄は None）。"""
    if not sym.get("tff"):
        return None
    rows = usable_rows(read_tff_csv(sym["slug"]))
    dates = sorted(rows)
    if not dates:
        return {"available": False,
                "note": "TFF未取得（バックフィル未実行）"}
    latest, prev = rows[dates[-1]], (rows[dates[-2]] if len(dates) >= 2 else None)
    entry = {
        "available": True,
        "source_report": "Traders in Financial Futures (Futures Only)",
        "coverage": coverage_block(dates),
        "latest": latest, "prev": prev,
        "change_1w": change_vs_prev(latest, prev, ("am_net", "lev_net")),
        "weeks_52": [{"date": r["date"], "am_net": r["am_net"], "lev_net": r["lev_net"]}
                     for r in rows_last_52_weeks(rows, dates)],
    }
    am_nets = [rows[d]["am_net"] for d in dates]
    lev_nets = [rows[d]["lev_net"] for d in dates]
    align, cross_ago = tff_alignment(am_nets, lev_nets, dates)
    entry["state"] = {
        "alignment": align,
        "levf_zerocross_weeks_ago": cross_ago,
        "lev_percentile_all": percentile_of_last(lev_nets),
        "lev_bias": classify_bias(percentile_of_last(lev_nets)),
    }
    return entry


# ============================================================
# 状態表示（v1.2）— 機械的基準による参考情報。売買助言ではない。
# 閾値はすべて仮置き（EA-Risk-MonitorのPhase 3方式に倣い実測で調整可能）。
# ============================================================

STATE_THRESHOLDS = {
    "percentile_extreme": [10, 90],   # p<=10 or p>=90 → extreme
    "percentile_biased":  [25, 75],   # p<=25 or p>=75 → biased
    "momentum_weeks": 4,              # 勢い判定: net の4週差分
    "levf_zerocross_weeks": 8,        # LevF直近ゼロクロス判定の遡り週数
    "min_samples_for_bias": 26,       # 偏り度を出すのに必要な最小サンプル数（半年）
    "note": "仮置き閾値による機械的な状態表示。売買助言ではない。実測に基づき調整可",
}


def percentile_of_last(values):
    """系列の最終値が全期間の中で何パーセンタイルか（当該値以下の割合×100）。

    サンプルが少なすぎる場合は None。2件しかないと必ず p=100 か p=50 になり、
    classify_bias が「極端」を返してしまうため（新規追加銘柄で誤表示になる）。
    """
    if len(values) < STATE_THRESHOLDS["min_samples_for_bias"]:
        return None
    cur = values[-1]
    return round(sum(1 for v in values if v <= cur) / len(values) * 100, 1)


def classify_bias(p):
    """パーセンタイル -> neutral / biased / extreme（境界は外側に割当て=保守側）。"""
    if p is None:
        return None
    lo_e, hi_e = STATE_THRESHOLDS["percentile_extreme"]
    lo_b, hi_b = STATE_THRESHOLDS["percentile_biased"]
    if p <= lo_e or p >= hi_e:
        return "extreme"
    if p <= lo_b or p >= hi_b:
        return "biased"
    return "neutral"


def _weeks_between(d_from, d_to):
    """ISO日付文字列2つの間の週数（小数）。"""
    a = datetime.strptime(d_from, "%Y-%m-%d")
    b = datetime.strptime(d_to, "%Y-%m-%d")
    return (b - a).days / 7.0


def momentum_state(nets, dates=None):
    """net系列 -> (4週差分, ラベル)。5週未満は (None, None)。

    dates を渡した場合、「4件前」が実際に暦の上でも約4週前かを検査する。
    eurjpy のように報告者20者未満で欠測する週がある銘柄では、4件前が
    暦では20週前ということが起こり得るため、その場合は 4週差分として
    提示せず (None, None) を返す（誤った数値を出すよりは出さない）。
    """
    w = STATE_THRESHOLDS["momentum_weeks"]
    if len(nets) < w + 1:
        return None, None
    if dates is not None:
        if len(dates) != len(nets):
            return None, None
        spanned = _weeks_between(dates[-1 - w], dates[-1])
        # 許容は0.5週まで（祝日ずれの±1日を吸収する幅）。以前は1.5週にしていたが、
        # それだと欠測1週を含む「実質5週」の窓が4週として出てしまう
        # （eurjpy 実測で234窓中42窓が該当）。
        if spanned > w + 0.5:
            return None, None
    delta = nets[-1] - nets[-1 - w]
    cur = nets[-1]
    if cur > 0:
        label = "ロング積み増し" if delta > 0 else ("ロング縮小" if delta < 0 else "ロング横ばい")
    elif cur < 0:
        label = "ショート積み増し" if delta < 0 else ("ショート縮小" if delta > 0 else "ショート横ばい")
    else:
        label = "ニュートラル"
    return delta, label


def _sign(x):
    return (x > 0) - (x < 0)


def tff_alignment(am_nets, lev_nets, dates=None):
    """AM×LevF整合状態 -> (state, levf_cross_weeks_ago)
    aligned: 符号一致 / divergence_warning: 符号不一致かつLevFが直近K週内にゼロクロス /
    mixed: 符号不一致（直近クロスなし）

    dates を渡した場合、ゼロクロスの「○週前」は件数ではなく**暦の週数**で数える。
    欠測のある銘柄（eurjpy等）で「8件前」が暦では40週前になる誤表示を防ぐ。
    """
    if not am_nets or not lev_nets:
        return None, None
    k = STATE_THRESHOLDS["levf_zerocross_weeks"]
    cross_ago = None
    tail = lev_nets[-(k + 1):]
    tail_dates = dates[-(k + 1):] if (dates and len(dates) == len(lev_nets)) else None
    for i in range(len(tail) - 1, 0, -1):
        if _sign(tail[i]) != 0 and _sign(tail[i - 1]) != 0 and _sign(tail[i]) != _sign(tail[i - 1]):
            if tail_dates is not None:
                # クロスを挟む2点自体が離れている場合、実際にいつ符号が反転したかは
                # 特定できない（例: 前回観測が1年前なら、その間のどこかで反転した）。
                # 「○週前」と断定せず不明として扱う。
                if _weeks_between(tail_dates[i - 1], tail_dates[i]) > 2:
                    break
                weeks = _weeks_between(tail_dates[i], tail_dates[-1])
                if weeks > k:
                    break      # 暦では K週より前 = 「直近のクロス」とは呼べない
                cross_ago = int(round(weeks))
            else:
                cross_ago = len(tail) - 1 - i
            break
    if _sign(am_nets[-1]) == _sign(lev_nets[-1]) and _sign(am_nets[-1]) != 0:
        return "aligned", cross_ago
    if cross_ago is not None:
        return "divergence_warning", cross_ago
    return "mixed", cross_ago


def legacy_state(rows_sorted_nets, dates=None):
    p = percentile_of_last(rows_sorted_nets)
    delta, label = momentum_state(rows_sorted_nets, dates)
    cur = rows_sorted_nets[-1] if rows_sorted_nets else None
    return {
        "percentile_all": p,
        "bias": classify_bias(p),
        "side": ("long" if cur and cur > 0 else "short" if cur and cur < 0 else "flat"),
        "momentum_4w": delta,
        "momentum_label": label,
    }
