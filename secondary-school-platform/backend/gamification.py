"""Gamification: XP/levels/streaks, badges, privacy-safe leaderboards,
daily challenge, 1v1 async battles, exam countdowns + predicted score,
and referral free-week credits.

Storage follows the test_centre.py pattern: Postgres when DATABASE_URL is
set (migration 027), in-memory dicts for demo/tests otherwise.

XP rules (idempotent ledger, UNIQUE(student, source, source_ref)):
  finished test-centre attempt: 10/correct + 20 completion (+30 perfect)
  daily challenge:              10/correct + 20 completion (+30 perfect)
  battle:                       win 100, draw 40 each, loss 20
  daily activity ping:          5, once per day
Level n needs 100*(n-1)^2 XP. Streaks/dates use Africa/Lagos days.
Leaderboard identity: initials only by default; display name only when
the student opts in. Email/photo are never exposed.
Referral credits are a counter only - no payment/entitlement is touched.
"""
import hashlib
import math
import os
import random
import secrets
import threading
import uuid
from datetime import date, datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
    _LAGOS = ZoneInfo("Africa/Lagos")
except Exception:  # pragma: no cover
    _LAGOS = timezone(timedelta(hours=1))

LABEL = "Original practice questions in exam style — not JAMB/WAEC past questions."
DAILY_QUESTIONS = 10
BATTLE_QUESTIONS = 10
BATTLE_TTL_DAYS = 7
_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no I/L/O/0/1 confusion
LEVEL_TITLES = ["Novice", "Explorer", "Learner", "Achiever", "Star",
                "Champion", "Scholar", "Master", "Grand Master", "Legend"]
# Estimated season defaults only; override via env or exam_countdown_config.
_COUNTDOWN_DEFAULTS = {"JAMB": (4, 15), "WAEC": (5, 4)}


class GamificationError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def today():
    return datetime.now(_LAGOS).date()


def _db():
    return bool(os.environ.get("DATABASE_URL"))


def _conn():
    from database import connection
    return connection()


def level_for_xp(xp):
    level = int(math.sqrt(max(0, xp) / 100)) + 1
    floor = 100 * (level - 1) ** 2
    nxt = 100 * level ** 2
    return {"level": level,
            "title": LEVEL_TITLES[min(level - 1, len(LEVEL_TITLES) - 1)],
            "xp": xp, "xp_into_level": xp - floor,
            "xp_for_next_level": nxt - floor, "next_level_at": nxt}


def initials(display_name):
    parts = [p for p in str(display_name or "").replace(".", " ").split() if p]
    if not parts:
        return "S."
    return " ".join(p[0].upper() + "." for p in parts[:2])


def _new_code(prefix=""):
    return prefix + "".join(secrets.choice(_CODE_ALPHABET) for _ in range(6))


# --- in-memory fallback (demo/tests, mirrors test_centre._memory) ----------
_mem = {"profiles": {}, "xp": [], "activity": {}, "daily": {},
        "battles": {}, "names": {}}
_lock = threading.Lock()


def reset_memory():
    """Test helper: clear in-memory state."""
    with _lock:
        for value in _mem.values():
            value.clear()


def _remember_identity(student_id, display_name=None, class_level=None):
    if _db() or not student_id:
        return
    with _lock:
        row = _mem["names"].setdefault(str(student_id), {})
        if display_name:
            row["display_name"] = display_name
        if class_level in ("JSS1","JSS2","JSS3","SS1", "SS2", "SS3"):
            row["class_level"] = class_level


def ensure_profile(student_id, display_name=None, class_level=None):
    """Create the student's gamification profile (+referral code) if absent."""
    if not student_id:
        raise GamificationError("Sign in first, your padi, so we can save your XP, streaks and badges.", 401)
    _remember_identity(student_id, display_name, class_level)
    if _db():
        with _conn() as conn:
            row = conn.execute(
                "SELECT * FROM gamification_profiles WHERE student_id=%s",
                (student_id,)).fetchone()
            if row:
                return _profile_public(dict(row))
            for _ in range(5):  # referral-code collision retry
                try:
                    row = conn.execute(
                        """INSERT INTO gamification_profiles
                           (student_id, referral_code) VALUES (%s,%s)
                           ON CONFLICT (student_id) DO NOTHING RETURNING *""",
                        (student_id, _new_code("TT-"))).fetchone()
                except Exception:
                    conn.rollback()
                    continue
                if row:
                    return _profile_public(dict(row))
                row = conn.execute(
                    "SELECT * FROM gamification_profiles WHERE student_id=%s",
                    (student_id,)).fetchone()
                if row:
                    return _profile_public(dict(row))
        raise GamificationError("Could not create profile.", 503)
    with _lock:
        profile = _mem["profiles"].get(str(student_id))
        if not profile:
            codes = {p["referral_code"] for p in _mem["profiles"].values()}
            code = _new_code("TT-")
            while code in codes:
                code = _new_code("TT-")
            profile = {"student_id": str(student_id),
                       "leaderboard_opt_in": False, "referral_code": code,
                       "referred_by": None, "referral_claimed_at": None,
                       "free_week_credits": 0}
            _mem["profiles"][str(student_id)] = profile
        return _profile_public(dict(profile))


def _profile_public(p):
    return {"leaderboard_opt_in": bool(p.get("leaderboard_opt_in")),
            "referral_code": p.get("referral_code"),
            "free_week_credits": int(p.get("free_week_credits") or 0),
            "referral_claimed": p.get("referral_claimed_at") is not None}


