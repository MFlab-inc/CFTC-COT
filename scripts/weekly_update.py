# -*- coding: utf-8 -*-
"""週次更新: CFTC公式 deafut.txt / FinFutWk.txt（最新週）を取り込む。

冪等設計:
  - 既に保存済みの週なら「変更なし」で正常終了（exit 0）
  - 新しい週が含まれていれば各銘柄CSVに追記し cot-feed.json を再生成

★ 公表は 2026-12-16 から週2回（docs/SPEC.md §15）。水曜公表＝月曜時点の分／金曜公表＝水曜時点の分。
  オーナー決定（2026-12-19）により、**取り込むのは「締め日が水曜」の行だけ**（金曜公表の分）。
  - 締め日が月曜（水曜公表の分）→ 取り込まない。ログと注釈に理由を残し、run は成功で終える。
  - 水曜でも月曜でもない曜日（祝日で締め日がずれた可能性）→ 取り込まず警告（run は赤くしない）。
    ただし本当に「水曜時点の分」だったなら、下の鮮度判定が取りこぼしとして表に出す。
  - 締め日が 2026-12-14 より前（週1回の時代）→ 従来どおり何でも取り込む。
  判定は scripts/release_schedule.py の classify_asof()。バックフィルも同じ判定を通す。

実行タイミング（workflow 側。時刻は UTC・括弧内は JST）:
  金曜公表（水曜時点の分）は 米国時間 金曜 15:30 ET（= JST 土曜 4:30/5:30）。米国の祝日がある週は
  月曜 15:30 ET（= JST 火曜 4:30/5:30）に繰り下がる（公表予定表の * 印。2027年は 1/4・6/21・11/15・
  11/29・12/27。金曜が祝日の週も木曜が祝日の週もある）。繰り下げ先も無い週は 2026-12-25 の週だけで、
  その週の「水曜時点の分」（締め日 12/23）は予定表に無い。
  cron は次の4本（週1回の時代から変えていない）:
    土 00:30（JST 土 9:30） … 通常週の本命
    月 21:37（JST 火 6:37） … 金曜公表が月曜に繰り下がった週の1回目（冬時間の公表の約1時間後）
    月 23:07（JST 火 8:07） … 同・予備（1回目が遅れた／CDNが古い週を返した場合）
    火 00:30（JST 火 9:30） … 同・最後の回収
  ファイル内の締め日で判定する冪等設計なので何度動かしても安全
  （繰り下がりの無い週に増えた回が動いても「変更なし」で終わる）。
  ★ GitHub の予約実行は予定時刻どおりには始まらない。2026-07〜12月の実測で 1.4〜19.3時間遅れ
    （新しい月曜の枠も 9.0〜18.1時間）、近年は悪化している（docs/SPEC.md §11-4）。cron の時刻は
    「その時刻に動く」保証ではない。実際の遅れは health の trigger 行に出る。

鮮度の判定（health）:
  基準は「公表予定表（scripts/release_schedule.py。CFTC公式を転記）で、いま保存済みのはずの
  『水曜時点の分』の最新の締め日」。実行日(UTC)や火曜・水曜の決め打ちではない。
  - 共通: 保存済みの各系列について、公表済みのはずの水曜時点の分で未取得のものを数え、
    STALE_AFTER_DAYS（14日）÷7 = **2回分以上**取りこぼしていれば degraded。公表予定が無い週は
    数えない（例: 12/16 の次が 12/30 でも、12/25 の週は赤くしない。旧基準の「実行日 − 14日超」
    なら赤くなっていた）。LegacyもTFFも同じ。
  - 火曜系の回（月 21:37 / 月 23:07 / 火 00:30）だけ、さらに「公表済みのはずの水曜時点の分を
    取れているか」を見る（Legacy・TFF それぞれ）。保存済みの最新が、予定表の最新の締め日より古ければ
    取りこぼし。
      ・最後の回（火 00:30）→ degraded（commit の後で run を赤くする）
      ・途中の2回（月 21:37 / 23:07）→ ::warning の注釈だけ（CDN が遅れているだけの回を赤くしない）
  - 土曜の回と手動実行は共通の14日基準のみ。
  - 予定表の範囲外（2027-12-29 より後など）は従来の「実行日 − 締め日が14日超」に戻し、注意を出す。
  どの回かは workflow が環境変数 COT_SCHEDULE に渡す github.event.schedule で見分ける
  （手動実行では空）。

終了コードと degraded 判定:
  Legacy取得の失敗は例外／exit 1 でそのまま失敗させる（データが無いので当然）。
  一方 TFF取得の失敗や鮮度異常では **exit 0 のまま**にする。ここで異常終了すると
  ワークフローのcommitステップが飛び、せっかく取れたLegacyの最新週まで
  捨ててしまうため。代わりに GITHUB_OUTPUT に degraded=1 を書き出し、
  ワークフロー側が「commitした後で」runを赤くする（§6-2/§6-3 対策）。
"""

