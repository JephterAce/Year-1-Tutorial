"""Upscale data plan (Emmanuel approved 2026-12-24).

Collect less at signup, learn more from usage:
- Optional profile: state, weak subjects, target exam + year,
  referral source (migration 042; pre-migration tolerant).
- Behaviour events: topics opened, audio played, quiz/test activity
  (existing topic-progress / test-centre / daily-activity tables are
  aggregated too, so streaks and weak topics need no duplicate store).
- Admin analytics: one compressed, ranked summary for Emmanuel/Juno.
Growth triggers live in growth.py; email sending stays OFF.
"""
import re
import uuid
from collections import Counter
from datetime import datetime, timezone

from database import connection, table_columns

NIGERIAN_STATES = (
    "Abia", "Adamawa", "Akwa Ibom", "Anambra", "Bauchi", "Bayelsa",
    "Benue", "Borno", "Cross River", "Delta", "Ebonyi", "Edo", "Ekiti",
    "Enugu", "FCT Abuja", "Gombe", "Imo", "Jigawa", "Kaduna", "Kano",
    "Katsina", "Kebbi", "Kogi", "Kwara", "Lagos", "Nasarawa", "Niger",
    "Ogun", "Ondo", "Osun", "Oyo", "Plateau", "Rivers", "Sokoto",
    "Taraba", "Yobe", "Zamfara",
)
TARGET_EXAMS = (
    "WAEC", "JAMB", "BECE", "NECO", "NABTEB", "GCE", "Post-UTME",
    "IJMB", "JUPEB", "IGCSE", "SAT", "IELTS", "TOEFL", "none",
)
REFERRAL_SOURCES = (
    "friend", "teacher", "school", "parent", "whatsapp", "telegram",
    "tiktok", "instagram", "facebook", "youtube", "google", "other",
)
EVENT_TYPES = (
    "topic_opened", "audio_played", "video_opened", "quiz_completed",
    "test_completed", "suggestion_sent", "page_view",
)
UPSCALE_COLUMNS = (
    "state", "weak_subjects", "target_exam", "target_exam_year",
    "referral_source",
)


class UpscaleError(ValueError):
    def __init__(self, code, message=None, status=400):
        super().__init__(message or code)
        self.code, self.status = code, status


def clean_state(value):
    if value is None or str(value).strip() == "":
        return None
    text = " ".join(str(value).split()).lower()
    for state in NIGERIAN_STATES:
        if text == state.lower() or (state == "FCT Abuja" and text in
                                      ("fct", "abuja", "federal capital territory")):
            return state
    raise UpscaleError("invalid_state", "Choose your state from the list.")


def clean_weak_subjects(value):
    """Accept a list or comma-separated text; return a clean list (max 8)."""
    if value is None or value == "" or value == []:
        return None
    items = value if isinstance(value, (list, tuple)) else str(value).split(",")
    cleaned = []
    for item in items:
        text = " ".join(str(item).split())
        if not text:
            continue
        if len(text) > 60:
            raise UpscaleError("invalid_weak_subjects",
                               "Each weak subject must be 60 characters or fewer.")
        if text.lower() not in [c.lower() for c in cleaned]:
            cleaned.append(text)
    if len(cleaned) > 8:
        raise UpscaleError("invalid_weak_subjects",
                           "Pick at most 8 subjects you want extra help with.")
    return cleaned or None


def clean_target_exam(value):
    if value is None or str(value).strip() == "":
        return None
    text = str(value).strip()
    for exam in TARGET_EXAMS:
        if text.lower() == exam.lower():
            return exam
    raise UpscaleError("invalid_target_exam",
                       "Choose your target exam from the list.")


def clean_target_exam_year(value, today=None):
    if value is None or str(value).strip() == "":
        return None
    try:
        year = int(value)
    except (TypeError, ValueError):
        raise UpscaleError("invalid_target_exam_year",
                           "Exam year must be a year like 2027.") from None
    current = (today or datetime.now(timezone.utc)).year
    if not current <= year <= current + 6:
        raise UpscaleError(
            "invalid_target_exam_year",
            f"Exam year must be between {current} and {current + 6}.")
    return year


def clean_referral_source(value):
    if value is None or str(value).strip() == "":
        return None
    text = str(value).strip().lower().replace(" ", "_")
    if text not in REFERRAL_SOURCES:
        raise UpscaleError("invalid_referral_source",
                           "Tell us how you heard about Think Tank.")
    return text


def validate_upscale_profile(data):
    """Clean optional upscale fields present in data; absent = untouched."""
    data = data or {}
    values = {}
    if "state" in data:
        values["state"] = clean_state(data.get("state"))
    if "weak_subjects" in data:
        values["weak_subjects"] = clean_weak_subjects(data.get("weak_subjects"))
    if "target_exam" in data:
        values["target_exam"] = clean_target_exam(data.get("target_exam"))
    if "target_exam_year" in data:
        values["target_exam_year"] = clean_target_exam_year(
            data.get("target_exam_year"))
    if "referral_source" in data:
        values["referral_source"] = clean_referral_source(
            data.get("referral_source"))
    return values


def validate_behaviour_event(data):
    data = data or {}
    event = str(data.get("event_type") or "").strip().lower()
    if event not in EVENT_TYPES:
        raise UpscaleError("invalid_event_type")
    def text(key, limit):
        value = re.sub(r"\s+", " ", str(data.get(key) or "")).strip()
        return value[:limit] or None
    score = data.get("score_percent")
    if score is not None:
        try:
            score = float(score)
        except (TypeError, ValueError):
            raise UpscaleError("invalid_score") from None
        if not 0 <= score <= 100:
            raise UpscaleError("invalid_score")
    return {
        "event_type": event,
        "subject": text("subject", 80),
        "topic_title": text("topic_title", 160),
        "section": text("section", 40),
        "score_percent": score,
    }


