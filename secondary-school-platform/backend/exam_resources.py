"""Super-effective exam resources: Basic / Advanced / Pro tiers and
30-minute deep-study sessions per topic.

A session is a timed plan (phases summing to exactly 30 minutes) built
from the topic lesson: core teaching, worked solutions, timed drills
(original practice questions), exam traps/misconceptions, memory hooks
and a scored recap. No shallow summaries: every phase carries real
content from the lesson plus questions with explanations.
"""
import json
from pathlib import Path

import test_centre

BASE = Path(__file__).resolve().parent
TIERS = {
    "basic": {"label": "Basic", "drills": 8, "pace": "Learn it properly, small small",
              "focus": "Start here if this topic confused you in class: core concepts in plain language, one worked solution at a time, then a gentle timed drill. No shame, your padi - everybody starts somewhere."},
    "advanced": {"label": "Advanced", "drills": 12, "pace": "Master it and apply it",
                 "focus": "You know the basics - now go deeper: mixed questions, the traps examiners set, and the misconceptions that cost students marks in WAEC and JAMB."},
    "pro": {"label": "Pro", "drills": 15, "pace": "Exam-day speed",
            "focus": "For when the exam is close: speed drills, the hardest mix, an error log, and exam technique - so you finish on time and make your parents proud."},
}
# (phase, minutes, instruction) per tier; each sums to 30.
_PLANS = {
    "basic": [("Recall warm-up", 3, "Say what you already know about this topic out loud; list 3 key terms from memory."),
              ("Core teaching", 8, "Read/listen to the core teaching slowly. Highlight every definition."),
              ("Worked solutions", 6, "Follow each worked solution step by step, then cover it and redo it yourself."),
              ("Timed drill", 7, "Answer the drill questions without notes. Mark honestly."),
              ("Traps & fixes", 4, "Study the exam traps; write how you will avoid each one."),
              ("Recap & score", 2, "Answer the recap questions, score yourself, note one thing to revisit tomorrow.")],
    "advanced": [("Recall warm-up", 2, "Closed-book: write the topic outline and key formulas/definitions from memory."),
                 ("Deep teaching", 7, "Study the deep sections; connect each idea to a real-life example."),
                 ("Worked solutions", 5, "Redo worked solutions at speed; find a second method where possible."),
                 ("Mixed timed drill", 10, "Mixed drill under time. Flag any question taking over 90 seconds."),
                 ("Traps & misconceptions", 4, "Attack the traps list; explain why each wrong option tempts students."),
                 ("Recap & error log", 2, "Score, log every error by cause: knowledge, reading, or calculation.")],
    "pro": [("Speed recall", 2, "90-second brain dump: everything examinable on this topic."),
            ("Pro teaching scan", 5, "Scan only the hardest parts; teach them aloud as if to a classmate."),
            ("Worked solutions race", 4, "Race the worked solutions against the clock; beat the model time."),
            ("Exam simulation drill", 13, "Full-speed drill, exam rules: no pausing, guess-and-move after 60 seconds."),
            ("Trap armour", 4, "Memorise trap patterns and the exact wording examiners use to mislead."),
            ("Score & strategy", 2, "Score, compute seconds-per-question, set tomorrow's target.")],
}

_lessons = None


