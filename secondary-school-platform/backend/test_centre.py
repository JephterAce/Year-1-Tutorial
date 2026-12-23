"""TEST DRILLER (simulated exam practice) + module after-tests.

Questions are ORIGINAL practice questions written in exam style. They are not
JAMB or WAEC past questions and are never labelled as such. Licensed past
questions can be added later through the admin import format documented in
``PAST_QUESTION_IMPORT.md`` (same JSON shape as backend/exam_questions/*.json,
with ``source``/``licence`` fields filled in).

Attempts are server-timed: the deadline is stored server-side (Postgres when
DATABASE_URL is set, in-memory for demo/tests), so the clock keeps running if
the student leaves, logs out, or loses connection. Leaving the test screen is
reported by the client: warnings on the 1st and 2nd departure, and on the 3rd
the attempt is submitted automatically and scored with whatever was answered.
"""
import hashlib
import json
import math
import os
import random
import secrets
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent
EXAM_YEARS = {"JAMB": list(range(1978, 2027)), "WAEC": list(range(1952, 2027)), "BECE": list(range(1990, 2027)),
 "NECO": list(range(2000, 2027)), "NABTEB": list(range(1993, 2027)), "GCE": list(range(1952, 2027)),
 "POSTUTME": list(range(2005, 2027)), "IJMB": list(range(1970, 2027)), "JUPEB": list(range(2014, 2027)),
 "IGCSE": list(range(1988, 2027)), "SAT": list(range(1926, 2027)),
 "IELTS": list(range(1989, 2027)), "TOEFL": list(range(1964, 2027))}
SUBJECTS = [
    ("english-language", "English Language"),
    ("general-mathematics", "General Mathematics"),
    ("further-mathematics", "Further Mathematics"),
    ("biology", "Biology"),
    ("chemistry", "Chemistry"),
    ("physics", "Physics"),
]
SS_EXTRA_SUBJECTS = [('literature-in-english', 'Literature in English'), ('government', 'Government'), ('christian-religious-studies', 'Christian Religious Studies'), ('islamic-religious-studies', 'Islamic Religious Studies'), ('history', 'History'), ('geography', 'Geography'), ('economics', 'Economics'), ('commerce', 'Commerce'), ('financial-accounting', 'Financial Accounting'), ('marketing', 'Marketing'), ('ss-civic-education', 'Civic Education'), ('computer-studies', 'Computer Studies'), ('data-processing', 'Data Processing'), ('ss-agricultural-science', 'Agricultural Science'), ('food-and-nutrition', 'Food and Nutrition'), ('technical-drawing', 'Technical Drawing'), ('visual-art', 'Visual Art'), ('music', 'Music'), ('ss-french', 'French'), ('yoruba-language', 'Yoruba Language'), ('ss-physical-health-education', 'Physical and Health Education')]
SUBJECTS = SUBJECTS + SS_EXTRA_SUBJECTS
JSS_SUBJECTS = [
    ("english-studies", "English Studies"), ("mathematics", "Mathematics"),
    ("basic-science", "Basic Science"), ("basic-technology", "Basic Technology"),
    ("social-studies", "Social Studies"), ("civic-education", "Civic Education"),
    ("computer-studies-ict", "Computer Studies/ICT"),
    ("agricultural-science", "Agricultural Science"),
    ("home-economics", "Home Economics"), ("business-studies", "Business Studies"),
] + [('jss-christian-religious-studies', 'Christian Religious Studies'), ('jss-islamic-religious-studies', 'Islamic Religious Studies'), ('jss-french', 'French'), ('jss-yoruba-language', 'Yoruba Language'), ('cultural-creative-arts', 'Cultural and Creative Arts'), ('jss-physical-health-education', 'Physical and Health Education'), ('security-education', 'Security Education')]
ALL_SUBJECTS = SUBJECTS + JSS_SUBJECTS
_CORE = [x for x in SUBJECTS if x[0] in ("english-language","general-mathematics","biology","chemistry","physics","government","economics","literature-in-english")]
_IGCSE = [x for x in SUBJECTS if x[0] in ("english-language","general-mathematics","biology","chemistry","physics","geography","economics","computer-studies")]
EXAM_SUBJECTS = {"JAMB": SUBJECTS, "WAEC": SUBJECTS, "BECE": JSS_SUBJECTS,
 "NECO": _CORE, "NABTEB": _CORE, "GCE": _CORE, "POSTUTME": _CORE,
 "IJMB": _CORE, "JUPEB": _CORE, "IGCSE": _IGCSE,
 "SAT": [x for x in SUBJECTS if x[0] in ("english-language","general-mathematics")],
 "IELTS": [x for x in SUBJECTS if x[0]=="english-language"],
 "TOEFL": [x for x in SUBJECTS if x[0]=="english-language"]}
