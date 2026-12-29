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
              "community": False,
              "blurb": "Inspiration and head knowledge to know if this "
                       "skill is for you. Honestly not detailed enough "
                       "to master it. No certificate, no community. "
                       "External links are free Alison/Coursera/Udemy "
                       "courses without certification."},
    "advanced": {"plan": "advanced", "label": "Advanced",
                 "amount_kobo": 2499900, "days": None, "per": "one-time",
                 "needs_skill": True, "levels": ["basic", "advanced"],
                 "certificate": True, "community": True,
                 "blurb": "Basic plus Advanced. Certificate courses "
                          "from Alison/Coursera/Udemy plus your Think "
                          "Tank certificate sent to your site email: "
                          "double certificate. Refinery community with "
                          "Ask Emmanuel Wednesdays 7-8pm, and a few of "
                          "Emmanuel's curated links."},
    "pro": {"plan": "pro", "label": "Pro", "amount_kobo": 4999900,
            "days": None, "per": "one-time", "needs_skill": True,
            "levels": ["basic", "advanced", "pro"], "certificate": True,
            "best_value": True, "bonus": True, "community": True,
            "blurb": "Everything: Basic, Advanced and Pro, the best "
                     "possible path, bonus section with ALL of "
                     "Emmanuel's curated links, Refinery community "
                     "with Ask Emmanuel Wednesdays 7-8pm, and double "
                     "certificate. Best value."},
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


COMMUNITY_PLANS = ("advanced", "pro")


def has_community_access(entitlements, now=None):
    """Community is for Advanced and Pro students (any skill).
    Basic and free tasting do not include the community."""
    now = now or datetime.now(timezone.utc)
    for row in entitlements or []:
        if row.get("plan") not in COMMUNITY_PLANS:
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


def require_community_access(entitlements):
    if not has_community_access(entitlements):
        raise RefineryError(
            "refinery_community_plan_required",
            "The Refinery community is for Advanced and Pro students. "
            "Advanced is NGN 24,999 one-time per skill and includes "
            "the community, Ask Emmanuel live Wednesdays 7:00 to "
            "8:00pm, a few of Emmanuel's curated links and the double "
            "certificate. Pro NGN 49,999 includes everything.", 402)


def visible_curated_links(entitlements, curated_links, skill):
    """Tier split: a link's level is the minimum tier that sees it.
    Advanced sees the few 'advanced' links; Pro sees those plus
    everything in the 'pro' bonus. Basic/free see neither."""
    owned = [lv for lv in LEVELS
             if access_covers(entitlements, skill, lv)]
    # access_covers(advanced) is true for Pro too (levels include it),
    # so derive the plan tier from the highest level owned.
    tier = ("pro" if "pro" in owned else
            "advanced" if "advanced" in owned else
            "basic" if "basic" in owned else None)
    allowed = {"pro": ("basic", "advanced", "pro"),
               "advanced": ("basic", "advanced"),
               "basic": ("basic",), None: ()}[tier]
    return [c for c in (curated_links or [])
            if c.get("skill") == skill
            and (c.get("level") or "basic") in allowed]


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


