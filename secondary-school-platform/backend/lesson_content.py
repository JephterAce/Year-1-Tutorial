"""Entitlement-checked lesson notes, practice and topic progress."""
from decimal import Decimal
from database import connection
from psycopg.types.json import Jsonb


class LessonContentError(ValueError):
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code, self.status = code, status


def _require_entitlement(conn, student_id, topic_id):
    row = conn.execute(
        """SELECT 1 FROM entitlements
           WHERE student_id=%s AND topic_id=%s AND revoked_at IS NULL LIMIT 1""",
        (student_id, topic_id),
    ).fetchone()
    if not row:
        raise LessonContentError("entitlement_required", "Unlock this lesson, your padi, to open its notes and practice: Normal audio is \u20a61,000 for this topic (one clear voice + Short video), Podcast is \u20a62,000 (two hosts + Short, Medium and Long videos, transcript and notes). Stream on Think Tank only.", 402)


def get_lesson_content(student_id, topic_id, preview=False):
    with connection() as conn:
        if not preview:
            _require_entitlement(conn, student_id, topic_id)
        row = conn.execute(
            """SELECT c.id,c.version,c.content_json
               FROM topic_lesson_content c
               JOIN topics t ON t.id=c.topic_id
               WHERE c.topic_id=%s AND (c.review_status='approved' OR %s)
                 AND ((t.status='published' AND t.curriculum_status='published') OR %s)
               ORDER BY c.version DESC LIMIT 1""",
            (topic_id, preview, preview),
        ).fetchone()
        if not row:
            raise LessonContentError("lesson_content_unavailable", "Reviewed lesson notes for this topic are not ready yet - no wahala, check back soon, your padi.", 404)
        questions = conn.execute(
            """SELECT id,question_type,prompt,options,points,sort_order
               FROM lesson_practice_questions
               WHERE topic_id=%s AND lesson_content_id=%s
                 AND (review_status='approved' OR %s)
               ORDER BY sort_order,id""",
            (topic_id, row["id"], preview),
        ).fetchall()
    content = row["content_json"] if isinstance(row["content_json"], dict) else {}
    if not content.get("summary"):
        # Recap derived from the notes themselves (no new claims).
        terms = [t.get("term") for t in content.get("key_terms", [])
                 if isinstance(t, dict) and t.get("term")]
        objectives = [o for o in content.get("learning_objectives", [])
                      if isinstance(o, str)]
        recap = []
        if objectives:
            recap.append("Well done, your padi - you should now be able to: " +
                         "; ".join(o.rstrip(".") for o in objectives) + ".")
        if terms:
            recap.append("Key terms to remember for your test: " + ", ".join(terms) + ". Say them out loud small small until they stick.")
        if recap:
            content = dict(content, summary=" ".join(recap))
    return {
        "content_id": str(row["id"]),
        "version": row["version"],
        "label": content.get("label") or
                 "AI-drafted, unofficial, not NERDC-authorised",
        "content": content,
        "practice": [{
            "id": str(q["id"]), "type": q["question_type"], "prompt": q["prompt"],
            "options": q["options"], "points": str(q["points"]),
        } for q in questions],
    }


def check_practice_answer(student_id, topic_id, question_id, answer, preview=False):
    if not isinstance(answer, (str, int, float, bool)):
        raise LessonContentError("invalid_answer", "Enter an answer first, your padi - even a try helps you learn.")
    if isinstance(answer, str) and len(answer) > 100:
        raise LessonContentError("invalid_answer", "Your answer is too long - keep it short and clear, like in the exam hall.")
    with connection() as conn:
        if not preview:
            _require_entitlement(conn, student_id, topic_id)
        row = conn.execute(
            """SELECT q.question_type,q.answer_key,q.explanation
               FROM lesson_practice_questions q
               JOIN topic_lesson_content c ON c.id=q.lesson_content_id
               JOIN topics t ON t.id=q.topic_id
               WHERE q.id=%s AND q.topic_id=%s
                 AND (q.review_status='approved' OR %s)
                 AND (c.review_status='approved' OR %s)
                 AND ((t.status='published' AND t.curriculum_status='published') OR %s)""",
            (question_id, topic_id, preview, preview, preview),
        ).fetchone()
        if not row:
            raise LessonContentError("practice_unavailable", "This practice question is not available right now - try the next one, your padi.", 404)
    expected = row["answer_key"].get("value") if isinstance(row["answer_key"], dict) else row["answer_key"]
    if row["question_type"] == "numeric":
        if isinstance(answer, bool) or not isinstance(answer, (int, float, str)):
            raise LessonContentError("invalid_answer", "Enter a number as your answer, your padi.")
        try:
            submitted_number, expected_number = Decimal(str(answer)), Decimal(str(expected))
            correct = submitted_number.is_finite() and expected_number.is_finite() and submitted_number == expected_number
        except Exception:
            correct = False
    else:
        correct = str(answer).strip().casefold() == str(expected).strip().casefold()
    with connection() as conn:
        conn.execute(
            """INSERT INTO student_lesson_practice_attempts
                 (student_id,topic_id,question_id,submitted_answer,is_correct)
               VALUES (%s,%s,%s,%s,%s)""",
            (student_id,topic_id,question_id,Jsonb({"value":answer}),correct),
        )
    return {"correct": correct, "explanation": row["explanation"]}