def _get_profile_row(student_id):
    ensure_profile(student_id)
    if _db():
        with _conn() as conn:
            return dict(conn.execute(
                "SELECT * FROM gamification_profiles WHERE student_id=%s",
                (student_id,)).fetchone())
    with _lock:
        return dict(_mem["profiles"][str(student_id)])


def set_leaderboard_opt_in(student_id, opt_in):
    ensure_profile(student_id)
    if _db():
        with _conn() as conn:
            conn.execute(
                """UPDATE gamification_profiles
                   SET leaderboard_opt_in=%s, updated_at=now()
                   WHERE student_id=%s""", (bool(opt_in), student_id))
    else:
        with _lock:
            _mem["profiles"][str(student_id)]["leaderboard_opt_in"] = bool(opt_in)
    return {"leaderboard_opt_in": bool(opt_in),
            "message": ("Your display name now shows on leaderboards - let them see who is climbing, your padi!"
                        if opt_in else
                        "You now appear on leaderboards as initials only. Your privacy, your choice - no wahala.")}


# --- XP ledger + daily activity --------------------------------------------
def award_xp(student_id, source, source_ref, xp, on=None):
    """Idempotent award; returns XP actually granted (0 if already given)."""
    if xp <= 0:
        return 0
    ensure_profile(student_id)
    day = on or today()
    if _db():
        with _conn() as conn:
            row = conn.execute(
                """INSERT INTO xp_events
                   (id,student_id,source,source_ref,xp,activity_date)
                   VALUES (%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (student_id,source,source_ref) DO NOTHING
                   RETURNING xp""",
                (str(uuid.uuid4()), student_id, source, str(source_ref),
                 int(xp), day)).fetchone()
            if not row:
                return 0
            conn.execute(
                """INSERT INTO daily_activity
                   (student_id,activity_date,xp_earned,events)
                   VALUES (%s,%s,%s,1)
                   ON CONFLICT (student_id,activity_date) DO UPDATE SET
                     xp_earned=daily_activity.xp_earned+EXCLUDED.xp_earned,
                     events=daily_activity.events+1""",
                (student_id, day, int(xp)))
        return int(xp)
    with _lock:
        key = (str(student_id), source, str(source_ref))
        if any((e["student_id"], e["source"], e["source_ref"]) == key
               for e in _mem["xp"]):
            return 0
        _mem["xp"].append({"student_id": str(student_id), "source": source,
                           "source_ref": str(source_ref), "xp": int(xp),
                           "activity_date": day})
        act = _mem["activity"].setdefault(
            (str(student_id), day), {"xp_earned": 0, "events": 0})
        act["xp_earned"] += int(xp)
        act["events"] += 1
    return int(xp)


def record_daily_activity(student_id):
    """5 XP once a day for showing up / studying (streak builder)."""
    granted = award_xp(student_id, "daily_activity", today().isoformat(), 5)
    return {"xp_awarded": granted, "already_recorded": granted == 0,
            "streak": streak(student_id)}


def total_xp(student_id):
    if _db():
        with _conn() as conn:
            row = conn.execute(
                "SELECT COALESCE(SUM(xp),0) AS xp FROM xp_events "
                "WHERE student_id=%s", (student_id,)).fetchone()
        return int(row["xp"])
    with _lock:
        return sum(e["xp"] for e in _mem["xp"]
                   if e["student_id"] == str(student_id))


def _activity_dates(student_id):
    dates = set()
    if _db():
        with _conn() as conn:
            rows = conn.execute(
                "SELECT activity_date FROM daily_activity WHERE student_id=%s",
                (student_id,)).fetchall()
            rows += conn.execute(
                """SELECT DISTINCT (submitted_at AT TIME ZONE 'Africa/Lagos')::date
                     AS activity_date FROM test_centre_attempts
                   WHERE student_id=%s AND submitted_at IS NOT NULL""",
                (student_id,)).fetchall()
        return {r["activity_date"] for r in rows if r["activity_date"]}
    with _lock:
        dates = {d for (sid, d) in _mem["activity"] if sid == str(student_id)}
    import test_centre
    for a in list(test_centre._memory.values()):
        if str(a.get("student_id")) == str(student_id) and a.get("submitted_at"):
            dates.add(_as_date(a["submitted_at"]))
    return dates


def _as_date(value):
    if isinstance(value, datetime):
        return value.astimezone(_LAGOS).date()
    if isinstance(value, date):
        return value
    return datetime.fromisoformat(str(value)).astimezone(_LAGOS).date()


def streak(student_id, on=None):
    dates = _activity_dates(student_id)
    day = on or today()
    current, cursor = 0, day if day in dates else day - timedelta(days=1)
    while cursor in dates:
        current += 1
        cursor -= timedelta(days=1)
    longest = run = 0
    previous = None
    for d in sorted(dates):
        run = run + 1 if previous and (d - previous).days == 1 else 1
        longest, previous = max(longest, run), d
    return {"current_streak": current, "longest_streak": longest,
            "active_today": day in dates, "active_days": len(dates)}


def recent_activity(student_id, days=7):
    start = today() - timedelta(days=days - 1)
    by_day = {}
    if _db():
        with _conn() as conn:
            rows = conn.execute(
                """SELECT activity_date, xp_earned FROM daily_activity
                   WHERE student_id=%s AND activity_date>=%s""",
                (student_id, start)).fetchall()
        by_day = {r["activity_date"]: int(r["xp_earned"]) for r in rows}
    else:
        with _lock:
            by_day = {d: v["xp_earned"] for (sid, d), v in
                      _mem["activity"].items()
                      if sid == str(student_id) and d >= start}
    return [{"date": (start + timedelta(days=i)).isoformat(),
             "xp": by_day.get(start + timedelta(days=i), 0)}
            for i in range(days)]


