"""Advanced bundle features: study partners, exam plan, per-service and
all-access 7-day entitlements, and extended leaderboards.

Pricing assumptions (OWNER REVIEW before charging): each individual
service (study_partners, exam_plan, jamb_test, waec_test) is NGN 1,999
per week. The all_access bundle is NGN 3,999 per week (owner-confirmed) -
owner-confirmed psychological pricing from 2026-12-28 (exam
services are NGN 4,999/week). Country pricing (PRICING below) is per service per week, with
all_access at double, in each country's currency. Those country amounts
are treated as approximately the NGN 1,999 equivalent and therefore as a
floor: price_for() never returns less than that approximate equivalent,
even if THINKTANK_PRICING_JSON tries to set a lower amount. A possible
"stronger-currency +2000 premium" is NOT applied: it is ambiguous
whether that would mean +NGN 1,999 equivalent or +2,000 units of the
stronger currency (very different amounts), so it needs owner review /
clarification before any such premium is charged.

Storage follows the gamification.py / test_centre.py pattern: Postgres when
DATABASE_URL is set (migration 029), in-memory dicts for demo/tests
otherwise. Identity privacy mirrors gamification: students appear as
initials unless they opted in to showing their display name
(gamification_profiles.leaderboard_opt_in); email/photo are never exposed.
Partner encouragement is preset messages only - there is deliberately no
free-text messaging between students.
"""
import hashlib
import json
import math
import os
import random
import threading
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

import gamification

try:
    import test_centre
    SUBJECTS = list(test_centre.ALL_SUBJECTS)
except Exception:  # pragma: no cover - test_centre always ships alongside
    SUBJECTS = [
        ("english-language", "English Language"),
        ("general-mathematics", "General Mathematics"),
        ("further-mathematics", "Further Mathematics"),
        ("biology", "Biology"),
        ("chemistry", "Chemistry"),
        ("physics", "Physics"),
    ]
SUBJECT_SLUGS = [slug for slug, _ in SUBJECTS]
SUBJECT_NAMES = dict(SUBJECTS)
LABEL = gamification.LABEL

BUNDLE_DAYS = 7
BUNDLE_PRODUCT_CODE = "bundle_7day"
SERVICE_PRICE_KOBO = 199900         # NGN 1,999 per service per week
# Owner-confirmed: all_access is NGN 3,999/week.
BUNDLE_PRICE_KOBO = 399900          # NGN 3,999 all-access per week
ALL_ACCESS = "all_access"
# Per-service unlocks, each NGN 1,999/week, plus the all_access bundle
# covering every service. price_kobo is the Nigerian (NGN) price; other
# countries use PRICING / price_for() below.
SERVICES = {
    "study_partners": {
        "service_code": "study_partners", "label": "Study Partners",
        "price_kobo": SERVICE_PRICE_KOBO, "days": BUNDLE_DAYS,
        "product_code": "study_partners_7day"},
    "exam_plan": {
        "service_code": "exam_plan", "label": "Exam Plan",
        "price_kobo": SERVICE_PRICE_KOBO, "days": BUNDLE_DAYS,
        "product_code": "exam_plan_7day"},
    "jamb_test": {
        "service_code": "jamb_test", "label": "JAMB Test",
        "price_kobo": 499900, "category": "national", "days": BUNDLE_DAYS,
        "product_code": "jamb_test_7day"},
    "waec_test": {
        "service_code": "waec_test", "label": "WAEC Test",
        "price_kobo": 499900, "category": "national", "days": BUNDLE_DAYS,
        "product_code": "waec_test_7day"},
    **{code: {"service_code": code, "label": label, "price_kobo": price,
              "days": BUNDLE_DAYS, "product_code": code + "_7day",
              "category": cat}
       for code, label, price, cat in [
           ("bece_test", "BECE Test", 499900, "national"),
           ("neco_test", "NECO SSCE Test", 499900, "national"),
           ("nabteb_test", "NABTEB Test", 499900, "national"),
           ("gce_test", "GCE Test", 499900, "national"),
           ("postutme_test", "Post-UTME Test", 499900, "national"),
           ("ijmb_test", "IJMB Test", 499900, "national"),
           ("jupeb_test", "JUPEB Test", 499900, "national"),
           ("igcse_test", "Cambridge IGCSE Test", 499900, "international"),
           ("sat_test", "SAT Test", 499900, "international"),
           ("ielts_test", "IELTS Test", 499900, "international"),
           ("toefl_test", "TOEFL Test", 499900, "international")]},
    ALL_ACCESS: {
        "service_code": ALL_ACCESS, "label": "All Access",
        "price_kobo": BUNDLE_PRICE_KOBO, "days": BUNDLE_DAYS,
        "product_code": BUNDLE_PRODUCT_CODE},
}
SERVICE_CODES = tuple(SERVICES)

# Country pricing: amount is per service per week in that country's
# currency (all_access is double); minor_units is that amount in the
# currency's minor unit (100 minor = 1 major for every currency here).
# Each amount is treated as approximately the NGN 1,999 equivalent and
# acts as a floor in price_for(). Override amounts (not below the floor)
# via THINKTANK_PRICING_JSON, e.g.
#   {"GH": {"currency": "GHS", "amount": 25}}
# A country not in this table may be added by the override only with an
# "ngn_per_unit" rate so the NGN 1,999-equivalent floor can be enforced,
# e.g. {"KE": {"currency": "KES", "amount": 200, "ngn_per_unit": 12}}.
PRICING = {
    "NG": {"currency": "NGN", "amount": 1999, "minor_units": 199900},
    "GH": {"currency": "GHS", "amount": 20, "minor_units": 2000},
    "SL": {"currency": "SLE", "amount": 4, "minor_units": 400},
    "LR": {"currency": "LRD", "amount": 240, "minor_units": 24000},
    "GM": {"currency": "GMD", "amount": 100, "minor_units": 10000},
}
_COUNTRY_NAMES = {
    "nigeria": "NG", "ghana": "GH", "sierra leone": "SL",
    "liberia": "LR", "gambia": "GM", "the gambia": "GM",
}
DEFAULT_WEEKLY_TESTS_TARGET = 3
SUBJECT_CHAMPION_MIN_ATTEMPTS = 3
PASS_MARK_PERCENT = 50

# Preset encouragement only. Clients send a message_id; free text is
# rejected, so students can never send each other arbitrary content.
ENCOURAGEMENT_MESSAGES = [
    {"id": "keep_going", "text": "Keep going - small small, step by step, you will get there. I believe in you!"},
    {"id": "great_work", "text": "Great work! Look how much you are improving - keep it up, no stopping now."},
    {"id": "study_today", "text": "Have you studied today? Even 10 minutes counts - let us protect our streak together."},
    {"id": "practice_time", "text": "Practice time, my friend! A few questions now will save us from exam-day fear later."},
    {"id": "proud_of_you", "text": "I am proud of your progress - your hard work is showing, well done!"},
    {"id": "dont_give_up", "text": "Do not give up - one topic at a time, step by step, we will get through it together."},
    {"id": "exam_ready", "text": "WAEC and JAMB will not scare us - we are getting exam-ready together, step by step!"},
    {"id": "well_done", "text": "Well done on today's effort! Rest well - tomorrow we continue."},
]
_ENCOURAGEMENT = {m["id"]: m["text"] for m in ENCOURAGEMENT_MESSAGES}


class AdvancedError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def _db():
    return bool(os.environ.get("DATABASE_URL"))


def _conn():
    from database import connection
    return connection()


def today():
    return gamification.today()


def _now(value=None):
    if value is None:
        return datetime.now(timezone.utc)
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day,
                        tzinfo=timezone.utc)
    parsed = datetime.fromisoformat(str(value))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _iso(value):
    return value.isoformat() if hasattr(value, "isoformat") else value


