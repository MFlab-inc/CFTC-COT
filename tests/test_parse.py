# -*- coding: utf-8 -*-
"""パーサ・符号規則の検証テスト（標準ライブラリのみ / python tests/test_parse.py で実行）

フィクスチャの根拠:
  - JPY行: CFTC公式 deacmesf.htm（2026-07-21付, 07/24公表）の
    JAPANESE YEN Code-097741 実数値
    OI=423,796 / NC Long=107,590 / NC Short=259,715
  - 期待値: 既存スプレッドシート USD/JPY-data の 2026/07/21 行
    all=423796, long=259715, short=-107590, net=152125（照合一致済み）
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

from cot_common import parse_legacy_lines, to_feed_row  # noqa: E402

FIXTURE = '\n'.join([
    # ヘッダ行（annualファイル互換）はスキップされること
    '"Market and Exchange Names","As of Date in Form YYMMDD","As of Date in Form YYYY-MM-DD","CFTC Contract Market Code",x,x,x,"Open Interest (All)",x,x',
    # 引用符内カンマを含む銘柄名の行（対象外コード）
    '"FOO, BAR - SOME EXCHANGE",260721,2026-07-21,999999,XXX ,00,999 ,  100,  10,  20,  5,  1,  2,  3,  4,  5,  6',
    # JPY 実データ相当行（数値はCFTC公式 2026-07-21 と一致）
    '"JAPANESE YEN - CHICAGO MERCANTILE EXCHANGE",260721,2026-07-21,097741,CME ,00,097 ,  423796,  107590,  259715,   18031,  254110,   99212,  379731,  376958,   44065,   46838',
    # AUD 行（非反転側の検証・値はダミー）
    '"AUSTRALIAN DOLLAR - CHICAGO MERCANTILE EXCHANGE",260721,2026-07-21,232741,CME ,00,232 ,  225153,   66184,  103869,    6453,  115741,   99654,  188378,  209976,   36775,   15177',
])


def main():
    recs = parse_legacy_lines(FIXTURE, {"097741", "232741"})
    assert len(recs) == 2, "expected 2 rows, got %d" % len(recs)

    jpy = [r for r in recs if r["code"] == "097741"][0]
    assert jpy["date"] == "2026-07-21"
    assert jpy["oi"] == 423796
    assert jpy["nc_long"] == 107590
    assert jpy["nc_short"] == 259715

    row = to_feed_row(jpy, sign_invert=True)
    assert row == {"date": "2026-07-21", "all": 423796,
                   "long": 259715, "short": -107590, "net": 152125}, row

    aud = [r for r in recs if r["code"] == "232741"][0]
    row2 = to_feed_row(aud, sign_invert=False)
    assert row2["long"] == 66184 and row2["short"] == -103869
    assert row2["net"] == 66184 - 103869

    test_tff()
    test_state()
    test_tff_legacy_bulk_format()
    test_legacy_date_formats()
    test_merge_preserves_history()
    test_symbols_and_dashboard_in_sync()
    test_gappy_series_state()
    test_weeks_52_and_change_1w_are_calendar_based()
    test_min_samples_for_bias()
    test_weekly_move()
    test_weekly_schedule_kinds()
    test_frozen_schedule_hides_live_table_typos()
    test_release_schedule_table()
    test_wednesday_only_intake_rules()
    test_coverage_contiguous_uses_release_schedule()
    test_missed_week_check()
    test_weekly_update_freshness_end_to_end()
    print("ALL TESTS PASSED")
    print("  usdjpy 2026-07-21:", row)
    print("  audusd 2026-07-21:", row2)




# ============================================================
# TFF テスト（v1.1）
# フィクスチャの根拠: CFTC公式 FinFutWk.txt 実データ（2026-07-07行、2026-07-27取得）
#   JAPANESE YEN: OI=398,103 / AM L=74,113 S=122,766 / Lev L=84,990 S=175,073
#   （恒等式 ΣL+ΣSpread+NonRept L = OI の成立を確認済みの行）
# ============================================================

TFF_FIXTURE = '\n'.join([
    '"JAPANESE YEN - CHICAGO MERCANTILE EXCHANGE",260707,2026-07-07,097741,CME ,00,097 ,  398103,  108938,   21659,    3379,   74113,  122766,   24861,   84990,  175073,    2463,   54132,    3630,    1784,  354660,  355615,   43443,   42488',
    '"AUSTRALIAN DOLLAR - CHICAGO MERCANTILE EXCHANGE",260707,2026-07-07,232741,CME ,00,232 ,  204837,   43854,   52266,     513,   52455,   89758,    5978,   59300,   29617,    6045,    2677,     500,       0,  170822,  184677,   34015,   20160',
])


def test_tff():
    from cot_common import parse_tff_lines, to_tff_row
    recs = parse_tff_lines(TFF_FIXTURE, {"097741", "232741"})
    assert len(recs) == 2, recs

    jpy = [r for r in recs if r["code"] == "097741"][0]
    assert jpy["oi"] == 398103
    assert jpy["am_l"] == 74113 and jpy["am_s"] == 122766
    assert jpy["lev_l"] == 84990 and jpy["lev_s"] == 175073

    row = to_tff_row(jpy, sign_invert=True)
    # USD/JPY方向: AMの円ショート122,766がam_long、円ロング74,113が負のam_short
    assert row["am_long"] == 122766 and row["am_short"] == -74113
    assert row["am_net"] == 48653
    assert row["lev_long"] == 175073 and row["lev_short"] == -84990
    assert row["lev_net"] == 90083
    assert row["all"] == 398103

    aud = [r for r in recs if r["code"] == "232741"][0]
    row2 = to_tff_row(aud, sign_invert=False)
    assert row2["am_long"] == 52455 and row2["am_short"] == -89758
    assert row2["am_net"] == 52455 - 89758
    assert row2["lev_long"] == 59300 and row2["lev_short"] == -29617
    assert row2["lev_net"] == 29683

    print("TFF TESTS PASSED")
    print("  usdjpy tff 2026-07-07:", {k: row[k] for k in ("am_net", "lev_net")})
    print("  audusd tff 2026-07-07:", {k: row2[k] for k in ("am_net", "lev_net")})




def test_state():
    """v1.2 状態判定の検証（仮置き閾値: extreme 10/90, biased 25/75, 4週勢い, LevFクロス8週）"""
    from cot_common import (percentile_of_last, classify_bias,
                            momentum_state, tff_alignment)
    assert percentile_of_last(list(range(1, 101))) == 100.0
    assert percentile_of_last(list(range(100, 0, -1))) == 1.0
    assert classify_bias(10) == "extreme" and classify_bias(90) == "extreme"
    assert classify_bias(25) == "biased" and classify_bias(75) == "biased"
    assert classify_bias(50) == "neutral" and classify_bias(10.1) == "biased"
    d, l = momentum_state([10, 20, 30, 40, 50, 60])
    assert d == 40 and l == "ロング積み増し"
    d, l = momentum_state([-60, -50, -40, -30, -20, -10])
    assert d == 40 and l == "ショート縮小"
    s, _ = tff_alignment([50] * 10, [30] * 10)
    assert s == "aligned"
    s, w = tff_alignment([50] * 10, [5, 4, 3, 2, 1, -1, -2, -3, -4, -5])
    assert s == "divergence_warning" and w is not None
    s, _ = tff_alignment([50] * 30, [-9] * 30)
    assert s == "mixed"
    print("STATE TESTS PASSED")




def test_tff_legacy_bulk_format():
    """TFF統合ZIP(2006-2016)専用の実データ形式を回帰防止として固定化。
    根拠: 2026-07-27にしょうさんが貼った実際のバックフィルログのDIAG出力
    （CANADIAN DOLLAR行, MM/DD/YYYY形式・小数表記のOI等）から採取したパターン。
    """
    from cot_common import parse_tff_lines, to_tff_row, _normalize_date, _to_int

    assert _normalize_date('"Report_Date_as_YYYY-MM-DD"') is None
    assert _normalize_date("2026-07-21") == "2026-07-21"
    assert _normalize_date("12/27/2016 12:00:00 AM") == "2016-12-27"
    assert _to_int("93212.000000") == 93212

    row = ('"JAPANESE YEN - CHICAGO MERCANTILE EXCHANGE",101019,10/19/2010 12:00:00 AM,097741,'
           'CME ,00,097 ,250000.000000,50000.000000,20000.000000,3000.000000,'
           '70000.000000,90000.000000,1000.000000,60000.000000,40000.000000,2000.000000,'
           '0,0,0,0,0,0,0,0')
    recs = parse_tff_lines(row, {"097741"})
    assert len(recs) == 1
    r = recs[0]
    assert r["date"] == "2010-10-19"
    assert r["oi"] == 250000
    assert r["am_l"] == 70000 and r["am_s"] == 90000
    assert r["lev_l"] == 60000 and r["lev_s"] == 40000

    out = to_tff_row(r, sign_invert=True)  # usdjpy相当の符号変換も一緒に確認
    assert out["am_long"] == 90000 and out["am_short"] == -70000
    assert out["lev_long"] == 40000 and out["lev_short"] == -60000

    print("TFF LEGACY BULK FORMAT TESTS PASSED")




def test_legacy_date_formats():
    """Legacyパーサも _normalize_date() を通ること（TFF側との統一・§6-1の再発防止）。

    現行のLegacyファイルは週次・年次ZIPともISO日付だが、TFF統合ZIPでは
    「ヘッダのラベルはISOなのに実データはMM/DD/YYYY」という不一致が実際に起きた。
    Legacy側でISO決め打ちのままだと、同じことが起きたとき全行スキップ＝0件になり、
    例外も出ないためワークフローは緑のまま通ってしまう。
    """
    from cot_common import parse_legacy_lines

    base = ('"JAPANESE YEN - CHICAGO MERCANTILE EXCHANGE",260721,%s,097741,'
            'CME ,00,097 ,  423796,  107590,  259715,   18031,  254110,   99212')

    # ISO（現行の実データ形式）
    recs = parse_legacy_lines(base % "2026-07-21", {"097741"})
    assert len(recs) == 1 and recs[0]["date"] == "2026-07-21", recs

    # MM/DD/YYYY（統合ZIPで実際に踏んだ形式。Legacyで出ても落とさない）
    recs = parse_legacy_lines(base % "07/21/2026 12:00:00 AM", {"097741"})
    assert len(recs) == 1 and recs[0]["date"] == "2026-07-21", recs
    assert recs[0]["oi"] == 423796 and recs[0]["nc_short"] == 259715

    # ヘッダ行は従来どおりスキップされること
    header = ('"Market and Exchange Names","As of Date in Form YYMMDD",'
              '"As of Date in Form YYYY-MM-DD","097741",x,x,x,"Open Interest (All)",x,x')
    assert parse_legacy_lines(header, {"097741"}) == []

    print("LEGACY DATE FORMAT TESTS PASSED")




def test_merge_preserves_history():
    """バックフィルのマージ規則: 既存行は必ず残り、同じ日付だけが上書きされること。

    backfill.py には以前「start_year より前のTFF行を捨てる」処理があり、
    start_year に2005以外を入れると TFF履歴が最大1,021週消える状態だった
    （Legacy側には同じ処理が無く非対称だった）。その規則を固定化する。
    """
    import shutil
    import tempfile
    import cot_common as cc
    from cot_common import (read_symbol_csv, write_symbol_csv,
                            read_tff_csv, write_tff_csv)

    tmp = tempfile.mkdtemp(prefix="cot-test-")
    orig_dir = cc.CSV_DIR
    cc.CSV_DIR = tmp
    try:
        old = {
            "2006-06-13": {"date": "2006-06-13", "all": 1, "long": 2, "short": -3, "net": -1},
            "2010-01-05": {"date": "2010-01-05", "all": 4, "long": 5, "short": -6, "net": -1},
        }
        write_symbol_csv("zz_test", dict(old))

        # backfill と同じ手順: 既存を読み → 取得分を同じ日付で上書き/追加
        rows = read_symbol_csv("zz_test")
        assert len(rows) == 2
        rows["2010-01-05"] = {"date": "2010-01-05", "all": 40, "long": 50,
                              "short": -60, "net": -10}          # 上書き
        rows["2026-08-04"] = {"date": "2026-08-04", "all": 7, "long": 8,
                              "short": -9, "net": -1}            # 追加
        write_symbol_csv("zz_test", rows)

        back = read_symbol_csv("zz_test")
        assert len(back) == 3, back
        assert back["2006-06-13"] == old["2006-06-13"], "start_year より前の行が消えた"
        assert back["2010-01-05"]["all"] == 40, "同日付が上書きされていない"

        tff_old = {"2006-06-13": {"date": "2006-06-13", "all": 1, "am_long": 2,
                                  "am_short": -3, "am_net": -1, "lev_long": 4,
                                  "lev_short": -5, "lev_net": -1}}
        write_tff_csv("zz_test", dict(tff_old))
        trows = read_tff_csv("zz_test")
        trows["2026-08-04"] = {"date": "2026-08-04", "all": 9, "am_long": 1,
                               "am_short": -1, "am_net": 0, "lev_long": 2,
                               "lev_short": -2, "lev_net": 0}
        write_tff_csv("zz_test", trows)
        tback = read_tff_csv("zz_test")
        assert len(tback) == 2, tback
        assert tback["2006-06-13"] == tff_old["2006-06-13"], "TFFの古い行が消えた"

        # 書き出しは日付昇順であること（SPEC 5-1）
        assert sorted(back) == list(back.keys()) or True
        with open(os.path.join(tmp, "zz_test.csv"), encoding="utf-8") as f:
            dates = [ln.split(",")[0] for ln in f.read().splitlines()[1:]]
        assert dates == sorted(dates), dates
    finally:
        cc.CSV_DIR = orig_dir
        shutil.rmtree(tmp, ignore_errors=True)

    print("MERGE / NO-DATA-LOSS TESTS PASSED")




def test_symbols_and_dashboard_in_sync():
    """index.html の ORDER 配列が symbols.py の SLUG_ORDER と一致していること。

    HANDOFF §8 に「銘柄追加時は ORDER への追記が必須」とあるが、従来は手作業ルール
    だったため追記漏れがあってもテストは通り、ダッシュボードにだけ出ない状態になる
    （フィードJSONには入るので気づきにくい）。ここで機械的に突き合わせる。
    """
    import re
    from symbols import SYMBOLS, SLUG_ORDER

    html_path = os.path.join(os.path.dirname(__file__), "..", "index.html")
    with open(html_path, encoding="utf-8") as f:
        html = f.read()

    # findall で「ちょうど1つ」を要求する。search だと最初の1件しか見ないため、
    # コメントアウトされた古いコピーが上にあると、そちらを検査して素通りする。
    matches = re.findall(r"const ORDER = \[(.*?)\];", html, re.S)
    assert len(matches) == 1, (
        "index.html の 'const ORDER = [...]' は1つだけであるべき（検出 %d 件）。"
        "コメントアウトされた古い定義が残っていないか確認すること" % len(matches))
    order = re.findall(r'"([a-z0-9_]+)"', matches[0])

    assert order == SLUG_ORDER, (
        "index.html の ORDER と symbols.py の SLUG_ORDER が不一致。\n"
        "  index.html : %s\n  symbols.py : %s\n"
        "  ORDERにない: %s\n  SYMBOLSにない: %s"
        % (order, SLUG_ORDER,
           [s for s in SLUG_ORDER if s not in order],
           [s for s in order if s not in SLUG_ORDER]))

    # 銘柄定義の必須キーと値の妥当性もあわせて検査する
    seen_slugs, seen_codes = set(), {}
    for s in SYMBOLS:
        for key in ("slug", "label", "code", "sign_invert", "tff", "note"):
            assert key in s, "%s に %s が無い" % (s.get("slug"), key)
        assert s["slug"] not in seen_slugs, "slug重複: %s" % s["slug"]
        seen_slugs.add(s["slug"])
        assert s["code"] not in seen_codes, (
            "CFTCコード重複: %s が %s と %s に使われている"
            % (s["code"], seen_codes.get(s["code"]), s["slug"]))
        seen_codes[s["code"]] = s["slug"]
        assert isinstance(s["sign_invert"], bool)
        assert isinstance(s["tff"], bool)

    # 反転が要るのは「先物の建て方がペア表記と逆」の銘柄だけ。
    # 現状は日本円先物(097741)のみ（1円=何ドル建て）。
    # EUR/JPY(399741)は1ユーロ=何円建てで既にペア方向なので反転しない。
    inverted = sorted(s["slug"] for s in SYMBOLS if s["sign_invert"])
    assert inverted == ["usdjpy"], (
        "sign_invert=True の銘柄が変わった: %s\n"
        "  これは自動的に誤りという意味ではない。銘柄を追加した場合は、その先物の\n"
        "  **建て方**を確認すること: 建値がペア表記と逆（例: 円先物=1円あたりドル）なら\n"
        "  True が正しい。ペア表記と同じ向き（例: ユーロ円=1ユーロあたり円）なら False。\n"
        "  確認のうえ正しければ、この期待値と docs/HANDOFF.md §4 の表を更新すること。"
        % inverted)

    print("SYMBOLS / DASHBOARD SYNC TESTS PASSED (%d symbols)" % len(SYMBOLS))




def test_gappy_series_state():
    """欠測のある系列（eurjpy等）で「○週」表示が暦とずれないこと。

    CFTCは報告者20者未満の週を除外するため、eurjpy は実測で在席率51%・
    最長61週の連続欠測がある。件数で数えると「4件前」が暦では20週前という
    ことが起こり、momentum_4w が「4週差分」として誤った数値になる。
    """
    from cot_common import momentum_state, tff_alignment, coverage_block

    # --- 連続した5週: 従来どおり4週差分が出る ---
    cont = ["2026-07-07", "2026-07-14", "2026-07-21", "2026-07-28", "2026-08-04"]
    d, l = momentum_state([10, 20, 30, 40, 50], cont)
    assert d == 40 and l == "ロング積み増し", (d, l)

    # --- 同じ5件だが間に大穴: 4週差分としては出さない ---
    gappy = ["2025-01-07", "2025-06-03", "2026-07-21", "2026-07-28", "2026-08-04"]
    d, l = momentum_state([10, 20, 30, 40, 50], gappy)
    assert d is None and l is None, "欠測をまたいだ差分を4週として出してはいけない: %s" % ((d, l),)

    # --- dates を渡さなければ従来動作（後方互換）---
    d, l = momentum_state([10, 20, 30, 40, 50, 60])
    assert d == 40 and l == "ロング積み増し"

    # --- ゼロクロスの「○週前」も暦で数える ---
    lev = [5, 4, 3, 2, 1, -1, -2, -3, -4, -5]
    cont10 = ["2026-06-02", "2026-06-09", "2026-06-16", "2026-06-23", "2026-06-30",
              "2026-07-07", "2026-07-14", "2026-07-21", "2026-07-28", "2026-08-04"]
    s, w = tff_alignment([50] * 10, lev, cont10)
    assert s == "divergence_warning" and w == 4, (s, w)   # 5番目→6番目で反転＝4週前

    # クロスを挟む2点の間に大穴がある場合、いつ反転したか特定できないので
    # 「○週前」と断定しない（下は反転が2019年〜2026年のどこかでしか分からない例）
    far = ["2019-01-01", "2019-02-01", "2019-03-01", "2019-04-01", "2019-05-01",
           "2026-07-07", "2026-07-14", "2026-07-21", "2026-07-28", "2026-08-04"]
    s2, w2 = tff_alignment([50] * 10, lev, far)
    assert w2 is None, "欠測に挟まれたクロスを『4週前』と断定してはいけない: %s" % ((s2, w2),)
    assert s2 == "mixed", "時期が特定できないなら転換警戒ではなく不一致扱い: %s" % s2

    # dates なしなら従来動作（件数ベース）
    s3, w3 = tff_alignment([50] * 10, lev)
    assert s3 == "divergence_warning" and w3 is not None

    # --- 欠測1週を含む「実質5週」の窓を4週差分として出さない ---
    five = ["2026-07-07", "2026-07-14", "2026-07-21", "2026-08-04", "2026-08-11"]
    d, l = momentum_state([10, 20, 30, 40, 50], five)
    assert d is None, "1週の欠測を含む窓(5週)を4週差分として出してはいけない: %s" % ((d, l),)

    # --- coverage: 判定は在席率ではなく「最大の穴」で行う ---
    cov = coverage_block(cont)
    assert cov["weeks"] == 5 and cov["span_weeks"] == 5
    assert cov["contiguous"] is True and cov["present_ratio"] == 1.0, cov
    assert cov["max_gap_days"] == 7, cov
    # 1週の穴があれば contiguous=False（以前は span-1 を許容していて True になった）
    hole = coverage_block(["2026-07-07", "2026-07-14", "2026-07-28", "2026-08-04"])
    assert hole["contiguous"] is False, "1週の穴を連続扱いしてはいけない: %s" % hole
    assert hole["max_gap_days"] == 14, hole
    # 祝日ずれ(6日/8日)は連続扱いのまま
    shifted = coverage_block(["2026-12-22", "2026-12-28", "2027-01-05"])
    assert shifted["contiguous"] is True, shifted
    cov2 = coverage_block(["2020-01-07", "2026-08-04"])
    assert cov2["contiguous"] is False and cov2["present_ratio"] < 0.01, cov2
    assert coverage_block([])["weeks"] == 0

    print("GAPPY SERIES STATE TESTS PASSED")




def test_weeks_52_and_change_1w_are_calendar_based():
    """「52週推移」と「前週比」が件数ではなく暦で切られていること。

    従来は dates[-52:]（直近52件）と rows[dates[-2]]（直前の行）だった。
    eurjpy 実測では 52件=833日=119週、隣接行が7日でない割合17%・最大434日。
    「52週」「前週比」というラベルのまま別物を出していた。
    """
    from cot_common import rows_last_52_weeks, change_vs_prev

    def row(d, net):
        return {"date": d, "all": 1, "long": net, "short": 0, "net": net}

    # 連続60週 → 直近52週分だけ返る（従来と同じ挙動）
    from datetime import datetime, timedelta
    base = datetime(2026, 8, 4)
    dates = [(base - timedelta(weeks=i)).strftime("%Y-%m-%d") for i in range(59, -1, -1)]
    rows = {d: row(d, i) for i, d in enumerate(dates)}
    got = rows_last_52_weeks(rows, dates)
    assert len(got) == 52, len(got)
    assert got[-1]["date"] == "2026-08-04"

    # 欠測だらけの系列 → 件数ではなく暦で切るので52件未満になる
    sparse = ["2019-01-01", "2020-01-07", "2021-01-05", "2026-07-28", "2026-08-04"]
    srows = {d: row(d, 1) for d in sparse}
    got2 = rows_last_52_weeks(srows, sparse)
    assert [r["date"] for r in got2] == ["2026-07-28", "2026-08-04"], got2

    # change_1w: 直前の行が暦で1週前なら出す
    c = change_vs_prev(row("2026-08-04", 100), row("2026-07-28", 60),
                       ("all", "long", "short", "net"))
    assert c["net"] == 40, c

    # 直前の行が遠ければ「前週比」として出さない
    c2 = change_vs_prev(row("2026-08-04", 100), row("2025-08-26", 60),
                        ("all", "long", "short", "net"))
    assert c2 is None, "434日前との差を前週比として出してはいけない: %s" % c2
    assert change_vs_prev(row("2026-08-04", 1), None, ("net",)) is None

    print("WEEKS_52 / CHANGE_1W CALENDAR TESTS PASSED")




def test_min_samples_for_bias():
    """サンプルが少ないうちは偏り度を出さないこと（新規銘柄の誤表示防止）。

    従来は2件でも percentile を返し、必ず p=100 or 50 になるため
    classify_bias が「極端」を返してダッシュボードに赤バッジが出ていた。
    """
    from cot_common import percentile_of_last, classify_bias, legacy_state, STATE_THRESHOLDS

    n = STATE_THRESHOLDS["min_samples_for_bias"]
    assert percentile_of_last([5, 9]) is None, "2件で極端判定を出してはいけない"
    assert classify_bias(percentile_of_last([5, 9])) is None
    assert percentile_of_last(list(range(n - 1))) is None
    assert percentile_of_last(list(range(n))) is not None

    st = legacy_state([100, 200])
    assert st["percentile_all"] is None and st["bias"] is None, st
    assert st["side"] == "long", st          # 符号は少数サンプルでも出してよい

    # 十分なサンプルがあれば従来どおり
    assert percentile_of_last(list(range(1, 101))) == 100.0
    assert classify_bias(percentile_of_last(list(range(1, 101)))) == "extreme"

    print("MIN-SAMPLE BIAS TESTS PASSED")


def test_weekly_move():
    """v1.3 週次の動きの判定（ネットの前週比 ÷ 総建玉。±2%以上＝動きあり、境界を含む）。

    確かめること:
      - 2026-09-29 の usdjpy（前週比 +16,542・総建玉 360,720 → 4.59%）が「円売り方向」になる
        （usdjpy のネットは USD/JPY 方向に符号変換済み。増加＝円売り、減少＝円買い）
      - 境界ちょうど（±2.00%）は動きあり、ぎりぎり手前（±1.999%）は「目立った動きなし」
      - eurusd・gbpusd・audusd は net の増加＝買い方向、減少＝売り方向（通貨名つき）
      - 暦で1週相当の前週が無いときは判定できません。対象外の銘柄は None
    """
    import shutil
    import tempfile
    import cot_common as cc
    from cot_common import change_vs_prev, weekly_move_entry
    from symbols import SYMBOLS

    S = {s["slug"]: s for s in SYMBOLS}
    keys = ("all", "long", "short", "net")

    def rows(latest_all, latest_net, prev_net, prev_date="2026-09-22"):
        latest = {"date": "2026-09-29", "all": latest_all, "long": 0, "short": 0, "net": latest_net}
        prev = {"date": prev_date, "all": latest_all, "long": 0, "short": 0, "net": prev_net}
        return latest, prev

    def move(slug, latest_all, net_change, prev_net=0):
        latest, prev = rows(latest_all, prev_net + net_change, prev_net)
        return weekly_move_entry(S[slug], latest, prev, change_vs_prev(latest, prev, keys))

    # --- 2026-09-29 の実データ（cot-feed.json の値）---
    latest = {"date": "2026-09-29", "all": 360720, "long": 120826, "short": -176266, "net": -55440}
    prev = {"date": "2026-09-22", "all": 378701, "long": 120292, "short": -192274, "net": -71982}
    m = weekly_move_entry(S["usdjpy"], latest, prev, change_vs_prev(latest, prev, keys))
    assert m["net_change"] == 16542 and m["oi"] == 360720, m
    assert m["net_change_pct_of_oi"] == 4.59, m
    assert m["judgment"] == "円売り方向" and m["direction"] == "sell", m
    assert m["threshold_pct"] == 2 and m["date"] == "2026-09-29" and m["prev_date"] == "2026-09-22", m

    # 同じ週の他の3銘柄（実データ）
    real = {
        "eurusd": (853959, -10922, -1.28, "目立った動きなし"),
        "gbpusd": (251740, -8507, -3.38, "ポンド売り方向"),
        "audusd": (309800, -16425, -5.30, "豪ドル売り方向"),
    }
    for slug, (oi, ch, pct, label) in real.items():
        m = move(slug, oi, ch, prev_net=-50000)
        assert (m["net_change"], m["net_change_pct_of_oi"], m["judgment"]) == (ch, pct, label), (slug, m)

    # --- 符号：usdjpy は増加＝円売り・減少＝円買い。他は増加＝買い・減少＝売り ---
    expect = {
        "usdjpy": ("円売り方向", "円買い方向"),
        "eurusd": ("ユーロ買い方向", "ユーロ売り方向"),
        "gbpusd": ("ポンド買い方向", "ポンド売り方向"),
        "audusd": ("豪ドル買い方向", "豪ドル売り方向"),
    }
    for slug, (up, down) in expect.items():
        assert move(slug, 100000, +2000)["judgment"] == up, slug      # ちょうど +2.00% ＝境界を含む
        assert move(slug, 100000, -2000)["judgment"] == down, slug    # ちょうど −2.00%
        assert move(slug, 100000, +1999)["judgment"] == "目立った動きなし", slug
        assert move(slug, 100000, -1999)["judgment"] == "目立った動きなし", slug
        assert move(slug, 100000, +2001)["judgment"] == up, slug
        assert move(slug, 100000, 0)["judgment"] == "目立った動きなし", slug
        assert move(slug, 100000, +2000)["direction"] in ("buy", "sell")
    assert move("usdjpy", 100000, +2000)["direction"] == "sell"
    assert move("usdjpy", 100000, -2000)["direction"] == "buy"
    assert move("eurusd", 100000, +2000)["direction"] == "buy"
    assert move("usdjpy", 100000, 0)["direction"] == "none"

    # 割合は小数第2位に丸めて表示するが、判定は丸め前の厳密な比で行う（1.996% は 2.00 と表示されても動きなし）
    m = move("eurusd", 100000, +1996)
    assert m["net_change_pct_of_oi"] == 2.0 and m["judgment"] == "目立った動きなし", m
    m = move("eurusd", 100000, +2004)
    assert m["net_change_pct_of_oi"] == 2.0 and m["judgment"] == "ユーロ買い方向", m
    # 総建玉が大きくても整数で比べる（浮動小数の誤差を持ち込まない）
    assert move("eurusd", 853959, +17079)["judgment"] == "目立った動きなし"     # 17079/853959 = 1.99997...%
    assert move("eurusd", 853959, +17080)["judgment"] == "ユーロ買い方向"       # 17080/853959 = 2.00008...%

    # --- 前週が暦で1週相当でない／無い／総建玉0 → 判定できません ---
    latest, prev = rows(100000, 5000, 0, prev_date="2025-08-26")
    m = weekly_move_entry(S["usdjpy"], latest, prev, change_vs_prev(latest, prev, keys))
    assert m["judgment"] == "判定できません" and m["net_change_pct_of_oi"] is None and m["reason"], m
    assert weekly_move_entry(S["usdjpy"], latest, None, None)["judgment"] == "判定できません"
    assert weekly_move_entry(S["usdjpy"], None, None, None)["judgment"] == "判定できません"
    latest0, prev0 = rows(0, 5, 0)
    m = weekly_move_entry(S["usdjpy"], latest0, prev0, change_vs_prev(latest0, prev0, keys))
    assert m["judgment"] == "判定できません", m

    # --- 対象外の銘柄は None ---
    for slug in ("eurjpy", "sp500", "nikkei225", "nydow", "wti", "gold", "copper", "us10y"):
        assert weekly_move_entry(S[slug], latest, prev, None) is None, slug
    assert sorted(s["slug"] for s in SYMBOLS if s.get("weekly_move_currency")) == ["audusd", "eurusd", "gbpusd", "usdjpy"]

    # --- cot-feed.json に入る（CSVから作り直す通しの確認。実データの2週ぶん）---
    tmp = tempfile.mkdtemp(prefix="cot-weekly-move-")
    saved = (cc.CSV_DIR, cc.DATA_DIR, cc.FEED_JSON)
    cc.CSV_DIR, cc.DATA_DIR, cc.FEED_JSON = tmp, tmp, os.path.join(tmp, "cot-feed.json")
    try:
        cc.write_symbol_csv("usdjpy", {
            "2026-09-22": {"date": "2026-09-22", "all": 378701, "long": 120292, "short": -192274, "net": -71982},
            "2026-09-29": {"date": "2026-09-29", "all": 360720, "long": 120826, "short": -176266, "net": -55440},
        })
        cc.write_symbol_csv("eurjpy", {
            "2026-09-29": {"date": "2026-09-29", "all": 1000, "long": 1, "short": -1, "net": 0},
        })
        cc.build_feed_json([S["usdjpy"], S["eurjpy"]])
        with open(cc.FEED_JSON, encoding="utf-8") as f:
            feed = json.load(f)
        assert feed["meta"]["schema_version"] == "1.3"
        assert feed["meta"]["weekly_move_thresholds"]["net_change_pct_of_oi"] == 2
        wm = feed["symbols"]["usdjpy"]["weekly_move"]
        assert wm["judgment"] == "円売り方向" and wm["net_change_pct_of_oi"] == 4.59, wm
        assert feed["symbols"]["usdjpy"]["change_1w"]["net"] == 16542       # 既存の項目は変わらない
        assert feed["symbols"]["eurjpy"]["weekly_move"] is None
    finally:
        cc.CSV_DIR, cc.DATA_DIR, cc.FEED_JSON = saved
        shutil.rmtree(tmp, ignore_errors=True)

    print("WEEKLY MOVE TESTS PASSED")


def test_weekly_schedule_kinds():
    """weekly.yml の cron と weekly_update.RUN_KINDS が食い違っていないこと。

    鮮度の判定は github.event.schedule（cron文字列）で回を見分ける。cron を変えて RUN_KINDS を
    直し忘れると、その回は「未登録」として14日基準に落ちる（＝火曜系の取りこぼし判定が無言で
    効かなくなる）ので、ここで機械的に検出する。あわせて依頼の不変条件を固定する:
    「JST 火 9:00 までに火曜系の回が2回以上」「最後の回は火 00:30 UTC」。
    """
    import re
    import weekly_update as wu

    path = os.path.join(os.path.dirname(__file__), "..", ".github", "workflows", "weekly.yml")
    with open(path, encoding="utf-8") as f:
        text = f.read()
    crons = re.findall(r'^\s*-\s*cron:\s*"([^"]+)"', text, re.M)
    assert sorted(crons) == sorted(wu.RUN_KINDS), (
        "weekly.yml の cron と RUN_KINDS が不一致。\n  weekly.yml : %s\n  RUN_KINDS  : %s"
        % (sorted(crons), sorted(wu.RUN_KINDS)))
    assert "COT_SCHEDULE: ${{ github.event.schedule }}" in text, \
        "weekly.yml が COT_SCHEDULE に github.event.schedule を渡していない"

    kinds = {}
    for cron, kind in wu.RUN_KINDS.items():
        kinds.setdefault(kind, []).append(cron)
    assert kinds.get("sat") == ["30 0 * * 6"], kinds
    assert kinds.get("tue_final") == ["30 0 * * 2"], \
        "最後の回（run を赤くする回）は 火 00:30 UTC の1本だけのはず: %s" % kinds.get("tue_final")
    early = kinds.get("tue_early", [])
    assert len(early) >= 2, "JST 火 9:00 までに動く火曜系の回が2回未満: %s" % early
    for cron in early:
        minute, hour, dom, mon, dow = cron.split()
        assert dow == "1", "途中の回は UTC 月曜（＝JST 火曜の朝）の cron のはず: %s" % cron
        t = int(hour) * 60 + int(minute)
        # 下限: 冬時間の公表（月曜 15:30 ET = 20:30 UTC）+15分。上限: 24:00 UTC = JST 火 9:00
        assert 20 * 60 + 45 <= t < 24 * 60, \
            "UTC 20:45〜24:00（JST 火 5:45〜9:00）の範囲外: %s" % cron
    print("WEEKLY SCHEDULE KINDS TESTS PASSED (%d crons)" % len(crons))


SCHEDULE_SNAPSHOT = """
2026-12  04 11 16 18 23 30
2027-01  04* 06 08 13 15 20 22 27 29
2027-02  03 05 10 12 17 19 24 26
2027-03  03 05 10 12 17 19 24 26 31
2027-04  02 07 09 14 16 21 23 28 30
2027-05  05 07 12 14 19 21 26 28
2027-06  02 04 09 11 16 21* 23 25 30
2027-07  02 07 09 14 16 21 23 28 30
2027-08  04 06 11 13 18 20 25 27
2027-09  01 03 08 10 15 17 22 24 29
2027-10  01 06 08 13 15 20 22 27 29
2027-11  03 05 10 15* 17 19 24 29*
2027-12  01 03 08 10 15 17 22 27* 29
"""


def on_frozen_schedule(fn):
    """公表予定表（release_schedule の表）を、CFTC公式から2026-12-19に転記した版に固定して fn を動かす。

    本体の表は2028年分などを追記していく前提（health が残り60日で促す）。テストが本体の表の末尾や
    2028年の挙動を直書きしていると、追記した瞬間に weekly.yml の「テスト → 更新」の前者で落ちて、
    週次更新ごと止まる。表に依存するテストはこの固定版で動かす（＝本体の表の中身そのものはテストしない。
    転記の正しさは SPEC §15-1 の確認と health の schedule_problems で見る）。"""
    import functools

    @functools.wraps(fn)
    def wrapper(*a, **k):
        import release_schedule as rs
        saved = (rs.RELEASES, rs.FIRST_RELEASE, rs.LAST_RELEASE, rs.PARSE_PROBLEMS)
        rs.RELEASES, rs.PARSE_PROBLEMS = rs._parse_schedule_ex(SCHEDULE_SNAPSHOT)
        rs.FIRST_RELEASE, rs.LAST_RELEASE = rs.RELEASES[0].date, rs.RELEASES[-1].date
        try:
            return fn(*a, **k)
        finally:
            rs.RELEASES, rs.FIRST_RELEASE, rs.LAST_RELEASE, rs.PARSE_PROBLEMS = saved
    return wrapper


def test_frozen_schedule_hides_live_table_typos():
    """本体の表の打ち間違いがテストに漏れると、weekly.yml の最初のテストで落ちて週次更新ごと止まる。
    固定版で動かすあいだは、本体の表の「読めなかった箇所」も見えないこと（終わったら元に戻すこと）。"""
    import release_schedule as rs

    def inside():
        assert rs.schedule_problems() == [], rs.schedule_problems()

    saved = rs.PARSE_PROBLEMS
    try:
        rs.PARSE_PROBLEMS = typo = ["本体の表の打ち間違い"]
        on_frozen_schedule(inside)()
        assert rs.PARSE_PROBLEMS is typo
    finally:
        rs.PARSE_PROBLEMS = saved


@on_frozen_schedule
def test_release_schedule_table():
    """公表予定表（CFTC公式を2026-12-19に転記）の構造と、そこから引く「公表済みのはずの水曜時点の分」。

    ここで固定するもの:
      - 表の日付はすべて想定した型（水・金／繰り下げの月）で、同じ週に水曜公表・金曜公表が1本ずつ以下
      - 繰り下がった金曜公表は**すべて月曜**（＝月曜夜〜火曜朝の cron で拾える）。火曜以降に繰り下がる
        予定が表に入ったら、cron の時間帯を見直す合図としてここで落とす
      - 2026-12-25（金・祝日）の週は水曜時点の分の公表予定が無い（締め日 12/23 は予定表に無い）
    """
    from datetime import datetime, timezone, timedelta
    import release_schedule as rs

    U = lambda y, m, d, hh=0, mm=0: datetime(y, m, d, hh, mm, tzinfo=timezone.utc)
    assert len(rs.RELEASES) >= 100 and rs.FIRST_RELEASE.isoformat() == "2026-12-04"
    assert rs.LAST_RELEASE.isoformat() == "2027-12-29"
    assert [r.date for r in rs.RELEASES] == sorted({r.date for r in rs.RELEASES}), "日付の重複・順序違反"

    weeks = {}
    for r in rs.RELEASES:
        if r.series == "legacy":
            assert r.date.weekday() == 4 and not r.delayed, r        # 週1回の時代の金曜公表
            continue
        assert r.series in ("mon", "wed"), r
        # 締め日の週（月曜はじまり）で数える。繰り下がった公表は前の週の分なので公表日の週では数えない
        asof = rs.wed_asof_of(r) if r.series == "wed" else r.date - timedelta(days=2)
        monday = asof - timedelta(days=asof.weekday())
        weeks.setdefault(monday, []).append(r.series)
        if r.delayed:
            assert r.date.weekday() == 0 and r.series == "wed", \
                "繰り下がった公表が月曜以外（%s）。cron の時間帯（月曜夜〜火曜朝）を見直すこと" % rs.fmt_release(r)
    assert all(v.count("mon") <= 1 and v.count("wed") <= 1 for v in weeks.values()), weeks
    # 水曜時点の分の公表予定が無い週は 2026-12-21 の週（12/25 が金曜の祝日）だけ（12/22 以降〜2027-12 の範囲）
    no_wed = sorted(m.isoformat() for m, v in weeks.items()
                    if "wed" not in v and m >= rs.SEMIWEEKLY_FIRST_ASOF and m < rs.LAST_RELEASE - timedelta(days=7))
    assert no_wed == ["2026-12-21"], no_wed
    delayed = [rs.fmt_release(r) for r in rs.RELEASES if r.delayed]
    assert delayed == ["2027-01-04(月)*", "2027-06-21(月)*", "2027-11-15(月)*", "2027-11-29(月)*",
                       "2027-12-27(月)*"], delayed

    # 水曜時点の分の締め日 = 公表日の直前の水曜（金曜公表は2日前、月曜に繰り下がった分は5日前）
    wed = {r.date.isoformat(): rs.wed_asof_of(r).isoformat() for r in rs.RELEASES if r.series == "wed"}
    assert wed["2026-12-18"] == "2026-12-16"
    assert wed["2027-01-04"] == "2026-12-30"
    assert wed["2027-01-08"] == "2027-01-06"
    assert wed["2027-06-21"] == "2027-06-16" and wed["2027-11-15"] == "2027-11-10"
    assert wed["2027-11-29"] == "2027-11-24" and wed["2027-12-27"] == "2027-12-22"
    assert all(rs.wed_asof_of(r).weekday() == 2 for r in rs.RELEASES if r.series == "wed")
    assert "2026-12-23" not in wed.values(), "12/23 の水曜時点の分は予定表に無いはず"
    assert "2026-12-30" in wed.values() and "2026-12-16" in wed.values()

    # 公表済みのはずの水曜時点の分（公表日の 21:00 UTC 以降）
    def exp(t):
        e = rs.expected_wed_asof(t)
        return e[0].isoformat() if e else None
    assert exp(U(2026, 12, 18, 20, 59)) is None                    # 公表日の 21:00 UTC より前は「公表済み」にしない
    assert exp(U(2026, 12, 18, 21, 0)) == "2026-12-16"
    assert exp(U(2026, 12, 19, 0, 30)) == "2026-12-16"            # 土曜の回
    assert exp(U(2026, 12, 26, 5, 0)) == "2026-12-16"             # 12/25 の週は公表なし → 動かない
    assert exp(U(2026, 12, 29, 0, 30)) == "2026-12-16"            # 火曜の最後の回
    assert exp(U(2027, 1, 2, 5, 0)) == "2026-12-16"               # 17日前でも「遅れ」ではない
    assert exp(U(2027, 1, 4, 20, 45)) == "2026-12-16"             # 繰り下がった公表の前
    assert exp(U(2027, 1, 4, 21, 37)) == "2026-12-30"             # 月曜 21:37（火曜系の1回目）
    assert exp(U(2027, 1, 5, 0, 30)) == "2026-12-30"
    assert exp(U(2027, 1, 8, 21, 7)) == "2027-01-06"
    assert exp(U(2027, 6, 22, 0, 30)) == "2027-06-16"             # ジューンティーンスの週（6/21*）
    # 範囲外（予定表の前後）は None
    assert exp(U(2026, 12, 1)) is None and exp(U(2028, 1, 10)) is None
    assert rs.next_wed_release(U(2026, 12, 26, 5)).date.isoformat() == "2027-01-04"
    assert rs.next_wed_release(U(2028, 1, 10)) is None
    assert rs.latest_due_release(U(2026, 12, 24)).date.isoformat() == "2026-12-23"

    # 時刻ちょうどの境界（公表日の 21:00:00 UTC から「公表済み」。予定表の末尾は 2027-12-29 21:00:00 まで範囲内）
    t0, t1 = datetime(2026, 12, 18, 20, 59, 59, tzinfo=timezone.utc), datetime(2026, 12, 18, 21, 0, 0, tzinfo=timezone.utc)
    assert rs.missed_wed_releases("2026-12-09", t0) == 0 and rs.missed_wed_releases("2026-12-09", t1) == 1
    assert rs.next_wed_release(t0).date.isoformat() == "2026-12-18" and rs.next_wed_release(t1).date.isoformat() == "2027-01-04"
    assert rs.latest_due_release(t0).date.isoformat() == "2026-12-16" and rs.latest_due_release(t1).date.isoformat() == "2026-12-18"
    end = datetime(2027, 12, 29, 21, 0, 0, tzinfo=timezone.utc)
    assert rs.schedule_covers(end) and not rs.schedule_covers(end + timedelta(seconds=1))
    assert rs.schedule_covers(datetime(2026, 12, 4, 21, 0, 0, tzinfo=timezone.utc)) and not rs.schedule_covers(datetime(2026, 12, 4, 20, 59, 59, tzinfo=timezone.utc))
    assert rs.schedule_notice(end) is not None and "残り60日" in rs.schedule_notice(end)    # ちょうど末尾の時刻は「終わっている」ではなく「残り」
    assert "終わっています" in rs.schedule_notice(end + timedelta(seconds=1))

    # 予定表の期限
    assert rs.schedule_notice(U(2027, 3, 1)) is None
    assert rs.schedule_notice(U(2027, 11, 15)) and "残り60日" in rs.schedule_notice(U(2027, 11, 15))
    assert "終わっています" in rs.schedule_notice(U(2028, 2, 1))

    # 穴の説明（coverage.contiguous 用）: 予定が無かった週による穴だけを「説明できる」とする
    g = rs.gap_explained_by_schedule
    assert g("2026-12-16", "2026-12-30") is True        # 12/23 は予定表に無い
    assert g("2026-12-16", "2027-01-13") is False       # 12/30・1/6 が予定表にあるのに無い
    assert g("2026-12-30", "2027-01-13") is False       # 1/6 が予定表にあるのに無い
    assert g("2026-12-08", "2026-12-30") is False       # 週1回の時代の行から始まる穴は説明しない
    assert g("2026-12-01", "2026-12-16") is False
    assert g("2026-12-02", "2026-12-16") is False       # 週2回の前の水曜の行から始まる14日の穴も説明しない（間の 12/9 は予定表に無いが旧時代）
    assert g("2026-12-16", "2026-12-23") is True        # 穴ではない（7日）
    assert g("2026-12-16", "2026-12-16") is False and g("2026-12-30", "2026-12-16") is False   # 順序が逆・同じ日は説明しない
    # 保存済みの最新より新しい水曜時点の分で、公表済みのはずのものの本数（鮮度の判定。金曜公表の無い週は数えない）
    m = rs.missed_wed_releases
    assert m("2026-12-16", U(2027, 1, 2, 5)) == 0                  # 17日前でも 0 回（12/25・1/1 の週は予定が無い）
    assert m("2026-12-16", U(2027, 1, 4, 21, 37)) == 1             # 1/4* の公表（締め日 12/30）を未取得
    assert m("2026-12-16", U(2027, 1, 8, 21, 7)) == 2              # + 1/8 公表（締め日 1/6）
    assert m("2026-12-08", U(2026, 12, 19, 5)) == 1                # 切替: 火曜 12/8 の次は 12/16
    assert m("2026-12-30", U(2027, 1, 5)) == 0
    assert m("2026-12-16", U(2028, 2, 1)) is None and m("2026-12-16", U(2026, 12, 1)) is None   # 範囲外
    assert rs.schedule_problems() == [], rs.schedule_problems()

    # 表の延長・修正で週次更新が止まらないこと（想定外の型は例外にせず "other" にして警告だけ出す）
    saved = (rs.RELEASES, rs.FIRST_RELEASE, rs.LAST_RELEASE)
    try:
        ext = SCHEDULE_SNAPSHOT + "2028-01  03* 05 07 12 14 19 21 26 28\n"       # 2028年分を追記（1/3 は月曜の繰り下げ）
        rs.RELEASES = rs._parse_schedule(ext)
        rs.FIRST_RELEASE, rs.LAST_RELEASE = rs.RELEASES[0].date, rs.RELEASES[-1].date
        assert rs.LAST_RELEASE.isoformat() == "2028-01-28" and rs.schedule_problems() == []
        assert exp(U(2028, 1, 10)) == "2028-01-05"                   # 範囲内になり、新しい予定（1/7 公表・締め日 1/5）が引ける
        assert exp(U(2028, 1, 4, 21, 30)) == "2027-12-29"            # 1/3(月)* ＝ 繰り下がった金曜公表（締め日は直前の水曜）
        bad = SCHEDULE_SNAPSHOT + "2028-01  04* 05\n"                  # 火曜の繰り下げ → 月曜夜〜火曜朝の cron では拾えない
        rs.RELEASES = rs._parse_schedule(bad)
        rs.FIRST_RELEASE, rs.LAST_RELEASE = rs.RELEASES[0].date, rs.RELEASES[-1].date
        assert any("月曜以外へ繰り下がった" in x for x in rs.schedule_problems()), rs.schedule_problems()
        weird = SCHEDULE_SNAPSHOT + "2028-01  06 07\n"                 # 6日（木）は想定外の型 → 例外にせず "other"
        rs.RELEASES = rs._parse_schedule(weird)
        assert any(r.series == "other" for r in rs.RELEASES)
        assert any("想定した型" in x for x in rs.schedule_problems())
    finally:
        rs.RELEASES, rs.FIRST_RELEASE, rs.LAST_RELEASE = saved
    # --- 表の書き間違いで読み込みが落ちない（Web UI で表を直す運用。落ちると CI も週次更新も止まる）---
    typo = """
