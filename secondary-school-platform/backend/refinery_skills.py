"""Refinery: soft tech skills for Think Tank students only.

Student section name is "Refinery" (Emmanuel, 2026-12-29). This is
different from the admin REFINERY at /admin/refinery; student routes live
at /refinery and /api/v1/refinery/*.

Pricing (Emmanuel refined 2026-12-29, one-time per level path, per skill):
  Basic    NGN 9,999  - inspiration and head knowledge, no certificate,
                        external links only to Alison/Coursera/Udemy
                        courses WITHOUT certification
  Advanced NGN 24,999 - Basic + Advanced, provider certificate courses
                        + Think Tank certificate (double certificate)
  Pro      NGN 49,999 - Basic + Advanced + Pro, best possible, bonus
                        section for Emmanuel's curated links, double
                        certificate (BEST VALUE)
Free tasting: first lesson of each Basic module, signed-in students.
Think Tank certificate is automated to the student's site email on
Advanced/Pro completion (queued in refinery_certificate_emails and
shown in-app; sending uses the existing Brevo sender when live).

Content: deep notes are ours (refinery_content_*.py). Audio/video lesson
slots follow the existing stream-only pattern: a slot is only playable
when an approved asset exists; until production fills it, the lesson
honestly says the recording is being prepared. External free courses are
linked only to verified provider catalog/search pages, labelled by
provider; Emmanuel's own curated links are added later in REFINERY admin
(refinery_curated_links, migration 044) - never invented here.
"""
import hashlib
import re
from datetime import date, datetime, timedelta, timezone

LEVELS = ("basic", "advanced", "pro")
SKILL_SLUGS = ("graphic-design", "data-analysis", "video-editing",
               "virtual-assistance", "ai-automation")

PLANS = {
    "basic": {"plan": "basic", "label": "Basic", "amount_kobo": 999900,
              "days": None, "per": "one-time", "needs_skill": True,
              "levels": ["basic"], "certificate": False,
              "blurb": "Inspiration and head knowledge to know if this "
                       "skill is for you. Honestly not detailed enough "
                       "to master it. No certificate. External links "
                       "are free Alison/Coursera/Udemy courses without "
                       "certification."},
    "advanced": {"plan": "advanced", "label": "Advanced",
                 "amount_kobo": 2499900, "days": None, "per": "one-time",
                 "needs_skill": True, "levels": ["basic", "advanced"],
                 "certificate": True,
                 "blurb": "Basic plus Advanced. Certificate courses "
                          "from Alison/Coursera/Udemy plus your Think "
                          "Tank certificate sent to your site email: "
                          "double certificate."},
    "pro": {"plan": "pro", "label": "Pro", "amount_kobo": 4999900,
            "days": None, "per": "one-time", "needs_skill": True,
            "levels": ["basic", "advanced", "pro"], "certificate": True,
            "best_value": True, "bonus": True,
            "blurb": "Everything: Basic, Advanced and Pro, the best "
                     "possible path, bonus section with Emmanuel's "
                     "curated links, and double certificate. Best "
                     "value."},
}
PRODUCT_CODE = "refinery_skills"

# Verified 2026-12-29 free-course catalog/search pages (provider-labelled).
# Alison courses are free to study; Coursera/Udemy free items vary, so the
# copy tells students to pick items marked free on the provider page.
# Basic external links: courses WITHOUT certification only (labelled).
# Advanced/Pro external links: provider certificate courses (labelled;
# provider may charge for its own certificate - students are told).
EXTERNAL_FREE = [
    {"provider": "Alison", "label": "Alison free Graphic Design courses",
     "url": "https://alison.com/tag/graphic-design", "skills": ["graphic-design"], "levels": ["basic"], "certification": False},
    {"provider": "Alison", "label": "Alison free Data Analytics courses",
     "url": "https://alison.com/courses?page=5&query=data analytics",
     "skills": ["data-analysis"], "levels": ["basic"], "certification": False},
    {"provider": "Coursera", "label": "Coursera free courses (pick ones marked free)",
     "url": "https://www.coursera.org/courses?query=free&productDifficultyLevel=Beginner&productTypeDescription=Specializations",
     "skills": list(SKILL_SLUGS), "levels": ["basic","advanced","pro"], "certification": "provider"},
    {"provider": "Udemy", "label": "Udemy free AI video creation course",
     "url": "https://www.udemy.com/course/master-ai-video-creation-for-free-unlock-your-creativity/",
     "skills": ["video-editing", "ai-automation"], "levels": ["basic"], "certification": False},
]

