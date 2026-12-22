"""Staging-only bulk loader for AI-drafted draft lessons.

Loads backend/ai_drafted_lessons/<subject>.json (218 lessons) onto the
matching draft ai_drafted_unofficial topics as draft topic_lesson_content
plus draft practice questions. Labelled 'AI-drafted, unofficial, not
NERDC-authorised'; nothing is approved/published/sold (publish guards in
migration 024 + app checks). Idempotent: topics that already have any
lesson content are skipped.
"""
import json
from pathlib import Path

LABEL = "AI-drafted, unofficial, not NERDC-authorised"
DATA_DIR = Path(__file__).resolve().parent / "ai_drafted_lessons"
_LOCK_KEY = "think-tank-staging-lesson-loader"
SUBJECT_SLUGS = ["english-language", "general-mathematics",
                 "further-mathematics", "biology", "chemistry", "physics"]


def load_lesson_files():
    files = []
    for slug in SUBJECT_SLUGS:
        path = DATA_DIR / f"{slug}.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        files.append(data)
    return files


def validate_lesson(lesson):
    """Raise ValueError unless lesson matches the Studio lesson schema."""
    content = lesson.get("content") or {}
    if content.get("label") != LABEL:
        raise ValueError(f"missing label: {lesson.get('title')}")
    if not str(content.get("intro", "")).strip():
        raise ValueError(f"missing intro: {lesson.get('title')}")
    if len(content.get("learning_objectives") or []) < 3:
        raise ValueError(f"objectives: {lesson.get('title')}")
    sections = content.get("sections") or []
    if len(sections) < 3 or any(
            not str(s.get("heading", "")).strip()
            or len(str(s.get("body", "")).split()) < 40 for s in sections):
        raise ValueError(f"sections too thin: {lesson.get('title')}")
    if len(content.get("key_terms") or []) < 3:
        raise ValueError(f"key_terms: {lesson.get('title')}")
    examples = content.get("worked_examples") or []
    if not examples or not examples[0].get("steps") \
            or not str(examples[0].get("answer", "")).strip():
        raise ValueError(f"worked example: {lesson.get('title')}")
    questions = lesson.get("practice_questions") or []
    if len(questions) < 3:
        raise ValueError(f"practice: {lesson.get('title')}")
    for q in questions:
        if q.get("question_type") not in {"single_choice", "true_false",
                                          "numeric"}:
            raise ValueError(f"question type: {lesson.get('title')}")
        if not str(q.get("prompt", "")).strip() \
                or not str(q.get("explanation", "")).strip():
            raise ValueError(f"question text: {lesson.get('title')}")
        if not isinstance(q.get("answer_key"), dict) \
                or "value" not in q["answer_key"]:
            raise ValueError(f"answer key: {lesson.get('title')}")
        if q["question_type"] == "single_choice":
            options = q.get("options") or []
            ids = [o.get("id") for o in options if isinstance(o, dict)]
            if len(options) < 2 or len(set(ids)) != len(options) \
                    or q["answer_key"]["value"] not in ids:
                raise ValueError(f"options: {lesson.get('title')}")
        elif q.get("options"):
            raise ValueError(f"options not allowed: {lesson.get('title')}")
    if len(json.dumps(content, ensure_ascii=False)) > 60000:
        raise ValueError(f"content too large: {lesson.get('title')}")
    return True


def expected_counts():
    counts = {}
    for data in load_lesson_files():
        counts[data["subject_slug"]] = len(data["lessons"])
    counts["total"] = sum(counts.values())
    return counts


def load_ai_drafted_lessons(conn, admin_id, admin_email=""):
    """Caller owns transaction. Returns created/skipped/missing counts."""
    from psycopg.types.json import Jsonb

    conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (_LOCK_KEY,))
    subjects = {r["slug"]: r["id"] for r in conn.execute(
        "SELECT id,slug FROM subjects WHERE is_active=true").fetchall()}

    totals = {"lessons_created": 0, "lessons_skipped": 0,
              "topics_missing": 0, "practice_questions_created": 0}
    per_subject = {}
    missing = []
    for data in load_lesson_files():
        slug = data["subject_slug"]
        subject_id = subjects.get(slug)
        if not subject_id:
            raise RuntimeError(f"subject unavailable: {slug}")
        rows = conn.execute(
            """SELECT t.id,lower(t.title) AS t,t.class_level,
                      EXISTS (SELECT 1 FROM topic_lesson_content c
                              WHERE c.topic_id=t.id) AS has_lesson
               FROM topics t
               JOIN curriculum_source_records s
                 ON s.id=t.curriculum_source_record_id
               WHERE t.subject_id=%s AND t.status='draft'
                 AND s.source_kind='ai_drafted_unofficial'""",
            (subject_id,)).fetchall()
        topics = {(r["class_level"], r["t"]): r for r in rows}
        created = skipped = missed = 0
        for lesson in data["lessons"]:
            validate_lesson(lesson)
            row = topics.get((lesson["class_level"],
                              lesson["title"].lower()))
            if not row:
                missed += 1
                missing.append(f"{slug} {lesson['class_level']} "
                               f"{lesson['title']}")
                continue
            if row["has_lesson"]:
                skipped += 1
                continue
            content_row = conn.execute(
                """INSERT INTO topic_lesson_content
                     (topic_id,version,content_json,review_status,created_by)
                   VALUES (%s,1,%s,'draft',%s) RETURNING id""",
                (row["id"], Jsonb(lesson["content"]),
                 admin_email or "ai-drafted-loader")).fetchone()
            for index, q in enumerate(lesson["practice_questions"], 1):
                conn.execute(
                    """INSERT INTO lesson_practice_questions
                         (topic_id,lesson_content_id,question_type,prompt,
                          options,answer_key,explanation,sort_order,
                          review_status)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'draft')""",
                    (row["id"], content_row["id"], q["question_type"],
                     q["prompt"],
                     Jsonb(q["options"]) if q.get("options") else None,
                     Jsonb(q["answer_key"]), q["explanation"], index))
                totals["practice_questions_created"] += 1
            row["has_lesson"] = True
            created += 1
        per_subject[slug] = {"created": created, "skipped": skipped,
                             "missing": missed}
        totals["lessons_created"] += created
        totals["lessons_skipped"] += skipped
        totals["topics_missing"] += missed

    conn.execute(
        """INSERT INTO audit_events(actor_admin_id,event_type,entity_type,
                                     entity_id,details)
           VALUES (%s,'admin.staging_ai_drafted_lessons.loaded',
                   'topic_lesson_content','staging',%s)""",
        (admin_id, Jsonb({**totals, "label": LABEL,
                          "per_subject": per_subject})))
    return {**totals, "label": LABEL, "per_subject": per_subject,
            "missing": missing}
