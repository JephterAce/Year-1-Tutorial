"""Global search, Continue Learning and the weak-topic coach.

Search only ever surfaces published, curriculum-approved topics (the same
gate as the public catalogue) plus active subjects. Continue Learning and
the coach read the student's own progress/test history; the coach ranks
weakness from real attempts and recommends published topics, inventing
nothing when there is no history yet.
"""
from database import connection, table_columns

SUBJECT_NAMES = {
    "english-language": "English Language",
    "general-mathematics": "General Mathematics",
    "further-mathematics": "Further Mathematics",
    "biology": "Biology",
    "chemistry": "Chemistry",
    "physics": "Physics",
}
WEAK_THRESHOLD = 60.0        # subject average below this needs work
PRACTICE_WEAK_THRESHOLD = 70.0
MIN_PRACTICE_ATTEMPTS = 2


def _iso(value):
    return value.isoformat() if value is not None and hasattr(value, "isoformat") else value


def _like(query):
    escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def search_catalogue(query, limit=20):
    query = (query or "").strip()[:100]
    if len(query) < 2:
        return {"query": query, "topics": [], "subjects": []}
    limit = max(1, min(int(limit or 20), 50))
    pattern = _like(query)
    with connection() as conn:
        topics = conn.execute(
            """SELECT t.id,t.title,t.summary,t.class_level,
                      s.slug AS subject_slug,s.name AS subject
               FROM topics t
               JOIN subjects s ON s.id=t.subject_id
               JOIN curriculum_versions cv ON cv.id=t.curriculum_version_id
               JOIN curriculum_source_records csr
                 ON csr.id=t.curriculum_source_record_id
               WHERE t.status='published' AND t.curriculum_status='published'
                 AND cv.version_code='nerdc_ssec_2025'
                 AND csr.verification_status='approved'
                 AND (t.title ILIKE %s ESCAPE '\\'
                      OR COALESCE(t.summary,'') ILIKE %s ESCAPE '\\'
                      OR s.name ILIKE %s ESCAPE '\\')
               ORDER BY (t.title ILIKE %s ESCAPE '\\') DESC,
                        t.class_level,s.sort_order,t.title
               LIMIT %s""",
            (pattern, pattern, pattern, pattern, limit),
        ).fetchall()
        subjects = conn.execute(
            """SELECT slug,name FROM subjects
               WHERE is_active=true AND name ILIKE %s ESCAPE '\\'
               ORDER BY sort_order,name LIMIT 10""",
            (pattern,),
        ).fetchall()
    return {
        "query": query,
        "topics": [{
            "topic_id": str(row["id"]), "title": row["title"],
            "summary": row["summary"], "class_level": row["class_level"],
            "subject": row["subject"], "subject_slug": row["subject_slug"],
            "url": f"/lesson.html?topic={row['id']}",
        } for row in topics],
        "subjects": [{"slug": row["slug"], "name": row["name"],
                      "url": f"/index.html#subjects"} for row in subjects],
    }


def _has_table(conn, table):
    return bool(table_columns(conn, table).get(table))