# Each exam is its own section/tab/product: ALL examination practices
# NGN5,000/week each (owner correction), national and international.
# All-Access (NGN4,000) covers Study Partners + Exam Plan only.
EXAMS = {}
for _code,_label in [("JAMB","JAMB"),("WAEC","WAEC"),("BECE","BECE"),("NECO","NECO SSCE"),
 ("NABTEB","NABTEB"),("GCE","GCE (WAEC/NECO private)"),("POSTUTME","Post-UTME"),
 ("IJMB","IJMB"),("JUPEB","JUPEB")]:
    EXAMS[_code]={"code":_code,"label":_label,"category":"national","price_kobo":500000,
                  "service_code":_code.lower()+"_test"}
for _code,_label in [("IGCSE","Cambridge IGCSE"),("SAT","SAT"),("IELTS","IELTS"),("TOEFL","TOEFL")]:
    EXAMS[_code]={"code":_code,"label":_label,"category":"international","price_kobo":500000,
                  "service_code":_code.lower()+"_test"}
CLASSES = ("JSS1","JSS2","JSS3","SS1","SS2","SS3")
RULES = [
    "Stay on this test screen until you submit, your padi - treat it like the real exam hall. If you leave the screen "
    "(switch app/tab, minimise, or exit full screen) you will get a warning "
    "the first and second time. The third time, your test ends immediately, "
    "you are signed out of the test, and your score so far is shown.",
    "Keep the questions on this screen only: do not copy, photograph, share "
    "or look them up elsewhere while the test is running. Copying and "
    "right-click are switched off during the test. Honest practice now is what protects you on exam day.",
    "The clock does not pause - just like WAEC and JAMB. If you leave, log out, or lose connection, "
    "your time keeps running on our server and the test is scored when time "
    "runs out. So find a quiet corner, charge your phone, and settle before you start.",
    "Answer on your own, without help from another person, book, phone or AI. Your real score, even if it is small today, shows you exactly what to fix.",
    "When time finishes your answers are marked automatically and your score "
    "is displayed. No wahala whatever the score - review it, learn from it, and come back stronger.",
]
LABEL = ("TEST DRILLER disclaimer: this is a simulated preparation system to help you "
         "prepare ahead. Original practice questions in exam style — not past questions "
         "of any examination body, and not exact past-question drafts.")


class TestCentreError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def minutes_for(count):
    """40 minutes per 60 questions, pro-rated, rounded up (min 1 minute)."""
    return max(1, math.ceil(count * 40 / 60))


def _load_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return None


_exam_cache = None
_module_cache = None


def exam_questions():
    global _exam_cache
    if _exam_cache is None:
        items = []
        folder = BASE / "exam_questions"
        if folder.is_dir():
            for path in sorted(folder.glob("*.json")):
                data = _load_json(path) or {}
                for q in data.get("questions", []):
                    q = dict(q)
                    q.setdefault("subject_slug", data.get("subject_slug"))
                    q.setdefault("subject", data.get("subject"))
                    items.append(q)
        _exam_cache = items
    return _exam_cache


def module_questions():
    """Practice questions from the 218 AI-drafted draft lessons."""
    global _module_cache
    if _module_cache is None:
        items = []
        folder = BASE / "ai_drafted_lessons"
        if folder.is_dir():
            for path in sorted(folder.glob("*.json")):
                data = _load_json(path) or {}
                for lesson in data.get("lessons", []):
                    for i, q in enumerate(lesson.get("practice_questions", [])):
                        options = q.get("options") or []
                        answer = (q.get("answer_key") or {}).get("value")
                        if q.get("question_type") == "single_choice" and options:
                            opts = [o["text"] for o in options]
                            idx = next((j for j, o in enumerate(options)
                                        if o.get("id") == answer), None)
                            if idx is None:
                                continue
                        elif q.get("question_type") == "true_false":
                            opts = ["True", "False"]
                            idx = 0 if answer is True else 1
                        elif q.get("question_type") == "numeric":
                            opts = []
                            idx = None
                        else:
                            continue
                        items.append({
                            "id": "mod-{}-{}-{}-{}".format(
                                data.get("subject_slug"), lesson.get("class_level"),
                                hashlib.sha1(lesson.get("title", "").encode()).hexdigest()[:8], i),
                            "subject_slug": data.get("subject_slug"),
                            "subject": data.get("subject"),
                            "class_level": lesson.get("class_level"),
                            "topic": lesson.get("title"),
                            "prompt": q.get("prompt"),
                            "options": opts,
                            "answer_index": idx,
                            "numeric_answer": answer if not opts else None,
                            "explanation": q.get("explanation"),
                        })
        _module_cache = items
    return _module_cache


