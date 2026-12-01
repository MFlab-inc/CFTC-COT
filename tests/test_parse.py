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
    test_tuesday_missed_week_check()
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


def test_tuesday_missed_week_check():
    """火曜系の回の「先週の火曜締めを取れているか」判定（日付を差し替えて確認）。

    依頼の4ケースに加え、判定の根拠になった境界（正常時の最大8日／取りこぼし時13日以上）も固定する。
    """
    from datetime import date
    from weekly_update import missed_week_check, classify_run, TUESDAY_MISSED_DAYS

    def chk(schedule, run_date, latest):
        return missed_week_check(classify_run(schedule), run_date, latest)[0]

    EARLY1, EARLY2, FINAL, SAT = "37 21 * * 1", "7 23 * * 1", "30 0 * * 2", "30 0 * * 6"
    # --- 依頼の4ケース ---
    # UTC 11/30 21:37（途中の回）・最新 11/17 → 13日前 → 警告だけ（赤くしない）
    assert chk(EARLY1, date(2026, 11, 30), "2026-11-17") == "warning"
    # UTC 12/1 00:30（最後の回）・最新 11/17 → 14日前 → degraded（赤）
    assert chk(FINAL, date(2026, 12, 1), "2026-11-17") == "degraded"
    # UTC 12/1 00:30（最後の回）・最新 11/24 → 7日前 → OK
    assert chk(FINAL, date(2026, 12, 1), "2026-11-24") == "ok"
    # 土曜の回・最新が4日前 → 判定対象外（従来の14日基準のまま）
    assert chk(SAT, date(2026, 11, 21), "2026-11-17") == "n/a"

    # --- 予備の回も途中の回と同じ（警告だけ）---
    assert chk(EARLY2, date(2026, 11, 30), "2026-11-17") == "warning"
    assert chk(EARLY2, date(2026, 11, 30), "2026-11-24") == "ok"   # 6日前
    # --- 祝日でない通常週: 月曜の回は6日・火曜の回は7日 → どれもOK ---
    assert chk(EARLY1, date(2026, 12, 7), "2026-12-01") == "ok"
    assert chk(FINAL, date(2026, 12, 8), "2026-12-01") == "ok"
    # 通常週で金曜の公表を取りこぼした場合（14日前）→ 最後の回は赤
    assert chk(FINAL, date(2026, 12, 8), "2026-11-24") == "degraded"

    # --- 境界: 正常時の最大は8日、取りこぼしは13日以上 ---
    assert TUESDAY_MISSED_DAYS == 9
    # 火曜が米祝日で締め日が月曜にずれた週の翌週（2025-11-10 月曜締め → 実行日 2025-11-18 火）は
    # 正常でも8日。依頼書の「8日以上」だとここが誤って赤くなる（2006〜2026で13回）
    assert chk(FINAL, date(2025, 11, 18), "2025-11-10") == "ok"
    assert chk(FINAL, date(2026, 12, 1), "2026-11-23") == "ok"      # 8日
    assert chk(FINAL, date(2026, 12, 1), "2026-11-22") == "degraded"  # 9日

    # --- 予約実行が1日以上遅れて水曜以降に動いた回は判定しない（正常でも差が8日を超えるため）---
    assert chk(FINAL, date(2026, 12, 2), "2026-11-17") == "n/a"
    # --- 手動実行・未登録のcronは対象外 ---
    assert chk("", date(2026, 12, 1), "2026-11-17") == "n/a"
    assert chk("1 2 3 4 5", date(2026, 12, 1), "2026-11-17") == "n/a"
    assert classify_run("") == "manual" and classify_run("1 2 3 4 5") == "unknown"
    # --- データが無いとき ---
    assert chk(FINAL, date(2026, 12, 1), None) == "degraded"
    assert chk(EARLY1, date(2026, 12, 1), None) == "warning"
    print("TUESDAY MISSED-WEEK CHECK TESTS PASSED")