# Free Fun Zone tasting (Emmanuel 2026-12-29): signed-in non-paying
# students get a small daily taste, then a clear upsell. Anti-abuse:
# per-student daily caps enforced server-side (fun_tasting_usage,
# migration 044), one account only, no XP farming beyond the taste,
# battles are practice-only (no leaderboard points from tasting).
FUN_TASTING = {
    "daily_quiz_questions": 5,
    "daily_battles": 1,
    "avatar_preview": True,
    "streak_preview_days": 3,
    "upsell_price_kobo": 199900,
    "upsell_label": "Fun Zone full pass - NGN 1,999/week",
    "upsell_copy": ("That is your free taste for today. The full Fun Zone "
                    "pass is NGN 1,999/week: unlimited battles, daily "
                    "challenge, streaks that count, leaderboard, avatar "
                    "and study partners."),
}


class RefineryError(ValueError):
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code, self.status = code, status


def _content():
    from refinery_content_graphic_design import SKILL as graphic
    from refinery_content_data_analysis import SKILL as data
    from refinery_content_video_editing import SKILL as video
    from refinery_content_virtual_assistance import SKILL as va
    from refinery_content_ai_automation import SKILL as ai
    skills = {}
    for skill in (graphic, data, video, va, ai):
        for index, level in enumerate(skill["levels"]):
            level.setdefault("slug", LEVELS[index])
        skills[skill["slug"]] = skill
    return skills


def lesson_id(skill, level, module_index, lesson_index):
    return "%s:%s:%d:%d" % (skill, level, module_index, lesson_index)


def parse_lesson_id(value):
    m = re.fullmatch(r"([a-z-]+):(basic|advanced|pro):(\d+):(\d+)",
                     str(value or ""))
    if not m or m.group(1) not in SKILL_SLUGS:
        raise RefineryError("invalid_lesson", "Choose a valid Refinery lesson.")
    return m.group(1), m.group(2), int(m.group(3)), int(m.group(4))


def is_preview(skill, level, module_index, lesson_index):
    """Free Basic tasting: first lesson of each Basic module only."""
    return level == "basic" and lesson_index == 0


def plan_terms(plan, skill=None):
    terms = PLANS.get(str(plan or ""))
    if not terms:
        raise RefineryError("invalid_plan",
                            "Choose Basic, Advanced or Pro.")
    if skill not in SKILL_SLUGS:
        raise RefineryError("invalid_skill", "Choose which skill first.")
    return dict(terms, skill=skill)


def access_covers(entitlements, skill, level=None, now=None):
    """Rows carry plan; plan levels decide scope. Legacy rows without
    plan cover all levels. One-time paths never expire."""
    now = now or datetime.now(timezone.utc)
    for row in entitlements or []:
        if row.get("skill") not in (None, skill):
            continue
        plan = PLANS.get(row.get("plan") or "")
        if level and plan and level not in plan["levels"]:
            continue
        expires = row.get("expires_at")
        if expires is None:
            return True
        if isinstance(expires, str):
            expires = datetime.fromisoformat(expires.replace("Z", "+00:00"))
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        if expires > now:
            return True
    return False


def can_open_lesson(entitlements, skill, level, module_index, lesson_index,
                    signed_in=True):
    if not signed_in:
        return False
    if is_preview(skill, level, module_index, lesson_index):
        return True
    return access_covers(entitlements, skill, level)


def pro_lesson_ids(skill):
    content = _content()[skill]
    pro = [l for l in content["levels"] if l["slug"] == "pro"][0]
    return [lesson_id(skill, "pro", mi, li)
            for mi, module in enumerate(pro["modules"])
            for li in range(len(module["lessons"]))]