def modules():
    data = _load_json(BASE / "ai_drafted_topics.json") or {"groups": []}
    return {"label": data.get("label"), "total_topics": sum(
        len(g["topics"]) for g in data["groups"]), "groups": data["groups"]}


def catalogue():
    qs = exam_questions()
    exams = {}
    for exam, years in EXAM_YEARS.items():
        exams[exam] = {
            "title": EXAMS[exam]["label"] + " TEST",
            "label": EXAMS[exam]["label"], "category": EXAMS[exam]["category"],
            "price_kobo": EXAMS[exam]["price_kobo"],
            "service_code": EXAMS[exam]["service_code"],
            "years": years,
            "subjects": [
                {"subject_slug": slug, "subject": name,
                 "practice_questions": sum(
                     1 for q in qs if q.get("exam") == exam
                     and q.get("subject_slug") == slug),
                 "year_styles_available": sorted({
                     q.get("year_style") for q in qs
                     if q.get("exam") == exam and q.get("subject_slug") == slug
                     and q.get("year_style")})}
                for slug, name in EXAM_SUBJECTS.get(exam, SUBJECTS)],
        }
    mq = module_questions()
    return {"label": LABEL, "exams": exams,
            "module_subjects": [
                {"subject_slug": slug, "subject": name,
                 "classes": {c: sum(1 for q in mq if q["subject_slug"] == slug
                                     and q["class_level"] == c)
                             for c in CLASSES}}
                for slug, name in ALL_SUBJECTS],
            "rules": RULES,
            "timing": "40 minutes for 60 questions, pro-rated by question count - real exam speed, so you train your timing before the real day."}


# --- attempt storage: Postgres when configured, else in-memory -------------
_memory = {}
_lock = threading.Lock()


def _db():
    return bool(os.environ.get("DATABASE_URL"))


def _save(attempt):
    if _db():
        from database import connection
        from psycopg.types.json import Jsonb
        with connection() as conn:
            conn.execute(
                """INSERT INTO test_centre_attempts
                   (id,student_id,kind,exam,subject_slug,class_level,year_style,
                    question_ids,answers,violations,status,score,total,
                    started_at,deadline_at,submitted_at)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (id) DO UPDATE SET answers=EXCLUDED.answers,
                     violations=EXCLUDED.violations,status=EXCLUDED.status,
                     score=EXCLUDED.score,submitted_at=EXCLUDED.submitted_at""",
                (attempt["id"], attempt.get("student_id"), attempt["kind"],
                 attempt.get("exam"), attempt.get("subject_slug"),
                 attempt.get("class_level"), attempt.get("year_style"),
                 Jsonb(attempt["question_ids"]), Jsonb(attempt["answers"]),
                 attempt["violations"], attempt["status"], attempt.get("score"),
                 attempt["total"], attempt["started_at"], attempt["deadline_at"],
                 attempt.get("submitted_at")))
    else:
        with _lock:
            _memory[attempt["id"]] = attempt


def _fetch(attempt_id):
    if _db():
        from database import connection
        with connection() as conn:
            row = conn.execute(
                "SELECT * FROM test_centre_attempts WHERE id=%s",
                (attempt_id,)).fetchone()
        if not row:
            return None
        row = dict(row)
        row["id"] = str(row["id"])
        if row.get("student_id"):
            row["student_id"] = str(row["student_id"])
        return row
    with _lock:
        return _memory.get(attempt_id)