def _community_info(entitlements):
    from refinery_moderator import MODERATOR_NAME, next_ask_session
    access = has_community_access(entitlements)
    return {"moderated": True, "private_dm": False,
            "ask_emmanuel": True, "access": access,
            "plans": list(COMMUNITY_PLANS),
            "moderator": MODERATOR_NAME,
            "session": next_ask_session(),
            "locked_message": ("" if access else
                               "The Refinery community is for Advanced "
                               "and Pro students. Advanced NGN 24,999 "
                               "one-time per skill opens the community "
                               "and Ask Emmanuel live Wednesdays 7:00 "
                               "to 8:00pm."),
            "rules": COMMUNITY_RULES}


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
            "bonus_curated_links": [c for c in visible_curated_links(
                                        entitlements, curated_links, slug)
                                    if c.get("level") == "pro"],
            "advanced_curated_links": [c for c in visible_curated_links(
                                           entitlements, curated_links,
                                           slug)
                                       if c.get("level") == "advanced"],
            "curated_links_locked": len(
                [c for c in (curated_links or [])
                 if c.get("skill") == slug])
            - len(visible_curated_links(entitlements, curated_links,
                                        slug)),
            "certificate_ready": certificate_ready(slug, completed),
            "external_free": [e for e in EXTERNAL_FREE
                              if slug in e["skills"]],
            "curated_links": visible_curated_links(
                entitlements, curated_links, slug)})
    return {"section": "Refinery", "students_only": True,
            "plans": [dict(PLANS[k]) for k in ("basic", "advanced", "pro")],
            "community": _community_info(entitlements),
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

# --- Refinery community: Advanced + Pro, moderator bot, no private DM ---
COMMUNITY_RULES = [
    "Be kind. We are learning together.",
    "No private messages between students here. Talk in the open room "
    "or Ask Emmanuel, so everybody stays safe.",
    "No phone numbers, addresses, passwords or payment details.",
    "No insults, spam, adverts or external links.",
    "The Refinery Moderator watches the room for Emmanuel: warn, "
    "then mute, then report. Emmanuel reviews flagged posts and "
    "answers Ask Emmanuel live Wednesdays 7:00 to 8:00pm.",
]


def validate_community_post(body, kind="community"):
    text = re.sub(r"\s+", " ", str(body or "")).strip()
    if kind not in ("community", "ask_emmanuel"):
        raise RefineryError("invalid_kind",
                            "Choose Community or Ask Emmanuel.")
    if not 2 <= len(text) <= 1000:
        raise RefineryError("invalid_message",
                            "Write a short, clear message (up to 1000 "
                            "characters).")
    from refinery_moderator import moderate_text
    verdict = moderate_text(text)
    if verdict["action"] == "block":
        raise RefineryError("unsafe_message", verdict["message"], 403)
    return {"kind": kind, "body": text}


def _moderation_state(student_id):
    try:
        with _db()() as conn:
            row = conn.execute(
                "SELECT warnings, muted_until, banned_at "
                "FROM refinery_student_moderation WHERE student_id=%s",
                (student_id,)).fetchone()
        return dict(row) if row else {"warnings": 0,
                                       "muted_until": None,
                                       "banned_at": None}
    except Exception:
        return {"warnings": 0, "muted_until": None, "banned_at": None}


def _record_event(conn, student_id, action, reasons=None, detail=None,
                  post_id=None):
    try:
        conn.execute(
            "INSERT INTO refinery_moderation_events"
            "(student_id, post_id, action, reasons, detail) "
            "VALUES (%s,%s,%s,%s,%s)",
            (student_id, post_id, action, list(reasons or []), detail))
    except Exception:
        pass  # pre-045 database: moderation still enforced in-app


def _apply_ladder(student_id, reasons):
    """warn -> mute 24h -> report + mute 7 days. Returns step."""
    from refinery_moderator import ladder_step
    state = _moderation_state(student_id)
    count = int(state.get("warnings") or 0) + 1
    step = ladder_step(count)
    muted_until = None
    if step["mute_hours"]:
        muted_until = (datetime.now(timezone.utc)
                       + timedelta(hours=step["mute_hours"]))
    try:
        with _db()() as conn:
            conn.execute(
                "INSERT INTO refinery_student_moderation"
                "(student_id, warnings, muted_until, updated_at) "
                "VALUES (%s,%s,%s,now()) "
                "ON CONFLICT (student_id) DO UPDATE SET "
                "warnings=EXCLUDED.warnings, "
                "muted_until=EXCLUDED.muted_until, updated_at=now()",
                (student_id, count, muted_until))
            _record_event(conn, student_id, step["action"], reasons,
                          "offence %d" % count)
    except Exception:
        pass
    return dict(step, offence_count=count,
                muted_until=muted_until.isoformat()
                if muted_until else None)


def community_list(entitlements=None, limit=50):
    require_community_access(entitlements)
    from refinery_moderator import MODERATOR_NAME, next_ask_session
    limit = max(1, min(int(limit or 50), 100))
    try:
        with _db()() as conn:
            rows = conn.execute(
                "SELECT p.id, p.kind, p.body, p.created_at, p.skill, "
                "p.is_pinned, p.is_bot_reply, p.parent_id, "
                "COALESCE(s.display_name,'Student') AS author, "
                "p.is_emmanuel_reply FROM refinery_community_posts p "
                "LEFT JOIN students s ON s.id=p.student_id "
                "WHERE p.status='visible' "
                "ORDER BY p.is_pinned DESC, p.created_at DESC "
                "LIMIT %s", (limit,)).fetchall()
        out = []
        for r in rows:
            r = dict(r); r["id"] = str(r["id"])
            if r.get("parent_id"):
                r["parent_id"] = str(r["parent_id"])
            if r.get("is_bot_reply"):
                r["author"] = MODERATOR_NAME
            elif r.get("is_emmanuel_reply"):
                r["author"] = "Emmanuel"
            if hasattr(r.get("created_at"), "isoformat"):
                r["created_at"] = r["created_at"].isoformat()
            out.append(r)
        pinned = [r for r in out if r.get("is_pinned")]
        rest = [r for r in out if not r.get("is_pinned")]
        return {"posts": pinned + list(reversed(rest)),
                "rules": COMMUNITY_RULES, "private_dm": False,
                "access": True, "moderator": MODERATOR_NAME,
                "session": next_ask_session()}
    except RefineryError:
        raise
    except Exception:
        return {"posts": [], "rules": COMMUNITY_RULES,
                "private_dm": False, "access": True,
                "moderator": MODERATOR_NAME,
                "session": next_ask_session()}


def community_post(student_id, body, kind="community",
                   entitlements=None, skill=None):
    require_community_access(
        entitlements if entitlements is not None
        else entitlements_for(student_id))
    from refinery_moderator import auto_answer, moderate_text
    from refinery_moderator import fraud_patterns, rate_limit_check
    fraud = fraud_patterns(body)
    verdict = moderate_text(body)
    if fraud["block"]:
        verdict = {"action": "block", "reasons": fraud["flags"],
                   "message": "The Refinery Moderator stopped that "
                              "message: money schemes, exam answers "
                              "for sale and account trading are not "
                              "allowed here."}
    if verdict["action"] == "block":
        step = _apply_ladder(student_id, verdict["reasons"])
        raise RefineryError(
            "moderator_blocked",
            verdict["message"] + " " + step["message"], 403)
    clean = validate_community_post(body, kind)
    if skill is not None and skill not in SKILL_SLUGS:
        raise RefineryError("invalid_skill", "Choose a valid skill room.")
    state = _moderation_state(student_id)
    if state.get("banned_at"):
        raise RefineryError(
            "community_banned",
            "Emmanuel has removed your community access. You can "
            "still learn your lessons.", 403)
    muted_until = state.get("muted_until")
    if muted_until:
        if isinstance(muted_until, str):
            muted_until = datetime.fromisoformat(
                muted_until.replace("Z", "+00:00"))
        if muted_until.tzinfo is None:
            muted_until = muted_until.replace(tzinfo=timezone.utc)
        if muted_until > datetime.now(timezone.utc):
            raise RefineryError(
                "community_muted",
                "You are muted by the Refinery Moderator until %s. "
                "You can still read and learn."
                % muted_until.astimezone(
                    timezone(timedelta(hours=1))).strftime(
                        "%A %d %B, %I:%M%p"), 403)
    try:
        with _db()() as conn:
            counts = conn.execute(
                "SELECT count(*) FILTER (WHERE created_at>"
                "now()-interval '1 hour') AS hour_count, "
                "count(*) FILTER (WHERE kind='ask_emmanuel' AND "
                "created_at::date=CURRENT_DATE) AS asks_today, "
                "count(*) FILTER (WHERE lower(body)=lower(%s)) "
                "AS identical FROM refinery_community_posts "
                "WHERE student_id=%s AND created_at>"
                "now()-interval '1 day'",
                (clean["body"], student_id)).fetchone()
        limit = rate_limit_check(counts["hour_count"],
                                 counts["asks_today"],
                                 counts["identical"])
        if not limit["allowed"]:
            raise RefineryError("rate_limited", limit["message"], 429)
    except RefineryError:
        raise
    except Exception:
        pass  # pre-045: rate limits start when migration applies
    with _db()() as conn:
        row = conn.execute(
            "INSERT INTO refinery_community_posts"
            "(student_id, kind, body, skill) VALUES (%s,%s,%s,%s) "
            "RETURNING id, created_at",
            (student_id, clean["kind"], clean["body"], skill)).fetchone()
        post_id = row["id"]
        from refinery_moderator import sentiment as _sentiment
        _tone = _sentiment(clean["body"])
        answer = auto_answer(clean["body"]) \
            if kind == "ask_emmanuel" else None
        if not answer and _tone["deescalation"]:
            answer = {"answered_by": "Refinery Moderator",
                      "answer": _tone["deescalation"]}
        bot_reply = None
        escalated = False
        if answer:
            bot = conn.execute(
                "INSERT INTO refinery_community_posts"
                "(student_id, kind, body, skill, is_bot_reply, "
                "parent_id) VALUES (NULL,'ask_emmanuel',%s,%s,true,%s) "
                "RETURNING id",
                (answer["answer"], skill, post_id)).fetchone()
            bot_reply = {"id": str(bot["id"]),
                         "author": answer["answered_by"],
                         "body": answer["answer"]}
            _record_event(conn, student_id, "auto_answer",
                          post_id=post_id)
        elif kind == "ask_emmanuel":
            from refinery_moderator import (draft_answer, duplicate_of,
                                            sentiment, triage_priority)
            triage = triage_priority(clean["body"], kind)
            draft = draft_answer(clean["body"])["draft"]
            tone = sentiment(clean["body"])["tone"]
            duplicate = None
            try:
                waiting = [dict(r) for r in conn.execute(
                    "SELECT p.id, p.body FROM refinery_ask_queue q "
                    "JOIN refinery_community_posts p ON p.id=q.post_id "
                    "WHERE q.status='waiting' AND q.post_id<>%s "
                    "ORDER BY q.created_at LIMIT 50",
                    (post_id,)).fetchall()]
                duplicate = duplicate_of(clean["body"], waiting)
            except Exception:
                duplicate = None
            try:
                conn.execute(
                    "INSERT INTO refinery_ask_queue(post_id, student_id, "
                    "priority_score, priority_label, duplicate_of, "
                    "draft_answer, sentiment) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s) "
                    "ON CONFLICT (post_id) DO NOTHING",
                    (post_id, student_id, triage["score"],
                     triage["label"],
                     duplicate["id"] if duplicate else None,
                     draft, tone))
            except Exception:
                try:
                    conn.execute(
                        "INSERT INTO refinery_ask_queue"
                        "(post_id, student_id) VALUES (%s,%s) "
                        "ON CONFLICT (post_id) DO NOTHING",
                        (post_id, student_id))
                except Exception:
                    pass
            _record_event(conn, student_id, "escalate",
                          [triage["label"]], post_id=post_id)
            escalated = True
            bot_reply = bot_reply or (
                {"author": "Refinery Moderator",
                 "body": duplicate["message"]} if duplicate else None)
    return {"id": str(post_id), **clean, "skill": skill,
            "status": "visible", "bot_reply": bot_reply,
            "escalated_to_emmanuel": escalated,
            "note": ("The Refinery Moderator answered you above."
                     if bot_reply else
                     "Emmanuel will answer in Ask Emmanuel, live "
                     "Wednesdays 7:00 to 8:00pm."
                     if escalated else "")}


def community_moderate(post_id, action, student_id=None):
    """One-tap REFINERY admin actions."""
    actions = ("hide", "restore", "pin", "unpin",
               "ban", "unban", "mute", "unmute")
    if action not in actions:
        raise RefineryError(
            "invalid_action",
            "Choose hide, restore, pin, unpin, ban, unban, mute or "
            "unmute.")
    with _db()() as conn:
        if action in ("hide", "restore"):
            conn.execute(
                "UPDATE refinery_community_posts SET status=%s, "
                "flagged_reason=%s WHERE id=%s",
                ("hidden" if action == "hide" else "visible",
                 "hidden_by_emmanuel" if action == "hide" else None,
                 post_id))
        elif action in ("pin", "unpin"):
            conn.execute(
                "UPDATE refinery_community_posts SET is_pinned=%s "
                "WHERE id=%s", (action == "pin", post_id))
        else:
            if not student_id:
                row = conn.execute(
                    "SELECT student_id FROM refinery_community_posts "
                    "WHERE id=%s", (post_id,)).fetchone()
                student_id = row["student_id"] if row else None
            if not student_id:
                raise RefineryError("student_not_found",
                                    "That post has no student to "
                                    "moderate.", 404)
            if action == "ban":
                conn.execute(
                    "INSERT INTO refinery_student_moderation"
                    "(student_id, banned_at, ban_reason, updated_at) "
                    "VALUES (%s,now(),'banned_by_emmanuel',now()) "
                    "ON CONFLICT (student_id) DO UPDATE SET "
                    "banned_at=now(), ban_reason='banned_by_emmanuel', "
                    "updated_at=now()", (student_id,))
            elif action == "unban":
                conn.execute(
                    "UPDATE refinery_student_moderation SET "
                    "banned_at=NULL, ban_reason=NULL, warnings=0, "
                    "muted_until=NULL, updated_at=now() "
                    "WHERE student_id=%s", (student_id,))
            elif action == "mute":
                conn.execute(
                    "INSERT INTO refinery_student_moderation"
                    "(student_id, muted_until, updated_at) "
                    "VALUES (%s,now()+interval '24 hours',now()) "
                    "ON CONFLICT (student_id) DO UPDATE SET "
                    "muted_until=now()+interval '24 hours', "
                    "updated_at=now()", (student_id,))
            elif action == "unmute":
                conn.execute(
                    "UPDATE refinery_student_moderation SET "
                    "muted_until=NULL, updated_at=now() "
                    "WHERE student_id=%s", (student_id,))
        _record_event(conn, student_id, action, post_id=post_id)
    return {"id": str(post_id), "action": action,
            "student_id": str(student_id) if student_id else None}


def emmanuel_answer(post_id, body, pin=False):
    """Emmanuel answers an escalated Ask Emmanuel question."""
    text = re.sub(r"\s+", " ", str(body or "")).strip()
    if not 2 <= len(text) <= 2000:
        raise RefineryError("invalid_message",
                            "Write a clear answer for the student.")
    with _db()() as conn:
        row = conn.execute(
            "INSERT INTO refinery_community_posts"
            "(student_id, kind, body, is_emmanuel_reply, is_pinned, "
            "parent_id) VALUES (NULL,'ask_emmanuel',%s,true,%s,%s) "
            "RETURNING id", (text, bool(pin), post_id)).fetchone()
        conn.execute(
            "UPDATE refinery_community_posts SET answered_at=now() "
            "WHERE id=%s", (post_id,))
        try:
            conn.execute(
                "UPDATE refinery_ask_queue SET status='answered', "
                "answered_at=now() WHERE post_id=%s", (post_id,))
        except Exception:
            pass
        _record_event(conn, None, "emmanuel_answer", post_id=post_id)
    return {"id": str(row["id"]), "body": text, "pinned": bool(pin),
            "author": "Emmanuel"}


def moderation_dashboard():
    """REFINERY admin: flagged, muted/banned, unanswered, digest."""
    from refinery_moderator import weekly_digest
    flagged, muted, unanswered, posts, events = [], [], [], [], []
    try:
        with _db()() as conn:
            flagged = [dict(r) for r in conn.execute(
                "SELECT p.id, p.body, p.kind, p.flagged_reason, "
                "p.student_id, COALESCE(s.display_name,'Student') "
                "AS author, p.created_at FROM refinery_community_posts p "
                "LEFT JOIN students s ON s.id=p.student_id "
                "WHERE p.status='hidden' "
                "ORDER BY p.created_at DESC LIMIT 50").fetchall()]
            muted = [dict(r) for r in conn.execute(
                "SELECT m.student_id, m.warnings, m.muted_until, "
                "m.banned_at, COALESCE(s.display_name,'Student') "
                "AS author FROM refinery_student_moderation m "
                "LEFT JOIN students s ON s.id=m.student_id "
                "WHERE m.banned_at IS NOT NULL OR m.muted_until>now() "
                "OR m.warnings>0 ORDER BY m.updated_at DESC "
                "LIMIT 50").fetchall()]
            unanswered = [dict(r) for r in conn.execute(
                "SELECT q.post_id AS id, p.body, q.student_id, "
                "q.priority_score, q.priority_label, q.duplicate_of, "
                "q.draft_answer, q.sentiment, "
                "COALESCE(s.display_name,'Student') AS author, "
                "q.created_at FROM refinery_ask_queue q "
                "JOIN refinery_community_posts p ON p.id=q.post_id "
                "LEFT JOIN students s ON s.id=q.student_id "
                "WHERE q.status='waiting' "
                "ORDER BY q.priority_score DESC, q.created_at "
                "LIMIT 50").fetchall()]
            posts = [dict(r) for r in conn.execute(
                "SELECT kind, is_pinned FROM refinery_community_posts "
                "WHERE created_at>now()-interval '7 days'").fetchall()]
            events = [dict(r) for r in conn.execute(
                "SELECT reasons FROM refinery_moderation_events "
                "WHERE action IN ('block','warn','mute','report') "
                "AND created_at>now()-interval '7 days'").fetchall()]
    except Exception:
        pass
    for rows in (flagged, muted, unanswered):
        for r in rows:
            for key in ("id", "student_id"):
                if r.get(key):
                    r[key] = str(r[key])
            for key in ("created_at", "muted_until", "banned_at"):
                if hasattr(r.get(key), "isoformat"):
                    r[key] = r[key].isoformat()
    showcase, audit, helpers = [], [], []
    try:
        with _db()() as conn:
            showcase = [dict(r) for r in conn.execute(
                "SELECT sh.id, sh.skill, sh.title, sh.body, sh.status, "
                "sh.student_id, COALESCE(s.display_name,'Student') "
                "AS author, sh.created_at FROM refinery_showcase sh "
                "LEFT JOIN students s ON s.id=sh.student_id "
                "WHERE sh.status IN ('submitted','featured') "
                "ORDER BY sh.created_at DESC LIMIT 50").fetchall()]
            audit = [dict(r) for r in conn.execute(
                "SELECT action, reasons, detail, created_at "
                "FROM refinery_moderation_events "
                "ORDER BY created_at DESC LIMIT 50").fetchall()]
            helpers = [dict(r) for r in conn.execute(
                "SELECT p.student_id, "
                "COALESCE(s.display_name,'Student') AS author, "
                "count(*) AS helpful_answers, 0 AS featured "
                "FROM refinery_community_posts p "
                "LEFT JOIN students s ON s.id=p.student_id "
                "WHERE p.is_pinned=true AND p.student_id IS NOT NULL "
                "GROUP BY p.student_id, s.display_name").fetchall()]
    except Exception:
        pass
    for rows in (showcase, audit, helpers):
        for r in rows:
            for key in ("id", "student_id", "duplicate_of"):
                if r.get(key):
                    r[key] = str(r[key])
            if hasattr(r.get("created_at"), "isoformat"):
                r["created_at"] = r["created_at"].isoformat()
    for r in unanswered:
        if r.get("duplicate_of"):
            r["duplicate_of"] = str(r["duplicate_of"])
    from refinery_moderator import helper_leaderboard
    urgent = [u for u in unanswered
              if u.get("priority_label") == "urgent"]
    return {"flagged": flagged, "muted_or_banned": muted,
            "unanswered": unanswered, "showcase": showcase,
            "audit_log": audit,
            "leaderboard": helper_leaderboard(helpers),
            "urgent_alerts": urgent,
            "digest": weekly_digest(posts, events, unanswered, muted)}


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


def approve_draft(post_id, edited_body=None, pin=False):
    """One-tap approve the moderator's suggested draft answer."""
    with _db()() as conn:
        row = conn.execute(
            "SELECT draft_answer FROM refinery_ask_queue "
            "WHERE post_id=%s", (post_id,)).fetchone()
    body = edited_body or (row or {}).get("draft_answer")
    if not body:
        raise RefineryError("no_draft",
                            "No draft answer is ready for that "
                            "question yet.", 404)
    return emmanuel_answer(post_id, body, pin=pin)


def showcase_submit(student_id, skill, title, body,
                    entitlements=None):
    require_community_access(
        entitlements if entitlements is not None
        else entitlements_for(student_id))
    if skill not in SKILL_SLUGS:
        raise RefineryError("invalid_skill", "Choose a valid skill.")
    title = re.sub(r"\s+", " ", str(title or "")).strip()
    clean = validate_community_post(body)
    if not 3 <= len(title) <= 160:
        raise RefineryError("invalid_title",
                            "Give your work a clear title.")
    with _db()() as conn:
        row = conn.execute(
            "INSERT INTO refinery_showcase"
            "(student_id, skill, title, body) VALUES (%s,%s,%s,%s) "
            "RETURNING id, status",
            (student_id, skill, title, clean["body"])).fetchone()
    return {"id": str(row["id"]), "status": row["status"],
            "note": "Submitted. Emmanuel features the best work; "
                    "featured work earns helper points and badges."}


def showcase_moderate(showcase_id, action):
    from refinery_moderator import showcase_transition
    with _db()() as conn:
        row = conn.execute(
            "SELECT status, student_id FROM refinery_showcase "
            "WHERE id=%s", (showcase_id,)).fetchone()
        if not row:
            raise RefineryError("showcase_not_found",
                                "That showcase work was not found.",
                                404)
        try:
            nxt = showcase_transition(row["status"], action)
        except ValueError as exc:
            raise RefineryError("invalid_action", str(exc))
        conn.execute(
            "UPDATE refinery_showcase SET status=%s, "
            "featured_at=CASE WHEN %s='featured' THEN now() "
            "ELSE featured_at END WHERE id=%s",
            (nxt, nxt, showcase_id))
        _record_event(conn, row["student_id"],
                      "pin" if nxt == "featured" else "hide",
                      detail="showcase %s" % nxt)
    return {"id": str(showcase_id), "status": nxt}


def community_nudges(entitlements, lessons_done=0, posted=False,
                     days_inactive=None, streak_days=0,
                     lessons_this_week=0, skill_title="your skill"):
    """Onboarding, re-engagement and streak/challenge prompts."""
    from refinery_moderator import (onboarding_nudge,
                                    reengagement_nudge, streak_prompt)
    plan = ("pro" if any(r.get("plan") == "pro"
                         for r in entitlements or []) else
            "advanced" if has_community_access(entitlements) else
            "basic")
    nudges = [onboarding_nudge(plan, lessons_done, posted),
              reengagement_nudge(days_inactive, skill_title),
              streak_prompt(streak_days, lessons_this_week)
              if plan in COMMUNITY_PLANS else ""]
    return {"nudges": [n for n in nudges if n]}