def level_lesson_ids(skill, level_slug):
    content = _content()[skill]
    level = [l for l in content["levels"] if l["slug"] == level_slug][0]
    return [lesson_id(skill, level_slug, mi, li)
            for mi, module in enumerate(level["modules"])
            for li in range(len(module["lessons"]))]


def certificate_ready(skill, completed_ids, level_slug="pro"):
    # Basic never certifies. Advanced and Pro do (double certificate:
    # provider certificate course + this Think Tank certificate).
    if level_slug == "basic":
        return False
    needed = set(level_lesson_ids(skill, level_slug))
    return needed.issubset(set(completed_ids or []))


def certificate_code(student_id, skill, issued_on=None):
    issued_on = issued_on or date.today()
    digest = hashlib.sha256(
        ("think-tank-refinery:%s:%s:%s" % (student_id, skill, issued_on))
        .encode()).hexdigest()[:10].upper()
    return "TT-REF-%s-%s" % (skill.replace("-", "")[:4].upper(), digest)


def catalog(entitlements=None, completed=None, curated_links=None,
            signed_in=True):
    """Guided catalog: skills -> levels -> modules -> lessons (titles).

    Notes bodies are only returned by lesson_detail() for lessons the
    student may open, so locked content never leaks in the catalog.
    """
    completed = set(completed or [])
    skills = []
    for slug in SKILL_SLUGS:
        content = _content()[slug]
        levels = []
        total = done = 0
        for level in content["levels"]:
            modules = []
            for mi, module in enumerate(level["modules"]):
                lessons = []
                for li, lesson in enumerate(module["lessons"]):
                    lid = lesson_id(slug, level["slug"], mi, li)
                    total += 1
                    done += lid in completed
                    lessons.append({
                        "id": lid, "title": lesson["title"],
                        "minutes": lesson.get("minutes"),
                        "preview": is_preview(slug, level["slug"], mi, li),
                        "locked": not can_open_lesson(
                            entitlements, slug, level["slug"], mi, li,
                            signed_in),
                        "completed": lid in completed,
                        "audio": "slot", "video": "slot"})
                modules.append({"title": module["title"],
                                "lessons": lessons})
            levels.append({"slug": level["slug"], "title": level["title"],
                           "summary": level["summary"],
                           "modules": modules})
        skills.append({
            "slug": slug, "title": content["title"],
            "tagline": content["tagline"], "outcome": content["outcome"],
            "tools": content.get("tools", []), "levels": levels,
            "lessons_total": total, "lessons_done": done,
            "progress_percent": round(100 * done / total) if total else 0,
            "has_access": access_covers(entitlements, slug),
            "levels_owned": [lv for lv in LEVELS
                             if access_covers(entitlements, slug, lv)],
            "bonus_curated_links": [c for c in (curated_links or [])
                                    if c.get("skill") == slug
                                    and c.get("level") == "pro"],
            "certificate_ready": certificate_ready(slug, completed),
            "external_free": [e for e in EXTERNAL_FREE
                              if slug in e["skills"]],
            "curated_links": [c for c in (curated_links or [])
                              if c.get("skill") == slug]})
    return {"section": "Refinery", "students_only": True,
            "plans": [dict(PLANS[k]) for k in ("basic", "advanced", "pro")],
            "community": {"moderated": True, "private_dm": False,
                          "ask_emmanuel": True,
                          "rules": COMMUNITY_RULES},
            "skills": skills,
            "parents_note": ("Parents can follow this progress in the "
                             "parents section reports, like school "
                             "subjects."),
            "media_note": ("Every lesson has deep notes now. Audio and "
                           "video recordings are being prepared lesson "
                           "by lesson and will stream here; a lesson "
                           "never pretends a recording exists before "
                           "it does.")}