def record_behaviour_event(student_id, data):
    """Store one behaviour event; tolerant until migration 042 is applied."""
    event = validate_behaviour_event(data)
    with connection() as conn:
        known = table_columns(conn, "student_behaviour_events")
        if "student_behaviour_events" not in known or not known[
                "student_behaviour_events"]:
            return {"recorded": False, "migration_pending": True,
                    "event_type": event["event_type"]}
        recent = conn.execute(
            "SELECT count(*) AS n FROM student_behaviour_events "
            "WHERE student_id=%s AND created_at>now()-interval '1 hour'",
            (student_id,)).fetchone()
        if recent and int(recent["n"]) >= 300:
            raise UpscaleError("too_many_events", status=429)
        conn.execute(
            """INSERT INTO student_behaviour_events
               (id,student_id,event_type,subject,topic_title,section,
                score_percent)
               VALUES(%s,%s,%s,%s,%s,%s,%s)""",
            (str(uuid.uuid4()), student_id, event["event_type"],
             event["subject"], event["topic_title"], event["section"],
             event["score_percent"]))
    return {"recorded": True, "migration_pending": False,
            "event_type": event["event_type"]}


def _ranked(counter, limit=10):
    return [{"rank": i + 1, "label": label, "count": count}
            for i, (label, count) in enumerate(counter.most_common(limit))]


def summarize(students, events, topic_opens=0, tests=0, active_days=0,
              expiring_soon=0):
    """Pure ranked summary (unit-testable without a database)."""
    students = list(students or [])
    events = list(events or [])
    weak = Counter()
    for row in students:
        for subject in row.get("weak_subjects") or []:
            weak[str(subject)] += 1
    by = lambda key: Counter(str(r.get(key) or "unspecified")
                             for r in students)
    event_counts = Counter(str(e.get("event_type") or "other")
                           for e in events)
    quiz_scores = [float(e["score_percent"]) for e in events
                   if e.get("score_percent") is not None]
    top_weak = _ranked(weak, 10)
    brief = (
        f"{len(students)} student(s); top weak subject: "
        f"{top_weak[0]['label']} ({top_weak[0]['count']}). "
        f"Topics opened {topic_opens}, tests {tests}, "
        f"active student-days {active_days}, expiring within 7 days "
        f"{expiring_soon}."
        if students else "No students yet.")
    return {
        "brief": brief,
        "students_total": len(students),
        "by_class": dict(by("class_level").most_common()),
        "by_state": _ranked(by("state")),
        "by_school": _ranked(by("school_name")),
        "by_target_exam": _ranked(by("target_exam")),
        "by_referral_source": _ranked(by("referral_source")),
        "top_weak_subjects": top_weak,
        "behaviour": {
            "events_by_type": dict(event_counts.most_common()),
            "topics_opened": topic_opens,
            "audio_played": event_counts.get("audio_played", 0),
            "tests_completed": tests,
            "average_quiz_percent": (round(sum(quiz_scores) / len(quiz_scores), 1)
                                     if quiz_scores else None),
            "active_student_days": active_days,
        },
        "expiring_within_7_days": expiring_soon,
        "sending_enabled": False,
    }


def admin_analytics(days=30):
    """Compressed ranked analytics from profile + behaviour + existing
    progress/test/activity/entitlement tables. Missing tables/columns
    (pre-migration) degrade to empty, never error the dashboard."""
    try:
        days = max(1, min(int(days), 365))
    except (TypeError, ValueError):
        days = 30
    with connection() as conn:
        student_cols = table_columns(conn, "students").get("students", set())
        wanted = [c for c in ("class_level", "school_name") + UPSCALE_COLUMNS
                  if c in student_cols]
        students = conn.execute(
            f"SELECT {','.join(wanted) or 'class_level'} FROM students "
            "WHERE is_synthetic_qa=false").fetchall() if wanted else []
        migration_pending = any(c not in student_cols
                                for c in UPSCALE_COLUMNS)

        def scalar(sql, params=()):
            try:
                row = conn.execute(sql, params).fetchone()
                return int(row["n"]) if row else 0
            except Exception:
                return 0

        events = []
        if table_columns(conn, "student_behaviour_events").get(
                "student_behaviour_events"):
            events = conn.execute(
                """SELECT event_type,subject,score_percent
                   FROM student_behaviour_events
                   WHERE created_at>now()-(%s||' days')::interval""",
                (str(days),)).fetchall()
        topic_opens = scalar(
            "SELECT count(*) AS n FROM student_topic_progress "
            "WHERE last_accessed_at>now()-(%s||' days')::interval",
            (str(days),))
        tests = scalar(
            "SELECT count(*) AS n FROM test_centre_attempts "
            "WHERE submitted_at>now()-(%s||' days')::interval",
            (str(days),))
        active_days = scalar(
            "SELECT count(*) AS n FROM daily_activity "
            "WHERE activity_date>=CURRENT_DATE-%s::int", (days,))
        expiring = scalar(
            "SELECT count(DISTINCT student_id) AS n FROM bundle_entitlements "
            "WHERE expires_at>now() AND expires_at<=now()+interval '7 days'")
    result = summarize(students, events, topic_opens, tests, active_days,
                       expiring)
    result["days"] = days
    result["migration_pending"] = migration_pending
    return result
