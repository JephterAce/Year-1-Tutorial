"""Search Bank: instant search across topics, lessons, questions, subjects.

Indexes the bundled AI-drafted catalogue (218 topics + lessons) and the
original JAMB/WAEC-style practice questions, so search works before any
topic is published. Everything is labelled AI-drafted/unofficial or
original practice; nothing here claims official past questions.
"""
import json
import re
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path

BASE = Path(__file__).resolve().parent
LABEL = "AI-drafted, unofficial, not NERDC-authorised"
TRENDING = ["Quadratic equations", "Cells", "Chemical bonding",
            "Comprehension", "Newton's laws", "Photosynthesis",
            "Indices and logarithms", "Organic chemistry", "Essay writing",
            "Electricity"]


def _slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _tokens(text):
    return [t for t in re.findall(r"[a-z0-9']+", (text or "").lower())
            if len(t) > 1]


@lru_cache(maxsize=1)
def _index():
    items = []
    topics = json.loads((BASE / "ai_drafted_topics.json").read_text())
    for group in topics["groups"]:
        items.append({"kind": "subject", "title": group["subject"],
                      "subject": group["subject"],
                      "subject_slug": group["subject_slug"],
                      "class_level": group["class_level"],
                      "url": "/modules", "label": LABEL,
                      "text": group["subject"]})
        for title in group["topics"]:
            items.append({
                "kind": "topic", "title": title,
                "subject": group["subject"],
                "subject_slug": group["subject_slug"],
                "class_level": group["class_level"],
                "url": "/topics/%s/%s/%s" % (
                    group["class_level"].lower(), group["subject_slug"],
                    _slug(title)),
                "label": LABEL, "text": title + " " + group["subject"]})
    for path in sorted((BASE / "ai_drafted_lessons").glob("*.json")):
        data = json.loads(path.read_text())
        for lesson in data.get("lessons", []):
            content = lesson.get("content") or {}
            items.append({
                "kind": "lesson", "title": lesson["title"],
                "subject": data["subject"],
                "subject_slug": data["subject_slug"],
                "class_level": lesson.get("class_level"),
                "url": "/modules", "label": LABEL,
                "text": lesson["title"] + " " + (content.get("intro") or "")})
    for path in sorted((BASE / "exam_questions").glob("*.json")):
        data = json.loads(path.read_text())
        for q in data.get("questions", []):
            items.append({
                "kind": "question",
                "title": q.get("topic") or q.get("prompt", "")[:80],
                "subject": q.get("subject") or data.get("subject") or q.get("subject_slug"),
                "subject_slug": q.get("subject_slug") or data.get("subject_slug"),
                "class_level": None, "exam": q.get("exam"),
                "url": "/test-centre",
                "label": "Original practice — not JAMB/WAEC past questions",
                "text": (q.get("topic") or "") + " " + q.get("prompt", "")})
    # de-dupe subjects per class kept; exact dupes removed
    seen, unique = set(), []
    for item in items:
        key = (item["kind"], item["title"], item.get("class_level"),
               item["subject_slug"])
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique


def _score(query, item):
    q = query.lower().strip()
    title = item["title"].lower()
    if title == q:
        return 1000
    score = 0
    if title.startswith(q):
        score += 400
    if q in title:
        score += 300
    qtokens = _tokens(q)
    title_tokens = set(_tokens(title))
    text_tokens = set(_tokens(item["text"]))
    for token in qtokens:
        if token in title_tokens:
            score += 80
        elif any(t.startswith(token) for t in title_tokens):
            score += 50
        elif token in text_tokens:
            score += 25
        else:
            # fuzzy typo tolerance
            best = max((SequenceMatcher(None, token, t).ratio()
                        for t in title_tokens), default=0)
            if best >= 0.8:
                score += 40
    if item["kind"] == "topic":
        score += 10
    return score


def search_bank(query, limit=30):
    query = (query or "").strip()[:100]
    if len(query) < 2:
        return {"query": query, "exact": [], "related": [],
                "suggestions": [], "trending": TRENDING}
    scored = [( _score(query, item), item) for item in _index()]
    scored = [(s, i) for s, i in scored if s >= 40]
    scored.sort(key=lambda pair: (-pair[0], pair[1]["title"]))
    results = [{k: v for k, v in item.items() if k != "text"}
               for _, item in scored[:limit]]
    exact = [r for r in results
             if r["title"].lower() == query.lower()
             or query.lower() in r["title"].lower()][:8]
    exact_keys = {(r["kind"], r["title"], r.get("class_level")) for r in exact}
    related = [r for r in results
               if (r["kind"], r["title"], r.get("class_level"))
               not in exact_keys]
    suggestions = []
    for r in results:
        if r["title"] not in suggestions:
            suggestions.append(r["title"])
        if len(suggestions) >= 8:
            break
    return {"query": query, "exact": exact, "related": related,
            "suggestions": suggestions, "trending": TRENDING,
            "total": len(results)}