import math
import os
import sys
from datetime import date, datetime, timedelta, timezone

from symbols import SYMBOLS, code_map
from release_schedule import (
    SKIP_UNCERTAIN, filter_intake, expected_wed_asof, next_wed_release,
    latest_due_release, fmt_release, wed_asof_of, schedule_notice, schedule_problems,
    missed_wed_releases, WEEKDAY_JA,
)
from cot_common import (
    WEEKLY_URL, TFF_WEEKLY_URL, http_get, parse_legacy_lines, to_feed_row,
    read_symbol_csv, write_symbol_csv, build_feed_json,
    parse_tff_lines, to_tff_row, read_tff_csv, write_tff_csv, usable_rows,
)

# 鮮度異常とみなす水準（日数）。水曜時点の分は週1回なので、14日 = 公表予定表の上で2回分を取りこぼした水準
# （STALE_AFTER_DAYS ÷ 7 回。銘柄ごとの max_stale_days も同じ換算）。CDNキャッシュ滞留か公表停止を疑う。
# 予定表の範囲外では従来どおり「実行日 − 締め日が STALE_AFTER_DAYS を超える」。
STALE_AFTER_DAYS = 14

# --- 回の種類（鮮度の判定を回ごとに変える）---
# workflow が環境変数 COT_SCHEDULE に github.event.schedule（cron文字列）を渡す。
# ★ weekly.yml の cron を変えたら、ここも合わせること。
#   tests/test_parse.py の test_weekly_schedule_kinds が、両者の食い違いと
#   「JST 火 9:00 までに火曜系が2回以上」を検査する。
# 名前の tue_* は「JST 火曜の朝に動く回」の意味（金曜公表が月曜に繰り下がった週の回収）。
RUN_KINDS = {
    "30 0 * * 6": "sat",         # JST 土 9:30  通常週の本命
    "37 21 * * 1": "tue_early",  # JST 火 6:37  金曜公表が月曜に繰り下がった週の1回目
    "7 23 * * 1": "tue_early",   # JST 火 8:07  同・予備
    "30 0 * * 2": "tue_final",   # JST 火 9:30  同・最後の回収
}


def _weekday(iso):
    """締め日（YYYY-MM-DD）の曜日（日本語1字）。日付として読めなければ "?"（壊れた日付で落とさない）。"""
    try:
        return WEEKDAY_JA[date.fromisoformat(iso).weekday()]
    except (ValueError, TypeError):
        return "?"


def _is_date(iso):
    try:
        date.fromisoformat(iso)
        return True
    except (ValueError, TypeError):
        return False


def classify_run(schedule):
    """COT_SCHEDULE（github.event.schedule のcron文字列。手動実行では空）→ 回の種類。
    "manual"（空）/ "sat" / "tue_early" / "tue_final" / "unknown"（RUN_KINDS に無いcron）"""
    s = (schedule or "").strip()
    if not s:
        return "manual"
    return RUN_KINDS.get(s, "unknown")