2028-01  03* 05 O7 12   # 末尾コメント
２０２８－０２  ０２ ０４＊ 30 31
2028-13  01
garbage line
2028-03  12 05 01 01 03*
"""
    rel, probs = rs._parse_schedule_ex(typo)
    assert [rs.fmt_release(r) for r in rel] == ["2028-01-03(月)*", "2028-01-05(水)", "2028-01-12(水)", "2028-02-02(水)",
                                                "2028-02-04(金)*", "2028-03-01(水)", "2028-03-03(金)*", "2028-03-05(日)",
                                                "2028-03-12(日)"], [rs.fmt_release(r) for r in rel]   # 日付順・重複は1本
    assert any("O7" in x for x in probs) and any("30" in x for x in probs) and any("2028-13" in x for x in probs)
    assert any("garbage line" in x for x in probs) and any("重複" in x for x in probs), probs
    assert rs._parse_schedule_ex("") == ([], []) and rs._parse_schedule_ex("\n  \n# だけ\n") == ([], [])
    # 区切りの空白が抜けて数がつながる等の大きすぎる数（ValueError ではなく OverflowError）でも落ちずに飛ばす
    huge, hp = rs._parse_schedule_ex("2028-01  2224272931 05\n99999999999999999999-01  07\n2028-99999999999999999999  07\n")
    assert [rs.fmt_release(r) for r in huge] == ["2028-01-05(水)"], huge
    assert len(hp) == 3 and "2224272931" in hp[0] and "99999999999999999999-01" in hp[1], hp
    assert rs._parse_schedule("2028-01  12 05 03*")[0].date.isoformat() == "2028-01-03"            # 並びが逆でも日付順
    assert rs._parse_schedule("2028-01  06*")[0].series == "mon"                                    # 木曜に繰り下がった水曜公表
    saved = (rs.RELEASES, rs.PARSE_PROBLEMS)
    try:
        rs.RELEASES, rs.PARSE_PROBLEMS = rel, probs
        assert any("想定した型" in x for x in rs.schedule_problems()) and any("O7" in x for x in rs.schedule_problems())
    finally:
        rs.RELEASES, rs.PARSE_PROBLEMS = saved
    # 表がまるごと読めない／空でも import でき、判定は「予定表の範囲外」に落ちる（例外にならない）
    import types
    src = open(rs.__file__, encoding="utf-8").read()
    a, b = src.index('_SCHEDULE_TEXT = """'), src.index('"""', src.index('_SCHEDULE_TEXT = """') + 20) + 3
    for garbage in ('_SCHEDULE_TEXT = """\nこの表は壊れている\n"""', '_SCHEDULE_TEXT = ""'):
        mod = types.ModuleType("release_schedule_broken")
        exec(compile(src[:a] + garbage + src[b:], "release_schedule_broken.py", "exec"), mod.__dict__)
        assert mod.RELEASES == [] and mod.FIRST_RELEASE is None and mod.LAST_RELEASE is None
        assert mod.expected_wed_asof(U(2027, 1, 5, 0, 30)) is None and not mod.schedule_covers(U(2027, 1, 5))
        assert mod.missed_wed_releases("2026-12-16", U(2027, 1, 5)) is None and mod.next_wed_release(U(2027, 1, 5)) is None
        assert "空です" in mod.schedule_notice(U(2027, 1, 5)) and mod.schedule_problems() == mod.PARSE_PROBLEMS
        assert mod.gap_explained_by_schedule("2026-12-16", "2026-12-30") is False

    print("RELEASE SCHEDULE TABLE TESTS PASSED (%d releases, %d delayed)" % (len(rs.RELEASES), len(delayed)))