def continue_learning(student_id):
    """Most recent lesson and most recent test, with resume links."""
    with connection() as conn:
        lesson = conn.execute(
            """SELECT t.id,t.title,t.class_level,s.name AS subject,
                      lp.completed_at,lp.last_accessed_at,lp.updated_at
               FROM student_topic_progress lp
               JOIN topics t ON t.id=lp.topic_id
               JOIN subjects s ON s.id=t.subject_id
               WHERE lp.student_id=%s AND t.status='published'
                 AND t.curriculum_status='published'
               ORDER BY lp.updated_at DESC LIMIT 1""",
            (student_id,),
        ).fetchone()
        test = conn.execute(
            """SELECT a.title,s.name AS subject,x.status,x.percentage,
                      x.started_at,x.submitted_at,x.created_at
               FROM assessment_attempts x
               JOIN assessments a ON a.id=x.assessment_id
               JOIN subjects s ON s.id=a.subject_id
               WHERE x.student_id=%s AND x.status <> 'briefing'
               ORDER BY x.created_at DESC LIMIT 1""",
            (student_id,),
        ).fetchone()
        centre = None
        if _has_table(conn, "test_centre_attempts"):
            centre = conn.execute(
                """SELECT kind,exam,subject_slug,class_level,status,score,total,
                          started_at,submitted_at
                   FROM test_centre_attempts WHERE student_id=%s
                   ORDER BY started_at DESC LIMIT 1""",
                (student_id,),
            ).fetchone()
    last_lesson = None
    if lesson:
        last_lesson = {
            "topic_id": str(lesson["id"]), "title": lesson["title"],
            "subject": lesson["subject"], "class_level": lesson["class_level"],
            "completed": lesson["completed_at"] is not None,
            "last_accessed_at": _iso(lesson["last_accessed_at"]),
            "url": f"/lesson.html?topic={lesson['id']}",
        }
    candidates = []
    if test:
        candidates.append({
            "kind": "assessment", "title": test["title"],
            "subject": test["subject"], "status": test["status"],
            "percentage": (float(test["percentage"])
                           if test["percentage"] is not None else None),
            "at": _iso(test["submitted_at"] or test["started_at"]
                       or test["created_at"]),
            "url": "/assessment.html",
        })
    if centre:
        pct = (round(100 * centre["score"] / centre["total"], 1)
               if centre["score"] is not None and centre["total"] else None)
        label = centre["exam"] or ("Module after-test"
                                   if centre["kind"] == "module" else "Test")
        candidates.append({
            "kind": "test_centre",
            "title": f"{label} — {SUBJECT_NAMES.get(centre['subject_slug'], centre['subject_slug'])}",
            "subject": SUBJECT_NAMES.get(centre["subject_slug"],
                                         centre["subject_slug"]),
            "status": centre["status"], "percentage": pct,
            "at": _iso(centre["submitted_at"] or centre["started_at"]),
            "url": "/test-centre.html",
        })
    candidates.sort(key=lambda item: item["at"] or "", reverse=True)
    last_test = candidates[0] if candidates else None
    resume = None
    if last_lesson and not last_lesson["completed"]:
        resume = {"type": "lesson", **last_lesson}
    elif last_test and last_test["status"] in ("in_progress", "briefing"):
        resume = {"type": "test", **last_test}
    elif last_lesson:
        resume = {"type": "lesson", **last_lesson}
    elif last_test:
        resume = {"type": "test", **last_test}
    return {"last_lesson": last_lesson, "last_test": last_test, "resume": resume}


def rank_weak_subjects(subject_rows):
    """subject_rows: dicts with subject, slug, attempts, average (0-100).

    Returns weakest-first subjects below the threshold (or the single
    weakest when all are at/above it but history exists, flagged focus).
    """
    scored = [r for r in subject_rows
              if r.get("attempts") and r.get("average") is not None]
    scored.sort(key=lambda r: (r["average"], -r["attempts"]))
    weak = [r for r in scored if r["average"] < WEAK_THRESHOLD][:3]
    if weak:
        return [{**r, "level": "weak"} for r in weak]
    if scored and scored[0]["average"] < 80:
        return [{**scored[0], "level": "focus"}]
    return []