def lesson_detail(entitlements, lid, signed_in=True):
    skill, level_slug, mi, li = parse_lesson_id(lid)
    if not signed_in:
        raise RefineryError("sign_in_first",
                            "Sign in first. Refinery is for Think Tank "
                            "students.", 401)
    if not can_open_lesson(entitlements, skill, level_slug, mi, li):
        raise RefineryError(
            "refinery_plan_required",
            "This lesson needs a Refinery path for this skill: Basic "
            "NGN 9,999, Advanced NGN 24,999, or Pro NGN 49,999 "
            "one-time (best value, bonus curated links, double "
            "certificate). The first lesson of each Basic module is "
            "free to taste.", 402)
    content = _content()[skill]
    level = [l for l in content["levels"] if l["slug"] == level_slug][0]
    try:
        module = level["modules"][mi]
        lesson = module["lessons"][li]
    except (IndexError, KeyError):
        raise RefineryError("invalid_lesson", "Choose a valid Refinery lesson.")
    return {"id": lid, "skill": skill, "skill_title": content["title"],
            "level": level_slug, "module": module["title"],
            "title": lesson["title"], "minutes": lesson.get("minutes"),
            "notes": lesson["notes"], "practice": lesson["practice"],
            "check": lesson["check"],
            "audio": {"status": "being_prepared",
                      "note": "Audio for this lesson is being prepared "
                              "and will stream here."},
            "video": {"status": "being_prepared",
                      "note": "Video for this lesson is being prepared "
                              "and will stream here."},
            "preview": is_preview(skill, level_slug, mi, li)}


# --- DB helpers (migration 044; fail honestly before it is applied) ---

def _db():
    from database import connection
    return connection


def entitlements_for(student_id):
    try:
        with _db()() as conn:
            rows = conn.execute(
                "SELECT skill, plan, expires_at FROM refinery_entitlements "
                "WHERE student_id=%s AND revoked_at IS NULL",
                (student_id,)).fetchall()
        return [dict(r) for r in rows]
    except Exception:
        return []


def completed_for(student_id):
    try:
        with _db()() as conn:
            rows = conn.execute(
                "SELECT lesson_id FROM refinery_progress "
                "WHERE student_id=%s", (student_id,)).fetchall()
        return [r["lesson_id"] for r in rows]
    except Exception:
        return []


def curated_links():
    try:
        with _db()() as conn:
            rows = conn.execute(
                "SELECT skill, level, title, provider, url "
                "FROM refinery_curated_links WHERE is_active=true "
                "ORDER BY skill, level, sort_order, title").fetchall()
        return [dict(r) for r in rows]
    except Exception:
        return []


def mark_complete(student_id, lid):
    skill, level_slug, mi, li = parse_lesson_id(lid)
    lesson_detail(entitlements_for(student_id), lid)  # access gate
    with _db()() as conn:
        conn.execute(
            "INSERT INTO refinery_progress(student_id, lesson_id) "
            "VALUES (%s,%s) ON CONFLICT DO NOTHING", (student_id, lid))
    completed = completed_for(student_id)
    cert = None
    if level_slug in ("advanced", "pro") and certificate_ready(
            skill, completed, level_slug):
        try:
            cert = issue_certificate(student_id, skill,
                                     level_slug=level_slug)
        except Exception:
            cert = None
    return {"completed": lid, "certificate": cert,
            "progress": catalog(entitlements_for(student_id), completed)
            ["skills"][[s for s in SKILL_SLUGS].index(skill)]
            ["progress_percent"]}