# --- sync XP from finished test-centre attempts -----------------------------
def _attempt_xp(score, total):
    xp = 10 * int(score or 0) + 20
    if total and int(score or 0) == int(total):
        xp += 30
    return xp


def sync_attempt_xp(student_id=None):
    """Award XP for finished test-centre attempts not yet in the ledger.
    With student_id=None syncs everyone (leaderboard freshness)."""
    granted = 0
    if _db():
        where = "AND student_id=%s" if student_id else ""
        params = (student_id,) if student_id else ()
        with _conn() as conn:
            # Profiles must exist for FK; create for attempt owners first.
            conn.execute(
                f"""INSERT INTO gamification_profiles (student_id, referral_code)
                    SELECT DISTINCT student_id,
                           'TT-' || upper(substr(md5(student_id::text),1,6))
                    FROM test_centre_attempts
                    WHERE student_id IS NOT NULL AND score IS NOT NULL {where}
                    ON CONFLICT DO NOTHING""", params)
            rows = conn.execute(
                f"""INSERT INTO xp_events
                      (id,student_id,source,source_ref,xp,activity_date)
                    SELECT gen_random_uuid(), student_id, 'test_centre',
                           id::text,
                           10*score + 20 + CASE WHEN score=total THEN 30 ELSE 0 END,
                           (COALESCE(submitted_at, now())
                             AT TIME ZONE 'Africa/Lagos')::date
                    FROM test_centre_attempts
                    WHERE student_id IS NOT NULL AND score IS NOT NULL {where}
                    ON CONFLICT (student_id,source,source_ref) DO NOTHING
                    RETURNING student_id, xp, activity_date""", params).fetchall()
            for r in rows:
                granted += int(r["xp"])
                conn.execute(
                    """INSERT INTO daily_activity
                         (student_id,activity_date,xp_earned,events)
                       VALUES (%s,%s,%s,1)
                       ON CONFLICT (student_id,activity_date) DO UPDATE SET
                         xp_earned=daily_activity.xp_earned+EXCLUDED.xp_earned,
                         events=daily_activity.events+1""",
                    (r["student_id"], r["activity_date"], int(r["xp"])))
        return granted
    import test_centre
    for a in list(test_centre._memory.values()):
        if a.get("score") is None or not a.get("student_id"):
            continue
        if student_id and str(a["student_id"]) != str(student_id):
            continue
        granted += award_xp(a["student_id"], "test_centre", a["id"],
                            _attempt_xp(a["score"], a["total"]),
                            on=_as_date(a["submitted_at"])
                            if a.get("submitted_at") else today())
    return granted


def _finished_attempts(student_id):
    """[{exam, subject_slug, score, total, submitted_at}] for one student."""
    if _db():
        with _conn() as conn:
            rows = conn.execute(
                """SELECT exam,subject_slug,score,total,submitted_at
                   FROM test_centre_attempts
                   WHERE student_id=%s AND score IS NOT NULL
                   ORDER BY submitted_at""", (student_id,)).fetchall()
        return [dict(r) for r in rows]
    import test_centre
    items = [dict(a) for a in test_centre._memory.values()
             if str(a.get("student_id")) == str(student_id)
             and a.get("score") is not None]
    items.sort(key=lambda a: str(a.get("submitted_at")))
    return items


# --- badges (computed) -------------------------------------------------------
def _battle_stats(student_id):
    wins = played = 0
    if _db():
        with _conn() as conn:
            row = conn.execute(
                """SELECT COUNT(*) AS played,
                          COUNT(*) FILTER (WHERE winner_id=%s) AS wins
                   FROM battles WHERE status='finished'
                     AND (creator_id=%s OR opponent_id=%s)""",
                (student_id, student_id, student_id)).fetchone()
        return int(row["played"]), int(row["wins"])
    with _lock:
        for b in _mem["battles"].values():
            if b["status"] == "finished" and str(student_id) in (
                    str(b["creator_id"]), str(b.get("opponent_id"))):
                played += 1
                wins += 1 if str(b.get("winner_id")) == str(student_id) else 0
    return played, wins


def _daily_done_count(student_id):
    if _db():
        with _conn() as conn:
            return int(conn.execute(
                "SELECT COUNT(*) AS n FROM daily_challenge_attempts "
                "WHERE student_id=%s AND status='submitted'",
                (student_id,)).fetchone()["n"])
    with _lock:
        return sum(1 for (sid, _), a in _mem["daily"].items()
                   if sid == str(student_id) and a["status"] == "submitted")