# --- in-memory fallback (demo/tests, mirrors gamification._mem) -------------
_mem = {"subjects": {}, "requests": {}, "messages": [],
        "exam_plans": {}, "bundle": []}
_lock = threading.Lock()


def reset_memory():
    """Test helper: clear in-memory state (not gamification/test_centre)."""
    with _lock:
        for value in _mem.values():
            value.clear()
    _streak_cache.clear()


def _require_student(student_id, display_name=None, class_level=None):
    if not student_id:
        raise AdvancedError("Sign in first.", 401)
    # Registers name/class in gamification's memory registry and ensures a
    # gamification profile (leaderboard opt-in, free-week credits) exists.
    gamification.ensure_profile(student_id, display_name, class_level)
    return str(student_id)


def _validate_subjects(subjects):
    if isinstance(subjects, str) or not isinstance(subjects, (list, tuple)):
        raise AdvancedError("Pick your subjects from the list, so we can find study partners who are fighting the same battles as you.")
    cleaned = []
    for slug in subjects:
        slug = str(slug or "").strip()
        if slug not in SUBJECT_NAMES:
            raise AdvancedError(
                "Unknown subject: {}. Choose from: {}".format(
                    slug or "(empty)", ", ".join(SUBJECT_SLUGS)))
        if slug not in cleaned:
            cleaned.append(slug)
    if not cleaned:
        raise AdvancedError("Choose at least one subject - even one is a good start.")
    # Keep catalogue order so output is stable.
    return [s for s in SUBJECT_SLUGS if s in cleaned]


# --- identity / stats helpers ------------------------------------------------
def _identities():
    """{student_id: {display_name, class_level, opt_in}} for all students."""
    if _db():
        with _conn() as conn:
            rows = conn.execute(
                """SELECT s.id AS student_id, s.display_name, s.class_level,
                          COALESCE(p.leaderboard_opt_in,false) AS opt_in
                   FROM students s
                   LEFT JOIN gamification_profiles p ON p.student_id=s.id
                   WHERE s.is_synthetic_qa=false""").fetchall()
        return {str(r["student_id"]): dict(r) for r in rows}
    with gamification._lock:
        names = {k: dict(v) for k, v in gamification._mem["names"].items()}
        profiles = {k: dict(v)
                    for k, v in gamification._mem["profiles"].items()}
    with _lock:
        subject_owners = list(_mem["subjects"])
    out = {}
    for sid in set(names) | set(profiles) | set(subject_owners):
        out[sid] = {
            "student_id": sid,
            "display_name": names.get(sid, {}).get("display_name"),
            "class_level": names.get(sid, {}).get("class_level"),
            "opt_in": bool(profiles.get(sid, {}).get("leaderboard_opt_in")),
        }
    return out


def _public_identity(student_id, identities=None, is_you=False):
    identities = _identities() if identities is None else identities
    row = identities.get(str(student_id), {})
    name = row.get("display_name")
    return {
        "student_id": str(student_id),
        # Privacy: initials unless opted in; never email/photo.
        "display_name": name if (row.get("opt_in") and name) else None,
        "initials": gamification.initials(name),
        "avatar_initials": gamification.initials(name),
        "class_level": row.get("class_level"),
        "is_you": bool(is_you),
    }


def _xp_map():
    """({student_id: total_xp}, {student_id: xp_last_7_days})"""
    gamification.sync_attempt_xp()
    start = today() - timedelta(days=6)
    total, weekly = {}, {}
    if _db():
        with _conn() as conn:
            rows = conn.execute(
                """SELECT student_id, COALESCE(SUM(xp),0) AS xp,
                          COALESCE(SUM(xp) FILTER
                            (WHERE activity_date>=%s),0) AS xp_7d
                   FROM xp_events GROUP BY student_id""",
                (start,)).fetchall()
        for r in rows:
            total[str(r["student_id"])] = int(r["xp"])
            weekly[str(r["student_id"])] = int(r["xp_7d"])
        return total, weekly
    with gamification._lock:
        events = list(gamification._mem["xp"])
    for e in events:
        sid = str(e["student_id"])
        total[sid] = total.get(sid, 0) + int(e["xp"])
        if e.get("activity_date") and e["activity_date"] >= start:
            weekly[sid] = weekly.get(sid, 0) + int(e["xp"])
    return total, weekly


def _attempts():
    """All finished test-centre attempts:
    [{student_id, subject_slug, score, total, submitted_at}]"""
    if _db():
        with _conn() as conn:
            rows = conn.execute(
                """SELECT student_id, subject_slug, score, total,
                          submitted_at
                   FROM test_centre_attempts
                   WHERE student_id IS NOT NULL AND score IS NOT NULL
                     AND total > 0""").fetchall()
        return [dict(r, student_id=str(r["student_id"])) for r in rows]
    with test_centre._lock:
        items = [dict(a) for a in test_centre._memory.values()]
    return [a for a in items
            if a.get("student_id") and a.get("score") is not None
            and a.get("total")]


def _pass_stats(attempts):
    """pass = score/total >= 50%. Returns dict with percentages (None when
    the student has no finished attempts yet)."""
    n = len(attempts)
    passes = sum(1 for a in attempts
                 if 100 * a["score"] / a["total"] >= PASS_MARK_PERCENT)
    return {
        "attempts": n,
        "passes": passes,
        "failures": n - passes,
        "pass_percent": round(100 * passes / n, 1) if n else None,
        "failure_rate": round(100 * (n - passes) / n, 1) if n else None,
    }


def _attempts_by_student():
    by_student = {}
    for a in _attempts():
        by_student.setdefault(str(a["student_id"]), []).append(a)
    return by_student


def _tests_this_week(attempts, on=None):
    day = on or today()
    monday = day - timedelta(days=day.weekday())
    count = 0
    for a in attempts:
        if not a.get("submitted_at"):
            continue
        when = gamification._as_date(a["submitted_at"])
        if monday <= when <= day:
            count += 1
    return count


_streak_cache = {}


def _streak(student_id):
    key = (str(student_id), today().isoformat())
    if key not in _streak_cache:
        if len(_streak_cache) > 500:
            _streak_cache.clear()
        _streak_cache[key] = gamification.streak(student_id)
    return _streak_cache[key]


# --- study subjects ------------------------------------------------------------
def set_subjects(student_id, subjects, display_name=None, class_level=None):
    """Save the subjects a student is studying (from the 6 catalogue slugs).
    Used to match study partners in the same class with shared subjects."""
    sid = _require_student(student_id, display_name, class_level)
    cleaned = _validate_subjects(subjects)
    if _db():
        with _conn() as conn:
            conn.execute(
                "DELETE FROM student_subjects WHERE student_id=%s", (sid,))
            for slug in cleaned:
                conn.execute(
                    """INSERT INTO student_subjects (student_id, subject_slug)
                       VALUES (%s,%s) ON CONFLICT DO NOTHING""", (sid, slug))
    else:
        with _lock:
            _mem["subjects"][sid] = list(cleaned)
    return {"subjects": cleaned,
            "subject_names": [SUBJECT_NAMES[s] for s in cleaned]}


def get_subjects(student_id, display_name=None, class_level=None):
    sid = _require_student(student_id, display_name, class_level)
    subjects = _subjects_map().get(sid, [])
    return {"subjects": subjects,
            "subject_names": [SUBJECT_NAMES[s] for s in subjects],
            "available_subjects": [{"subject_slug": s, "subject": n}
                                   for s, n in SUBJECTS]}


