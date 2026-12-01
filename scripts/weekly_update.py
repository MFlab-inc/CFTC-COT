# -*- coding: utf-8 -*-
"""週次更新: CFTC公式 deafut.txt / FinFutWk.txt（最新週）を取り込む。

冪等設計:
  - 既に保存済みの週なら「変更なし」で正常終了（exit 0）
  - 新しい週が含まれていれば各銘柄CSVに追記し cot-feed.json を再生成

実行タイミング（workflow 側。時刻は UTC・括弧内は JST）:
  COT公表は通常 米国時間 金曜 15:30 ET（= JST 土曜 4:30/5:30）。米国の祝日がある週は
  公表が月曜 15:30 ET（= JST 火曜 4:30/5:30）に延びる。cron は次の4本:
    土 00:30（JST 土 9:30） … 通常週の本命
    月 21:37（JST 火 6:37） … 祝日で公表が月曜に延びた週の1回目（冬時間の公表の約1時間後）
    月 23:07（JST 火 8:07） … 同・予備（1回目が遅れた／CDNが古い週を返した場合）
    火 00:30（JST 火 9:30） … 同・最後の回収
  ファイル内の as-of 日付で判定する冪等設計なので何度動かしても安全
  （祝日でない週に増えた回が動いても「変更なし」で終わる）。
  ★ GitHub の予約実行は予定時刻どおりには始まらない。2026-07〜11月の実測（36回）で
    1.4〜9.8時間遅れ、近年は悪化している（docs/SPEC.md §11-4）。cron の時刻は
    「その時刻に動く」保証ではない。実際の遅れは health の trigger 行に出る。

鮮度の判定（health）:
  日数は常に「実行日 − 締め日」。実行日は **UTC の日付**（ランナーの時計。JST ではない）。
  - 共通: 保存済みの各系列の最新の締め日が STALE_AFTER_DAYS（14日）を超えて古ければ degraded。
  - 火曜系の回（月 21:37 / 月 23:07 / 火 00:30）だけ、さらに「先週の火曜締めを取れているか」を見る。
    最新の締め日が実行日(UTC)の TUESDAY_MISSED_DAYS（9日）以上前なら取りこぼし。
      ・最後の回（火 00:30）→ degraded（commit の後で run を赤くする）
      ・途中の2回（月 21:37 / 23:07）→ ::warning の注釈だけ（CDN が遅れているだけの回を赤くしない）
  - 土曜の回と手動実行は従来どおり14日のみ。
  どの回かは workflow が環境変数 COT_SCHEDULE に渡す github.event.schedule で見分ける
  （手動実行では空）。

終了コードと degraded 判定:
  Legacy取得の失敗は例外／exit 1 でそのまま失敗させる（データが無いので当然）。
  一方 TFF取得の失敗や鮮度異常では **exit 0 のまま**にする。ここで異常終了すると
  ワークフローのcommitステップが飛び、せっかく取れたLegacyの最新週まで
  捨ててしまうため。代わりに GITHUB_OUTPUT に degraded=1 を書き出し、
  ワークフロー側が「commitした後で」runを赤くする（§6-2/§6-3 対策）。
"""

import os
import sys
from datetime import date, datetime, timedelta, timezone

from symbols import SYMBOLS, code_map
from cot_common import (
    WEEKLY_URL, TFF_WEEKLY_URL, http_get, parse_legacy_lines, to_feed_row,
    read_symbol_csv, write_symbol_csv, build_feed_json,
    parse_tff_lines, to_tff_row, read_tff_csv, write_tff_csv,
)

# 締め日（火曜）からこの日数を超えて古いデータしか取れていない場合は鮮度異常とみなす。
# 通常は土曜run=4日・火曜run=7日。米祝日で公表が順延しても10日程度に収まるため、
# 14日を超えるのはCDNキャッシュ滞留か公表停止を疑うべき水準。
STALE_AFTER_DAYS = 14

# --- 回の種類（鮮度の判定を回ごとに変える）---
# workflow が環境変数 COT_SCHEDULE に github.event.schedule（cron文字列）を渡す。
# ★ weekly.yml の cron を変えたら、ここも合わせること。
#   tests/test_parse.py の test_weekly_schedule_kinds が、両者の食い違いと
#   「JST 火 9:00 までに火曜系が2回以上」を検査する。
RUN_KINDS = {
    "30 0 * * 6": "sat",         # JST 土 9:30  通常週の本命
    "37 21 * * 1": "tue_early",  # JST 火 6:37  祝日で公表が月曜に延びた週の1回目
    "7 23 * * 1": "tue_early",   # JST 火 8:07  同・予備
    "30 0 * * 2": "tue_final",   # JST 火 9:30  同・最後の回収
}

