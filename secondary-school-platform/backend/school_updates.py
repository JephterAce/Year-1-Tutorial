"""Latest School Updates: daily exam/school news, tips and deadlines.

Free sources only. No date is ever invented here: a deadline is shown only
when an admin posts it with its official source. Proposed/circulating exam
dates are never seeded. Published reads are cached 15 minutes in memory to
protect Neon transfer and Render bandwidth on free plans.
"""
import re, time
from datetime import date
from database import connection

CATEGORIES = {"jamb","waec","neco","bece","nabteb","gce","post_utme",
              "school_news","tips","deadlines","general"}
STATUSES = {"draft","published"}
# Official free sources students/admin should verify against (checked
# 2026-12-25). Links only; no scraping, no copied content.
OFFICIAL_SOURCES = [
 {"name":"JAMB","url":"https://www.jamb.gov.ng","covers":"UTME / Direct Entry news, registration, admission"},
 {"name":"WAEC Nigeria","url":"https://www.waecnigeria.org","covers":"WASSCE (school + private/GCE) news and timetables"},
 {"name":"NECO","url":"https://neco.gov.ng","covers":"NECO SSCE / BECE news and timetables"},
 {"name":"NABTEB","url":"https://nabteb.gov.ng","covers":"NABTEB examinations news"},
 {"name":"Federal Ministry of Education","url":"https://education.gov.ng","covers":"National school policy and calendar announcements"},
]
# Daily tips rotate by day-of-year. Evergreen study/exam guidance only:
# no dates, no fees, nothing that can go stale or be wrong.
DAILY_TIPS = [
 "Read the question twice before you answer. Half of exam mistakes na rush, no be ignorance.",
 "Past questions show pattern, but understanding na the real power. Learn the topic, then drill am.",
 "For theory papers, plan your points first for rough paper. Neat, ordered answers dey score better.",
 "Revise small-small every day. One hour daily beat ten hours the night before exam.",
 "Know your exam body syllabus. Wetin no dey syllabus no suppose chop your reading time.",
 "In objective papers, answer the easy ones first. Come back to the hard ones with fresh eye.",
 "Write your name, exam number and subject correctly before anything. Small mistake, big wahala.",
 "Sleep well before exam day. Tired brain dey forget wetin rested brain remember.",
 "Practise with time. If you fit finish TEST DRILLER inside time, exam hall no go shake you.",
 "For calculations, show your working step by step. Method marks fit save you even if final answer miss.",
 "Keep your registration slip, PIN and profile code safe. No share am with anybody.",
 "Confirm every date and deadline from the official exam body website before you act on am.",
 "Group reading dey help if una dey serious: teach each other, no be gist session.",
 "Mark topics wey still dey confuse you and attack them first while time still dey.",
]
_cache = {}
CACHE_SECONDS = 900

class SchoolUpdateError(ValueError):
    def __init__(self, code, status=400):
        super().__init__(code); self.code = code; self.status = status

def _clean(v, lo, hi, code):
    v = re.sub(r"\s+", " ", v.strip()) if isinstance(v, str) else ""
    if not lo <= len(v) <= hi: raise SchoolUpdateError(code)
    return v

def validate(data):
    data = data or {}
    cat = str(data.get("category") or "general").lower()
    if cat not in CATEGORIES: raise SchoolUpdateError("invalid_category")
    status = str(data.get("status") or "draft").lower()
    if status not in STATUSES: raise SchoolUpdateError("invalid_status")
    source_url = _clean(data.get("source_url") or "", 0, 500, "invalid_source_url") or None
    if source_url and not re.match(r"^https://[^\s]+$", source_url):
        raise SchoolUpdateError("invalid_source_url")
    deadline = data.get("deadline_date") or None
    if deadline:
        try: deadline = date.fromisoformat(str(deadline)[:10]).isoformat()
        except ValueError: raise SchoolUpdateError("invalid_deadline_date")
        # A deadline without an official source is how wrong dates spread.
        if not source_url: raise SchoolUpdateError("deadline_needs_source")
    return {"category": cat, "status": status,
      "title": _clean(data.get("title"), 3, 160, "invalid_title"),
      "body": _clean(data.get("body"), 3, 3000, "invalid_body"),
      "source_name": _clean(data.get("source_name") or "", 0, 120, "invalid_source_name") or None,
      "source_url": source_url, "deadline_date": deadline,
      "pinned": bool(data.get("pinned"))}

def daily_tip(today=None):
    today = today or date.today()
    tip = DAILY_TIPS[today.timetuple().tm_yday % len(DAILY_TIPS)]
    return {"date": today.isoformat(), "tip": tip}

def _row(r):
    out = dict(r)
    for k in ("id","created_by_admin_id"):
        if out.get(k) is not None: out[k] = str(out[k])
    for k in ("deadline_date","published_at","created_at","updated_at"):
        if out.get(k) is not None and hasattr(out[k], "isoformat"):
            out[k] = out[k].isoformat()
    return out