def badges(student_id, xp=None, attempts=None, streak_info=None):
    xp = total_xp(student_id) if xp is None else xp
    attempts = _finished_attempts(student_id) if attempts is None else attempts
    streak_info = streak(student_id) if streak_info is None else streak_info
    played, wins = _battle_stats(student_id)
    daily = _daily_done_count(student_id)
    perfect = sum(1 for a in attempts
                  if a.get("total") and a.get("score") == a["total"])
    subjects = {}
    for a in attempts:
        if a.get("total"):
            s = subjects.setdefault(a["subject_slug"], [0, 0, 0])
            s[0] += a["score"]; s[1] += a["total"]; s[2] += 1
    star = any(n >= 3 and tot and sc / tot >= 0.8
               for sc, tot, n in subjects.values())
    defs = [
        ("first_test", "First Steps", "Finish your first test - every champion started with one",
         len(attempts), 1),
        ("perfect_score", "Perfect Score", "Score 100% in a test - clean sheet, well done!", perfect, 1),
        ("tests_10", "Test Regular", "Finish 10 tests - small small, you are building a habit", len(attempts), 10),
        ("tests_50", "Test Machine", "Finish 50 tests - exam fear has nothing on you now", len(attempts), 50),
        ("subject_star", "Subject Star",
         "Average 80%+ over 3+ tests in one subject - that subject is becoming your strength", 1 if star else 0, 1),
        ("streak_3", "On Fire", "3-day study streak - consistency beats cramming",
         streak_info["longest_streak"], 3),
        ("streak_7", "Week Warrior", "7-day study streak - one full week of showing up",
         streak_info["longest_streak"], 7),
        ("streak_30", "Unstoppable", "30-day study streak - your parents will be proud of this discipline",
         streak_info["longest_streak"], 30),
        ("xp_500", "Rising Star", "Earn 500 XP - you are on your way up", xp, 500),
        ("xp_2000", "XP Hunter", "Earn 2,000 XP - keep hunting, your padi", xp, 2000),
        ("xp_5000", "XP Legend", "Earn 5,000 XP - legend status, earned not given", xp, 5000),
        ("daily_first", "Daily Challenger", "Finish a daily challenge - today is already a win",
         daily, 1),
        ("daily_7", "Daily Devotee", "Finish 7 daily challenges - one week of daily effort", daily, 7),
        ("battle_first_win", "Battle Winner", "Win a 1v1 battle - first victory, sweet feeling!", wins, 1),
        ("battle_5_wins", "Battle Champion", "Win 5 battles - champion level, keep going", wins, 5),
    ]
    return [{"id": i, "name": n, "description": d, "progress": min(p, t),
             "target": t, "earned": p >= t} for i, n, d, p, t in defs]


# --- predicted score + countdowns -------------------------------------------
def _waec_grade(pct):
    for cut, grade in [(75, "A1"), (70, "B2"), (65, "B3"), (60, "C4"),
                       (55, "C5"), (50, "C6"), (45, "D7"), (40, "E8")]:
        if pct >= cut:
            return grade
    return "F9"


def predicted_scores(student_id, attempts=None):
    attempts = _finished_attempts(student_id) if attempts is None else attempts
    out = {}
    for exam in ("JAMB", "WAEC"):
        rows = [a for a in attempts if a.get("exam") == exam and a.get("total")]
        if not rows:
            out[exam] = {"exam": exam, "predicted": None,
                         "basis_attempts": 0,
                         "message": "Take a {} TEST, your padi, and we will "
                                    "show you a predicted score - so you know "
                                    "where you stand and what to fix before "
                                    "the real day.".format(exam)}
            continue
        # Recency-weighted average percentage (latest attempt weighs most).
        num = den = 0.0
        for i, a in enumerate(rows):
            w = 1 + i / max(1, len(rows))
            num += w * 100 * a["score"] / a["total"]
            den += w
        pct = num / den
        entry = {"exam": exam, "basis_attempts": len(rows),
                 "average_percentage": round(pct, 1),
                 "confidence": ("high" if len(rows) >= 8 else
                                "medium" if len(rows) >= 3 else "low"),
                 "note": "This is an estimate from your practice tests only - "
                         "not a guarantee. The more you practise, the clearer "
                         "the picture; your effort is what moves the score."}
        if exam == "JAMB":
            entry["predicted"] = round(pct * 4)
            entry["predicted_out_of"] = 400
        else:
            entry["predicted"] = _waec_grade(pct)
            entry["predicted_out_of"] = "A1-F9 grade"
        out[exam] = entry
    return out


def countdowns(on=None):
    day = on or today()
    configured = {}
    if _db():
        try:
            with _conn() as conn:
                for r in conn.execute(
                        "SELECT exam,exam_date,label FROM "
                        "exam_countdown_config").fetchall():
                    configured[r["exam"]] = (r["exam_date"], r["label"])
        except Exception:
            configured = {}
    out = []
    for exam in ("JAMB", "WAEC"):
        env = os.environ.get(exam + "_EXAM_DATE", "").strip()
        if env:
            try:
                target, source = date.fromisoformat(env), "configured"
                label = "{} exam date - we are counting down with you".format(exam)
            except ValueError:
                target, source, label = None, None, None
        elif exam in configured:
            target, label = configured[exam]
            source = "configured"
        else:
            target = source = label = None
        if target is None:
            month, dom = _COUNTDOWN_DEFAULTS[exam]
            target = date(day.year, month, dom)
            if target < day:
                target = date(day.year + 1, month, dom)
            source = "estimated_default"
            label = ("Estimated {} season - official date to be confirmed; "
                     "start preparing small small now".format(exam))
        out.append({"exam": exam, "date": target.isoformat(),
                    "days_remaining": (target - day).days,
                    "label": label, "source": source})
    return out


