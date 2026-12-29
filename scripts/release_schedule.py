# -*- coding: utf-8 -*-
"""CFTC COT の公表予定表と、「水曜時点の分だけを使う」規則（週2回公表への対応）。

背景（CFTC 公式で確認済み・2026-12-19。docs/SPEC.md §15）:
  2026-12-16 から COT は週2回公表になった。どちらも米東部時間 15:30。
    水曜公表 = 前の月曜時点の分 ／ 金曜公表 = 前の水曜時点の分
  （公式: https://www.cftc.gov/PressRoom/PressReleases/9336-26 と下記の公表予定表ページ）
  公表日は祝日で1〜2日繰り下がることがある（予定表の * 印。月曜に繰り下がった金曜公表が実例）。
  過去（週1回の時代）には、祝日の週に**締め日そのもの**が月曜などへ前倒しされた例もある
  （2008-12-22・2009-11-09・2020-12-21 ほか。data/csv の締め日。docs/SPEC.md §15-3）。水曜以外の締め日が来る可能性は残る。

オーナー決定（2026-12-19）:
  記事の「建玉の週の動き」には、金曜公表の「水曜時点」の分だけを使い、前の週の水曜と比べる。
  月曜時点の分（水曜公表）は latest / prev / weekly_move のどれにも使わない。
  → 取り込むのは「締め日が水曜」の行だけ。月曜は取り込まない。それ以外の曜日（祝日ずれの
    可能性）は、月曜分か水曜分か断定できないので**取り込まず警告**する（誤った週を黙って
    混ぜるより、取りこぼしとして表に出すほうが安全）。
  週2回公表の前（締め日が 2026-12-14 より前）の行は従来どおり（火曜締め。祝日で月・水にずれた
  週を含む）すべて取り込む。

この表の使い道は2つだけ（どちらも「判定の根拠」であって、データの中身には触れない）:
  1. 鮮度の判定: 「公表済みのはずの水曜時点の分」がまだ保存されていないかを見る
     （金曜公表が無い週に誤って赤くしない・金曜公表を取りこぼした週はちゃんと赤くする）。
  2. coverage.contiguous: 公表予定が無かった週による14日の穴を「欠測」と数えない。
"""

import unicodedata
from collections import namedtuple
from datetime import date, datetime, timedelta, timezone

SCHEDULE_URL = "https://www.cftc.gov/MarketReports/CommitmentsofTraders/ReleaseSchedule/index.htm"
SCHEDULE_VERIFIED_ON = "2026-12-19"

# 週2回公表の初回（2026-12-16 公表分）の締め日と公表日。
SEMIWEEKLY_FIRST_ASOF = date(2026, 12, 14)
SEMIWEEKLY_FIRST_RELEASE = date(2026, 12, 16)

# 公表日の「実際にファイルが取れる」とみなす時刻（UTC）。公表は米東部 15:30 =
# UTC 20:30（冬）／19:30（夏）。実測では 2026-12-18 の deafut.txt が 15:27 ET に更新されていた。
# 夏冬どちらでも確実に過ぎている 21:00 UTC を使う。
RELEASE_READY_UTC_HOUR = 21