def _subjects_map():
    if _db():
        with _conn() as conn:
            rows = conn.execute(
                "SELECT student_id, subject_slug FROM student_subjects"
            ).fetchall()
        out = {}
        for r in rows:
            out.setdefault(str(r["student_id"]), []).append(r["subject_slug"])
        return {k: [s for s in SUBJECT_SLUGS if s in v]
                for k, v in out.items()}
    with _lock:
        return {k: list(v) for k, v in _mem["subjects"].items()}


# --- study partners --------------------------------------------------------------
def _pair_row(a, b):
    """The single request row between two students, or None."""
    if _db():
        with _conn() as conn:
            row = conn.execute(
                """SELECT * FROM study_partner_requests
                   WHERE (requester_id=%s AND addressee_id=%s)
                      OR (requester_id=%s AND addressee_id=%s)""",
                (a, b, b, a)).fetchone()
        return _normalise_request(dict(row)) if row else None
    with _lock:
        for r in _mem["requests"].values():
            if {r["requester_id"], r["addressee_id"]} == {str(a), str(b)}:
                return dict(r)
    return None


def _all_requests(student_id):
    if _db():
        with _conn() as conn:
            rows = conn.execute(
                """SELECT * FROM study_partner_requests
                   WHERE requester_id=%s OR addressee_id=%s
                   ORDER BY created_at DESC""", (student_id, student_id)
            ).fetchall()
        return [_normalise_request(dict(r)) for r in rows]
    with _lock:
        rows = [dict(r) for r in _mem["requests"].values()
                if str(student_id) in (r["requester_id"], r["addressee_id"])]
    rows.sort(key=lambda r: str(r.get("created_at")), reverse=True)
    return rows


def _normalise_request(row):
    for key in ("id", "requester_id", "addressee_id"):
        if row.get(key):
            row[key] = str(row[key])
    return row


def _save_request(row):
    row["updated_at"] = _now()
    if _db():
        with _conn() as conn:
            conn.execute(
                """INSERT INTO study_partner_requests
                     (id,requester_id,addressee_id,status,
                      weekly_tests_target,created_at,updated_at,responded_at)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (id) DO UPDATE SET
                     requester_id=EXCLUDED.requester_id,
                     addressee_id=EXCLUDED.addressee_id,
                     status=EXCLUDED.status,
                     weekly_tests_target=EXCLUDED.weekly_tests_target,
                     updated_at=EXCLUDED.updated_at,
                     responded_at=EXCLUDED.responded_at""",
                (row["id"], row["requester_id"], row["addressee_id"],
                 row["status"], row["weekly_tests_target"],
                 row.get("created_at") or _now(), row["updated_at"],
                 row.get("responded_at")))
    else:
        with _lock:
            _mem["requests"][row["id"]] = dict(row)
    return row


def _other_id(row, student_id):
    return row["addressee_id"] if row["requester_id"] == str(student_id) \
        else row["requester_id"]


def discover(student_id, display_name=None, class_level=None, limit=50):
    """Students in the same class level who share at least one subject.
    Identity is initials-only unless that student opted in to their name."""
    sid = _require_student(student_id, display_name, class_level)
    identities = _identities()
    me = identities.get(sid, {})
    my_class = me.get("class_level") or class_level
    subjects = _subjects_map()
    mine = subjects.get(sid, [])
    if not my_class:
        raise AdvancedError(
            "Tell us your class level first, so we can match you with "
            "study partners in your own class - it only takes a second.")
    if not mine:
        return {"items": [], "class_level": my_class, "your_subjects": [],
                "message": "Reading alone can be hard, especially when a topic "
                           "was rushed in class. Choose your subjects first, "
                           "and we will find you a study partner who shares them - "
                           "someone to revise with, keep streaks with, and "
                           "encourage on the days motivation is low."}
    relationships = {}
    for row in _all_requests(sid):
        relationships[_other_id(row, sid)] = row["status"]
    xp_total, _ = _xp_map()
    items = []
    for other, identity in identities.items():
        if other == sid or identity.get("class_level") != my_class:
            continue
        shared = [s for s in mine if s in subjects.get(other, [])]
        if not shared:
            continue
        if relationships.get(other) == "accepted":
            continue  # already partners; they appear in list_partners
        entry = _public_identity(other, identities)
        entry.update({
            "shared_subjects": shared,
            "shared_subject_names": [SUBJECT_NAMES[s] for s in shared],
            "xp": xp_total.get(other, 0),
            "relationship": relationships.get(other),  # pending/declined/…
        })
        items.append(entry)
    items.sort(key=lambda e: (-len(e["shared_subjects"]), -e["xp"],
                              e["student_id"]))
    limit = max(1, min(int(limit or 50), 100))
    return {"items": items[:limit], "class_level": my_class,
            "your_subjects": mine,
            "privacy_note": "Your privacy is safe: students show as initials "
                            "only, unless they choose to show their display name."}


def request_partner(student_id, partner_id, display_name=None,
                    class_level=None):
    """Send a study-partner request. Re-requesting after a decline/removal
    reopens the same pair row as pending."""
    sid = _require_student(student_id, display_name, class_level)
    other = str(partner_id or "")
    if not other or other == sid:
        raise AdvancedError("Choose a fellow student to be your study partner - you cannot partner with yourself.")
    if other not in _identities():
        raise AdvancedError("We could not find that student. Check and try another study partner.", 404)
    existing = _pair_row(sid, other)
    if existing:
        if existing["status"] == "accepted":
            raise AdvancedError("Good news - you two are already study partners. Go and revise together!", 409)
        if existing["status"] == "pending":
            if existing["requester_id"] == sid:
                raise AdvancedError(
                    "You already sent this student a request - give them a little "
                    "time to reply.", 409)
            raise AdvancedError(
                "This student already sent you a request - accept it and "
                "start studying together instead.", 409)
        existing.update(requester_id=sid, addressee_id=other,
                        status="pending", responded_at=None)
        _save_request(existing)
        row = existing
    else:
        row = _save_request({
            "id": str(uuid.uuid4()), "requester_id": sid,
            "addressee_id": other, "status": "pending",
            "weekly_tests_target": DEFAULT_WEEKLY_TESTS_TARGET,
            "created_at": _now(), "responded_at": None})
    return {"request_id": row["id"], "partner_id": other,
            "status": "pending",
            "message": "Request sent! Once they accept, you will have a study partner to revise with, share streaks with, and encourage before exams."}


send_partner_request = request_partner
request_study_partner = request_partner


def _resolve_request(student_id, request_or_partner_id):
    """Accept either a request id or the other student's id."""
    wanted = str(request_or_partner_id or "")
    for row in _all_requests(student_id):
        if row["id"] == wanted or _other_id(row, student_id) == wanted:
            return row
    return None


def accept_partner(student_id, request_or_partner_id, display_name=None,
                   class_level=None):
    sid = _require_student(student_id, display_name, class_level)
    row = _resolve_request(sid, request_or_partner_id)
    if not row or row["status"] != "pending" \
            or row["addressee_id"] != sid:
        raise AdvancedError("No pending request from that student - maybe they already replied. Check your partners list.", 404)
    row.update(status="accepted", responded_at=_now())
    _save_request(row)
    return {"request_id": row["id"], "partner_id": row["requester_id"],
            "status": "accepted", "message": "You now have a study partner! Set a small weekly goal together and keep each other going - no more reading alone and giving up."}


def decline_partner(student_id, request_or_partner_id, display_name=None,
                    class_level=None):
    sid = _require_student(student_id, display_name, class_level)
    row = _resolve_request(sid, request_or_partner_id)
    if not row or row["status"] != "pending" \
            or row["addressee_id"] != sid:
        raise AdvancedError("No pending request from that student - maybe they already replied. Check your partners list.", 404)
    row.update(status="declined", responded_at=_now())
    _save_request(row)
    return {"request_id": row["id"], "partner_id": row["requester_id"],
            "status": "declined", "message": "Request declined. Do not worry - there are other study partners waiting for you."}