def weak_topic_coach(student_id, class_level=None):
    with connection() as conn:
        practice = conn.execute(
            """SELECT t.id,t.title,t.class_level,s.name AS subject,
                      s.slug AS subject_slug,
                      count(*) AS attempts,
                      count(*) FILTER (WHERE pa.is_correct) AS correct
               FROM student_lesson_practice_attempts pa
               JOIN topics t ON t.id=pa.topic_id
               JOIN subjects s ON s.id=t.subject_id
               WHERE pa.student_id=%s AND t.status='published'
                 AND t.curriculum_status='published'
               GROUP BY t.id,t.title,t.class_level,s.name,s.slug
               HAVING count(*) >= %s""",
            (student_id, MIN_PRACTICE_ATTEMPTS),
        ).fetchall()
        assessments = conn.execute(
            """SELECT s.slug,s.name AS subject,count(*) AS attempts,
                      avg(x.percentage) AS average
               FROM assessment_attempts x
               JOIN assessments a ON a.id=x.assessment_id
               JOIN subjects s ON s.id=a.subject_id
               WHERE x.student_id=%s AND x.percentage IS NOT NULL
               GROUP BY s.slug,s.name""",
            (student_id,),
        ).fetchall()
        centre_rows = []
        if _has_table(conn, "test_centre_attempts"):
            centre_rows = conn.execute(
                """SELECT subject_slug,count(*) AS attempts,
                          avg(100.0 * score / NULLIF(total,0)) AS average
                   FROM test_centre_attempts
                   WHERE student_id=%s AND score IS NOT NULL AND total > 0
                   GROUP BY subject_slug""",
                (student_id,),
            ).fetchall()
        # Merge subject evidence, weighting each source by attempts.
        merged = {}
        for row in list(assessments) + list(centre_rows):
            slug = row["slug"] if "slug" in row else row["subject_slug"]
            attempts = int(row["attempts"] or 0)
            average = float(row["average"]) if row["average"] is not None else None
            if not attempts or average is None:
                continue
            entry = merged.setdefault(slug, {
                "slug": slug,
                "subject": row.get("subject") or SUBJECT_NAMES.get(slug, slug),
                "attempts": 0, "_weighted": 0.0})
            entry["attempts"] += attempts
            entry["_weighted"] += average * attempts
        subject_rows = []
        for entry in merged.values():
            entry["average"] = round(entry.pop("_weighted") / entry["attempts"], 1)
            subject_rows.append(entry)
        weak_subjects = rank_weak_subjects(subject_rows)
        recommendations = []
        for subject in weak_subjects:
            topics = conn.execute(
                """SELECT t.id,t.title,t.class_level,
                          (lp.completed_at IS NOT NULL) AS completed
                   FROM topics t
                   JOIN subjects s ON s.id=t.subject_id
                   LEFT JOIN student_topic_progress lp
                     ON lp.topic_id=t.id AND lp.student_id=%s
                   WHERE s.slug=%s AND t.status='published'
                     AND t.curriculum_status='published'
                     AND (%s IS NULL OR t.class_level=%s)
                   ORDER BY (lp.completed_at IS NOT NULL),t.sort_order,t.title
                   LIMIT 3""",
                (student_id, subject["slug"], class_level, class_level),
            ).fetchall()
            subject["recommended_topics"] = [{
                "topic_id": str(t["id"]), "title": t["title"],
                "class_level": t["class_level"],
                "completed": bool(t["completed"]),
                "url": f"/lesson.html?topic={t['id']}",
            } for t in topics]
            recommendations.extend(subject["recommended_topics"])
    weak_topics = []
    for row in practice:
        attempts, correct = int(row["attempts"]), int(row["correct"])
        accuracy = round(100 * correct / attempts, 1) if attempts else None
        if accuracy is not None and accuracy < PRACTICE_WEAK_THRESHOLD:
            weak_topics.append({
                "topic_id": str(row["id"]), "title": row["title"],
                "subject": row["subject"], "subject_slug": row["subject_slug"],
                "class_level": row["class_level"], "attempts": attempts,
                "accuracy": accuracy,
                "url": f"/lesson.html?topic={row['id']}",
                "advice": (f"You got {correct} of {attempts} practice questions "
                           "right here - no shame, your padi, this is exactly "
                           "what practice is for. Re-read the lesson small "
                           "small, then retry and watch your score climb."),
            })
    weak_topics.sort(key=lambda t: (t["accuracy"], -t["attempts"]))
    has_history = bool(practice or subject_rows)
    if not has_history:
        message = ("Take a lesson practice or a test first, your padi - your "
                   "coach will spot your weak topics from your real results, "
                   "so you fix the right things instead of guessing and "
                   "cramming everything.")
    elif weak_topics or weak_subjects:
        message = "Here is where a little focused practice will help most. Small small, one weak topic at a time - that is how WAEC and JAMB scores climb."
    else:
        message = "Strong work, your padi - no weak topics spotted in your recent results. Keep your streak alive and your parents will see the difference."
    return {
        "has_history": has_history, "message": message,
        "weak_topics": weak_topics[:5], "weak_subjects": weak_subjects,
        "recommended_topics": recommendations[:6],
    }