# --- leaderboard (privacy-safe) ---------------------------------------------
def leaderboard(student_id, scope="overall", limit=50,
                display_name=None, class_level=None):
    if scope not in ("overall", "class"):
        raise GamificationError("Choose the overall leaderboard or your class leaderboard, your padi.")
    ensure_profile(student_id, display_name, class_level)
    sync_attempt_xp()
    limit = max(1, min(int(limit or 50), 100))
    rows = []
    if _db():
        with _conn() as conn:
            me = conn.execute(
                "SELECT class_level FROM students WHERE id=%s",
                (student_id,)).fetchone()
            my_class = me["class_level"] if me else class_level
            rows = [dict(r) for r in conn.execute(
                """SELECT s.id AS student_id, s.display_name, s.class_level,
                          COALESCE(p.leaderboard_opt_in,false) AS opt_in,
                          COALESCE(SUM(x.xp),0) AS xp
                   FROM students s
                   LEFT JOIN gamification_profiles p ON p.student_id=s.id
                   LEFT JOIN xp_events x ON x.student_id=s.id
                   WHERE s.is_synthetic_qa=false
                   GROUP BY s.id, s.display_name, s.class_level,
                            p.leaderboard_opt_in""").fetchall()]
    else:
        with _lock:
            ids = set(_mem["profiles"]) | {e["student_id"] for e in _mem["xp"]}
            names = dict(_mem["names"])
            profiles = {k: dict(v) for k, v in _mem["profiles"].items()}
            xp_by = {}
            for e in _mem["xp"]:
                xp_by[e["student_id"]] = xp_by.get(e["student_id"], 0) + e["xp"]
        my_class = (names.get(str(student_id), {}).get("class_level")
                    or class_level)
        rows = [{"student_id": sid,
                 "display_name": names.get(sid, {}).get("display_name"),
                 "class_level": names.get(sid, {}).get("class_level"),
                 "opt_in": profiles.get(sid, {}).get("leaderboard_opt_in"),
                 "xp": xp_by.get(sid, 0)} for sid in ids]
    if scope == "class":
        if not my_class:
            raise GamificationError(
                "Tell us your class level first, so we can show your class "
                "leaderboard - see where you stand among your mates.")
        rows = [r for r in rows if r.get("class_level") == my_class]
    rows = [r for r in rows if int(r["xp"]) > 0
            or str(r["student_id"]) == str(student_id)]
    rows.sort(key=lambda r: (-int(r["xp"]), str(r["student_id"])))
    entries, your_rank = [], None
    for i, r in enumerate(rows, 1):
        is_you = str(r["student_id"]) == str(student_id)
        if is_you:
            your_rank = i
        if i > limit:
            continue
        name = r.get("display_name")
        entries.append({
            "rank": i, "xp": int(r["xp"]),
            "level": level_for_xp(int(r["xp"]))["level"],
            "class_level": r.get("class_level"),
            # Privacy: initials unless opted in; never email/photo.
            "display_name": name if (r.get("opt_in") and name) else None,
            "initials": initials(name), "avatar_initials": initials(name),
            "is_you": is_you})
    return {"scope": scope, "class_level": my_class if scope == "class" else None,
            "entries": entries, "your_rank": your_rank,
            "privacy_note": "Your privacy is safe: students show as initials "
                            "only, unless they choose to show their display name."}


# --- questions / marking helpers ---------------------------------------------
def _questions_by_ids(ids):
    import test_centre
    by_id = {q["id"]: q for q in test_centre.exam_questions()}
    return [by_id[i] for i in ids if i in by_id]


def _public_questions(questions):
    return [{"id": q["id"], "subject": q.get("subject"),
             "subject_slug": q.get("subject_slug"), "topic": q.get("topic"),
             "prompt": q["prompt"], "options": q.get("options") or []}
            for q in questions]


def _mark(question_ids, answers):
    answers = answers if isinstance(answers, dict) else {}
    score, review = 0, []
    for q in _questions_by_ids(question_ids):
        given = answers.get(q["id"])
        correct = given == q.get("answer_index")
        score += 1 if correct else 0
        opts = q.get("options") or []
        review.append({
            "id": q["id"], "topic": q.get("topic"), "prompt": q["prompt"],
            "your_answer": opts[given] if isinstance(given, int)
                and 0 <= given < len(opts) else None,
            "correct_answer": opts[q["answer_index"]]
                if q.get("answer_index") is not None else None,
            "correct": correct, "explanation": q.get("explanation")})
    return score, review


def daily_question_ids(on=None):
    """Same 10 questions for everyone on a given Lagos date; rotates daily.
    Round-robin across subjects so the mix is balanced."""
    import test_centre
    day = on or today()
    seed = int(hashlib.sha256(
        ("daily-challenge:" + day.isoformat()).encode()).hexdigest(), 16)
    rng = random.Random(seed)
    by_subject = {}
    for q in test_centre.exam_questions():
        by_subject.setdefault(q["subject_slug"], []).append(q)
    for pool in by_subject.values():
        rng.shuffle(pool)
    slugs = sorted(by_subject)
    rng.shuffle(slugs)
    chosen, i = [], 0
    while len(chosen) < DAILY_QUESTIONS:
        pool = by_subject[slugs[i % len(slugs)]]
        idx = i // len(slugs)
        if idx < len(pool):
            chosen.append(pool[idx]["id"])
        i += 1
        if i > 10000:  # pool exhausted (should not happen with 360 questions)
            break
    return chosen


def get_daily_challenge(student_id, display_name=None, class_level=None):
    ensure_profile(student_id, display_name, class_level)
    day = today()
    ids = daily_question_ids(day)
    attempt = _daily_attempt(student_id, day, ids, create=True)
    result = {"date": day.isoformat(), "total": len(ids), "label": LABEL,
              "status": attempt["status"],
              "questions": _public_questions(_questions_by_ids(ids))}
    if attempt["status"] == "submitted":
        result.update(score=attempt["score"],
                      xp_awarded=attempt["xp_awarded"],
                      message="You have finished today's challenge - well done, "
                              "your padi! Rest small and come back tomorrow "
                              "for a new one. Small small every day is how "
                              "champions are made.")
    return result