def remove_partner(student_id, partner_or_request_id, display_name=None,
                   class_level=None):
    """End an accepted partnership (either side may remove)."""
    sid = _require_student(student_id, display_name, class_level)
    row = _resolve_request(sid, partner_or_request_id)
    if not row or row["status"] != "accepted":
        raise AdvancedError("That student is not your study partner yet - send them a request first.", 404)
    row.update(status="removed", responded_at=_now())
    _save_request(row)
    return {"request_id": row["id"], "partner_id": _other_id(row, sid),
            "status": "removed", "message": "Study partner removed. You can find a new study partner any time."}


def list_requests(student_id, display_name=None, class_level=None):
    sid = _require_student(student_id, display_name, class_level)
    identities = _identities()
    subjects = _subjects_map()
    mine = subjects.get(sid, [])
    incoming, outgoing = [], []
    for row in _all_requests(sid):
        if row["status"] != "pending":
            continue
        other = _other_id(row, sid)
        entry = _public_identity(other, identities)
        shared = [s for s in mine if s in subjects.get(other, [])]
        entry.update({"request_id": row["id"], "status": "pending",
                      "shared_subjects": shared,
                      "created_at": _iso(row.get("created_at"))})
        (incoming if row["addressee_id"] == sid else outgoing).append(entry)
    return {"incoming": incoming, "outgoing": outgoing}


def set_shared_goal(student_id, partner_id, weekly_tests_target,
                    display_name=None, class_level=None):
    """Set the pair's shared goal: tests each partner aims to finish weekly."""
    sid = _require_student(student_id, display_name, class_level)
    try:
        target = int(weekly_tests_target)
    except (TypeError, ValueError):
        raise AdvancedError("Choose a weekly tests target between 1 and 21 - starting small is fine; consistency beats cramming.")
    if isinstance(weekly_tests_target, bool) or not 1 <= target <= 21:
        raise AdvancedError("Choose a weekly tests target between 1 and 21 - starting small is fine; consistency beats cramming.")
    row = _pair_row(sid, str(partner_id or ""))
    if not row or row["status"] != "accepted":
        raise AdvancedError("That student is not your study partner yet - send them a request first.", 404)
    row["weekly_tests_target"] = target
    _save_request(row)
    return {"partner_id": _other_id(row, sid),
            "shared_goal": {"weekly_tests_target": target}}


def list_partners(student_id, display_name=None, class_level=None):
    """Accepted partners with shared subjects, shared streak (the lower of
    the two current streaks - both must show up to grow it), and progress
    toward the shared weekly-tests goal."""
    sid = _require_student(student_id, display_name, class_level)
    identities = _identities()
    subjects = _subjects_map()
    mine = subjects.get(sid, [])
    attempts = _attempts_by_student()
    my_streak = _streak(sid)
    my_week = _tests_this_week(attempts.get(sid, []))
    items = []
    for row in _all_requests(sid):
        if row["status"] != "accepted":
            continue
        other = _other_id(row, sid)
        partner_streak = _streak(other)
        partner_week = _tests_this_week(attempts.get(other, []))
        target = int(row.get("weekly_tests_target")
                     or DEFAULT_WEEKLY_TESTS_TARGET)
        shared = [s for s in mine if s in subjects.get(other, [])]
        entry = _public_identity(other, identities)
        entry.update({
            "request_id": row["id"],
            "shared_subjects": shared,
            "shared_subject_names": [SUBJECT_NAMES[s] for s in shared],
            "your_streak": my_streak["current_streak"],
            "partner_streak": partner_streak["current_streak"],
            "shared_streak": min(my_streak["current_streak"],
                                 partner_streak["current_streak"]),
            "shared_goal": {
                "weekly_tests_target": target,
                "your_tests_this_week": my_week,
                "partner_tests_this_week": partner_week,
                "you_met_goal": my_week >= target,
                "partner_met_goal": partner_week >= target,
                "both_met_goal": my_week >= target
                                 and partner_week >= target,
            },
            "encouragement_messages": ENCOURAGEMENT_MESSAGES,
        })
        items.append(entry)
    return {"items": items,
            "encouragement_messages": ENCOURAGEMENT_MESSAGES}


def send_encouragement(student_id, partner_id, message_id,
                       display_name=None, class_level=None):
    """Send a preset encouragement message to an accepted partner.
    message_id must be one of ENCOURAGEMENT_MESSAGES - free text is
    rejected by design."""
    sid = _require_student(student_id, display_name, class_level)
    if message_id not in _ENCOURAGEMENT:
        raise AdvancedError(
            "Pick one of the ready-made encouragement messages for your "
            "study partner: " + ", ".join(_ENCOURAGEMENT))
    row = _pair_row(sid, str(partner_id or ""))
    if not row or row["status"] != "accepted":
        raise AdvancedError("That student is not your study partner yet - send them a request first.", 404)
    other = _other_id(row, sid)
    message = {"id": str(uuid.uuid4()), "request_id": row["id"],
               "sender_id": sid, "recipient_id": other,
               "message_id": message_id, "created_at": _now()}
    if _db():
        with _conn() as conn:
            conn.execute(
                """INSERT INTO partner_messages
                     (id,request_id,sender_id,recipient_id,message_id)
                   VALUES (%s,%s,%s,%s,%s)""",
                (message["id"], row["id"], sid, other, message_id))
    else:
        with _lock:
            _mem["messages"].append(dict(message))
    return {"message": _message_public(message, sid),
            "sent": True}


send_partner_message = send_encouragement


def _message_public(message, student_id):
    return {
        "id": str(message["id"]),
        "partner_id": message["recipient_id"]
            if message["sender_id"] == str(student_id)
            else message["sender_id"],
        "message_id": message["message_id"],
        "text": _ENCOURAGEMENT.get(message["message_id"], ""),
        "is_you": message["sender_id"] == str(student_id),
        "direction": "sent" if message["sender_id"] == str(student_id)
                     else "received",
        "created_at": _iso(message.get("created_at")),
    }


def list_messages(student_id, partner_id=None, limit=50,
                  display_name=None, class_level=None):
    """Preset encouragement messages sent/received, newest first,
    optionally filtered to one partner."""
    sid = _require_student(student_id, display_name, class_level)
    if _db():
        with _conn() as conn:
            rows = conn.execute(
                """SELECT * FROM partner_messages
                   WHERE sender_id=%s OR recipient_id=%s
                   ORDER BY created_at DESC LIMIT %s""",
                (sid, sid, max(1, min(int(limit or 50), 200)))).fetchall()
        messages = []
        for r in rows:
            m = dict(r)
            for key in ("id", "request_id", "sender_id", "recipient_id"):
                if m.get(key):
                    m[key] = str(m[key])
            messages.append(m)
    else:
        with _lock:
            messages = [dict(m) for m in _mem["messages"]
                        if sid in (m["sender_id"], m["recipient_id"])]
        messages.sort(key=lambda m: str(m.get("created_at")), reverse=True)
    if partner_id:
        messages = [m for m in messages
                    if str(partner_id) in (m["sender_id"],
                                           m["recipient_id"])]
    limit = max(1, min(int(limit or 50), 200))
    return {"items": [_message_public(m, sid) for m in messages[:limit]],
            "encouragement_messages": ENCOURAGEMENT_MESSAGES}


list_partner_messages = list_messages