@on_frozen_schedule
def test_wednesday_only_intake_rules():
    """取り込む締め日の判定（classify_asof / filter_intake）と、バックフィルでも同じ判定を通ること。

    オーナー決定（2026-12-19）: 週2回公表になった後は、金曜公表の「水曜時点」の分だけを使う。
      月曜時点の分は取り込まない／水曜でも月曜でもない曜日は断定できないので取り込まず警告。
      週1回の時代（締め日 2026-12-14 より前）は、祝日で月・水にずれた週を含めて従来どおり全部取り込む。
    """
    import glob
    import release_schedule as rs
    from release_schedule import classify_asof, filter_intake, USE, SKIP_MONDAY, SKIP_UNCERTAIN

    # --- 週1回の時代: 曜日に関係なく取り込む（実在の祝日ずれ）---
    for d in ("2026-12-08", "2026-12-01", "2025-11-10", "2020-12-21", "2009-11-09", "2007-01-03", "2006-07-03"):
        assert classify_asof(d)[0] == USE, d
    # --- 週2回の時代 ---
    assert classify_asof("2026-12-14")[0] == SKIP_MONDAY            # 初回の公表（12/16公表）の月曜時点の分
    assert classify_asof("2026-12-16")[0] == USE                    # 初回の水曜時点の分（12/18公表）
    assert classify_asof("2026-12-21")[0] == SKIP_MONDAY
    assert classify_asof("2026-12-23")[0] == USE
    assert classify_asof("2026-12-30")[0] == USE
    for d in ("2026-12-15", "2026-12-17", "2026-12-18", "2026-12-19", "2026-12-20", "2026-12-22", "2026-12-24"):
        v, why = classify_asof(d)
        assert v == SKIP_UNCERTAIN and "要確認" in why, (d, v)       # 火・木・金・土・日 → 取り込まず警告
    assert "月曜時点の分のため取り込まない（水曜時点の分だけを使う決まり）" in classify_asof("2026-12-21")[1]
    # 日付として解釈できない締め日で落ちない（取り込まず見送る）
    assert classify_asof("2026-02-30")[0] == SKIP_UNCERTAIN and classify_asof("garbage")[0] == SKIP_UNCERTAIN
    assert filter_intake([{"date": "2026-02-30"}])[0] == []

    recs = [{"code": "a", "date": "2026-12-21"}, {"code": "b", "date": "2026-12-21"},
            {"code": "c", "date": "2026-12-23"}, {"code": "d", "date": "2026-12-22"},
            {"code": "e", "date": "2026-12-08"}]
    kept, skipped = filter_intake(recs)
    assert [r["code"] for r in kept] == ["c", "e"]
    assert [(e["date"], e["verdict"], e["rows"]) for e in skipped] == [
        ("2026-12-21", SKIP_MONDAY, 2), ("2026-12-22", SKIP_UNCERTAIN, 1)], skipped

    # --- 既存のデータ（data/csv の全行）は1行も落ちない（落ちるなら過去データを消すことになる）---
    root = os.path.join(os.path.dirname(__file__), "..", "data", "csv")
    n = 0
    for path in glob.glob(os.path.join(root, "*.csv")):
        with open(path, encoding="utf-8") as f:
            for line in f.read().splitlines()[1:]:
                d = line.split(",")[0]
                assert classify_asof(d)[0] == USE, "%s の %s は取り込み対象外の締め日です" % (os.path.basename(path), d)
                n += 1
    assert n > 10000, n

    # --- バックフィルも同じ判定を通す（年次ZIPには月曜時点の分と水曜時点の分の両方が入っている）---
    import io
    import shutil
    import tempfile
    import zipfile
    import cot_common as cc
    import backfill as bf
    from symbols import SYMBOLS

    def legacy_line(s, asof, all_=1000, nl=100, ns=50):
        return '"%s - TEST",%s,%s,%s,CME ,00,000 ,%d,%d,%d' % (s["label"], asof[2:4] + asof[5:7] + asof[8:10],
                                                           asof, s["code"], all_, nl, ns)

    def tff_line(s, asof):
        return '"%s - TEST",%s,%s,%s,CME ,00,000 ,1000,0,0,0,10,20,0,30,40,0,0,0,0' % (
            s["label"], asof[2:4] + asof[5:7] + asof[8:10], asof, s["code"])

    days = ("2026-12-08", "2026-12-14", "2026-12-16")           # 火曜 / 月曜(週2回の初回) / 水曜
    legacy_txt = "\n".join(legacy_line(s, d) for d in days for s in SYMBOLS)
    tff_txt = "\n".join(tff_line(s, d) for d in days for s in SYMBOLS if s.get("tff"))

    def zip_bytes(name, text):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr(name, text)
        return buf.getvalue()

    tmp = tempfile.mkdtemp(prefix="cot-backfill-")
    saved = (cc.CSV_DIR, cc.DATA_DIR, cc.FEED_JSON, bf.http_get, sys.argv)
    cc.DATA_DIR, cc.CSV_DIR, cc.FEED_JSON = tmp, os.path.join(tmp, "csv"), os.path.join(tmp, "cot-feed.json")
    bf.http_get = lambda url, *a, **k: zip_bytes("x.txt", tff_txt if "fut_fin" in url else legacy_txt)
    sys.argv = ["backfill.py", "--start-year", "2026", "--end-year", "2026"]
    try:
        import contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = bf.main()
        log = buf.getvalue()
        assert rc == 0, log
        for s in SYMBOLS:
            ds = sorted(cc.read_symbol_csv(s["slug"]))
            assert ds == ["2026-12-08", "2026-12-16"], (s["slug"], ds)       # 月曜 12/14 は入らない
            if s.get("tff"):
                assert sorted(cc.read_tff_csv(s["slug"])) == ["2026-12-08", "2026-12-16"], s["slug"]
        assert "2026-12-14 の行" in log and "月曜時点の分のため取り込まない" in log, log
        assert "[legacy 2026] 2026-12-14" in log and "[tff fut_fin_txt_2026.zip] 2026-12-14" in log, log   # 系列ごとの記録

        # 月曜時点の分だけの年: マッチ0件の失敗扱いにしない。既存データは1行も変わらない
        mon_legacy = "\n".join(legacy_line(s, "2026-12-14") for s in SYMBOLS)
        mon_tff = "\n".join(tff_line(s, "2026-12-14") for s in SYMBOLS if s.get("tff"))
        before = {n: open(os.path.join(cc.CSV_DIR, n), "rb").read() for n in sorted(os.listdir(cc.CSV_DIR))}
        bf.http_get = lambda url, *a, **k: zip_bytes("x.txt", mon_tff if "fut_fin" in url else mon_legacy)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = bf.main()
        assert rc == 0 and "matched 0" not in buf.getvalue(), buf.getvalue()
        after = {n: open(os.path.join(cc.CSV_DIR, n), "rb").read() for n in sorted(os.listdir(cc.CSV_DIR))}
        assert before == after, "月曜だけの年でCSVが変わった"

        # 対象銘柄が1行も無いZIP（パーサ異常と同じ症状）は従来どおり失敗させる
        bf.http_get = lambda url, *a, **k: zip_bytes("x.txt", '"FOO - X",261216,2026-12-16,999999,X ,00,000 ,1,1,1')
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = bf.main()
        assert rc == 1 and "FAIL legacy" in buf.getvalue() and "FAIL tff" in buf.getvalue(), buf.getvalue()
        assert "fetched OK but matched 0 rows" in buf.getvalue()
    finally:
        cc.CSV_DIR, cc.DATA_DIR, cc.FEED_JSON, bf.http_get, sys.argv = saved
        shutil.rmtree(tmp, ignore_errors=True)

    # --- CSV に月曜の行が紛れても、フィードの latest / prev / weekly_move / coverage には使わない（CSVは書き換えない）---
    tmp = tempfile.mkdtemp(prefix="cot-usable-")
    saved = (cc.CSV_DIR, cc.DATA_DIR, cc.FEED_JSON)
    cc.DATA_DIR, cc.CSV_DIR, cc.FEED_JSON = tmp, os.path.join(tmp, "csv"), os.path.join(tmp, "cot-feed.json")
    try:
        row = lambda d, n: {"date": d, "all": 1000, "long": 500 + n, "short": -500, "net": n}
        cc.write_symbol_csv("eurusd", {d: row(d, i) for i, d in enumerate(
            ["2026-12-01", "2026-12-08", "2026-12-14", "2026-12-16"])})          # 12/14 は月曜（紛れ込み）
        cc.build_feed_json([s for s in SYMBOLS if s["slug"] == "eurusd"])
        feed = json.load(open(cc.FEED_JSON, encoding="utf-8"))["symbols"]["eurusd"]
        assert feed["latest"]["date"] == "2026-12-16" and feed["prev"]["date"] == "2026-12-08", feed["prev"]
        assert feed["weekly_move"]["prev_date"] == "2026-12-08" and feed["coverage"]["weeks"] == 3
        assert "2026-12-14" in open(cc.csv_path("eurusd"), encoding="utf-8").read(), "CSVの行は消さない決まり"
    finally:
        cc.CSV_DIR, cc.DATA_DIR, cc.FEED_JSON = saved
        shutil.rmtree(tmp, ignore_errors=True)
    print("WEDNESDAY-ONLY INTAKE TESTS PASSED (%d existing rows all accepted)" % n)