def _pool(kind, exam, subject_slug, class_level, year_style, topic):
    if kind == "exam":
        pool = [q for q in exam_questions()
                if q.get("exam") == exam and q.get("subject_slug") == subject_slug]
        if year_style:
            # Prefer that year's style, then fill from the subject pool so
            # the student still gets the number of questions they chose.
            styled = [q for q in pool if q.get("year_style") == year_style]
            rest = [q for q in pool if q.get("year_style") != year_style]
            pool = styled + rest
        return pool
    pool = [q for q in module_questions()
            if q["subject_slug"] == subject_slug
            and (not class_level or q["class_level"] == class_level)]
    if topic:
        pool = [q for q in pool if q["topic"] == topic] or pool
    return pool


def _by_id(qid):
    for q in exam_questions() + module_questions():
        if q["id"] == qid:
            return q
    return None


def start_attempt(student_id, kind, exam=None, subject_slug=None,
                  class_level=None, year_style=None, topic=None,
                  question_count=20, agreed=False):
    if agreed is not True:
        raise TestCentreError("Read and agree to the test rules first, your padi - they protect your practice score.")
    if kind not in ("exam", "module"):
        raise TestCentreError("Choose a test type to begin your practice.")
    if kind == "exam" and exam not in EXAM_YEARS:
        raise TestCentreError("Choose your exam TEST section - JAMB, WAEC or the exam you are preparing for.")
    if subject_slug not in dict(ALL_SUBJECTS):
        raise TestCentreError("Choose a subject, your padi - start with the one that is worrying you most.")
    try:
        count = int(question_count)
    except (TypeError, ValueError):
        raise TestCentreError("Choose how many questions you want - even a short set today beats cramming tomorrow.")
    if not 1 <= count <= 200:
        raise TestCentreError("Choose between 1 and 200 questions - small small is fine; consistency is what wins.")
    pool = _pool(kind, exam, subject_slug, class_level, year_style, topic)
    if not pool:
        raise TestCentreError(
            "No practice questions for that selection yet - no wahala, try "
            "another subject or exam section for now.", 404)
    count = min(count, len(pool))
    rng = random.Random(secrets.token_hex(8))
    chosen = pool[:count] if kind == "exam" and year_style \
        else rng.sample(pool, count)
    rng.shuffle(chosen)
    now = datetime.now(timezone.utc)
    minutes = minutes_for(count)
    attempt = {
        "id": str(uuid.uuid4()), "student_id": student_id, "kind": kind,
        "exam": exam, "subject_slug": subject_slug,
        "class_level": class_level, "year_style": year_style,
        "question_ids": [q["id"] for q in chosen], "answers": {},
        "violations": 0, "status": "in_progress", "score": None,
        "total": count, "started_at": now,
        "deadline_at": now + timedelta(minutes=minutes),
        "submitted_at": None,
    }
    _save(attempt)
    return _public(attempt, chosen)


def _public(attempt, questions=None):
    if questions is None:
        questions = [q for q in (_by_id(i) for i in attempt["question_ids"]) if q]
    return {
        "attempt_id": attempt["id"], "kind": attempt["kind"],
        "exam": attempt.get("exam"), "subject_slug": attempt.get("subject_slug"),
        "class_level": attempt.get("class_level"),
        "year_style": attempt.get("year_style"),
        "status": attempt["status"], "violations": attempt["violations"],
        "total": attempt["total"],
        "minutes_allowed": minutes_for(attempt["total"]),
        "deadline_at": attempt["deadline_at"].isoformat()
        if hasattr(attempt["deadline_at"], "isoformat") else attempt["deadline_at"],
        "questions": [{"id": q["id"], "topic": q.get("topic"),
                       "prompt": q["prompt"], "options": q.get("options") or []}
                      for q in questions],
        "answers": attempt["answers"], "label": LABEL,
    }


def _owned(student_id, attempt_id):
    attempt = _fetch(attempt_id)
    if not attempt:
        raise TestCentreError("We could not find that test attempt - start a fresh one, your padi.", 404)
    if student_id and attempt.get("student_id") and \
            str(attempt["student_id"]) != str(student_id):
        raise TestCentreError("We could not find that test attempt - start a fresh one, your padi.", 404)
    return attempt


def _expired(attempt):
    deadline = attempt["deadline_at"]
    if isinstance(deadline, str):
        deadline = datetime.fromisoformat(deadline)
    return datetime.now(timezone.utc) >= deadline