def partner_leaderboard(student_id, display_name=None, class_level=None):
    """You + your accepted partners ranked by XP, with pass % (pass>=50%)."""
    sid = _require_student(student_id, display_name, class_level)
    identities = _identities()
    partner_ids = [_other_id(r, sid) for r in _all_requests(sid)
                   if r["status"] == "accepted"]
    xp_total, _ = _xp_map()
    attempts = _attempts_by_student()
    entries = []
    for member in [sid] + partner_ids:
        stats = _pass_stats(attempts.get(member, []))
        entry = _public_identity(member, identities, is_you=member == sid)
        entry.update({"xp": xp_total.get(member, 0),
                      "level": gamification.level_for_xp(
                          xp_total.get(member, 0))["level"],
                      "streak": _streak(member)["current_streak"],
                      **stats})
        entries.append(entry)
    entries.sort(key=lambda e: (-e["xp"],
                                -(e["pass_percent"] or 0), e["student_id"]))
    for i, entry in enumerate(entries, 1):
        entry["rank"] = i
    return {"entries": entries,
            "your_rank": next(e["rank"] for e in entries if e["is_you"]),
            "privacy_note": "Your privacy is safe: students show as initials "
                            "only, unless they choose to show their display name."}


# --- exam plan -------------------------------------------------------------------
def _parse_exam_date(value, label):
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value).strip())
    except ValueError:
        raise AdvancedError(
            "Enter the {} date as YYYY-MM-DD.".format(label))


def set_exam_dates(student_id, jamb_date=None, waec_date=None, subjects=None,
                   display_name=None, class_level=None):
    """Save the student's JAMB/WAEC dates and exam subjects. Subjects
    default to their saved study subjects when not given."""
    sid = _require_student(student_id, display_name, class_level)
    jamb = _parse_exam_date(jamb_date, "JAMB")
    waec = _parse_exam_date(waec_date, "WAEC")
    if jamb is None and waec is None:
        raise AdvancedError("Enter your JAMB date, your WAEC date, or both - once we know your exam day, we will count down with you and plan your revision step by step, with no last-minute cramming.")
    if subjects is not None:
        cleaned = _validate_subjects(subjects)
    else:
        cleaned = _subjects_map().get(sid, [])
    plan = {"student_id": sid, "jamb_date": jamb, "waec_date": waec,
            "subjects": cleaned}
    if _db():
        from psycopg.types.json import Jsonb
        with _conn() as conn:
            conn.execute(
                """INSERT INTO student_exam_plans
                     (student_id,jamb_date,waec_date,subjects)
                   VALUES (%s,%s,%s,%s)
                   ON CONFLICT (student_id) DO UPDATE SET
                     jamb_date=EXCLUDED.jamb_date,
                     waec_date=EXCLUDED.waec_date,
                     subjects=EXCLUDED.subjects, updated_at=now()""",
                (sid, jamb, waec, Jsonb(cleaned)))
    else:
        with _lock:
            _mem["exam_plans"][sid] = dict(plan)
    return get_plan(sid)


def _stored_plan(student_id):
    if _db():
        with _conn() as conn:
            row = conn.execute(
                "SELECT * FROM student_exam_plans WHERE student_id=%s",
                (student_id,)).fetchone()
        if not row:
            return None
        plan = dict(row)
        plan["subjects"] = list(plan.get("subjects") or [])
        return plan
    with _lock:
        plan = _mem["exam_plans"].get(str(student_id))
        return dict(plan) if plan else None


def daily_practice_count(days_remaining):
    """Daily practice set size scales up as the nearest exam approaches."""
    if days_remaining is None:
        return 10
    if days_remaining > 90:
        return 10
    if days_remaining > 60:
        return 15
    if days_remaining > 30:
        return 20
    if days_remaining > 7:
        return 30
    return 40


def _daily_practice(student_id, day, exam, subjects, count):
    """Deterministic (student + date seeded) question ids from the
    test_centre exam pool, round-robin across the student's subjects."""
    pool = [q for q in test_centre.exam_questions()
            if (not subjects or q.get("subject_slug") in subjects)
            and (not exam or q.get("exam") == exam)]
    if not pool and exam:  # fall back to either exam's pool
        pool = [q for q in test_centre.exam_questions()
                if not subjects or q.get("subject_slug") in subjects]
    seed = int(hashlib.sha256(
        "exam-plan:{}:{}:{}:{}".format(
            student_id, day.isoformat(), exam or "any",
            ",".join(subjects)).encode()).hexdigest(), 16)
    rng = random.Random(seed)
    by_subject = {}
    for q in pool:
        by_subject.setdefault(q["subject_slug"], []).append(q)
    for questions in by_subject.values():
        rng.shuffle(questions)
    slugs = sorted(by_subject)
    rng.shuffle(slugs)
    chosen, i = [], 0
    while slugs and len(chosen) < min(count, len(pool)):
        subject_pool = by_subject[slugs[i % len(slugs)]]
        idx = i // len(slugs)
        if idx < len(subject_pool):
            chosen.append(subject_pool[idx])
        i += 1
        if i > 10000:
            break
    return {
        "date": day.isoformat(),
        "exam": exam,
        "count": len(chosen),
        "question_ids": [q["id"] for q in chosen],
        "questions": gamification._public_questions(chosen),
        "label": LABEL,
    }


def _topics_of_day(student_id, day, subjects, class_level, count=3):
    """Deterministic topic-of-the-day picks from the module catalogue
    (test_centre.modules()), preferring the student's subjects/class."""
    try:
        groups = test_centre.modules().get("groups", [])
    except Exception:
        groups = []
    candidates = []
    for group in groups:
        if subjects and group.get("subject_slug") not in subjects:
            continue
        if class_level and group.get("class_level") != class_level:
            continue
        for topic in group.get("topics", []):
            candidates.append({
                "subject_slug": group.get("subject_slug"),
                "subject": group.get("subject"),
                "class_level": group.get("class_level"),
                "topic": topic})
    if not candidates and class_level:  # relax class filter before giving up
        return _topics_of_day(student_id, day, subjects, None, count)
    if not candidates and subjects:
        return _topics_of_day(student_id, day, [], class_level, count)
    seed = int(hashlib.sha256(
        "topic-of-day:{}:{}".format(student_id, day.isoformat()).encode()
    ).hexdigest(), 16)
    rng = random.Random(seed)
    rng.shuffle(candidates)
    picked, seen_subjects = [], set()
    for candidate in candidates:  # first pass: one topic per subject
        if candidate["subject_slug"] in seen_subjects:
            continue
        picked.append(candidate)
        seen_subjects.add(candidate["subject_slug"])
        if len(picked) >= count:
            return picked
    for candidate in candidates:
        if candidate not in picked:
            picked.append(candidate)
        if len(picked) >= count:
            break
    return picked