# 公式の「公表予定表」ページ（Release Schedule）の Dates 欄を月ごとにそのまま転記したもの。
# * は公式の注記 "Delayed release date due to a Federal holiday."（公表日の繰り下げ）。
# 公式は "a tentative schedule of releases through 2027"（暫定・2027年末まで）と書いている。
# → 2028年分は公式ページに載ったら追記すること（残り60日を切ると health に注意が出る）。
# 書式: 1行1か月「YYYY-MM  日 日* 日 …」。# 以降はコメント。全角の数字・＊も読める。
#   読めない行・日付や重複は**飛ばして** health に警告を出す（表の書き間違いで週次更新が止まらないように。
#   飛ばした分は判定に使われないので、警告が出たら公式ページと見比べて直すこと）。
_SCHEDULE_TEXT = """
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

# series: "legacy"=週1回の時代の金曜公表（火曜締め）／"mon"=水曜公表（月曜時点の分）／
#         "wed"=金曜公表（水曜時点の分）。祝日で月・火に繰り下がった金曜公表も "wed"。
#         木曜に繰り下がった水曜公表は "mon"。想定外の型は "other"（判定には使わない）。
Release = namedtuple("Release", "date delayed series")

WEEKDAY_JA = "月火水木金土日"


def _parse_schedule_ex(text):
    """表の文字列 → (Release のリスト（日付順・重複なし）, 読めなかった箇所のメッセージ)。例外は投げない。"""
    found, problems = {}, []
    for no, raw in enumerate(text.splitlines(), 1):
        line = unicodedata.normalize("NFKC", raw).split("#", 1)[0].strip()
        if not line:
            continue
        try:
            ym, *days = line.split()
            year, month = (int(x) for x in ym.split("-"))
            date(year, month, 1)
        except (ValueError, TypeError, OverflowError):   # OverflowError = 数がつながった等の大きすぎる数
            problems.append("公表予定表の%d行目「%s」は「YYYY-MM  日 日* …」の形で読めないため飛ばしました" % (no, raw.strip()))
            continue
        for tok in days:
            try:
                delayed = tok.endswith("*")
                d = date(year, month, int(tok.rstrip("*")))
            except (ValueError, OverflowError):
                problems.append("公表予定表の%d行目の「%s」は%d年%d月の日付として読めないため飛ばしました" % (no, tok, year, month))
                continue
            if d in found:
                problems.append("公表予定表に %s が重複しています（1本として数えます）" % d)
                continue
            found[d] = Release(d, delayed, _series_of(d, delayed))
    return sorted(found.values()), problems


def _parse_schedule(text):
    return _parse_schedule_ex(text)[0]


def _series_of(d, delayed):
    if d < SEMIWEEKLY_FIRST_RELEASE:
        return "legacy"
    wd = d.weekday()
    if not delayed:
        if wd == 2:
            return "mon"
        if wd == 4:
            return "wed"
    else:
        if wd in (0, 1):
            return "wed"      # 金曜公表が月曜（または火曜）に繰り下がった
        if wd == 3:
            return "mon"      # 水曜公表が木曜に繰り下がった
    # 想定外の型。import 時に例外にすると、表を直した瞬間に週次更新ごと止まる（Web UI で表を直す運用のため）。
    # 取り込みや鮮度の判定には使わず（"other"）、health に警告を出す（schedule_problems）。
    return "other"


RELEASES, PARSE_PROBLEMS = _parse_schedule_ex(_SCHEDULE_TEXT)
FIRST_RELEASE = RELEASES[0].date if RELEASES else None
LAST_RELEASE = RELEASES[-1].date if RELEASES else None


def fmt_release(r):
    return "%s(%s)%s" % (r.date.isoformat(), WEEKDAY_JA[r.date.weekday()], "*" if r.delayed else "")


def release_ready_utc(d):
    """公表日 d の公表データが取れるはずの時刻（UTC）。"""
    return datetime(d.year, d.month, d.day, RELEASE_READY_UTC_HOUR, 0, tzinfo=timezone.utc)


def wed_asof_of(release):
    """金曜公表（水曜時点の分）の締め日 = 公表日の直前の水曜。"""
    return release.date - timedelta(days=(release.date.weekday() - 2) % 7)


def schedule_covers(now_utc):
    """予定表が now_utc をカバーしているか（最初の公表日 〜 最後の公表日の終わり）。"""
    if FIRST_RELEASE is None or LAST_RELEASE is None:
        return False
    return release_ready_utc(FIRST_RELEASE) <= now_utc <= release_ready_utc(LAST_RELEASE)


def expected_wed_asof(now_utc):
    """now_utc 時点で、公表済みのはずの「水曜時点の分」の最新。
    戻り値 (締め日 date, 公表 Release)。予定表の範囲外・まだ1本も無いときは None。"""
    if not schedule_covers(now_utc):
        return None
    due = [r for r in RELEASES
           if r.series == "wed" and release_ready_utc(r.date) <= now_utc]
    if not due:
        return None
    r = max(due, key=lambda x: x.date)
    return wed_asof_of(r), r


def next_wed_release(now_utc):
    """now_utc より後の、次の「水曜時点の分」の公表（Release）。無ければ None。"""
    later = [r for r in RELEASES
             if r.series == "wed" and release_ready_utc(r.date) > now_utc]
    return min(later, key=lambda x: x.date) if later else None


def latest_due_release(now_utc):
    """now_utc 時点で公表済みのはずの最新の公表（種別を問わない。警告文の手がかり用）。"""
    due = [r for r in RELEASES if release_ready_utc(r.date) <= now_utc]
    return max(due, key=lambda x: x.date) if due else None


FORMAT_HINT = "書式は1行1か月「2028-01  03* 05 07 …」（* は祝日で繰り下がった日。半角でも全角でも可）"


def schedule_notice(now_utc):
    """予定表の期限が近い／切れたときのメッセージ（無ければ None）。health の注意に使う。"""
    if LAST_RELEASE is None:
        return ("公表予定表が空です（読めた行がありません）。公式ページ（%s）を見て scripts/release_schedule.py を直してください。"
                "それまで鮮度は14日基準だけで判定します。%s" % (SCHEDULE_URL, FORMAT_HINT))
    if now_utc > release_ready_utc(LAST_RELEASE):
        return ("公表予定表の登録が %s で終わっています。公式ページ（%s）で新しい予定を確認し、"
                "scripts/release_schedule.py に追記してください。それまで鮮度は14日基準だけで判定します。%s"
                % (LAST_RELEASE, SCHEDULE_URL, FORMAT_HINT))
    if now_utc > release_ready_utc(LAST_RELEASE) - timedelta(days=60):
        return ("公表予定表の登録は %s までです（残り60日未満）。公式ページ（%s）で次の予定を確認し、"
                "scripts/release_schedule.py に追記してください。%s" % (LAST_RELEASE, SCHEDULE_URL, FORMAT_HINT))
    return None


def schedule_problems():
    """予定表そのものの不整合（health の警告用）。無ければ空リスト。

    ・読めなかった行・日付、重複は飛ばしている（表の書き間違い。PARSE_PROBLEMS）。
    ・想定外の型の日付（"other"）は判定に使われない。
    ・月曜以外に繰り下がった金曜公表があると、月曜夜〜火曜朝の cron（火曜系）では拾えない週になる。
    """
    out = list(PARSE_PROBLEMS)
    for r in RELEASES:
        if r.series == "other":
            out.append("公表予定表の %s は想定した型（水・金／繰り下げの月・火・木）でないため判定に使っていません。"
                       "公式ページと照らして scripts/release_schedule.py を見直してください" % fmt_release(r))
        elif r.series == "wed" and r.delayed and r.date.weekday() != 0:
            out.append("公表予定表に月曜以外へ繰り下がった金曜公表 %s があります。月曜夜〜火曜朝の cron では拾えない"
                       "ので、weekly.yml の cron の時間帯を見直してください" % fmt_release(r))
    return out


def missed_wed_releases(latest_iso, now_utc):
    """保存済みの最新（latest_iso）より新しい締め日の「水曜時点の分」で、now_utc までに公表済みのはずの
    ものの本数。予定表の範囲外なら None。金曜公表の無い週は本数に入らない（鮮度の判定用）。"""
    if not schedule_covers(now_utc):
        return None
    latest = date.fromisoformat(latest_iso)
    return sum(1 for r in RELEASES
               if r.series == "wed" and release_ready_utc(r.date) <= now_utc and wed_asof_of(r) > latest)


# ---------------------------------------------------------------------------
# 取り込みの選別（週次・バックフィル共通）
# ---------------------------------------------------------------------------
USE = "use"
SKIP_MONDAY = "skip_monday"        # 月曜時点の分: 取り込まない（想定内。注釈だけ）
SKIP_UNCERTAIN = "skip_uncertain"  # 水曜でも月曜でもない曜日: 取り込まず警告


def classify_asof(date_iso):
    """締め日（YYYY-MM-DD）→ (判定, 理由)。"""
    try:
        d = date.fromisoformat(date_iso)
    except ValueError:
        return SKIP_UNCERTAIN, "締め日 %r は日付として解釈できないため取り込みません（要確認）" % (date_iso,)
    if d < SEMIWEEKLY_FIRST_ASOF:
        return USE, "週1回公表の時代（火曜締め。祝日で月・水にずれた週を含む）"
    wd = d.weekday()
    if wd == 2:
        return USE, "水曜時点の分（金曜公表）"
    if wd == 0:
        return SKIP_MONDAY, "月曜時点の分のため取り込まない（水曜時点の分だけを使う決まり）"
    return SKIP_UNCERTAIN, (
        "締め日 %s は%s曜です。水曜でも月曜でもなく、祝日で締め日がずれた「水曜時点の分」か"
        "「月曜時点の分」か断定できないため取り込みません（要確認）" % (date_iso, WEEKDAY_JA[wd]))


def filter_intake(recs):
    """パース済みの行（dict に "date" を持つ）を、取り込む行と見送る行に分ける。

    戻り値 (kept, skipped)。skipped は日付ごとに1件の dict
      {"date", "verdict", "reason", "rows"}（日付の昇順）。
    """
    kept, by_date = [], {}
    for r in recs:
        verdict, reason = classify_asof(r["date"])
        if verdict == USE:
            kept.append(r)
            continue
        e = by_date.setdefault(r["date"], {"date": r["date"], "verdict": verdict,
                                           "reason": reason, "rows": 0})
        e["rows"] += 1
    return kept, [by_date[k] for k in sorted(by_date)]


def gap_explained_by_schedule(a_iso, b_iso):
    """保存済みの隣り合う2行（a < b）の間の穴が、公表予定表だけで説明できるか。

    説明できる = a が週2回公表の時代の水曜時点の行で、間にある水曜のどれについても
    「その水曜時点の分の公表予定」が予定表に無い（例: 2026-12-16 → 2026-12-30。12/23 分は予定表に無い）。
    予定表に載っている週が抜けている穴・週1回の時代の穴は説明できない（欠測として数える）。
    """
    a, b = date.fromisoformat(a_iso), date.fromisoformat(b_iso)
    if a < SEMIWEEKLY_FIRST_ASOF or a.weekday() != 2 or b <= a:
        return False
    scheduled = {wed_asof_of(r) for r in RELEASES if r.series == "wed"}
    if not scheduled:
        return False
    last_known = max(scheduled)
    w = a + timedelta(days=7)
    while w < b:
        if w in scheduled or w > last_known:
            return False       # 予定があるのに無い、または予定表の範囲外 → 説明できない
        w += timedelta(days=7)
    return True