# 火曜系の回で「先週の火曜締めを取りこぼした」とみなす日数（実行日(UTC) − 最新の締め日）。
#   正常時 : 火曜の回は通常7日・月曜の回は通常6日。ただし火曜が米祝日の週は締め日が月曜に
#            ずれ、その翌週の火曜の回は正常でも8日になる（2006〜2026で13回。SPEC §11-3）。
#   取りこぼし時: 月曜の回で13日・火曜の回で14日以上。
# 正常時の最大（8日）より大きい9日以上を取りこぼしとする（8日以上だと上の13回が誤警報になる）。
TUESDAY_MISSED_DAYS = 9


def classify_run(schedule):
    """COT_SCHEDULE（github.event.schedule のcron文字列。手動実行では空）→ 回の種類。
    "manual"（空）/ "sat" / "tue_early" / "tue_final" / "unknown"（RUN_KINDS に無いcron）"""
    s = (schedule or "").strip()
    if not s:
        return "manual"
    return RUN_KINDS.get(s, "unknown")


def missed_week_check(kind, run_date, latest_iso):
    """火曜系の回で「先週の火曜締めを取れているか」を判定する（run_date は UTC の日付）。

    戻り値 (結果, メッセージ):
      "ok"       取れている
      "warning"  取りこぼしの疑い・途中の回（注釈だけ。run は赤くしない）
      "degraded" 取りこぼしの疑い・最後の回（run を赤くする）
      "n/a"      この回では判定しない（土曜・手動・未登録cron・遅延で月火以外に実行された回）
    """
    if kind not in ("tue_early", "tue_final"):
        return "n/a", "対象外の回（%s）。14日基準のみ" % kind
    level = "degraded" if kind == "tue_final" else "warning"
    if latest_iso is None:
        return level, "保存済みのLegacyデータがありません"
    # 9日という基準は「実行日(UTC)が月曜か火曜」を前提にしている。予約実行が1日以上遅れて
    # 水曜以降に動いた回は、正常でも差が8日を超えるため、この判定は行わない（14日基準は別に効く）。
    if run_date.weekday() not in (0, 1):
        return "n/a", ("実行日(UTC) %s が月・火ではありません（予約実行の大幅な遅れ）。"
                       "火曜系の判定は行わず14日基準のみ" % run_date.strftime("%Y-%m-%d %a"))
    lag = (run_date - date.fromisoformat(latest_iso)).days
    if lag < TUESDAY_MISSED_DAYS:
        return "ok", ("最新の締め日 %s は実行日(UTC %s) の %d日前（%d日未満＝先週の火曜締めを取得済み）"
                      % (latest_iso, run_date, lag, TUESDAY_MISSED_DAYS))
    return level, ("先週の火曜締めを取りこぼしている疑い: 最新の締め日 %s が実行日(UTC %s) の %d日前"
                   "（%d日以上）。祝日で公表が月曜(米国)に延びた週なら、公表後にまだ取り込めていない"
                   % (latest_iso, run_date, lag, TUESDAY_MISSED_DAYS))


def _nominal_time_utc(schedule, now_utc):
    """"M H * * D" 形式のcronについて、now_utc 以前で最新の予定時刻（UTC）。解釈できなければ None。"""
    parts = (schedule or "").split()
    if len(parts) != 5 or parts[2] != "*" or parts[3] != "*":
        return None
    try:
        minute, hour, dow = int(parts[0]), int(parts[1]), int(parts[4])
    except ValueError:
        return None
    py_wd = (dow - 1) % 7  # cron: 0/7=日・1=月…6=土 → Python: 0=月…6=日
    t = now_utc.replace(hour=hour, minute=minute, second=0, microsecond=0)
    while t > now_utc or t.weekday() != py_wd:
        t -= timedelta(days=1)
    return t


def describe_trigger(schedule, kind, now_utc):
    """health に出す「どの回か・予定に対して何時間遅れて始まったか」。遅れの記録用。"""
    jst = timezone(timedelta(hours=9))
    if not (schedule or "").strip():
        return "手動実行（workflow_dispatch）→ %s" % kind
    s = "schedule '%s' → %s" % (schedule, kind)
    nominal = _nominal_time_utc(schedule, now_utc)
    if nominal is not None:
        s += (" / 予定 %s UTC（JST %s）→ 実際 %s UTC（JST %s）= %.1f時間遅れ" % (
            nominal.strftime("%m-%d %H:%M"), nominal.astimezone(jst).strftime("%m-%d %H:%M"),
            now_utc.strftime("%m-%d %H:%M"), now_utc.astimezone(jst).strftime("%m-%d %H:%M"),
            (now_utc - nominal).total_seconds() / 3600.0))
    return s