def get_plan(student_id, on=None, display_name=None, class_level=None):
    """Exam countdowns, today's practice set, tutelage tasks (topic of the
    day from the modules) and in-app reminders. Without saved dates, the
    estimated season countdowns from gamification are used and flagged."""
    sid = _require_student(student_id, display_name, class_level)
    day = on or today()
    if isinstance(day, datetime):
        day = day.date()
    identities = _identities()
    my_class = identities.get(sid, {}).get("class_level") or class_level
    plan = _stored_plan(sid)
    subjects = (plan or {}).get("subjects") or _subjects_map().get(sid, [])
    countdowns = []
    if plan and (plan.get("jamb_date") or plan.get("waec_date")):
        configured = True
        for exam, key in (("JAMB", "jamb_date"), ("WAEC", "waec_date")):
            target = plan.get(key)
            if target:
                if isinstance(target, datetime):
                    target = target.date()
                countdowns.append({
                    "exam": exam, "date": target.isoformat(),
                    "days_remaining": (target - day).days,
                    "label": "Your {} exam date - we are counting down with you".format(exam),
                    "source": "student"})
    else:
        configured = False
        for entry in gamification.countdowns(on=day):
            entry = dict(entry)
            entry["days_remaining"] = (
                date.fromisoformat(entry["date"]) - day).days
            countdowns.append(entry)
    upcoming = [c for c in countdowns if c["days_remaining"] >= 0]
    nearest = min(upcoming, key=lambda c: c["days_remaining"]) \
        if upcoming else None
    count = daily_practice_count(
        nearest["days_remaining"] if nearest else None)
    practice = _daily_practice(
        sid, day, nearest["exam"] if nearest else None, subjects, count)
    topics = _topics_of_day(sid, day, subjects, my_class)
    tasks = [{
        "type": "study_topic",
        "title": "Study: {}".format(t["topic"]),
        "subject_slug": t["subject_slug"], "subject": t["subject"],
        "class_level": t["class_level"], "topic": t["topic"],
        "label": "AI-drafted, unofficial, not NERDC-authorised",
    } for t in topics]
    tasks.append({
        "type": "daily_practice",
        "title": "Today's {}-question practice set - take it step by step and finish it".format(
            practice["count"]),
        "question_count": practice["count"],
        "exam": practice["exam"], "label": LABEL})
    if nearest and nearest["days_remaining"] <= 30:
        tasks.append({
            "type": "mock_test",
            "title": "Take one full timed {} TEST this week - feel the real exam pressure now, not on the day".format(
                nearest["exam"]),
            "exam": nearest["exam"]})
    reminders = []
    if not configured:
        reminders.append({
            "id": "set_exam_dates", "type": "setup",
            "title": "Set your exam dates",
            "message": "Add your JAMB/WAEC dates so your plan counts down "
                       "to your real exams and spreads your revision out - "
                       "no more fear, no more cramming everything the "
                       "night before.",
            "due_date": day.isoformat()})
    for c in countdowns:
        days = c["days_remaining"]
        if days < 0:
            message = "Your {} date has passed - update it if you are " \
                      "writing again. Do not worry, we will plan it together.".format(c["exam"])
        elif days == 0:
            message = "Your {} exam is today. Take a breath - you have prepared for this. Go and make yourself and your parents proud. Good luck!".format(c["exam"])
        elif days == 1:
            message = "Your {} exam is tomorrow! Light revision today, sleep early, and trust your preparation.".format(c["exam"])
        else:
            message = "{} days to your {} exam - one topic at a time, and you will be ready.".format(days, c["exam"])
        reminders.append({
            "id": "countdown_" + c["exam"].lower(), "type": "countdown",
            "exam": c["exam"], "days_remaining": days,
            "title": "{} countdown".format(c["exam"]),
            "message": message, "due_date": c["date"]})
    reminders.append({
        "id": "daily_practice", "type": "daily_practice",
        "title": "Today's practice is ready",
        "message": "{} questions picked for you today - finish them and "
                   "today is a win, even if power cuts or data problems tried to spoil "
                   "your plans.".format(
            practice["count"]),
        "due_date": day.isoformat()})
    if topics:
        reminders.append({
            "id": "topic_of_day", "type": "study_topic",
            "title": "Topic of the day - one topic, well understood",
            "message": "{} ({})".format(topics[0]["topic"],
                                        topics[0]["subject"]),
            "due_date": day.isoformat()})
    if nearest and nearest["days_remaining"] <= 7 and \
            nearest["days_remaining"] >= 0:
        reminders.append({
            "id": "final_week", "type": "exam_week",
            "exam": nearest["exam"],
            "days_remaining": nearest["days_remaining"],
            "title": "Final week before {} - you are almost there".format(nearest["exam"]),
            "message": "Light revision, exam-style practice and proper rest - "
                       "no cramming all night. You have prepared for this.",
            "due_date": nearest["date"]})
    return {
        "configured": configured,
        "subjects": subjects,
        "subject_names": [SUBJECT_NAMES[s] for s in subjects
                          if s in SUBJECT_NAMES],
        "class_level": my_class,
        "countdowns": countdowns,
        "nearest_exam": nearest,
        "daily_practice": practice,
        "tutelage_tasks": tasks,
        "topics_of_day": topics,
        "reminders": reminders,
        "label": LABEL,
    }


get_exam_plan = get_plan


# --- pricing ---------------------------------------------------------------------
def _validate_service(service_code):
    code = str(service_code or "").strip().lower() \
        .replace("-", "_").replace(" ", "_")
    if code == "bundle":
        code = ALL_ACCESS
    if code not in SERVICES:
        raise AdvancedError(
            "Unknown service: {}. Choose from: {}".format(
                service_code or "(empty)", ", ".join(SERVICE_CODES)))
    return code


def _decimal(value, label):
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise AdvancedError(
            "THINKTANK_PRICING_JSON: {} must be a number.".format(label))
    if not number.is_finite() or number <= 0:
        raise AdvancedError(
            "THINKTANK_PRICING_JSON: {} must be positive.".format(label))
    return number


def _pricing_table():
    """PRICING merged with the THINKTANK_PRICING_JSON env override.

    Override shape: {"GH": {"currency": "GHS", "amount": 25}} (a bare
    number amount is also accepted). Amounts are per service per week.
    The currency of a country already in PRICING cannot be changed by
    the override, and a new country must supply "ngn_per_unit" - both
    so the NGN 1,999-equivalent floor in price_for() stays enforceable.
    """
    table = {cc: {"currency": entry["currency"],
                  "amount": Decimal(entry["amount"]),
                  "ngn_per_unit": None}
             for cc, entry in PRICING.items()}
    raw = os.environ.get("THINKTANK_PRICING_JSON")
    if not raw:
        return table
    try:
        override = json.loads(raw)
    except ValueError:
        raise AdvancedError("THINKTANK_PRICING_JSON is not valid JSON.")
    if not isinstance(override, dict):
        raise AdvancedError(
            "THINKTANK_PRICING_JSON must be a JSON object by country.")
    for country_key, entry in override.items():
        cc = _COUNTRY_NAMES.get(str(country_key).strip().lower(),
                                str(country_key).strip().upper())
        if len(cc) != 2 or not cc.isalpha():
            raise AdvancedError(
                "THINKTANK_PRICING_JSON: {!r} is not a country code."
                .format(country_key))
        if isinstance(entry, (int, float, str)):
            entry = {"amount": entry}
        if not isinstance(entry, dict):
            raise AdvancedError(
                "THINKTANK_PRICING_JSON: {} must be an object."
                .format(cc))
        amount = entry.get("amount", entry.get("per_service_amount"))
        if amount is None:
            raise AdvancedError(
                "THINKTANK_PRICING_JSON: {} needs an amount.".format(cc))
        base = PRICING.get(cc)
        currency = str(entry.get("currency")
                       or (base or {}).get("currency") or "").upper()
        if len(currency) != 3 or not currency.isalpha():
            raise AdvancedError(
                "THINKTANK_PRICING_JSON: {} needs a 3-letter currency."
                .format(cc))
        if base and currency != base["currency"]:
            raise AdvancedError(
                "THINKTANK_PRICING_JSON: {} currency cannot change from "
                "{} (owner review needed to reprice in another currency)."
                .format(cc, base["currency"]))
        rate = entry.get("ngn_per_unit",
                         entry.get("ngn_equivalent_per_unit"))
        if rate is None and base is None:
            raise AdvancedError(
                "THINKTANK_PRICING_JSON: new country {} needs "
                "ngn_per_unit so the NGN 1,999-equivalent floor can be "
                "enforced.".format(cc))
        table[cc] = {
            "currency": currency,
            "amount": _decimal(amount, cc + " amount"),
            "ngn_per_unit": _decimal(rate, cc + " ngn_per_unit")
                            if rate is not None else None,
        }
    return table


def _amount_out(amount):
    return int(amount) if amount == amount.to_integral_value() \
        else float(amount)