def issue_certificate(student_id, skill, display_name=None, level_slug="pro", email=None):
    if skill not in SKILL_SLUGS:
        raise RefineryError("invalid_skill", "Choose a valid skill.")
    if level_slug == "basic":
        raise RefineryError(
            "basic_no_certificate",
            "Basic is inspiration and head knowledge, with no "
            "certificate. Advanced and Pro carry the double "
            "certificate.", 409)
    if not certificate_ready(skill, completed_for(student_id), level_slug):
        raise RefineryError(
            "level_not_complete",
            "Finish every %s lesson first, then your Think Tank "
            "certificate will be ready here and sent to your site "
            "email." % level_slug.title(), 409)
    code = certificate_code(student_id, skill)
    with _db()() as conn:
        row = conn.execute(
            "INSERT INTO refinery_certificates"
            "(student_id, skill, certificate_code) VALUES (%s,%s,%s) "
            "ON CONFLICT (student_id, skill) DO UPDATE "
            "SET certificate_code=refinery_certificates.certificate_code "
            "RETURNING certificate_code, issued_at",
            (student_id, skill, code)).fetchone()
    title = _content()[skill]["title"]
    issued = row["issued_at"].date().isoformat() \
        if hasattr(row["issued_at"], "date") else str(row["issued_at"])[:10]
    html = certificate_html(display_name, title, level_slug.title(),
                            row["certificate_code"], issued)
    # Automated to the student's site email: queued here, sent by the
    # existing Brevo sender worker when live; never faked as sent.
    email_status = "queued"
    try:
        with _db()() as conn:
            student = conn.execute(
                "SELECT email, display_name FROM students WHERE id=%s",
                (student_id,)).fetchone()
            to_email = email or (student or {}).get("email")
            if to_email:
                conn.execute(
                    "INSERT INTO refinery_certificate_emails"
                    "(student_id, skill, level, certificate_code, "
                    "to_email, subject, html_body) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s) "
                    "ON CONFLICT (certificate_code) DO NOTHING",
                    (student_id, skill, level_slug,
                     row["certificate_code"], to_email,
                     "Your Think Tank Refinery certificate - %s %s"
                     % (title, level_slug.title()), html))
            else:
                email_status = "no_email_on_file"
    except Exception:
        email_status = "queued_unverified"
    return {"skill": skill, "skill_title": title, "level": level_slug,
            "certificate_html": html, "email_status": email_status,
            "double_certificate": ("Provider certificate course plus "
                                   "this Think Tank certificate."),
            "certificate_code": row["certificate_code"],
            "issued_at": row["issued_at"].isoformat()
            if hasattr(row["issued_at"], "isoformat")
            else str(row["issued_at"]),
            "student_name": display_name,
            "text": ("Think Tank Refinery Certificate: %s completed the "
                     "%s level in %s." % (display_name or "This student",
                                          level_slug.title(), title))}


def validate_curated_link(data):
    data = data or {}
    skill = str(data.get("skill") or "")
    level = str(data.get("level") or "basic")
    title = re.sub(r"\s+", " ", str(data.get("title") or "")).strip()
    provider = re.sub(r"\s+", " ", str(data.get("provider") or "")).strip()
    url = str(data.get("url") or "").strip()
    if skill not in SKILL_SLUGS:
        raise RefineryError("invalid_skill", "Choose one of the five skills.")
    if level not in LEVELS:
        raise RefineryError("invalid_level", "Choose Basic, Advanced or Pro.")
    if not 3 <= len(title) <= 160:
        raise RefineryError("invalid_title", "Give the course a clear title.")
    if not 2 <= len(provider) <= 80:
        raise RefineryError("invalid_provider",
                            "Name the provider, for example Alison.")
    if not re.fullmatch(r"https://[^\s]{4,500}", url):
        raise RefineryError("invalid_url",
                            "Paste the full https link to the course.")
    return {"skill": skill, "level": level, "title": title,
            "provider": provider, "url": url}


def add_curated_link(admin_id, data):
    clean = validate_curated_link(data)
    with _db()() as conn:
        row = conn.execute(
            "INSERT INTO refinery_curated_links"
            "(skill, level, title, provider, url, created_by_admin_id) "
            "VALUES (%s,%s,%s,%s,%s,%s) RETURNING id",
            (clean["skill"], clean["level"], clean["title"],
             clean["provider"], clean["url"], admin_id)).fetchone()
    return dict(clean, id=str(row["id"]))


def remove_curated_link(link_id):
    with _db()() as conn:
        conn.execute("UPDATE refinery_curated_links SET is_active=false "
                     "WHERE id=%s", (link_id,))
    return {"removed": str(link_id)}


# --- Free Fun Zone tasting ---