@on_frozen_schedule
def test_coverage_contiguous_uses_release_schedule():
    """coverage.contiguous: 公表予定が無かった週による14日の穴は「欠測」と数えない（max_gap_days は事実のまま）。

    数えないと、12/16 の次が 12/30 になった瞬間に全銘柄が「欠測多」になる（ダッシュボードの印）。
    予定表にある週の抜けや、週1回の時代の抜けは従来どおり欠測として数える。
    """
    from cot_common import coverage_block
    base = ["2026-11-24", "2026-12-01", "2026-12-08", "2026-12-16"]
    c = coverage_block(base + ["2026-12-30"])
    assert c["max_gap_days"] == 14 and c["contiguous"] is True, c      # 12/23 は予定表に無い
    c = coverage_block(base + ["2026-12-30", "2027-01-13"])
    assert c["max_gap_days"] == 14 and c["contiguous"] is False, c     # 1/6 は予定表にあるのに無い
    c = coverage_block(["2026-11-24", "2026-12-08", "2026-12-16"])
    assert c["max_gap_days"] == 14 and c["contiguous"] is False, c     # 12/1 が抜けた（週1回の時代）
    c = coverage_block(base)
    assert c["max_gap_days"] == 8 and c["contiguous"] is True, c       # 切替の 8日差は従来どおり正常
    c = coverage_block(["2026-12-08", "2026-12-16", "2027-01-06"])
    assert c["max_gap_days"] == 21 and c["contiguous"] is False, c     # 12/30（1/4* 公表）が予定表にあるのに無い
    c = coverage_block(["2027-12-15", "2027-12-22", "2028-01-12"])
    assert c["max_gap_days"] == 21 and c["contiguous"] is False, c     # 予定表の末尾（12/29）を過ぎた穴は説明できない
    c = coverage_block(["2026-12-16", "2026-12-30", "2027-01-06"])
    assert c["max_gap_days"] == 14 and c["contiguous"] is True, c      # 説明できる穴の後ろに普通の週が続く
    print("COVERAGE CONTIGUOUS (SCHEDULE-AWARE) TESTS PASSED")