def _daily_attempt(student_id, day, ids, create=False):
    if _db():
        from psycopg.types.json import Jsonb
        with _conn() as conn:
            row = conn.execute(
                """SELECT * FROM daily_challenge_attempts
                   WHERE student_id=%s AND challenge_date=%s""",
                (student_id, day)).fetchone()
            if not row and create:
                row = conn.execute(
                    """INSERT INTO daily_challenge_attempts
                         (id,student_id,challenge_date,question_ids,total)
                       VALUES (%s,%s,%s,%s,%s)
                       ON CONFLICT (student_id,challenge_date) DO UPDATE
                         SET student_id=EXCLUDED.student_id
                       RETURNING *""",
                    (str(uuid.uuid4()), student_id, day, Jsonb(ids),
                     len(ids))).fetchone()
        return dict(row) if row else None
    with _lock:
        attempt = _mem["daily"].get((str(student_id), day))
        if not attempt and create:
            attempt = {"id": str(uuid.uuid4()), "student_id": str(student_id),
                       "challenge_date": day, "question_ids": list(ids),
                       "answers": {}, "status": "in_progress", "score": None,
                       "total": len(ids), "xp_awarded": 0,
                       "submitted_at": None}
            _mem["daily"][(str(student_id), day)] = attempt
        return dict(attempt) if attempt else None


def submit_daily_challenge(student_id, answers):
    ensure_profile(student_id)
    day = today()
    ids = daily_question_ids(day)
    attempt = _daily_attempt(student_id, day, ids, create=True)
    if attempt["status"] == "submitted":
        score, review = _mark(ids, attempt.get("answers") or {})
        return {"date": day.isoformat(), "status": "submitted",
                "score": attempt["score"], "total": attempt["total"],
                "xp_awarded": 0, "already_submitted": True, "review": review}
    score, review = _mark(ids, answers)
    xp = _attempt_xp(score, len(ids))
    if _db():
        from psycopg.types.json import Jsonb
        with _conn() as conn:
            conn.execute(
                """UPDATE daily_challenge_attempts
                   SET answers=%s,status='submitted',score=%s,xp_awarded=%s,
                       submitted_at=now()
                   WHERE student_id=%s AND challenge_date=%s
                     AND status='in_progress'""",
                (Jsonb(answers if isinstance(answers, dict) else {}),
                 score, xp, student_id, day))
    else:
        with _lock:
            stored = _mem["daily"][(str(student_id), day)]
            stored.update(answers=answers if isinstance(answers, dict) else {},
                          status="submitted", score=score, xp_awarded=xp,
                          submitted_at=datetime.now(timezone.utc))
    granted = award_xp(student_id, "daily_challenge", day.isoformat(), xp)
    return {"date": day.isoformat(), "status": "submitted", "score": score,
            "total": len(ids),
            "percentage": round(100 * score / len(ids), 1) if ids else 0,
            "xp_awarded": granted, "review": review, "label": LABEL}


# --- 1v1 async battles ---------------------------------------------------------
def _battle_public(battle, student_id):
    is_creator = str(battle["creator_id"]) == str(student_id)
    finished = battle["status"] == "finished"
    return {
        "battle_id": str(battle["id"]), "code": battle["code"],
        "status": battle["status"], "exam": battle.get("exam"),
        "subject_slug": battle.get("subject_slug"),
        "total": battle["total"], "label": LABEL,
        "you_are": "creator" if is_creator else "opponent",
        "opponent_joined": battle.get("opponent_id") is not None,
        "you_submitted": (battle.get("creator_answers") is not None
                          if is_creator
                          else battle.get("opponent_answers") is not None),
        "opponent_submitted": (battle.get("opponent_answers") is not None
                               if is_creator
                               else battle.get("creator_answers") is not None),
        # Scores stay hidden until both have played (async fairness).
        "your_score": (battle.get("creator_score") if is_creator
                       else battle.get("opponent_score")) if finished else None,
        "opponent_score": (battle.get("opponent_score") if is_creator
                           else battle.get("creator_score")) if finished else None,
        "winner": ("draw" if battle.get("is_draw") else
                   "you" if finished and str(battle.get("winner_id"))
                   == str(student_id) else
                   "opponent" if finished else None),
        "expires_at": battle["expires_at"].isoformat()
            if hasattr(battle.get("expires_at"), "isoformat")
            else battle.get("expires_at"),
        "questions": _public_questions(
            _questions_by_ids(battle["question_ids"])),
    }


def _save_battle(battle):
    if _db():
        from psycopg.types.json import Jsonb
        with _conn() as conn:
            conn.execute(
                """INSERT INTO battles
                     (id,code,creator_id,opponent_id,exam,subject_slug,
                      question_ids,creator_answers,opponent_answers,
                      creator_score,opponent_score,total,status,winner_id,
                      is_draw,expires_at,finished_at)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (id) DO UPDATE SET
                     opponent_id=EXCLUDED.opponent_id,
                     creator_answers=EXCLUDED.creator_answers,
                     opponent_answers=EXCLUDED.opponent_answers,
                     creator_score=EXCLUDED.creator_score,
                     opponent_score=EXCLUDED.opponent_score,
                     status=EXCLUDED.status, winner_id=EXCLUDED.winner_id,
                     is_draw=EXCLUDED.is_draw,
                     finished_at=EXCLUDED.finished_at""",
                (battle["id"], battle["code"], battle["creator_id"],
                 battle.get("opponent_id"), battle.get("exam"),
                 battle.get("subject_slug"), Jsonb(battle["question_ids"]),
                 Jsonb(battle["creator_answers"])
                   if battle.get("creator_answers") is not None else None,
                 Jsonb(battle["opponent_answers"])
                   if battle.get("opponent_answers") is not None else None,
                 battle.get("creator_score"), battle.get("opponent_score"),
                 battle["total"], battle["status"], battle.get("winner_id"),
                 bool(battle.get("is_draw")), battle["expires_at"],
                 battle.get("finished_at")))
    else:
        with _lock:
            _mem["battles"][str(battle["id"])] = battle