def missed_week_check(kind, now_utc, latest_iso, label="Legacy"):
    """火曜系の回で「公表済みのはずの水曜時点の分を取れているか」を判定する（now_utc は UTC）。

    基準は公表予定表（release_schedule）。now_utc 時点で公表済みのはずの最新の「水曜時点の分」の
    締め日より、保存済みの最新が古ければ取りこぼし。金曜が祝日で予定が無い週は、直前の予定のまま
    なので取りこぼしにならない。

    戻り値 (結果, メッセージ):
      "ok"       取れている
      "warning"  取りこぼしの疑い・途中の回（注釈だけ。run は赤くしない）
      "degraded" 取りこぼしの疑い・最後の回（run を赤くする）
      "n/a"      この回では判定しない（土曜・手動・未登録cron・予定表の範囲外）
    """
    if kind not in ("tue_early", "tue_final"):
        return "n/a", "対象外の回（%s）。14日基準のみ" % kind
    level = "degraded" if kind == "tue_final" else "warning"
    if latest_iso is None:
        return level, "保存済みの%sデータがありません" % label
    exp = expected_wed_asof(now_utc)
    if exp is None:
        return "n/a", "公表予定表の範囲外（%s UTC）のため判定しない。14日基準のみ" % now_utc.strftime("%Y-%m-%d %H:%M")
    asof, rel = exp
    if date.fromisoformat(latest_iso) >= asof:
        return "ok", ("%s の最新の締め日 %s は、公表予定表で公表済みのはずの水曜時点の分（締め日 %s・%s 公表）以降"
                      % (label, latest_iso, asof, fmt_release(rel)))
    return level, ("水曜時点の分の取りこぼしの疑い（%s）: 公表予定表では %s に公表済みのはずの水曜時点の分"
                   "（締め日 %s）が未取得です（保存済みの最新は %s）。祝日で公表が繰り下がった週なら、"
                   "公表後にまだ取り込めていない" % (label, fmt_release(rel), asof, latest_iso))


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