def price_for(country, service=ALL_ACCESS, service_code=None):
    """Weekly price for one service in a country's currency.

    Returns {country, service_code, currency, amount, minor_units, ...}
    where amount is in major units (e.g. 20 GHS) and minor_units in
    minor units (2000 pesewas). all_access is double the per-service
    amount. The result is never below approximately the NGN 1,999
    equivalent per service (NGN 3,999 for all_access): each PRICING
    amount is treated as that approximate equivalent and acts as a
    floor, so a lower THINKTANK_PRICING_JSON override is clamped up to
    it (floor_applied says when). Unknown countries fall back to NG/NGN
    pricing rather than risk undercharging. Assumption for owner
    review: no stronger-currency "+2000 premium" is applied - whether
    that meant +NGN 1,999 equivalent or +2,000 units of the stronger
    currency is ambiguous and must be clarified before charging it.
    """
    code = _validate_service(service_code if service_code is not None
                             else service)
    table = _pricing_table()
    cc = _COUNTRY_NAMES.get(str(country or "").strip().lower(),
                            str(country or "").strip().upper())
    if cc not in table:
        cc = "NG"
    entry = table[cc]
    per_service = entry["amount"]
    if cc == "NG" and per_service == 2000:
        # Legacy override from before the 2026-12-28 price change.
        per_service = Decimal(1999)
    floor = Decimal(PRICING[cc]["amount"]) if cc in PRICING else Decimal(0)
    if entry.get("ngn_per_unit"):
        floor = max(floor, Decimal(1999) / entry["ngn_per_unit"])
    floor_applied = per_service < floor
    if floor_applied:
        per_service = floor
    multiplier = 2 if code == ALL_ACCESS else (2.5 if code.endswith("_test") else 1)
    # Round up to whole minor units so rounding never dips below floor.
    minor_units = math.ceil(per_service * Decimal(str(multiplier)) * 100)
    if cc == "NG" and per_service == 1999:
        # Exact psychological prices (not simple multiples of ₦1,999).
        minor_units = (399900 if code == ALL_ACCESS
                       else 499900 if code.endswith("_test") else 199900)
    amount = Decimal(minor_units) / 100
    return {
        "country": cc,
        "service_code": code,
        "currency": entry["currency"],
        "amount": _amount_out(amount),
        "minor_units": minor_units,
        "amount_minor": minor_units,
        "per_service_amount": _amount_out(
            Decimal(math.ceil(per_service * 100)) / 100),
        "days": BUNDLE_DAYS,
        "floor_applied": floor_applied,
    }


# --- 7-day per-service / bundle entitlements ---------------------------------------
def _row_service(row):
    # Rows written before service_code existed were whole-bundle grants.
    return row.get("service_code") or ALL_ACCESS


def _covers(row, service_code):
    """An all_access row covers every service; a single-service row
    covers only itself (never all_access)."""
    if _row_service(row) == service_code:
        return True
    # All-Access covers Study Partners + Exam Plan; every examination
    # practice is NGN5,000/week bought separately.
    return _row_service(row) == ALL_ACCESS and not service_code.endswith("_test")


def _bundle_rows(student_id):
    if _db():
        with _conn() as conn:
            rows = conn.execute(
                """SELECT * FROM bundle_entitlements WHERE student_id=%s
                   ORDER BY starts_at""", (student_id,)).fetchall()
        return [dict(r, id=str(r["id"]), student_id=str(r["student_id"]))
                for r in rows]
    with _lock:
        return [dict(r) for r in _mem["bundle"]
                if r["student_id"] == str(student_id)]


def _service_status(rows, service_code, moment):
    covering = [r for r in rows if _covers(r, service_code)]
    active = any(_now(r["starts_at"]) <= moment < _now(r["expires_at"])
                 for r in covering)
    expiry = max((_now(r["expires_at"]) for r in covering
                  if _now(r["expires_at"]) > moment), default=None)
    return {
        "service_code": service_code,
        "label": SERVICES[service_code]["label"],
        "active": active,
        "expires_at": _iso(expiry) if expiry else None,
        "price_kobo": SERVICES[service_code]["price_kobo"],
        "days_remaining": math.ceil(
            (expiry - moment).total_seconds() / 86400) if expiry else 0,
    }


def bundle_status(student_id, now=None, display_name=None, class_level=None):
    """Entitlement status. Top-level active/has_bundle/expires_at refer
    to all_access only; `services` reports every service (each
    {active, expires_at, price_kobo, ...}), where a service counts as
    active if the student holds it directly or via all_access."""
    sid = _require_student(student_id, display_name, class_level)
    moment = _now(now)
    rows = _bundle_rows(sid)
    services = {code: _service_status(rows, code, moment)
                for code in SERVICE_CODES}
    bundle = services[ALL_ACCESS]
    profile = gamification.ensure_profile(sid)
    return {
        "active": bundle["active"],
        "has_bundle": bundle["active"],
        "product_code": BUNDLE_PRODUCT_CODE,
        "price_kobo": BUNDLE_PRICE_KOBO,
        "price_naira": BUNDLE_PRICE_KOBO // 100,
        "bundle_days": BUNDLE_DAYS,
        "expires_at": bundle["expires_at"],
        "days_remaining": bundle["days_remaining"],
        "services": services,
        "free_week_credits": profile["free_week_credits"],
        "entitlements": [{
            "id": str(r["id"]), "source": r["source"],
            "source_ref": r["source_ref"],
            "service_code": _row_service(r),
            "starts_at": _iso(r["starts_at"]),
            "expires_at": _iso(r["expires_at"]),
        } for r in rows],
    }


def has_service(student_id, service, now=None, service_code=None):
    """True if the student currently holds `service` directly or via an
    active all_access bundle. has_service(sid, 'all_access') is true
    only for an all_access grant, never for single services."""
    code = _validate_service(service_code if service_code is not None
                             else service)
    if not student_id:
        return False
    moment = _now(now)
    return any(_covers(r, code)
               and _now(r["starts_at"]) <= moment < _now(r["expires_at"])
               for r in _bundle_rows(student_id))


def has_bundle(student_id, now=None):
    """True only with an active all_access bundle (single-service
    unlocks do not count)."""
    return has_service(student_id, ALL_ACCESS, now=now)