def _emit(problems, warnings=(), env=None):
    """GitHub Actions のログ注釈と step output を出す。ローカル実行では無害。

    problems … run を赤くする問題（degraded=1。commit の後の別ステップで赤くする）
    warnings … 注釈だけで run は赤くしない（火曜系の途中の回の取りこぼしの疑いなど）
    """
    env = os.environ if env is None else env
    for p in problems:
        print("::warning title=COT feed degraded::%s" % p)
    for w in warnings:
        print("::warning title=COT feed notice (run is not failed)::%s" % w)
    out = env.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write("degraded=%d\n" % (1 if problems else 0))
            f.write("degraded_reason=%s\n" % (" / ".join(problems) if problems else ""))


def main(now_utc=None, env=None):
    """now_utc / env はテスト用（既定は現在のUTC時刻と os.environ）。"""
    env = os.environ if env is None else env
    now_utc = now_utc or datetime.now(timezone.utc)
    # ★ 鮮度の日数はすべて UTC の日付で数える（ランナーの時計。JST ではない）
    run_date = now_utc.date()
    schedule = env.get("COT_SCHEDULE", "")
    kind = classify_run(schedule)

    cmap = code_map()
    raw = http_get(WEEKLY_URL)
    text = raw.decode("utf-8", errors="replace")
    recs = parse_legacy_lines(text, set(cmap.keys()))
    if not recs:
        print("ERROR: no target rows found in %s" % WEEKLY_URL)
        _emit(["Legacy週次ファイルから対象銘柄が1件も取れませんでした（パーサ異常の疑い）"], env=env)
        return 1

    report_date = max(r["date"] for r in recs)
    print("weekly file as-of date: %s / matched rows: %d" % (report_date, len(recs)))

    problems = []
    warnings = []
    changed = False
    missing_legacy = []
    for sym in SYMBOLS:
        my = [r for r in recs if cmap.get(r["code"], {}).get("slug") == sym["slug"]]
        if not my:
            print("  [%s] not present in this week's file (code %s)" % (sym["slug"], sym["code"]))
            missing_legacy.append(sym["slug"])
            continue
        # 同一銘柄に複数行は想定しないが、あれば主コード優先
        rec = sorted(my, key=lambda r: 0 if r["code"] == sym["code"] else 1)[0]
        row = to_feed_row(rec, sym["sign_invert"])
        rows = read_symbol_csv(sym["slug"])
        prev = rows.get(row["date"])
        if prev == row:
            print("  [%s] %s already up to date (net=%d)" % (sym["slug"], row["date"], row["net"]))
            continue
        rows[row["date"]] = row
        write_symbol_csv(sym["slug"], rows)
        changed = True
        print("  [%s] %s written: all=%d long=%d short=%d net=%d"
              % (sym["slug"], row["date"], row["all"], row["long"], row["short"], row["net"]))

    # --- TFF（金融先物のみ: AM / Leveraged Funds） ---
    tff_syms = [x for x in SYMBOLS if x.get("tff")]
    tff_codes = {x["code"] for x in tff_syms}
    missing_tff = []
    try:
        tff_text = http_get(TFF_WEEKLY_URL).decode("utf-8", errors="replace")
        tff_recs = parse_tff_lines(tff_text, tff_codes)
        print("TFF file rows matched: %d" % len(tff_recs))
        if not tff_recs:
            problems.append("TFF週次ファイルから対象銘柄が1件も取れませんでした（パーサ異常の疑い）")
        for sym in tff_syms:
            my = [r for r in tff_recs if r["code"] == sym["code"]]
            if not my:
                print("  [%s/tff] not present this week" % sym["slug"])
                missing_tff.append(sym["slug"])
                continue
            row = to_tff_row(my[0], sym["sign_invert"])
            rows = read_tff_csv(sym["slug"])
            if rows.get(row["date"]) == row:
                print("  [%s/tff] %s already up to date (am_net=%d lev_net=%d)"
                      % (sym["slug"], row["date"], row["am_net"], row["lev_net"]))
                continue
            rows[row["date"]] = row
            write_tff_csv(sym["slug"], rows)
            changed = True
            print("  [%s/tff] %s written: am_net=%d lev_net=%d"
                  % (sym["slug"], row["date"], row["am_net"], row["lev_net"]))
    except Exception as e:  # noqa: BLE001
        print("WARN: TFF fetch failed (%s: %s) - legacy data is unaffected"
              % (type(e).__name__, e))
        problems.append("TFF取得に失敗しました（%s）。Legacyは正常に更新されています" % type(e).__name__)

    if changed:
        build_feed_json(SYMBOLS, generated_note="weekly update from %s" % WEEKLY_URL)
        print("cot-feed.json regenerated")
    else:
        print("no changes; feed json untouched")

    # --- health: 取り込み後の鮮度・整合チェック（§6-3 対策）---
    #
    # 判定は「その週に居たかどうか」ではなく「保存済みデータが古びていないか」で行う。
    # CFTCは報告トレーダーが20者未満の銘柄をその週だけ除外することがあり（§3）、
    # 1週の欠席で赤くすると毎回オオカミ少年になる。一方でコードが恒久的に
    # 廃止・変更された場合は数週で鮮度異常として必ず表面化する。
    today = run_date  # UTC の日付（上の run_date と同じ）

    def _stale(latest_iso):
        if latest_iso is None:
            return None
        return (today - date.fromisoformat(latest_iso)).days

    print("\n=== health ===")
    print("  trigger        : %s" % describe_trigger(schedule, kind, now_utc))
    if kind == "unknown":
        warnings.append("未登録の schedule '%s' で起動しました。火曜系の判定は行わず14日基準のみです。"
                        "scripts/weekly_update.py の RUN_KINDS に追加してください" % schedule)
    age = _stale(report_date)
    print("  legacy as-of   : %s (%d days old)" % (report_date, age))
    if age > STALE_AFTER_DAYS:
        problems.append("Legacyの最新データが%d日前です（%s）。CDNキャッシュ滞留か公表停止の疑い"
                        % (age, report_date))
    if missing_legacy:
        print("  legacy absent  : %s（今週のみなら正常。鮮度で判定する）" % missing_legacy)
    if missing_tff:
        print("  tff absent     : %s（同上）" % missing_tff)

    # 銘柄ごとに許容日数を変えられる。CFTCが報告者20者未満の週を除外するため、
    # 建玉の薄い銘柄は長期欠測が正常挙動になる（eurjpy: 在席率51%・最長61週）。
    # 一律14日で判定すると、そういう銘柄を持った瞬間に毎週赤くなってしまう。
    # 「古い」と「そもそも無い」は原因も対処も違うので分けて報告する。
    # 一緒くたにすると、CSV未生成の銘柄が max_stale_days を無視して
    # 常に赤くなり、しかも理由が「鮮度」と表示されて誤解を招く。
    stale_syms, nodata_syms = [], []
    legacy_latest = []  # 各銘柄の最新の締め日（火曜系の判定で最大値を使う＝フィードの report_date_latest）
    for s in SYMBOLS:
        limit = s.get("max_stale_days", STALE_AFTER_DAYS)
        ds = sorted(read_symbol_csv(s["slug"]))
        if not ds:
            nodata_syms.append("%s(legacy)" % s["slug"])
        else:
            legacy_latest.append(ds[-1])
            if _stale(ds[-1]) > limit:
                stale_syms.append("%s(legacy:%s/許容%d日)" % (s["slug"], ds[-1], limit))
    tff_dates = []
    for s in tff_syms:
        limit = s.get("max_stale_days", STALE_AFTER_DAYS)
        ds = sorted(read_tff_csv(s["slug"]))
        tff_dates.append(ds[-1] if ds else None)
        if not ds:
            nodata_syms.append("%s(tff)" % s["slug"])
        elif _stale(ds[-1]) > limit:
            stale_syms.append("%s(tff:%s/許容%d日)" % (s["slug"], ds[-1], limit))
    print("  tff as-of      : %s" % sorted(set(v for v in tff_dates if v)))
    thin = [s["slug"] for s in SYMBOLS if s.get("max_stale_days")]
    if thin:
        print("  thin symbols   : %s（長期欠測が正常。許容日数を個別設定）" % thin)
    if stale_syms:
        problems.append("許容日数を超えて更新されていない系列: %s" % ", ".join(stale_syms))
    if nodata_syms:
        problems.append("CSVが存在しない系列: %s（backfill-history の実行が必要）"
                        % ", ".join(nodata_syms))

    # --- 火曜系の回: 先週の火曜締めを取れているか ---
    # 14日基準だけだと、祝日の週に前々週の締め日（14日前）しか取れていなくても「14日を超える」に
    # 当たらず、取りこぼしに気づけない。火曜系の回は9日以上前なら取りこぼしとみなす。
    # 最後の回だけ run を赤くする（途中の回は CDN が遅れているだけのことがあるため注釈のみ）。
    latest_stored = max(legacy_latest) if legacy_latest else None
    level, msg = missed_week_check(kind, run_date, latest_stored)
    print("  tuesday check  : [%s] %s" % (level, msg))
    if level == "degraded":
        problems.append(msg)
    elif level == "warning":
        warnings.append(msg)

    print("  RESULT: %s" % ("DEGRADED" if problems else "OK"))
    for p in problems:
        print("    - %s" % p)
    for w in warnings:
        print("    (notice) %s" % w)
    _emit(problems, warnings, env)
    return 0


if __name__ == "__main__":
    sys.exit(main())