def _emit(problems, warnings=(), env=None, notices=()):
    """GitHub Actions のログ注釈と step output を出す。ローカル実行では無害。

    problems … run を赤くする問題（degraded=1。commit の後の別ステップで赤くする）
    warnings … 注釈だけで run は赤くしない（火曜系の途中の回の取りこぼしの疑い・曜日が不明な締め日など）
    notices  … 想定内の出来事の記録（月曜時点の分を取り込まなかった、など）。注釈だけ・赤くしない
    """
    env = os.environ if env is None else env
    for p in problems:
        print("::warning title=COT feed degraded::%s" % p)
    for w in warnings:
        print("::warning title=COT feed notice (run is not failed)::%s" % w)
    for n in notices:
        print("::notice title=COT intake note (not an error)::%s" % n)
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
    all_recs = parse_legacy_lines(text, set(cmap.keys()))
    if not all_recs:
        print("ERROR: no target rows found in %s" % WEEKLY_URL)
        _emit(["Legacy週次ファイルから対象銘柄が1件も取れませんでした（パーサ異常の疑い）"], env=env)
        return 1

    # ファイルの締め日。日付として読めない行（例: 2026-12-32）は取り込まず警告するだけで、ここでは数えない
    readable = [r["date"] for r in all_recs if _is_date(r["date"])]
    report_date = max(readable) if readable else None
    print("weekly file as-of date: %s (%s曜) / matched rows: %d"
          % (report_date, _weekday(report_date), len(all_recs)))

    problems = []
    warnings = []
    notices = []
    skipped_seen = {}   # 締め日 -> 見送りの記録（Legacy と TFF で同じ日付なら注釈は1件にまとめる）

    def note_skipped(label, entries):
        for e in entries:
            print("  [intake/%s] %s の行 %d 件を取り込まない: %s" % (label, e["date"], e["rows"], e["reason"]))
            rec = skipped_seen.setdefault(e["date"], {"verdict": e["verdict"], "reason": e["reason"], "labels": []})
            rec["labels"].append(label)

    recs, skipped = filter_intake(all_recs)
    note_skipped("legacy", skipped)
    before = [sorted(usable_rows(read_symbol_csv(x["slug"])))[-1:] for x in SYMBOLS]
    before_latest = max((b[0] for b in before if b), default=None)   # 取り込み前の保存済みの最新
    changed = False
    missing_legacy = []
    if not recs:
        print("  取り込む行がありません（このファイルの締め日はすべて見送り）。保存済みデータはそのままです")
    for sym in (SYMBOLS if recs else []):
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
        tff_all = parse_tff_lines(tff_text, tff_codes)
        print("TFF file rows matched: %d" % len(tff_all))
        if not tff_all:
            problems.append("TFF週次ファイルから対象銘柄が1件も取れませんでした（パーサ異常の疑い）")
        tff_recs, tff_skipped = filter_intake(tff_all)
        note_skipped("tff", tff_skipped)
        for sym in (tff_syms if tff_recs else []):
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

    # 「保存済みのはずの水曜時点の分」の基準（公表予定表。範囲外なら None → 従来の日数基準）
    exp = expected_wed_asof(now_utc)

    def _age(latest_iso):
        """実行日(UTC) − 締め日（ファイルそのものの古さを見るときに使う）。"""
        if latest_iso is None:
            return None
        return (today - date.fromisoformat(latest_iso)).days

    def _stale(latest_iso, limit_days):
        """(鮮度異常か, 説明)。公表予定表の範囲内では「公表済みのはずの水曜時点の分で未取得の本数」が
        limit_days ÷ 7（切り上げ）回以上かで見る。金曜が祝日で公表予定が無い週は本数に入らない。
        範囲外では従来どおり 実行日 − 締め日 が limit_days を超えるか。"""
        n = missed_wed_releases(latest_iso, now_utc)
        age = _age(latest_iso)
        if n is not None:
            allowed = math.ceil(limit_days / 7.0)
            # 許容日数を伸ばしてある薄い銘柄（eurjpy: 550日）は、予定表の本数（表の期間の本数が上限）では
            # 届かない長さなので、従来の「実行日 − 締め日」も併用する。標準の14日は祝日の週で誤って赤くなるため併用しない。
            too_old = limit_days > STALE_AFTER_DAYS and age > limit_days
            return (n >= allowed or too_old), "未取得の公表%d回（%d回以上で異常）・%d日前（許容%d日）" % (n, allowed, age, limit_days)
        return age > limit_days, "%d日前（許容%d日）" % (age, limit_days)

    print("\n=== health ===")
    print("  trigger        : %s" % describe_trigger(schedule, kind, now_utc))
    if kind == "unknown":
        warnings.append("未登録の schedule '%s' で起動しました。取りこぼしの判定は行わず14日基準のみです。"
                        "scripts/weekly_update.py の RUN_KINDS に追加してください" % schedule)
    sched_msg = schedule_notice(now_utc)
    if sched_msg:
        print("  schedule table : %s" % sched_msg)
        warnings.append(sched_msg)
    for sp in schedule_problems():
        print("  schedule table : %s" % sp)
        warnings.append(sp)
    if report_date is None:
        print("  legacy as-of   : 読める締め日がありません（上の警告を参照）")
    else:
        age = _age(report_date)
        print("  legacy as-of   : %s (%s曜・%d days old)" % (report_date, _weekday(report_date), age))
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
    legacy_latest = []  # 各銘柄の最新の締め日（取りこぼしの判定で最大値を使う＝フィードの report_date_latest）
    for s in SYMBOLS:
        limit = s.get("max_stale_days", STALE_AFTER_DAYS)
        ds = sorted(usable_rows(read_symbol_csv(s["slug"])))
        if not ds:
            nodata_syms.append("%s(legacy)" % s["slug"])
        else:
            legacy_latest.append(ds[-1])
            bad, why = _stale(ds[-1], limit)
            if bad:
                stale_syms.append("%s(legacy:%s/%s)" % (s["slug"], ds[-1], why))
    tff_dates = []
    for s in tff_syms:
        limit = s.get("max_stale_days", STALE_AFTER_DAYS)
        ds = sorted(usable_rows(read_tff_csv(s["slug"])))
        tff_dates.append(ds[-1] if ds else None)
        if not ds:
            nodata_syms.append("%s(tff)" % s["slug"])
        else:
            bad, why = _stale(ds[-1], limit)
            if bad:
                stale_syms.append("%s(tff:%s/%s)" % (s["slug"], ds[-1], why))
    print("  tff as-of      : %s" % sorted(set(v for v in tff_dates if v)))
    thin = [s["slug"] for s in SYMBOLS if s.get("max_stale_days")]
    if thin:
        print("  thin symbols   : %s（長期欠測が正常。許容日数を個別設定）" % thin)
    if stale_syms:
        problems.append("許容日数を超えて更新されていない系列: %s" % ", ".join(stale_syms))
    if nodata_syms:
        problems.append("CSVが存在しない系列: %s（backfill-history の実行が必要）"
                        % ", ".join(nodata_syms))

    # --- 取り込まなかった行の記録（月曜時点の分・曜日が不明な締め日）---
    latest_stored = max(legacy_latest) if legacy_latest else None
    if skipped_seen:
        due = latest_due_release(now_utc)
        nxt = next_wed_release(now_utc)
        for d, e in sorted(skipped_seen.items()):
            line = "締め日 %s（%s曜）の行は取り込みませんでした（%s）。%s" % (
                d, _weekday(d), "・".join(e["labels"]), e["reason"])
            if e["verdict"] == SKIP_UNCERTAIN:
                if due:
                    line += "。公表予定表の直近の公表は %s" % fmt_release(due)
                warnings.append(line)
            else:
                notices.append(line)
        # 「それと分かる記録」: フィードの最新は前の水曜時点の分のまま、次の公表はいつか
        # （同じ実行で別の行を取り込んだ場合は「据え置き」と書かない）
        if latest_stored == before_latest:
            carried = ("Legacy（フィードの report_date_latest）の最新は保存済みの水曜時点の分（締め日 %s）のまま据え置き"
                       % latest_stored)
        else:
            carried = ("この実行で一部の行（最新 %s）は取り込んだ。上記の締め日の行だけ取り込んでいない"
                       % latest_stored)
        if exp and latest_stored and date.fromisoformat(latest_stored) < exp[0]:
            # 公表済みのはずの水曜時点の分がまだ取れていない（次の公表を待つ話ではなく、取りこぼしの疑い）
            carried += ("。ただし公表予定表では %s に公表済みのはずの水曜時点の分（締め日 %s）が未取得"
                        % (fmt_release(exp[1]), exp[0]))
        elif nxt:
            carried += "。次の水曜時点の分の公表予定: %s（締め日 %s）" % (fmt_release(nxt), wed_asof_of(nxt))
        notices.append(carried)
        print("  intake         : 取り込まなかった締め日 %s" % sorted(skipped_seen))
        print("  carried over   : %s" % carried)
    else:
        print("  intake         : 取り込み対象のファイル（締め日 %s）" % (report_date or "なし"))

    # --- 火曜系の回: 公表済みのはずの水曜時点の分を取れているか ---
    # 14日基準だけだと、金曜公表を1回取りこぼしても（遅れ7日）14日に届かず気づけない。
    # 火曜系の回は、予定表の最新の水曜時点の分より保存済みが古ければ取りこぼしとみなす。
    # 最後の回だけ run を赤くする（途中の回は CDN が遅れているだけのことがあるため注釈のみ）。
    if exp:
        print("  expected       : 公表済みのはずの水曜時点の分 = 締め日 %s（%s 公表）" % (exp[0], fmt_release(exp[1])))
    tff_valid = [v for v in tff_dates if v]
    checks = [("Legacy", latest_stored)]
    if tff_syms and tff_valid:
        checks.append(("TFF", max(tff_valid)))      # Legacyだけ新しくTFFが古い（取りこぼし）を見逃さない
    for label, latest in checks:
        level, msg = missed_week_check(kind, now_utc, latest, label)
        print("  missed check   : [%s] %s" % (level, msg))
        if level == "degraded":
            problems.append(msg)
        elif level == "warning":
            warnings.append(msg)
        elif level == "n/a":
            break           # この回は判定しない（Legacy と TFF で同じ行を2回出さない）

    print("  RESULT: %s" % ("DEGRADED" if problems else "OK"))
    for p in problems:
        print("    - %s" % p)
    for w in warnings:
        print("    (notice) %s" % w)
    for n in notices:
        print("    (note) %s" % n)
    _emit(problems, warnings, env, notices)
    return 0


if __name__ == "__main__":
    sys.exit(main())