def grant_bundle(student_id, source, source_ref, days=BUNDLE_DAYS, now=None,
                 display_name=None, class_level=None,
                 service_code=ALL_ACCESS):
    """Grant `days` of one service (default all_access, i.e. every
    service). Stacking: a grant starts when the student's existing
    coverage of that service ends - so re-buying the same service (or
    buying a service already covered by all_access) queues after the
    current expiry, while different services run in parallel and an
    all_access upgrade starts immediately. Idempotent on (student,
    source, source_ref, service_code): replaying the same
    payment/credit never double-grants, but one source_ref may grant
    different services separately."""
    code = _validate_service(service_code)
    sid = _require_student(student_id, display_name, class_level)
    source = str(source or "").strip()
    source_ref = str(source_ref or "").strip()
    if not source or not source_ref:
        raise AdvancedError("A grant source and reference are required.")
    try:
        days = int(days)
    except (TypeError, ValueError):
        raise AdvancedError("Grant days must be a whole number.")
    if days <= 0:
        raise AdvancedError("Grant days must be positive.")
    moment = _now(now)
    existing = [r for r in _bundle_rows(sid)
                if r["source"] == source
                and str(r["source_ref"]) == source_ref
                and _row_service(r) == code]
    if existing:
        result = bundle_status(sid, now=moment)
        result.update(granted=False, already_granted=True,
                      service_code=code,
                      entitlement_id=str(existing[0]["id"]))
        return result
    starts = moment
    for r in _bundle_rows(sid):
        # Queue behind existing coverage of this service. For an
        # all_access grant only all_access rows cover it, so upgrading
        # from a single service still starts right away.
        if _covers(r, code) and _now(r["expires_at"]) > starts:
            starts = _now(r["expires_at"])
    row = {"id": str(uuid.uuid4()), "student_id": sid, "source": source,
           "source_ref": source_ref, "service_code": code,
           "starts_at": starts,
           "expires_at": starts + timedelta(days=days),
           "created_at": moment}
    if _db():
        with _conn() as conn:
            inserted = conn.execute(
                """INSERT INTO bundle_entitlements
                     (id,student_id,source,source_ref,service_code,
                      starts_at,expires_at)
                   VALUES (%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (student_id,source,source_ref,service_code)
                     DO NOTHING
                   RETURNING id""",
                (row["id"], sid, source, source_ref, code,
                 row["starts_at"], row["expires_at"])).fetchone()
        if not inserted:  # concurrent replay won the race
            result = bundle_status(sid, now=moment)
            result.update(granted=False, already_granted=True,
                          service_code=code)
            return result
    else:
        with _lock:
            if any(r["student_id"] == sid and r["source"] == source
                   and str(r["source_ref"]) == source_ref
                   and _row_service(r) == code
                   for r in _mem["bundle"]):
                result = bundle_status(sid, now=moment)
                result.update(granted=False, already_granted=True,
                              service_code=code)
                return result
            _mem["bundle"].append(dict(row))
    result = bundle_status(sid, now=moment)
    result.update(granted=True, already_granted=False, service_code=code,
                  entitlement_id=row["id"],
                  granted_starts_at=_iso(row["starts_at"]),
                  granted_expires_at=_iso(row["expires_at"]))
    return result


def redeem_free_week(student_id, now=None, display_name=None,
                     class_level=None, service_code=ALL_ACCESS):
    """Spend one gamification free-week credit for 7 days of one service
    (default all_access). The service is validated before the credit is
    touched, and the credit is decremented atomically; no credit means
    no grant."""
    code = _validate_service(service_code)
    sid = _require_student(student_id, display_name, class_level)
    if _db():
        with _conn() as conn:
            updated = conn.execute(
                """UPDATE gamification_profiles
                   SET free_week_credits=free_week_credits-1,
                       updated_at=now()
                   WHERE student_id=%s AND free_week_credits>0
                   RETURNING free_week_credits""", (sid,)).fetchone()
        if not updated:
            raise AdvancedError(
                "You have no free-week credits yet. Invite a friend with your referral code and you both earn one - or unlock this week for \u20a61,999/service, or All-Access (Study Partners + Exam Plan) for \u20a63,999/week.", 409)
        remaining = int(updated["free_week_credits"])
    else:
        with gamification._lock:
            profile = gamification._mem["profiles"].get(sid)
            if not profile or profile.get("free_week_credits", 0) <= 0:
                raise AdvancedError(
                    "You have no free-week credits yet. Invite a friend with your referral code and you both earn one - or unlock this week for \u20a61,999/service, or All-Access (Study Partners + Exam Plan) for \u20a63,999/week.", 409)
            profile["free_week_credits"] -= 1
            remaining = profile["free_week_credits"]
    try:
        result = grant_bundle(sid, "free_week_credit", str(uuid.uuid4()),
                              days=BUNDLE_DAYS, now=now, service_code=code)
    except Exception:
        # Refund the credit if the grant could not be recorded.
        if _db():
            with _conn() as conn:
                conn.execute(
                    """UPDATE gamification_profiles
                       SET free_week_credits=free_week_credits+1,
                           updated_at=now() WHERE student_id=%s""", (sid,))
        else:
            with gamification._lock:
                gamification._mem["profiles"][sid]["free_week_credits"] += 1
        raise
    result.update(redeemed=True, free_week_credits=remaining,
                  service_code=code,
                  message="Free week redeemed - enjoy! 7 days of {} access "
                          "added. Use it well, a little every day.".format(SERVICES[code]["label"]))
    return result


# --- extended global leaderboard -----------------------------------------------------
def _leader_entry(student_id, identities, xp_total, attempts, is_you=False):
    stats = _pass_stats(attempts.get(student_id, []))
    entry = _public_identity(student_id, identities, is_you=is_you)
    entry.update({
        "xp": xp_total.get(student_id, 0),
        "level": gamification.level_for_xp(xp_total.get(student_id, 0))
                 ["level"],
        "streak": _streak(student_id)["current_streak"],
        **stats,
    })
    return entry


def global_leaderboard(student_id, limit=50, display_name=None,
                       class_level=None):
    """Overall XP ranking with streak, pass % / failure rate (pass>=50%),
    weekly champions (XP earned in the last 7 days) and subject
    kings/queens (best pass % per subject, min attempts)."""
    sid = _require_student(student_id, display_name, class_level)
    identities = _identities()
    xp_total, xp_weekly = _xp_map()
    attempts = _attempts_by_student()
    member_ids = [m for m in identities
                  if xp_total.get(m, 0) > 0 or m == sid]
    if sid not in member_ids:
        member_ids.append(sid)
    ranked = sorted(
        member_ids,
        key=lambda m: (-xp_total.get(m, 0),
                       -(_pass_stats(attempts.get(m, []))["pass_percent"]
                         or 0),
                       m))
    limit = max(1, min(int(limit or 50), 100))
    entries, your_rank, you = [], None, None
    for i, member in enumerate(ranked, 1):
        if member == sid:
            your_rank = i
            you = _leader_entry(member, identities, xp_total, attempts,
                                is_you=True)
            you["rank"] = i
        if i <= limit:
            entry = you if member == sid else _leader_entry(
                member, identities, xp_total, attempts)
            entry["rank"] = i
            entries.append(entry)
    weekly_ranked = sorted(
        (m for m in identities if xp_weekly.get(m, 0) > 0),
        key=lambda m: (-xp_weekly[m], m))[:5]
    weekly_champions = []
    for i, member in enumerate(weekly_ranked, 1):
        entry = _public_identity(member, identities, is_you=member == sid)
        entry.update({"rank": i, "xp_last_7_days": xp_weekly[member],
                      "xp": xp_total.get(member, 0)})
        weekly_champions.append(entry)
    subject_champions = []
    for slug, name in SUBJECTS:
        best = None
        for member, rows in attempts.items():
            if member not in identities:
                continue
            subject_rows = [a for a in rows
                            if a.get("subject_slug") == slug]
            if len(subject_rows) < SUBJECT_CHAMPION_MIN_ATTEMPTS:
                continue
            stats = _pass_stats(subject_rows)
            key = (stats["pass_percent"], stats["attempts"],
                   xp_total.get(member, 0))
            if best is None or key > best[0]:
                best = (key, member, stats)
        if best is None:
            subject_champions.append({
                "subject_slug": slug, "subject": name, "champion": None,
                "min_attempts": SUBJECT_CHAMPION_MIN_ATTEMPTS})
        else:
            _, member, stats = best
            champion = _public_identity(member, identities,
                                        is_you=member == sid)
            champion.update(stats)
            subject_champions.append({
                "subject_slug": slug, "subject": name,
                "champion": champion,
                "min_attempts": SUBJECT_CHAMPION_MIN_ATTEMPTS})
    return {
        "entries": entries,
        "your_rank": your_rank,
        "you": you,
        "weekly_champions": weekly_champions,
        "subject_champions": subject_champions,
        # Same list under the kings/queens name (gender-neutral champion
        # entries; we never infer a student's gender).
        "subject_kings_queens": subject_champions,
        "pass_mark_percent": PASS_MARK_PERCENT,
        "privacy_note": "Your privacy is safe: students show as initials "
                        "only, unless they choose to show their display name.",
    }