def _score(attempt):
    score, review = 0, []
    for qid in attempt["question_ids"]:
        q = _by_id(qid)
        if not q:
            continue
        given = attempt["answers"].get(qid)
        if q.get("options"):
            correct = given == q.get("answer_index")
            correct_text = q["options"][q["answer_index"]] \
                if q.get("answer_index") is not None else None
            given_text = q["options"][given] if isinstance(given, int) \
                and 0 <= given < len(q["options"]) else None
        else:
            try:
                correct = given is not None and \
                    abs(float(given) - float(q["numeric_answer"])) < 1e-9
            except (TypeError, ValueError):
                correct = False
            correct_text, given_text = q.get("numeric_answer"), given
        score += 1 if correct else 0
        review.append({"id": qid, "topic": q.get("topic"),
                       "prompt": q["prompt"], "your_answer": given_text,
                       "correct_answer": correct_text, "correct": correct,
                       "explanation": q.get("explanation")})
    return score, review


def _finish(attempt, status):
    score, review = _score(attempt)
    attempt.update(status=status, score=score,
                   submitted_at=datetime.now(timezone.utc))
    _save(attempt)
    return {"attempt_id": attempt["id"], "status": status, "score": score,
            "total": attempt["total"],
            "percentage": round(100 * score / attempt["total"], 1)
            if attempt["total"] else 0,
            "violations": attempt["violations"], "review": review,
            "label": LABEL}


def save_answer(student_id, attempt_id, question_id, answer):
    attempt = _owned(student_id, attempt_id)
    if attempt["status"] != "in_progress":
        raise TestCentreError("This test has ended - check your score and review, then start a new one when you are ready.", 409)
    if _expired(attempt):
        return _finish(attempt, "time_expired")
    if question_id not in attempt["question_ids"]:
        raise TestCentreError("That question is not in this test - return to your current question.", 404)
    attempt["answers"][question_id] = answer
    _save(attempt)
    return {"saved": True, "answered": len(attempt["answers"])}


def record_violation(student_id, attempt_id, event="left_screen"):
    attempt = _owned(student_id, attempt_id)
    if attempt["status"] != "in_progress":
        return _finish(attempt, attempt["status"]) \
            if attempt.get("score") is None else {
                "attempt_id": attempt["id"], "status": attempt["status"],
                "score": attempt["score"], "total": attempt["total"],
                "violations": attempt["violations"]}
    if _expired(attempt):
        return _finish(attempt, "time_expired")
    attempt["violations"] += 1
    if attempt["violations"] >= 3:
        result = _finish(attempt, "ended_left_screen")
        result["message"] = ("You left the test screen three times, so the "
                             "test has ended and been scored. No wahala - "
                             "review your answers, learn from them, and "
                             "stay on the screen next time, your padi.")
        result["logout"] = True
        return result
    _save(attempt)
    return {"warning": attempt["violations"], "violations": attempt["violations"],
            "message": "Warning {} of 2: stay on the test screen, your padi. "
                       "Your timer keeps running, just like the real exam.".format(attempt["violations"])}


def submit(student_id, attempt_id):
    attempt = _owned(student_id, attempt_id)
    if attempt["status"] != "in_progress":
        score, review = _score(attempt)
        return {"attempt_id": attempt["id"], "status": attempt["status"],
                "score": attempt.get("score", score), "total": attempt["total"],
                "percentage": round(100 * attempt.get("score", score)
                                    / attempt["total"], 1),
                "violations": attempt["violations"], "review": review}
    return _finish(attempt, "time_expired" if _expired(attempt) else "submitted")


def history(student_id):
    if _db() and student_id:
        from database import connection
        with connection() as conn:
            rows = conn.execute(
                """SELECT id,kind,exam,subject_slug,class_level,year_style,
                          status,score,total,violations,started_at,submitted_at
                   FROM test_centre_attempts WHERE student_id=%s
                   ORDER BY started_at DESC LIMIT 100""",
                (student_id,)).fetchall()
        items = [dict(r) for r in rows]
    else:
        with _lock:
            items = [dict(a) for a in _memory.values()
                     if not student_id or str(a.get("student_id")) == str(student_id)]
        items.sort(key=lambda a: str(a["started_at"]), reverse=True)
    for item in items:
        item["id"] = str(item["id"])
        item.pop("question_ids", None)
        item.pop("answers", None)
        item.pop("student_id", None)
        item.pop("deadline_at", None)
        for key in ("started_at", "submitted_at"):
            if hasattr(item.get(key), "isoformat"):
                item[key] = item[key].isoformat()
        if item.get("score") is not None and item.get("total"):
            item["percentage"] = round(100 * item["score"] / item["total"], 1)
    return {"items": items[:100]}