def _invalidate():
    _cache.clear()

def list_published(category=None, search=None, limit=30):
    limit = max(1, min(int(limit or 30), 100))
    if category and category not in CATEGORIES:
        raise SchoolUpdateError("invalid_category")
    key = (category or "", (search or "").strip().lower(), limit)
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]
    clauses = ["status='published'"]; params = []
    if category: clauses.append("category=%s"); params.append(category)
    if search:
        clauses.append("(title ILIKE %s OR body ILIKE %s)")
        params += [f"%{search.strip()}%", f"%{search.strip()}%"]
    with connection() as conn:
        rows = conn.execute(
            "SELECT id,category,title,body,source_name,source_url,"
            "deadline_date,pinned,status,published_at,created_at "
            "FROM school_updates WHERE " + " AND ".join(clauses) +
            " ORDER BY pinned DESC, COALESCE(published_at,created_at) DESC LIMIT %s",
            (*params, limit)).fetchall()
        deadlines = conn.execute(
            "SELECT id,category,title,deadline_date,source_name,source_url "
            "FROM school_updates WHERE status='published' "
            "AND deadline_date IS NOT NULL AND deadline_date >= CURRENT_DATE "
            "ORDER BY deadline_date ASC LIMIT 10").fetchall()
    today = date.today()
    deadline_items = []
    for r in deadlines:
        item = _row(r)
        d = date.fromisoformat(str(item["deadline_date"])[:10])
        item["days_left"] = (d - today).days
        deadline_items.append(item)
    out = {"items": [_row(r) for r in rows], "deadlines": deadline_items,
           "daily_tip": daily_tip(), "official_sources": OFFICIAL_SOURCES,
           "disclaimer": "Always confirm dates and deadlines on the official "
                         "exam body website before you act."}
    _cache[key] = (time.time(), out)
    return out

def admin_list(limit=50):
    limit = max(1, min(int(limit or 50), 200))
    with connection() as conn:
        rows = conn.execute(
            "SELECT id,category,title,body,source_name,source_url,"
            "deadline_date,pinned,status,published_at,created_at,updated_at "
            "FROM school_updates ORDER BY created_at DESC LIMIT %s",
            (limit,)).fetchall()
    return {"items": [_row(r) for r in rows],
            "categories": sorted(CATEGORIES),
            "official_sources": OFFICIAL_SOURCES}

def create_update(admin_id, data, notify=False):
    v = validate(data)
    with connection() as conn:
        row = conn.execute(
            "INSERT INTO school_updates(category,title,body,source_name,"
            "source_url,deadline_date,pinned,status,published_at,"
            "created_by_admin_id) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,"
            "CASE WHEN %s='published' THEN now() END,%s) "
            "RETURNING id,created_at,published_at",
            (v["category"], v["title"], v["body"], v["source_name"],
             v["source_url"], v["deadline_date"], v["pinned"], v["status"],
             v["status"], admin_id)).fetchone()
    _invalidate()
    out = {"id": str(row["id"]), **v}
    if notify and v["status"] == "published":
        out["notification"] = _notify(admin_id, v)
    return out

def update_update(update_id, data, admin_id=None, notify=False):
    v = validate(data)
    with connection() as conn:
        row = conn.execute(
            "UPDATE school_updates SET category=%s,title=%s,body=%s,"
            "source_name=%s,source_url=%s,deadline_date=%s,pinned=%s,"
            "status=%s,published_at=CASE WHEN %s='published' "
            "THEN COALESCE(published_at,now()) ELSE published_at END,"
            "updated_at=now() WHERE id=%s RETURNING id",
            (v["category"], v["title"], v["body"], v["source_name"],
             v["source_url"], v["deadline_date"], v["pinned"], v["status"],
             v["status"], update_id)).fetchone()
        if not row: raise SchoolUpdateError("update_not_found", 404)
    _invalidate()
    out = {"id": str(update_id), **v}
    if notify and v["status"] == "published" and admin_id:
        out["notification"] = _notify(admin_id, v)
    return out

def delete_update(update_id):
    with connection() as conn:
        row = conn.execute(
            "DELETE FROM school_updates WHERE id=%s RETURNING id",
            (update_id,)).fetchone()
        if not row: raise SchoolUpdateError("update_not_found", 404)
    _invalidate()
    return {"id": str(update_id), "deleted": True}

def _notify(admin_id, v):
    """Push a published update into the student Notification Centre."""
    from notifications import broadcast_to_students
    body = v["body"][:240]
    if v.get("deadline_date"):
        body = f"Deadline: {v['deadline_date']}. " + body
    result = broadcast_to_students(
        admin_id, ("Latest School Update: " + v["title"])[:120],
        body[:1000], "/updates")
    return {"delivered_count": result.get("delivered_count", 0)}