def tasting_status(usage_today, has_full_pass):
    """usage_today: {quiz_questions, battles} already used today."""
    if has_full_pass:
        return {"tasting": False, "full_pass": True,
                "message": "Your full Fun Zone pass is active. Enjoy "
                           "everything, no limits."}
    quiz_left = max(0, FUN_TASTING["daily_quiz_questions"]
                    - int((usage_today or {}).get("quiz_questions") or 0))
    battles_left = max(0, FUN_TASTING["daily_battles"]
                       - int((usage_today or {}).get("battles") or 0))
    return {"tasting": True, "full_pass": False,
            "quiz_questions_left_today": quiz_left,
            "battles_left_today": battles_left,
            "avatar_preview": True,
            "streak_preview_days": FUN_TASTING["streak_preview_days"],
            "upsell_price_kobo": FUN_TASTING["upsell_price_kobo"],
            "upsell_label": FUN_TASTING["upsell_label"],
            "message": ("Free taste today: %d quiz questions, %d practice "
                        "battle, avatar preview and a %d-day streak "
                        "preview. %s" % (
                            quiz_left, battles_left,
                            FUN_TASTING["streak_preview_days"],
                            FUN_TASTING["upsell_copy"]))}


def tasting_claim(usage_today, kind, has_full_pass):
    """Pure anti-abuse gate: returns new usage or raises when capped."""
    if has_full_pass:
        return dict(usage_today or {}, unlimited=True)
    usage = {"quiz_questions": int((usage_today or {})
                                   .get("quiz_questions") or 0),
             "battles": int((usage_today or {}).get("battles") or 0)}
    if kind == "quiz":
        if usage["quiz_questions"] >= FUN_TASTING["daily_quiz_questions"]:
            raise RefineryError("tasting_limit", FUN_TASTING["upsell_copy"],
                                402)
        usage["quiz_questions"] += 1
    elif kind == "battle":
        if usage["battles"] >= FUN_TASTING["daily_battles"]:
            raise RefineryError("tasting_limit", FUN_TASTING["upsell_copy"],
                                402)
        usage["battles"] += 1
    elif kind in ("avatar_preview", "streak_preview"):
        pass  # preview only; nothing to farm
    else:
        raise RefineryError("invalid_tasting_kind",
                            "Choose quiz, battle, avatar preview or "
                            "streak preview.")
    return usage


def tasting_usage_today(student_id):
    try:
        with _db()() as conn:
            row = conn.execute(
                "SELECT quiz_questions, battles FROM fun_tasting_usage "
                "WHERE student_id=%s AND usage_date=CURRENT_DATE",
                (student_id,)).fetchone()
        return dict(row) if row else {"quiz_questions": 0, "battles": 0}
    except Exception:
        return {"quiz_questions": 0, "battles": 0}


def tasting_record(student_id, kind, has_full_pass):
    usage = tasting_claim(tasting_usage_today(student_id), kind,
                          has_full_pass)
    if has_full_pass:
        return tasting_status(usage, True)
    with _db()() as conn:
        conn.execute(
            "INSERT INTO fun_tasting_usage"
            "(student_id, usage_date, quiz_questions, battles) "
            "VALUES (%s, CURRENT_DATE, %s, %s) "
            "ON CONFLICT (student_id, usage_date) DO UPDATE SET "
            "quiz_questions=EXCLUDED.quiz_questions, "
            "battles=EXCLUDED.battles",
            (student_id, usage["quiz_questions"], usage["battles"]))
    return tasting_status(usage, False)

# --- Refinery community: moderated, no private DM between students ---
COMMUNITY_RULES = [
    "Be kind. We are learning together.",
    "No private messages between students here. Talk in the open room "
    "or Ask Emmanuel, so everybody stays safe.",
    "No phone numbers, addresses, passwords or payment details.",
    "No insults, spam, adverts or answers-for-money.",
    "Emmanuel and moderators can hide a message and mute repeat "
    "offenders. Report anything that worries you.",
]
_BLOCKED = re.compile(
    r"(\b\d{11}\b|password|send me money|whatsapp me|dm me|"
    r"private message me)", re.I)