def _fetch_battle(battle_id=None, code=None):
    if _db():
        with _conn() as conn:
            row = conn.execute(
                "SELECT * FROM battles WHERE id=%s" if battle_id
                else "SELECT * FROM battles WHERE code=%s",
                (battle_id or code,)).fetchone()
        if not row:
            return None
        battle = dict(row)
        for key in ("id", "creator_id", "opponent_id", "winner_id"):
            if battle.get(key):
                battle[key] = str(battle[key])
        return battle
    with _lock:
        if battle_id:
            battle = _mem["battles"].get(str(battle_id))
        else:
            battle = next((b for b in _mem["battles"].values()
                           if b["code"] == code), None)
        return battle


def _check_battle_live(battle):
    expires = battle["expires_at"]
    if isinstance(expires, str):
        expires = datetime.fromisoformat(expires)
    if battle["status"] in ("waiting", "active") and \
            datetime.now(timezone.utc) >= expires:
        battle["status"] = "expired"
        _save_battle(battle)
    return battle


def create_battle(student_id, exam=None, subject_slug=None,
                  display_name=None, class_level=None):
    import test_centre
    ensure_profile(student_id, display_name, class_level)
    if exam is not None and exam not in ("JAMB", "WAEC"):
        raise GamificationError("Choose JAMB, WAEC, or any exam for your battle, your padi.")
    if subject_slug is not None and subject_slug not in dict(test_centre.SUBJECTS):
        raise GamificationError("Choose a subject for the battle, or any subject if you are feeling brave.")
    pool = [q for q in test_centre.exam_questions()
            if (not exam or q.get("exam") == exam)
            and (not subject_slug or q.get("subject_slug") == subject_slug)]
    if len(pool) < BATTLE_QUESTIONS:
        raise GamificationError(
            "Not enough practice questions for that battle yet - no wahala, "
            "try another subject or exam.", 404)
    chosen = random.Random(secrets.token_hex(8)).sample(pool, BATTLE_QUESTIONS)
    for _ in range(5):
        battle = {"id": str(uuid.uuid4()), "code": _new_code(),
                  "creator_id": student_id, "opponent_id": None,
                  "exam": exam, "subject_slug": subject_slug,
                  "question_ids": [q["id"] for q in chosen],
                  "creator_answers": None, "opponent_answers": None,
                  "creator_score": None, "opponent_score": None,
                  "total": BATTLE_QUESTIONS, "status": "waiting",
                  "winner_id": None, "is_draw": False,
                  "expires_at": datetime.now(timezone.utc)
                      + timedelta(days=BATTLE_TTL_DAYS),
                  "finished_at": None}
        if _fetch_battle(code=battle["code"]):
            continue
        try:
            _save_battle(battle)
        except Exception:
            if _db():
                continue
            raise
        return _battle_public(battle, student_id)
    raise GamificationError("Could not create battle.", 503)


def join_battle(student_id, code, display_name=None, class_level=None):
    ensure_profile(student_id, display_name, class_level)
    battle = _fetch_battle(code=str(code or "").strip().upper())
    if not battle:
        raise GamificationError("That battle code did not work - check it with your friend and try again.", 404)
    battle = _check_battle_live(battle)
    if str(battle["creator_id"]) == str(student_id):
        return _battle_public(battle, student_id)
    if battle.get("opponent_id"):
        if str(battle["opponent_id"]) == str(student_id):
            return _battle_public(battle, student_id)
        raise GamificationError("This battle already has two players - start your own and invite a friend instead.", 409)
    if battle["status"] != "waiting":
        raise GamificationError("This battle has expired - no wahala, start a fresh one and challenge your friend again.", 410)
    battle["opponent_id"] = student_id
    battle["status"] = "active"
    _save_battle(battle)
    return _battle_public(battle, student_id)


def get_battle(student_id, battle_id):
    battle = _fetch_battle(battle_id=battle_id)
    if not battle or str(student_id) not in (
            str(battle["creator_id"]), str(battle.get("opponent_id"))):
        raise GamificationError("We could not find that battle - check the code or start a new challenge.", 404)
    return _battle_public(_check_battle_live(battle), student_id)


def list_battles(student_id):
    if _db():
        with _conn() as conn:
            rows = conn.execute(
                """SELECT * FROM battles
                   WHERE creator_id=%s OR opponent_id=%s
                   ORDER BY created_at DESC LIMIT 20""",
                (student_id, student_id)).fetchall()
        battles = []
        for r in rows:
            b = dict(r)
            for key in ("id", "creator_id", "opponent_id", "winner_id"):
                if b.get(key):
                    b[key] = str(b[key])
            battles.append(b)
    else:
        with _lock:
            battles = [b for b in _mem["battles"].values()
                       if str(student_id) in (str(b["creator_id"]),
                                              str(b.get("opponent_id")))]
    items = []
    for b in battles:
        public = _battle_public(_check_battle_live(b), student_id)
        public.pop("questions", None)
        items.append(public)
    return {"items": items}