def mark_topic_complete(student_id, topic_id, preview=False):
    with connection() as conn:
        if not preview:
            _require_entitlement(conn, student_id, topic_id)
        content = conn.execute(
            """SELECT c.id FROM topic_lesson_content c
               JOIN topics t ON t.id=c.topic_id
               WHERE c.topic_id=%s AND (c.review_status='approved' OR %s)
                 AND ((t.status='published' AND t.curriculum_status='published') OR %s)
               ORDER BY c.version DESC LIMIT 1""",
            (topic_id, preview, preview),
        ).fetchone()
        if not content:
            raise LessonContentError("lesson_content_unavailable", "Reviewed lesson notes for this topic are not ready yet - no wahala, check back soon, your padi.", 404)
        conn.execute(
            """INSERT INTO student_topic_progress
                 (student_id,topic_id,lesson_content_id,last_accessed_at,completed_at)
               VALUES (%s,%s,%s,now(),now())
               ON CONFLICT(student_id,topic_id) DO UPDATE SET
                 lesson_content_id=EXCLUDED.lesson_content_id,
                 last_accessed_at=now(),completed_at=COALESCE(student_topic_progress.completed_at,now()),
                 updated_at=now()""",
            (student_id, topic_id, content["id"]),
        )
    return {"completed": True}


def get_tutor_context(student_id, topic_id, max_chars=4000):
    """Retrieve only published, teacher-approved lesson material the student may access."""
    with connection() as conn:
        _require_entitlement(conn, student_id, topic_id)
        row=conn.execute(
            """SELECT t.title,s.name AS subject,t.class_level,c.content_json
               FROM topic_lesson_content c
               JOIN topics t ON t.id=c.topic_id
               JOIN subjects s ON s.id=t.subject_id
               WHERE c.topic_id=%s AND c.review_status='approved'
                 AND t.status='published' AND t.curriculum_status='published'
               ORDER BY c.version DESC LIMIT 1""",
            (topic_id,),
        ).fetchone()
        if not row:
            raise LessonContentError("lesson_content_unavailable","Reviewed lesson notes are not available yet.",404)
    content=row["content_json"] if isinstance(row["content_json"],dict) else {}
    parts=[
        f"Approved lesson: {row['title']}",
        f"Subject: {row['subject']}; class: {row['class_level']}",
    ]
    intro=content.get("intro")
    if isinstance(intro,str):parts.append(intro)
    for section in content.get("sections",[])[:10]:
        if isinstance(section,dict):
            heading=section.get("heading","")
            body=section.get("body","")
            if isinstance(heading,str) and isinstance(body,str):
                parts.append(f"{heading}: {body}")
    for term in content.get("key_terms",[])[:10]:
        if isinstance(term,dict) and isinstance(term.get("term"),str) and isinstance(term.get("definition"),str):
            parts.append(f"{term['term']}: {term['definition']}")
    for example in content.get("worked_examples",[])[:4]:
        if isinstance(example,dict):
            parts.append("Worked example: "+str(example.get("problem",""))+" Steps: "+"; ".join(
                x for x in example.get("steps",[])[:5] if isinstance(x,str)
            ))
    return "\\n".join(parts)[:max_chars]