def validate_community_post(body, kind="community"):
    text = re.sub(r"\s+", " ", str(body or "")).strip()
    if kind not in ("community", "ask_emmanuel"):
        raise RefineryError("invalid_kind",
                            "Choose Community or Ask Emmanuel.")
    if not 2 <= len(text) <= 1000:
        raise RefineryError("invalid_message",
                            "Write a short, clear message (up to 1000 "
                            "characters).")
    if _BLOCKED.search(text):
        raise RefineryError(
            "unsafe_message",
            "For safety, do not share phone numbers, passwords or "
            "payment details, and do not move chats to private "
            "messages. Ask here in the open room instead.")
    return {"kind": kind, "body": text}


def community_list(limit=50):
    limit = max(1, min(int(limit or 50), 100))
    try:
        with _db()() as conn:
            rows = conn.execute(
                "SELECT p.id, p.kind, p.body, p.created_at, "
                "COALESCE(s.display_name,'Student') AS author, "
                "p.is_emmanuel_reply FROM refinery_community_posts p "
                "LEFT JOIN students s ON s.id=p.student_id "
                "WHERE p.status='visible' "
                "ORDER BY p.created_at DESC LIMIT %s", (limit,)).fetchall()
        out = []
        for r in rows:
            r = dict(r); r["id"] = str(r["id"])
            if hasattr(r.get("created_at"), "isoformat"):
                r["created_at"] = r["created_at"].isoformat()
            out.append(r)
        return {"posts": list(reversed(out)), "rules": COMMUNITY_RULES,
                "private_dm": False}
    except Exception:
        return {"posts": [], "rules": COMMUNITY_RULES, "private_dm": False}


def community_post(student_id, body, kind="community"):
    clean = validate_community_post(body, kind)
    with _db()() as conn:
        row = conn.execute(
            "INSERT INTO refinery_community_posts(student_id, kind, body) "
            "VALUES (%s,%s,%s) RETURNING id, created_at",
            (student_id, clean["kind"], clean["body"])).fetchone()
    return {"id": str(row["id"]), **clean, "status": "visible"}


def community_moderate(post_id, action):
    if action not in ("hide", "restore"):
        raise RefineryError("invalid_action", "Choose hide or restore.")
    with _db()() as conn:
        conn.execute(
            "UPDATE refinery_community_posts SET status=%s WHERE id=%s",
            ("hidden" if action == "hide" else "visible", post_id))
    return {"id": str(post_id), "action": action}


def certificate_html(student_name, skill_title, level_title, code,
                     issued_date):
    """Matches Emmanuel's sample: green double border, think tank
    wordmark, REFINERY, founder signature line."""
    import html as _html
    name = _html.escape(student_name or "Student")
    skill = _html.escape(skill_title)
    return (
        "<div style='border:6px solid #73c219;padding:8px;background:#fff;"
        "font-family:system-ui,sans-serif;text-align:center'>"
        "<div style='border:1px solid #14532d;padding:36px 20px'>"
        "<div style='color:#73c219;font-size:40px;font-weight:900'>"
        "think tank</div>"
        "<div style='color:#14532d;font-weight:900;letter-spacing:2px'>"
        "REFINERY</div>"
        "<h1>Certificate of Completion</h1>"
        "<p>This is to certify that</p>"
        "<p style='color:#14532d;font-size:28px;font-weight:900'>%s</p>"
        "<p>has successfully completed the %s level in</p>"
        "<p style='font-size:26px;font-weight:900'>%s</p>"
        "<p>Basic &bull; Advanced &bull; Pro | Think Tank Refinery</p>"
        "<p>Date: %s &nbsp;&nbsp; Certificate ID: %s</p>"
        "<p style='font-weight:900;margin-top:28px'>"
        "Jephter Emmanuel Baribe</p>"
        "<p>Founder, Think Tank</p>"
        "</div></div>" % (name, _html.escape(level_title), skill,
                          _html.escape(str(issued_date)),
                          _html.escape(code)))