def submit_battle(student_id, battle_id, answers):
    battle = _fetch_battle(battle_id=battle_id)
    if not battle or str(student_id) not in (
            str(battle["creator_id"]), str(battle.get("opponent_id"))):
        raise GamificationError("We could not find that battle - check the code or start a new challenge.", 404)
    battle = _check_battle_live(battle)
    if battle["status"] == "expired":
        raise GamificationError("This battle has expired - no wahala, start a fresh one and challenge your friend again.", 410)
    if battle["status"] == "waiting":
        raise GamificationError(
            "Your friend has not joined yet - send them the battle code and "
            "give them small time, your padi.", 409)
    is_creator = str(battle["creator_id"]) == str(student_id)
    side = "creator" if is_creator else "opponent"
    if battle.get(side + "_answers") is not None:
        raise GamificationError("You have already submitted this battle - relax, your answers are safe. Wait for your friend's result.", 409)
    answers = answers if isinstance(answers, dict) else {}
    score, review = _mark(battle["question_ids"], answers)
    battle[side + "_answers"] = answers
    battle[side + "_score"] = score
    xp_awarded = 0
    if battle.get("creator_answers") is not None and \
            battle.get("opponent_answers") is not None:
        battle["status"] = "finished"
        battle["finished_at"] = datetime.now(timezone.utc)
        if battle["creator_score"] == battle["opponent_score"]:
            battle["is_draw"], battle["winner_id"] = True, None
            awards = [(battle["creator_id"], 40), (battle["opponent_id"], 40)]
        else:
            winner = battle["creator_id"] \
                if battle["creator_score"] > battle["opponent_score"] \
                else battle["opponent_id"]
            battle["winner_id"] = winner
            loser = battle["opponent_id"] if winner == battle["creator_id"] \
                else battle["creator_id"]
            awards = [(winner, 100), (loser, 20)]
        _save_battle(battle)
        for sid, xp in awards:
            granted = award_xp(sid, "battle", battle["id"], xp)
            if str(sid) == str(student_id):
                xp_awarded = granted
    else:
        _save_battle(battle)
    result = _battle_public(battle, student_id)
    result.update(xp_awarded=xp_awarded, review=review)
    return result


# --- referrals -----------------------------------------------------------------
def claim_referral(student_id, code, display_name=None, class_level=None):
    """Enter a friend's referral code (e.g. right after signup): both the
    new student and the referrer get +1 free-week credit. Once per student,
    never your own code. Credits are a counter only - no payment touched."""
    ensure_profile(student_id, display_name, class_level)
    code = str(code or "").strip().upper()
    if not code:
        raise GamificationError("Enter your friend's referral code, so you both earn a free-week credit.")
    me = _get_profile_row(student_id)
    if me.get("referral_claimed_at") is not None:
        raise GamificationError(
            "You have already claimed a referral code, your padi - now share your own code so your friends can earn too.", 409)
    if code == (me.get("referral_code") or "").upper():
        raise GamificationError("That is your own referral code - share it with a friend instead, and you both earn.")
    if _db():
        with _conn() as conn:
            referrer = conn.execute(
                "SELECT student_id FROM gamification_profiles "
                "WHERE upper(referral_code)=%s", (code,)).fetchone()
            if not referrer:
                raise GamificationError("That referral code did not work - check it with your friend and try again.", 404)
            updated = conn.execute(
                """UPDATE gamification_profiles
                   SET referred_by=%s, referral_claimed_at=now(),
                       free_week_credits=free_week_credits+1,
                       updated_at=now()
                   WHERE student_id=%s AND referral_claimed_at IS NULL
                   RETURNING free_week_credits""",
                (referrer["student_id"], student_id)).fetchone()
            if not updated:
                raise GamificationError(
                    "You have already claimed a referral code, your padi - now share your own code so your friends can earn too.", 409)
            conn.execute(
                """UPDATE gamification_profiles
                   SET free_week_credits=free_week_credits+1, updated_at=now()
                   WHERE student_id=%s""", (referrer["student_id"],))
            credits = int(updated["free_week_credits"])
    else:
        with _lock:
            referrer = next((p for p in _mem["profiles"].values()
                             if p["referral_code"].upper() == code), None)
            if not referrer:
                raise GamificationError("That referral code did not work - check it with your friend and try again.", 404)
            mine = _mem["profiles"][str(student_id)]
            if mine.get("referral_claimed_at") is not None:
                raise GamificationError(
                    "You have already claimed a referral code, your padi - now share your own code so your friends can earn too.", 409)
            mine.update(referred_by=referrer["student_id"],
                        referral_claimed_at=datetime.now(timezone.utc))
            mine["free_week_credits"] += 1
            referrer["free_week_credits"] += 1
            credits = mine["free_week_credits"]
    return {"claimed": True, "free_week_credits": credits,
            "message": "Referral claimed - well done, your padi! You and your "
                       "friend each earned 1 free-week credit. Redeem it for "
                       "7 days of a weekly service (\u20a62,000/week value) or "
                       "All-Access (\u20a64,000/week value), and keep learning "
                       "together."}


# --- summary -------------------------------------------------------------------
def summary(student_id, display_name=None, class_level=None):
    profile = ensure_profile(student_id, display_name, class_level)
    sync_attempt_xp(student_id)
    xp = total_xp(student_id)
    attempts = _finished_attempts(student_id)
    streak_info = streak(student_id)
    all_badges = badges(student_id, xp=xp, attempts=attempts,
                        streak_info=streak_info)
    daily = _daily_attempt(student_id, today(), daily_question_ids())
    return {
        **level_for_xp(xp),
        "streak": streak_info,
        "badges": all_badges,
        "badges_earned": sum(1 for b in all_badges if b["earned"]),
        "tests_finished": len(attempts),
        "predicted_scores": predicted_scores(student_id, attempts),
        "countdowns": countdowns(),
        "leaderboard_opt_in": profile["leaderboard_opt_in"],
        "referral_code": profile["referral_code"],
        "free_week_credits": profile["free_week_credits"],
        "referral_claimed": profile["referral_claimed"],
        "daily_challenge_done_today":
            daily is not None and daily["status"] == "submitted",
        "recent_activity": recent_activity(student_id),
    }