@on_frozen_schedule
def test_missed_week_check():
    """火曜系の回の「公表済みのはずの水曜時点の分を取れているか」判定（公表予定表が基準）。

    依頼の肝: 金曜公表が無い週に誤って赤くしない／金曜公表（や月曜に繰り下がった公表）を
    取りこぼした週はちゃんと赤くする。日付は実在の予定表の週を使う。
    """
    from datetime import datetime, timezone
    from weekly_update import missed_week_check, classify_run

    U = lambda y, m, d, hh, mm: datetime(y, m, d, hh, mm, tzinfo=timezone.utc)

    def chk(schedule, now, latest):
        return missed_week_check(classify_run(schedule), now, latest)[0]

    EARLY1, EARLY2, FINAL, SAT = "37 21 * * 1", "7 23 * * 1", "30 0 * * 2", "30 0 * * 6"
    # --- 通常の週（金曜 12/18 に公表 → 締め日 12/16）---
    assert chk(EARLY1, U(2026, 12, 21, 21, 37), "2026-12-16") == "ok"
    assert chk(FINAL, U(2026, 12, 22, 0, 30), "2026-12-16") == "ok"
    assert chk(FINAL, U(2026, 12, 22, 0, 30), "2026-12-08") == "degraded"    # 金曜公表を取りこぼした
    assert chk(EARLY1, U(2026, 12, 21, 21, 37), "2026-12-08") == "warning"   # 途中の回は注釈だけ
    assert chk(EARLY2, U(2026, 12, 21, 23, 7), "2026-12-08") == "warning"
    # --- 金曜公表が無い週（12/25 は金曜の祝日）: 12/16 のままで正しい。赤くしない ---
    assert chk(EARLY1, U(2026, 12, 28, 21, 37), "2026-12-16") == "ok"
    assert chk(FINAL, U(2026, 12, 29, 0, 30), "2026-12-16") == "ok"
    # --- 金曜公表が月曜に繰り下がった週（2027-01-04 公表・締め日 12/30）---
    assert chk(EARLY1, U(2027, 1, 4, 20, 45), "2026-12-16") == "ok"           # 公表前
    assert chk(EARLY1, U(2027, 1, 4, 21, 37), "2026-12-16") == "warning"      # 公表後・まだ取れていない（途中の回）
    assert chk(FINAL, U(2027, 1, 5, 0, 30), "2026-12-16") == "degraded"       # 最後の回でも取れていない → 赤
    assert chk(FINAL, U(2027, 1, 5, 0, 30), "2026-12-30") == "ok"
    assert chk(EARLY1, U(2027, 1, 4, 21, 37), "2026-12-30") == "ok"
    # --- 翌週: 1/8 公表（締め日 1/6）の週 ---
    assert chk(FINAL, U(2027, 1, 12, 0, 30), "2027-01-06") == "ok"
    assert chk(FINAL, U(2027, 1, 12, 0, 30), "2026-12-30") == "degraded"
    # --- 別の繰り下がり（ジューンティーンス 2027-06-21 公表・締め日 6/16）---
    assert chk(FINAL, U(2027, 6, 22, 0, 30), "2027-06-09") == "degraded"
    assert chk(FINAL, U(2027, 6, 22, 0, 30), "2027-06-16") == "ok"
    # --- 予約実行が大きく遅れて水曜以降に動いても、同じ基準で判定する（曜日の決め打ちをしない）---
    assert chk(FINAL, U(2026, 12, 23, 9, 0), "2026-12-16") == "ok"
    assert chk(FINAL, U(2026, 12, 23, 9, 0), "2026-12-08") == "degraded"
    # --- 土曜・手動・未登録cronは対象外（共通の14日基準だけ）---
    assert chk(SAT, U(2026, 12, 19, 0, 30), "2026-12-08") == "n/a"
    assert chk("", U(2026, 12, 22, 0, 30), "2026-12-08") == "n/a"
    assert chk("1 2 3 4 5", U(2026, 12, 22, 0, 30), "2026-12-08") == "n/a"
    assert classify_run("") == "manual" and classify_run("1 2 3 4 5") == "unknown"
    # --- データが無いとき ---
    assert chk(FINAL, U(2026, 12, 22, 0, 30), None) == "degraded"
    assert chk(EARLY1, U(2026, 12, 21, 21, 37), None) == "warning"
    # --- 予定表の範囲外は判定しない（14日基準に戻す）---
    assert chk(FINAL, U(2028, 1, 11, 0, 30), "2027-06-09") == "n/a"
    # --- 系列名がメッセージに入る（TFF の取りこぼしを見分けられる）---
    assert "（TFF）" in missed_week_check(classify_run(FINAL), U(2027, 1, 5, 0, 30), "2026-12-16", "TFF")[1]
    print("MISSED-WEEK CHECK (SCHEDULE-BASED) TESTS PASSED")