def test_weekly_update_freshness_end_to_end():
    """main() を通した確認（日付とcronを差し替え、公式ファイルは固定データに差し替える）。

    degraded（run を赤くする印）が GITHUB_OUTPUT に実際にどう書かれるかまで見る。
    """
    import io
    import shutil
    import tempfile
    from contextlib import redirect_stdout
    from datetime import datetime, timedelta, timezone
    import cot_common as cc
    import weekly_update as wu
    from symbols import SYMBOLS

    def weekly_text(asof):
        yymmdd = asof[2:4] + asof[5:7] + asof[8:10]
        return "\n".join('"%s - TEST",%s,%s,%s,CME ,00,000 ,1000,100,50' % (s["label"], yymmdd, asof, s["code"])
                         for s in SYMBOLS)

    def tff_text(asof):
        yymmdd = asof[2:4] + asof[5:7] + asof[8:10]
        return "\n".join('"%s - TEST",%s,%s,%s,CME ,00,000 ,1000,0,0,0,10,20,0,30,40,0,0,0,0' % (s["label"], yymmdd, asof, s["code"])
                         for s in SYMBOLS if s.get("tff"))

    def run(schedule, now_utc, asof):
        tmp = tempfile.mkdtemp(prefix="cot-fresh-")
        saved = (cc.CSV_DIR, cc.DATA_DIR, cc.FEED_JSON, wu.http_get)
        cc.DATA_DIR = tmp
        cc.CSV_DIR = os.path.join(tmp, "csv")
        cc.FEED_JSON = os.path.join(tmp, "cot-feed.json")
        try:
            # 履歴は「公式ファイルの1週前まで」（今回の週を取り込めば最新になる）
            prev = datetime.strptime(asof, "%Y-%m-%d")
            for s in SYMBOLS:
                rows = {}
                for i in range(1, 31):
                    d = (prev - timedelta(weeks=i)).strftime("%Y-%m-%d")
                    rows[d] = {"date": d, "all": 1000, "long": 100, "short": -50, "net": 50}
                cc.write_symbol_csv(s["slug"], rows)
                if s.get("tff"):
                    trows = {}
                    for d in rows:
                        trows[d] = {"date": d, "all": 1000, "am_long": 10, "am_short": -20, "am_net": -10,
                                    "lev_long": 30, "lev_short": -40, "lev_net": -10}
                    cc.write_tff_csv(s["slug"], trows)
            wu.http_get = lambda url, *a, **k: (
                (tff_text(asof) if "FinFut" in url else weekly_text(asof)).encode("utf-8"))
            out_path = os.path.join(tmp, "github_output.txt")
            env = {"COT_SCHEDULE": schedule, "GITHUB_OUTPUT": out_path}
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = wu.main(now_utc=now_utc, env=env)
            out = open(out_path, encoding="utf-8").read()
            return rc, out, buf.getvalue()
        finally:
            cc.CSV_DIR, cc.DATA_DIR, cc.FEED_JSON, wu.http_get = saved
            shutil.rmtree(tmp, ignore_errors=True)

    U = lambda y, m, d, hh, mm: datetime(y, m, d, hh, mm, tzinfo=timezone.utc)
    EARLY1, FINAL, SAT = "37 21 * * 1", "30 0 * * 2", "30 0 * * 6"
    cases = [
        # (名前, cron, 実行時刻UTC, 公式ファイルの最新=取り込み後の最新, 期待 degraded, 期待 注釈(警告) の有無)
        ("途中の回 UTC 11/30 21:37・最新 11/17", EARLY1, U(2026, 11, 30, 21, 37), "2026-11-17", 0, True),
        ("最後の回 UTC 12/1 00:30・最新 11/17",  FINAL,  U(2026, 12, 1, 0, 30),   "2026-11-17", 1, False),
        ("最後の回 UTC 12/1 00:30・最新 11/24",  FINAL,  U(2026, 12, 1, 0, 30),   "2026-11-24", 0, False),
        ("土曜の回 UTC 11/21 00:30・最新 11/17", SAT,    U(2026, 11, 21, 0, 30),  "2026-11-17", 0, False),
        ("手動実行 UTC 12/1 01:16・最新 11/17",  "",     U(2026, 12, 1, 1, 16),   "2026-11-17", 0, False),
    ]
    print("  --- 結合テスト（main() を通した結果）---")
    for name, cron, now, asof, want_deg, want_notice in cases:
        rc, out, log = run(cron, now, asof)
        deg = int(out.split("degraded=")[1].split()[0])
        has_notice = "::warning title=COT feed notice" in log
        trig = [l for l in log.splitlines() if l.startswith("  trigger")][0].strip()
        chk_line = [l for l in log.splitlines() if l.startswith("  tuesday check")][0].strip()
        print("  %-34s → exit=%d degraded=%d 注釈=%s" % (name, rc, deg, "あり" if has_notice else "なし"))
        print("      %s" % trig)
        print("      %s" % chk_line[:150])
        assert rc == 0, (name, rc)
        assert deg == want_deg, "%s: degraded=%d（期待 %d）\n%s" % (name, deg, want_deg, log)
        assert has_notice == want_notice, "%s: 注釈 %s（期待 %s）" % (name, has_notice, want_notice)
        if want_deg:
            assert "先週の火曜締めを取りこぼしている疑い" in out, out
        else:
            assert "degraded_reason=\n" in out, out
    # 未登録のcronは警告だけ・赤にしない（14日基準に落ちる）
    rc, out, log = run("1 2 3 4 5", U(2026, 12, 1, 0, 30), "2026-11-24")
    assert "degraded=0" in out and "未登録の schedule" in log
    print("WEEKLY FRESHNESS END-TO-END TESTS PASSED")


if __name__ == "__main__":
    main()