def _all_lessons():
    global _lessons
    if _lessons is None:
        _lessons = []
        for path in sorted((BASE / "ai_drafted_lessons").glob("*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            for lesson in data.get("lessons", []):
                _lessons.append({"subject_slug": data.get("subject_slug"),
                                 "subject": data.get("subject"), **lesson})
    return _lessons


def topics_for(subject_slug):
    return sorted({l["title"] for l in _all_lessons()
                   if l["subject_slug"] == subject_slug})


def _find(subject_slug, topic):
    cands = [l for l in _all_lessons() if l["subject_slug"] == subject_slug]
    if topic:
        exact = [l for l in cands if l["title"].lower() == topic.lower()]
        if exact:
            return exact[0]
        part = [l for l in cands if topic.lower() in l["title"].lower()]
        if part:
            return part[0]
    return cands[0] if cands else None


def session(exam, subject_slug, tier="basic", topic=None):
    exam = str(exam or "JAMB").upper()
    if exam not in test_centre.EXAMS:
        raise ValueError("Choose your exam section first, your padi - JAMB, WAEC or another exam you are preparing for.")
    tier = str(tier or "basic").lower()
    if tier not in TIERS:
        raise ValueError("Choose your level: Basic to learn it properly, Advanced to master it, or Pro for exam-day speed.")
    lesson = _find(subject_slug, topic)
    if not lesson:
        raise ValueError("No study material for that subject yet - no wahala, try another subject for now and check back soon.")
    content = lesson.get("content") or {}
    # Drills: exam questions for this exam+subject first, then module pool.
    drills = [q for q in test_centre.exam_questions()
              if q.get("exam") == exam and q.get("subject_slug") == subject_slug]
    topic_qs = [q for q in drills if (q.get("topic") or "").lower()
                in lesson["title"].lower() or lesson["title"].lower()
                in (q.get("topic") or "").lower()]
    pool = topic_qs + [q for q in drills if q not in topic_qs]
    if len(pool) < TIERS[tier]["drills"]:
        pool += [q for q in test_centre.module_questions()
                 if q["subject_slug"] == subject_slug and q.get("options")]
    chosen = pool[:TIERS[tier]["drills"]]
    key_terms = content.get("key_terms") or []
    traps = [
        "Confusing " + kt["term"] + " with a similar term — examiners test the exact definition: " + kt["definition"]
        for kt in key_terms[:3]]
    traps += [
        "Reading the question too fast and missing NOT/EXCEPT wording - slow down small, your padi; examiners love that trap.",
        "Choosing the first familiar-looking option before checking all four - that is how cramming catches people; check every option first.",
        "Spending over 2 minutes on one question - mark it, move on, and return if time remains. One hard question must not spoil your whole paper."]
    phases, clock = [], 0
    for name, minutes, instruction in _PLANS[tier]:
        phases.append({"phase": name, "minutes": minutes,
                       "starts_at_minute": clock, "instruction": instruction})
        clock += minutes
    return {
        "exam": exam, "exam_label": test_centre.EXAMS[exam]["label"],
        "category": test_centre.EXAMS[exam]["category"],
        "price_kobo": test_centre.EXAMS[exam]["price_kobo"],
        "service_code": test_centre.EXAMS[exam]["service_code"],
        "subject_slug": subject_slug, "subject": lesson.get("subject"),
        "class_level": lesson.get("class_level"), "topic": lesson["title"],
        "tier": tier, "tier_label": TIERS[tier]["label"],
        "tier_focus": TIERS[tier]["focus"], "total_minutes": clock,
        "label": ("TEST DRILLER disclaimer: simulated preparation to help you prepare ahead. "
                    "AI-drafted, unofficial, not NERDC-authorised. Original practice — not past questions."),
        "phases": phases,
        "teaching": {"intro": content.get("intro"),
                     "objectives": content.get("learning_objectives") or [],
                     "sections": content.get("sections") or [],
                     "key_terms": key_terms},
        "worked_solutions": content.get("worked_examples") or [],
        "drills": [{"id": q["id"], "topic": q.get("topic"),
                    "prompt": q["prompt"], "options": q.get("options") or [],
                    "answer_index": q.get("answer_index"),
                    "explanation": q.get("explanation")} for q in chosen],
        "traps": traps,
        "recap_questions": [
            "Define " + kt["term"] + " in your own words." for kt in key_terms[:3]
        ] + ["What was your biggest error in this drill, and what will you do differently in the exam hall? Be honest, your padi - that is how you improve."],
        "next_session": "Well done, your padi! Repeat this topic at the next tier within 48 hours, then again after one week. Small small, spaced out like this, is how it stays in your head - far better than cramming everything the night before.",
    }


def catalogue():
    return {"tiers": TIERS, "total_minutes": 30,
            "exams": {code: {"label": m["label"], "category": m["category"],
                             "price_kobo": m["price_kobo"],
                             "service_code": m["service_code"]}
                      for code, m in test_centre.EXAMS.items()}}