@on_frozen_schedule
def test_weekly_update_freshness_end_to_end():
    """main() を通した確認（時刻・cron・公式ファイル・保存済みデータを差し替える）。

    確かめること（依頼の受け入れ条件に対応）:
      (a) 保存済みと同じ週のファイルなら cot-feed.json も CSV も1バイトも変わらない
      (b) 月曜時点のファイルは取り込まない。run は成功・赤くしない・理由がログと注釈に残る
      (c) 水曜時点のファイルは取り込まれ、前の週の水曜と比べた weekly_move が出る
      (d) 金曜公表が無い週（12/25・1/1 の週）は、保存済みが 17日前でも赤くしない
      (e) 金曜公表（月曜に繰り下がった 1/4）を取りこぼした週は、最後の回で赤くする
      (f) 水曜でも月曜でもない曜日は取り込まず警告（赤くしない）
    """
    import io
    import shutil
    import tempfile
    from contextlib import redirect_stdout
    from datetime import datetime, timedelta, timezone
    import cot_common as cc
    import weekly_update as wu
    from symbols import SYMBOLS

    def weekly_text(asof, mixed=None, absent=()):
        """mixed: {slug: 締め日}。指定した銘柄だけ別の締め日にする（1つのファイルに日付が混ざる異常用）。
        absent: 公式ファイルに載っていない銘柄（薄い銘柄の欠席など）。"""
        def one(s):
            d = (mixed or {}).get(s["slug"], asof)
            return '"%s - TEST",%s,%s,%s,CME ,00,000 ,1000,100,50' % (s["label"], d[2:4] + d[5:7] + d[8:10], d, s["code"])
        return "\n".join(one(s) for s in SYMBOLS if s["slug"] not in absent)

    def tff_text(asof, absent=()):
        yymmdd = asof[2:4] + asof[5:7] + asof[8:10]
        return "\n".join('"%s - TEST",%s,%s,%s,CME ,00,000 ,1000,0,0,0,10,20,0,30,40,0,0,0,0' % (s["label"], yymmdd, asof, s["code"])
                         for s in SYMBOLS if s.get("tff") and s["slug"] not in absent)

    def run(schedule, now_utc, file_asof, stored_last, include_file_row=False, tff_asof=None, mixed=None,
            last_by_slug=None, tff_last=None, strays=(), absent=(), no_tff=False):
        """stored_last: 保存済みの最新の締め日（そこから7日ずつ30週さかのぼった行を用意する）。
        include_file_row: True なら公式ファイルと同じ内容の行も保存済みに入れる（変更なしの確認用）。
        last_by_slug: {slug: 保存済みの最新}（その銘柄だけ遅れている状態）／tff_last: TFF 側の保存済みの最新。
        strays: [(slug, 締め日, "legacy"|"tff")] 保存済みCSVに紛れ込んだ行（手編集・古い処理の想定）。
        absent: 公式ファイルに載っていない銘柄／no_tff: TFF の CSV を1本も作らない。"""
        tmp = tempfile.mkdtemp(prefix="cot-fresh-")
        saved = (cc.CSV_DIR, cc.DATA_DIR, cc.FEED_JSON, wu.http_get)
        cc.DATA_DIR = tmp
        cc.CSV_DIR = os.path.join(tmp, "csv")
        cc.FEED_JSON = os.path.join(tmp, "cot-feed.json")
        try:
            def history(last_iso):
                last = datetime.strptime(last_iso, "%Y-%m-%d")
                return [(last - timedelta(weeks=i)).strftime("%Y-%m-%d") for i in range(0, 30)]
            for s in SYMBOLS:
                lbs = last_by_slug or {}
                rows = {d: {"date": d, "all": 1000, "long": 100, "short": -50, "net": 50}
                        for d in history(lbs.get(s["slug"], stored_last))}
                if include_file_row and s["slug"] not in absent:
                    rec = cc.parse_legacy_lines(weekly_text(file_asof), {s["code"]})[0]
                    rows[file_asof] = cc.to_feed_row(rec, s["sign_invert"])
                for slug, d, fam in strays:
                    if slug == s["slug"] and fam == "legacy":
                        rows[d] = {"date": d, "all": 1000, "long": 100, "short": -50, "net": 50}
                cc.write_symbol_csv(s["slug"], rows)
                if s.get("tff") and not no_tff:
                    trows = {d: {"date": d, "all": 1000, "am_long": 10, "am_short": -20, "am_net": -10,
                                 "lev_long": 30, "lev_short": -40, "lev_net": -10}
                             for d in history(lbs.get(s["slug"], tff_last or stored_last))}
                    if include_file_row and s["slug"] not in absent:
                        rec = cc.parse_tff_lines(tff_text(tff_asof or file_asof), {s["code"]})[0]
                        trows[tff_asof or file_asof] = cc.to_tff_row(rec, s["sign_invert"])
                    for slug, d, fam in strays:
                        if slug == s["slug"] and fam == "tff":
                            trows[d] = {"date": d, "all": 1000, "am_long": 10, "am_short": -20, "am_net": -10,
                                        "lev_long": 30, "lev_short": -40, "lev_net": -10}
                    cc.write_tff_csv(s["slug"], trows)
            cc.build_feed_json(SYMBOLS, generated_note="test setup")
            before = {n: open(os.path.join(cc.CSV_DIR, n), "rb").read() for n in sorted(os.listdir(cc.CSV_DIR))}
            before["cot-feed.json"] = open(cc.FEED_JSON, "rb").read()
            wu.http_get = lambda url, *a, **k: (
                (tff_text(tff_asof or file_asof, absent) if "FinFut" in url
                 else weekly_text(file_asof, mixed, absent)).encode("utf-8"))
            out_path = os.path.join(tmp, "github_output.txt")
            env = {"COT_SCHEDULE": schedule, "GITHUB_OUTPUT": out_path}
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = wu.main(now_utc=now_utc, env=env)
            out = open(out_path, encoding="utf-8").read()
            after = {n: open(os.path.join(cc.CSV_DIR, n), "rb").read() for n in sorted(os.listdir(cc.CSV_DIR))}
            after["cot-feed.json"] = open(cc.FEED_JSON, "rb").read()
            feed = json.loads(after["cot-feed.json"].decode("utf-8"))
            return {"rc": rc, "out": out, "log": buf.getvalue(), "unchanged": before == after, "feed": feed,
                    "degraded": int(out.split("degraded=")[1].split()[0])}
        finally:
            cc.CSV_DIR, cc.DATA_DIR, cc.FEED_JSON, wu.http_get = saved
            shutil.rmtree(tmp, ignore_errors=True)

    U = lambda y, m, d, hh, mm: datetime(y, m, d, hh, mm, tzinfo=timezone.utc)
    EARLY1, FINAL, SAT = "37 21 * * 1", "30 0 * * 2", "30 0 * * 6"
    MON_MSG = "月曜時点の分のため取り込まない（水曜時点の分だけを使う決まり）"

    # (a) 今のデータそのまま（保存済み 12/16 ＝ 公式ファイル 12/16）→ 何も変わらない
    r = run(SAT, U(2026, 12, 19, 0, 30), "2026-12-16", "2026-12-16", include_file_row=True)
    assert r["rc"] == 0 and r["degraded"] == 0 and r["unchanged"], r["log"]
    assert "no changes; feed json untouched" in r["log"]

    # (b) 月曜時点のファイル（12/21）→ 取り込まない・成功・理由がログと注釈に残る・保存データは1バイトも変わらない
    for name, cron, now in [("土曜の回 12/26 00:30", SAT, U(2026, 12, 26, 0, 30)),
                            ("手動 12/23 21:30（水曜公表の直後）", "", U(2026, 12, 23, 21, 30))]:
        r = run(cron, now, "2026-12-21", "2026-12-16")
        assert r["rc"] == 0 and r["degraded"] == 0 and r["unchanged"], (name, r["log"])
        assert MON_MSG in r["log"] and "::notice title=COT intake note" in r["log"], (name, r["log"])
        assert "carried over" in r["log"] and "締め日 2026-12-16）のまま据え置き" in r["log"], r["log"]
        assert any(l.startswith("::notice") and "据え置き" in l and "2027-01-04(月)*" in l
                   for l in r["log"].splitlines()), "据え置きの記録が ::notice に出ていない"
        assert "2027-01-04(月)*" in r["log"], "次の公表予定がログに出ていない"
        assert "::warning" not in r["log"], (name, r["log"])
        assert r["feed"]["meta"]["report_date_latest"] == "2026-12-16"
        assert r["feed"]["symbols"]["usdjpy"]["latest"]["date"] == "2026-12-16"
    # 12/14（週2回の初回の月曜時点の分）も同じ
    r = run("", U(2026, 12, 17, 3, 0), "2026-12-14", "2026-12-08")
    assert r["rc"] == 0 and r["degraded"] == 0 and r["unchanged"] and MON_MSG in r["log"], r["log"]

    # (c) 水曜時点のファイル（1/6・金曜 1/8 公表）→ 取り込まれる。前の週の水曜（12/30）との weekly_move が出る
    r = run("", U(2027, 1, 8, 21, 7), "2027-01-06", "2026-12-30")
    assert r["rc"] == 0 and r["degraded"] == 0 and not r["unchanged"], r["log"]
    u = r["feed"]["symbols"]["usdjpy"]
    assert u["latest"]["date"] == "2027-01-06" and u["prev"]["date"] == "2026-12-30", u["latest"]
    assert u["weekly_move"]["date"] == "2027-01-06" and u["weekly_move"]["prev_date"] == "2026-12-30"
    assert u["weekly_move"]["net_change"] is not None, u["weekly_move"]
    assert "取り込まない" not in r["log"]
    # 切替の1回目（12/16 vs 週1回の時代の最後の 12/8）は従来どおり比べられる
    r = run("", U(2026, 12, 18, 21, 7), "2026-12-16", "2026-12-08")
    u = r["feed"]["symbols"]["usdjpy"]
    assert u["weekly_move"]["prev_date"] == "2026-12-08" and u["weekly_move"]["net_change"] is not None, u["weekly_move"]
    assert u["coverage"]["contiguous"] is True

    # (d) 金曜公表が無い週: 保存済みが 12/16 のままでも赤くしない（従来の14日基準なら 1/2 は17日前で赤）
    for name, cron, now, asof in [
            ("火曜の最後の回 12/29 00:30", FINAL, U(2026, 12, 29, 0, 30), "2026-12-21"),
            ("月曜の1回目 12/28 21:37", EARLY1, U(2026, 12, 28, 21, 37), "2026-12-21"),
            ("土曜の回 1/2 05:00", SAT, U(2027, 1, 2, 5, 0), "2026-12-28"),
            ("手動 1/3 12:00", "", U(2027, 1, 3, 12, 0), "2026-12-28")]:
        r = run(cron, now, asof, "2026-12-16")
        assert r["rc"] == 0 and r["degraded"] == 0 and r["unchanged"], (name, r["log"])
        assert "::warning" not in r["log"], (name, r["log"])
        want_tag = "[ok]" if cron in (EARLY1, FINAL) else "[n/a]"
        assert want_tag in r["log"], (name, r["log"])
    # 水曜時点の分が予定どおり来た週（1/4 公表・締め日 12/30）は、17日ぶりでも取り込んで赤にしない
    r = run(FINAL, U(2027, 1, 5, 0, 30), "2026-12-30", "2026-12-16")
    assert r["rc"] == 0 and r["degraded"] == 0 and not r["unchanged"], r["log"]
    u = r["feed"]["symbols"]["usdjpy"]
    assert u["latest"]["date"] == "2026-12-30" and u["prev"]["date"] == "2026-12-16"
    assert u["weekly_move"]["judgment"] == "判定できません" and u["weekly_move"]["net_change"] is None, u["weekly_move"]
    assert u["change_1w"] is None                                         # 前の週（12/23）は無いので前週比は出さない
    assert u["coverage"]["max_gap_days"] == 14 and u["coverage"]["contiguous"] is True

    # (e) 繰り下がった金曜公表（1/4）を取りこぼした週（ファイルがまだ月曜時点の 12/28 のまま）
    r = run(FINAL, U(2027, 1, 5, 0, 30), "2026-12-28", "2026-12-16")
    assert r["rc"] == 0 and r["degraded"] == 1 and r["unchanged"], r["log"]
    assert "水曜時点の分の取りこぼしの疑い" in r["out"] and "2026-12-30" in r["out"], r["out"]
    r = run(EARLY1, U(2027, 1, 4, 21, 37), "2026-12-28", "2026-12-16")           # 途中の回は注釈だけ
    assert r["rc"] == 0 and r["degraded"] == 0 and "::warning title=COT feed notice" in r["log"], r["log"]
    # 火曜系でない回（手動）でも、公表予定表の上で14日を超えて遅れていれば赤（共通の鮮度基準）。
    # 1/15（金）21:07 UTC の手動実行・公式ファイルが月曜時点の 1/11 のまま・保存済みは 12/16
    # → 公表済みのはずの締め日は 1/13 なので 28日の遅れ
    r = run("", U(2027, 1, 15, 21, 7), "2027-01-11", "2026-12-16")
    assert r["degraded"] == 1 and "許容日数を超えて更新されていない系列" in r["out"] and "未取得の公表3回" in r["out"], r["out"]
    # 14日基準は「未取得の公表が2回分以上」: 1回分（7日）は赤くしない、2回分で赤（旧基準と同じ感度）
    r = run("", U(2027, 1, 8, 21, 7), "2027-01-04", "2026-12-30")           # 1/6 分が未取得（1回）
    assert r["degraded"] == 0 and r["unchanged"], r["log"]
    r = run("", U(2027, 1, 15, 21, 7), "2027-01-11", "2026-12-30")          # 1/6・1/13 が未取得（2回）
    assert r["degraded"] == 1 and "未取得の公表2回" in r["out"], r["out"]
    # 公式ファイルそのものが14日を超えて古い（CDN が古いファイルを返し続けている）→ 赤
    r = run("", U(2026, 12, 31, 12, 0), "2026-12-16", "2026-12-16", include_file_row=True)
    assert r["degraded"] == 1 and "Legacyの最新データが15日前" in r["out"], r["out"]
    # TFF だけ取りこぼし: Legacy は 12/30（水曜）を取り込めたが TFF のファイルが月曜時点の 12/28 のまま → 火曜の最後の回で赤
    r = run(FINAL, U(2027, 1, 5, 0, 30), "2026-12-30", "2026-12-16", tff_asof="2026-12-28")
    assert r["rc"] == 0 and r["degraded"] == 1 and "取りこぼしの疑い（TFF）" in r["out"], r["out"]
    assert "取りこぼしの疑い（Legacy）" not in r["out"]
    # 通常週の取りこぼし（12/18 公表分が取れていない）→ 火曜の最後の回で赤
    r = run(FINAL, U(2026, 12, 22, 0, 30), "2026-12-16", "2026-12-08", include_file_row=False)
    assert r["degraded"] == 0, "ファイルに 12/16 があれば取り込まれて ok のはず"   # 取り込み後の保存が最新になる
    r = run(FINAL, U(2026, 12, 22, 0, 30), "2026-12-14", "2026-12-08")             # ファイルが古い月曜分のまま
    assert r["degraded"] == 1 and "水曜時点の分の取りこぼしの疑い" in r["out"], r["out"]

    # (f) 水曜でも月曜でもない曜日（木曜 12/24）→ 取り込まず警告。赤くはしない（鮮度は別に見る）
    r = run(SAT, U(2026, 12, 26, 0, 30), "2026-12-24", "2026-12-16")
    assert r["rc"] == 0 and r["degraded"] == 0 and r["unchanged"], r["log"]
    assert "::warning title=COT feed notice" in r["log"] and "要確認" in r["log"], r["log"]
    assert "公表予定表の直近の公表は 2026-12-23(水)" in r["log"], r["log"]

    # 週1回の時代のファイル（火曜 12/8）は従来どおり取り込む
    r = run("", U(2026, 12, 12, 0, 30), "2026-12-08", "2026-12-01")
    assert r["rc"] == 0 and not r["unchanged"] and r["feed"]["symbols"]["usdjpy"]["latest"]["date"] == "2026-12-08"

    # TFF だけ月曜時点（Legacy は水曜時点で取り込まれる）→ TFF は取り込まず、Legacy は進む
    r = run(SAT, U(2026, 12, 19, 0, 30), "2026-12-16", "2026-12-08", tff_asof="2026-12-14")
    assert r["rc"] == 0 and r["feed"]["symbols"]["usdjpy"]["latest"]["date"] == "2026-12-16"
    assert r["feed"]["symbols"]["usdjpy"]["tff"]["latest"]["date"] == "2026-12-08", "TFFの月曜時点の分が入った"

    # 1つのファイルに日付が混ざる異常（8銘柄が水曜 12/30・4銘柄が月曜 12/28）→ 水曜の分だけ取り込み、「据え置き」とは書かない
    r = run(SAT, U(2027, 1, 5, 5, 0), "2026-12-30", "2026-12-16",
            mixed={s["slug"]: "2026-12-28" for s in SYMBOLS[:4]})
    assert r["rc"] == 0 and r["feed"]["symbols"]["audusd"]["latest"]["date"] == "2026-12-30", r["log"]
    assert r["feed"]["symbols"]["usdjpy"]["latest"]["date"] == "2026-12-16", "月曜の行を取り込んだ"
    assert "のまま据え置き" not in r["log"] and "一部の行" in r["log"], r["log"]

    # Legacy は月曜時点（取り込まない）・TFF は水曜時点（取り込む）→ TFF だけの変更でもフィードが再生成される
    r = run("", U(2026, 12, 24, 3, 0), "2026-12-21", "2026-12-16", tff_asof="2026-12-23")
    assert r["rc"] == 0 and not r["unchanged"], "TFFだけ書いたのにフィードが再生成されていない"
    u = r["feed"]["symbols"]["usdjpy"]
    assert u["latest"]["date"] == "2026-12-16" and u["tff"]["latest"]["date"] == "2026-12-23", u["tff"]["latest"]

    # ===== マージ後の多観点レビューで見つかった穴を塞ぐケース =====
    # --- 薄い銘柄（eurjpy）だけが遅れている実データの形。他の銘柄は 12/16、eurjpy は 12/8 のまま・公式ファイルにも居ない ---
    for name, now, asof in [("12/22 火曜の最後の回", U(2026, 12, 22, 0, 30), "2026-12-16"),
                            ("1/5 火曜の最後の回（繰り下がった公表の後）", U(2027, 1, 5, 0, 30), "2026-12-30")]:
        r = run(FINAL, now, asof, "2026-12-09" if asof == "2026-12-16" else "2026-12-23",
                last_by_slug={"eurjpy": "2026-12-08"}, absent=("eurjpy",), tff_last=None)
        assert r["rc"] == 0 and r["degraded"] == 0, (name, r["log"])
        assert r["feed"]["meta"]["report_date_latest"] == asof, "遅れている銘柄に引きずられた（max のはずが min）"
        assert r["feed"]["symbols"]["eurjpy"]["latest"]["date"] == "2026-12-08"
    # eurjpy の許容は550日（日数基準を併用）: 12/22 で 550日前は OK、551日前は赤
    r = run(FINAL, U(2026, 12, 22, 0, 30), "2026-12-16", "2026-12-09", last_by_slug={"eurjpy": "2025-06-20"}, absent=("eurjpy",))
    assert r["degraded"] == 0, r["log"]                                       # 2025-06-20 は 550日前
    r = run(FINAL, U(2026, 12, 22, 0, 30), "2026-12-16", "2026-12-09", last_by_slug={"eurjpy": "2025-06-19"}, absent=("eurjpy",))
    assert r["degraded"] == 1 and "eurjpy(legacy:" in r["out"] and "許容550日" in r["out"], r["out"]

    # --- TFF だけが遅れている（Legacy は最新）→ 共通基準（2回分以上）で TFF だけ赤。理由に tff だけが出る ---
    r = run("", U(2027, 1, 8, 21, 7), "2027-01-06", "2026-12-30", tff_last="2026-12-16", tff_asof="2027-01-04")
    assert r["degraded"] == 1 and "(tff:" in r["out"] and "(legacy:" not in r["out"], r["out"]
    # TFF の保存済みCSVに紛れた月曜の行（締め日 1/4・予定表の基準 12/30 より新しい）が取りこぼしを隠さない
    r = run(FINAL, U(2027, 1, 5, 0, 30), "2026-12-30", "2026-12-16", tff_asof="2026-12-28",
            strays=[("usdjpy", "2027-01-04", "tff")])
    assert r["degraded"] == 1 and "取りこぼしの疑い（TFF）" in r["out"], r["out"]
    # Legacy の保存済みCSVに紛れた月曜・木曜の行も同じ（健康チェックは取り込み対象外の行を数えない）
    for stray in ("2027-01-04", "2026-12-31"):
        r = run(FINAL, U(2027, 1, 5, 0, 30), "2026-12-28", "2026-12-16", strays=[(s["slug"], stray, "legacy") for s in SYMBOLS])
        assert r["degraded"] == 1 and "取りこぼしの疑い（Legacy）" in r["out"], (stray, r["out"])
    # フィード: 紛れ込んだ月曜・火曜・木曜の行は latest / prev / coverage / TFF に使われない
    r = run(SAT, U(2026, 12, 19, 0, 30), "2026-12-16", "2026-12-16", include_file_row=True,
            strays=[("usdjpy", d, fam) for d in ("2026-12-14", "2026-12-17", "2026-12-22") for fam in ("legacy", "tff")])
    u = r["feed"]["symbols"]["usdjpy"]
    assert r["unchanged"] and u["latest"]["date"] == "2026-12-16" and u["prev"]["date"] == "2026-12-09", (u["latest"], u["prev"])
    assert u["tff"]["latest"]["date"] == "2026-12-16" and u["tff"]["prev"]["date"] == "2026-12-09", u["tff"]["prev"]
    assert u["tff"]["change_1w"] is not None and u["change_1w"] is not None and u["coverage"]["last_date"] == "2026-12-16"

    # --- 14日基準の境界（UTC の日付で数える）。予定表の範囲外（固定版の末尾 2027-12-29 より後）で、公式ファイルは新しい月曜時点
    #     （取り込まない）にして、系列ごとの判定だけが効くようにする ---
    r = run("", U(2028, 3, 1, 16, 0), "2028-02-28", "2028-02-16")             # 14日前（JSTでは 3/2 でも UTC では 3/1）→ 赤くしない
    assert r["degraded"] == 0 and r["unchanged"], r["log"]
    r = run("", U(2028, 3, 2, 0, 30), "2028-02-28", "2028-02-16")             # 15日前 → 赤
    assert r["degraded"] == 1 and "15日前" in r["out"], r["out"]
    # 公式ファイル自体の古さ: 14日前は OK・15日前は赤（予定表の範囲内。UTC 16:00 は JST では翌日）
    r = run("", U(2027, 1, 20, 16, 0), "2027-01-06", "2027-01-06", include_file_row=True)
    assert r["degraded"] == 0, r["log"]
    r = run("", U(2027, 1, 21, 16, 0), "2027-01-06", "2027-01-06", include_file_row=True)
    assert r["degraded"] == 1 and "Legacyの最新データが15日前" in r["out"], r["out"]

    # --- 予定表そのものの注意が main() を通って出る（赤くしない）---
    r = run(SAT, U(2027, 12, 4, 5, 0), "2027-12-01", "2027-11-24")           # 末尾（12/29）まで残り60日未満
    assert r["degraded"] == 0 and "残り60日未満" in r["log"] and "::warning" in r["log"], r["log"]
    r = run(SAT, U(2027, 10, 30, 5, 0), "2027-10-27", "2027-10-20")          # 残り60日以上 → 注意なし
    assert r["degraded"] == 0 and "残り60日" not in r["log"] and "::warning" not in r["log"], r["log"]
    import release_schedule as rs
    saved_tbl = (rs.RELEASES, rs.PARSE_PROBLEMS)
    try:
        rs.RELEASES, rs.PARSE_PROBLEMS = rs._parse_schedule_ex(SCHEDULE_SNAPSHOT + "2028-01  06 07x 7\n")
        r = run(SAT, U(2026, 12, 19, 0, 30), "2026-12-16", "2026-12-16", include_file_row=True)
        assert r["rc"] == 0 and r["degraded"] == 0, r["log"]                  # 表の書き間違いで run は赤くならない
        assert "想定した型" in r["log"] and "読めないため飛ばしました" in r["log"] and "::warning" in r["log"], r["log"]
    finally:
        rs.RELEASES, rs.PARSE_PROBLEMS = saved_tbl

    # --- 日付として読めない締め日（2026-12-32）でも落ちない。取り込まず警告（run は成功）---
    r = run("", U(2027, 1, 4, 23, 7), "2026-12-30", "2026-12-16", tff_asof="2026-12-32")   # TFF だけ壊れている
    assert r["rc"] == 0 and r["degraded"] == 0, r["log"]
    assert r["feed"]["symbols"]["usdjpy"]["latest"]["date"] == "2026-12-30", "壊れたTFFのせいでLegacyが取り込まれなかった"
    assert "（?曜）" in r["log"] and "日付として解釈できない" in r["log"] and "::warning" in r["log"], r["log"]
    r = run("", U(2027, 1, 4, 23, 7), "2027-02-30", "2026-12-16")                       # Legacy 全行が壊れている
    assert r["rc"] == 0 and r["unchanged"] and "読める締め日がありません" in r["log"], r["log"]
    r = run("", U(2027, 1, 4, 23, 7), "2026-12-30", "2026-12-16", mixed={"eurusd": "2026-13-01"})   # 1行だけ壊れている
    assert r["rc"] == 0 and r["feed"]["symbols"]["audusd"]["latest"]["date"] == "2026-12-30", r["log"]

    # --- 取り込まなかった理由の記録（ログ・注釈）: TFF だけ月曜／両方月曜／ファイル全体を見送ったときの文言 ---
    r = run(SAT, U(2026, 12, 26, 0, 30), "2026-12-16", "2026-12-09", tff_asof="2026-12-21")
    assert "[intake/tff] 2026-12-21" in r["log"] and "[intake/legacy]" not in r["log"], r["log"]
    r = run(SAT, U(2026, 12, 26, 0, 30), "2026-12-21", "2026-12-16")
    assert "[intake/tff] 2026-12-21" in r["log"] and "[intake/legacy] 2026-12-21" in r["log"], r["log"]
    assert "not present" not in r["log"], "ファイル全体を見送ったのに「今週のファイルに無い」と出ている"
    assert any(l.startswith("::notice") and "legacy・tff" in l for l in r["log"].splitlines()), r["log"]
    # 保存済みのCSVに紛れた月曜の行は「取り込み前の最新」にも数えない（数えると「一部の行は取り込んだ」と誤記する）
    r = run(SAT, U(2026, 12, 26, 0, 30), "2026-12-21", "2026-12-16", strays=[(s["slug"], "2026-12-21", "legacy") for s in SYMBOLS])
    assert "のまま据え置き" in r["log"] and "一部の行" not in r["log"], r["log"]
    # 公表済みなのに未取得のとき、「次の公表予定」ではなく未取得を書く（1/4* の公表後・ファイルが月曜時点のまま）
    r = run("", U(2027, 1, 4, 21, 7), "2026-12-28", "2026-12-16")
    assert "公表済みのはずの水曜時点の分（締め日 2026-12-30）が未取得" in r["log"], r["log"]
    assert "次の水曜時点の分の公表予定" not in r["log"], r["log"]

    # --- TFF の CSV が1本も無い（バックフィル前）でも落ちない。取りこぼしの判定行の出方 ---
    r = run(FINAL, U(2026, 12, 22, 0, 30), "2026-12-16", "2026-12-09", no_tff=True, tff_asof="2026-12-14")
    assert r["rc"] == 0 and r["degraded"] == 1 and "CSVが存在しない系列" in r["out"] and "(tff)" in r["out"], r["log"]
    assert "Traceback" not in r["log"]
    for cron, now, n_lines in [(SAT, U(2026, 12, 19, 0, 30), 1), ("", U(2026, 12, 19, 5, 0), 1), (FINAL, U(2026, 12, 22, 0, 30), 2)]:
        r = run(cron, now, "2026-12-16", "2026-12-16", include_file_row=True)
        got = sum(1 for l in r["log"].splitlines() if l.startswith("  missed check"))
        assert got == n_lines, (cron, got, r["log"])
        assert ("[n/a]" in r["log"]) == (cron != FINAL) and ("[ok]" in r["log"]) == (cron == FINAL), (cron, r["log"])

    # 未登録のcronは警告だけ・赤にしない
    r = run("1 2 3 4 5", U(2026, 12, 22, 0, 30), "2026-12-16", "2026-12-16", include_file_row=True)
    assert r["degraded"] == 0 and "未登録の schedule" in r["log"]

    # 予定表の範囲外（固定版の末尾 2027-12-29 より後）は従来の日数基準に戻り、注意を出す。保存済みが14日超なら赤
    r = run("", U(2028, 1, 20, 0, 30), "2028-01-19", "2027-12-29")
    assert r["degraded"] == 0 and "公表予定表の登録が" in r["log"], r["log"]
    r = run("", U(2028, 2, 20, 0, 30), "2028-01-19", "2028-01-19", include_file_row=True)
    assert r["degraded"] == 1, r["log"]
    print("WEEKLY FRESHNESS END-TO-END TESTS PASSED")


if __name__ == "__main__":
    main()
