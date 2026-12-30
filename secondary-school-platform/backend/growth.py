"""Growth/engagement content and scheduling logic.

This module builds email templates, referral copy, exam-season campaign
copy and daily tips, and works out *when* a message would be due. It never
sends anything: there is no SMTP, HTTP or messaging client here, and every
payload it returns is marked ``sending_enabled: True`` since the Brevo
sender Think Tank Academy <thinktankacademynigeria@gmail.com> was
verified on 2026-12-24. Actual delivery goes through identity_email.

Copy rules (owner-set):
- Mostly clear English. A small pidgin flavour is allowed in the opening
  hook only ("your padi", "small small"); the body stays plain English.
- Warm "Realest Gee" sign-off. No emojis anywhere.
- Never sell what a student already owns: offer lines are filtered
  against the student's owned products, and template bodies carry no
  prices of their own -- prices only enter through the filtered offers.
- At most 3 engagement emails in any rolling 7 days, at least 48 hours
  apart, never during quiet hours (21:00-07:00 Africa/Lagos).
- Exam dates are configurable and default to unset. No official
  JAMB/WAEC/BECE date is invented here; an unconfigured exam simply has
  no campaign until an admin supplies a date.
"""
import base64
import hashlib
import hmac
import json
import re
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

LAGOS = ZoneInfo("Africa/Lagos")
MAX_EMAILS_PER_WEEK = 3
MIN_GAP = timedelta(hours=48)
QUIET_START = time(21, 0)
QUIET_END = time(7, 0)
SENDING_ENABLED = True

# Owner-approved defaults (Emmanuel, 2026-12-24). Sender identity is
# recorded here; Brevo sender verified 2026-12-24, growth sending ON.
# BREVO_SENDER_EMAIL env is set to this verified sender on Render.
APPROVED_DEFAULTS = {
    "sender_name": "Think Tank Academy",
    "sender_email": "thinktankacademynigeria@gmail.com",
    "growth_sending_enabled": True,
    "growth_sending_gate": "brevo_sender_verified_2026-12-24",
    "paystack_mode": "test_only_no_live",
    "exam_dates": "configurable_official_dates_only_no_invented_dates",
    "ambassador_rewards": "free_week_credits_non_cash",
    "prize_rewards": "free_week_credits_non_cash",
    "school_discounts": "per_school_owner_approval_only",
    "infrastructure": "free_plans_first_no_paid_upgrade_without_owner_approval",
    "usage_alert_threshold_percent": 80,
    "usage_check": "daily_notify_before_critical",
    "domain_choice": "com_ng_6650_ngn_per_year_when_needed",
}

# Exact owner-set prices. Do not edit without owner approval.
PRICES = {
    "normal_audio": "\u20a6999",
    "podcast_audio": "\u20a61,999",
    "exam_pass": "\u20a64,999/week",
    "all_access": "\u20a63,999/week",
    "fun_service": "\u20a61,999/service",
}

PRODUCTS = {
    "normal_audio": {
        "label": "Normal audio",
        "price": PRICES["normal_audio"],
        "blurb": "one clear voice teaching the topic, plus the Short video",
    },
    "podcast_audio": {
        "label": "Podcast audio",
        "price": PRICES["podcast_audio"],
        "blurb": "two hosts from basic to pro, plus Short, Medium and Long "
                 "videos, transcript and study notes",
    },
    "exam_pass": {
        "label": "Exam pass (TEST DRILLER)",
        "price": PRICES["exam_pass"],
        "blurb": "timed, original exam-style practice for one exam, with "
                 "scores and review after every test",
    },
    "all_access": {
        "label": "All-Access",
        "price": PRICES["all_access"],
        "blurb": "Study Partners and Exam Plan together for the week",
    },
    "fun_service": {
        "label": "Fun Zone service",
        "price": PRICES["fun_service"],
        "blurb": "one weekly Fun Zone service, so revision does not feel "
                 "like punishment",
    },
}

_OWNED_ALIASES = {
    "normal": "normal_audio", "normal_audio": "normal_audio",
    "podcast": "podcast_audio", "podcast_audio": "podcast_audio",
    "exam": "exam_pass", "exam_pass": "exam_pass",
    "test_driller": "exam_pass",
    "all_access": "all_access", "all-access": "all_access",
    "fun": "fun_service", "fun_zone": "fun_service",
    "fun_service": "fun_service",
    "study_partners": "fun_service", "exam_plan": "fun_service",
}
# Owning the bigger thing means we never pitch the smaller one.
_IMPLIED_OWNED = {
    "podcast_audio": {"normal_audio"},
    "all_access": {"fun_service"},
}

CATEGORIES = ("engagement", "weekly_value", "exam_campaign",
              "daily_tips", "referral")


class GrowthError(ValueError):
    def __init__(self, code, status=400):
        super().__init__(code)
        self.code = code
        self.status = status


def normalize_owned(owned):
    """Return the canonical set of products a student already owns."""
    result = set()
    for item in owned or []:
        key = _OWNED_ALIASES.get(str(item).strip().lower())
        if key:
            result.add(key)
    for key in list(result):
        result |= _IMPLIED_OWNED.get(key, set())
    return result


def offer_lines(owned, candidates=None):
    """Numbered offer lines for products the student does NOT own.

    Returns [] when every candidate is already owned, so callers can
    swap in a "you already have this" line instead of a price.
    """
    owned_set = normalize_owned(owned)
    keys = list(candidates) if candidates else list(PRODUCTS)
    lines = []
    for key in keys:
        if key in owned_set or key not in PRODUCTS:
            continue
        product = PRODUCTS[key]
        lines.append("{}. {} - {}: {}.".format(
            len(lines) + 1, product["label"], product["price"],
            product["blurb"]))
    return lines


def _clean(value, fallback="", limit=80):
    text = re.sub(r"[\r\n\x00-\x1f\x7f]+", " ", str(value or "")).strip()
    return (text[:limit].strip() or fallback)


def _fill(text, context):
    def replace(match):
        return _clean(context.get(match.group(1), ""), limit=120)
    return re.sub(r"\{([a-z_]+)\}", replace, text)


# --------------------------------------------------------------------------
# Email templates. Bodies contain no prices and no emojis; {offers} is
# filled from the owned-filtered offer lines at render time.
# --------------------------------------------------------------------------
_SIGNOFF = "Your Realest Gee,\nThink Tank"

TEMPLATES = {
    "welcome_1": {
        "sequence": "welcome", "step": 1, "delay_days": 0,
        "category": "engagement",
        "subject": "Welcome to Think Tank, {first_name} - start small small",
        "body": (
            "Welcome, your padi. You just gave yourself a fair chance, and "
            "that matters more than you know.\n\n"
            "Here is how to get value from day one:\n"
            "1. Pick the one topic that has been worrying you most.\n"
            "2. Listen to the lesson once, without pausing to cram.\n"
            "3. Answer the practice questions and check what to fix.\n\n"
            "{offers}\n\n"
            "No pressure and no rush. One topic today is a real start."
        ),
        "cta_label": "Pick your first topic", "cta_path": "/topics",
        "offers": ["normal_audio", "podcast_audio"],
    },
    "welcome_2": {
        "sequence": "welcome", "step": 2, "delay_days": 2,
        "category": "engagement",
        "subject": "The 20-minute habit that beats cramming, {first_name}",
        "body": (
            "Quick one, your padi - the students who improve fastest are "
            "rarely the ones who read longest.\n\n"
            "They do this instead:\n"
            "1. Twenty focused minutes on one topic, phone face-down.\n"
            "2. A short practice test straight after, while it is fresh.\n"
            "3. One line in a notebook: what they got wrong and why.\n\n"
            "{offers}\n\n"
            "Small small, every day. That is how the fear leaves."
        ),
        "cta_label": "Start today's 20 minutes", "cta_path": "/topics",
        "offers": ["podcast_audio"],
    },
    "welcome_3": {
        "sequence": "welcome", "step": 3, "delay_days": 5,
        "category": "engagement",
        "subject": "Your first week on Think Tank - what next, {first_name}?",
        "body": (
            "One week in, friend. However it went, you showed up, and "
            "showing up is the hard part.\n\n"
            "A simple plan for week two:\n"
            "1. Revisit the topic you found hardest and listen again.\n"
            "2. Try one timed practice set, exam style, no pausing.\n"
            "3. Set a small weekly goal you can actually keep.\n\n"
            "{offers}\n\n"
            "We are in your corner. Keep going at your pace."
        ),
        "cta_label": "See your next step", "cta_path": "/account.html",
        "offers": ["all_access", "exam_pass"],
    },
    "weekly_study_tip": {
        "sequence": "weekly_value", "category": "weekly_value",
        "subject": "This week's study tip: teach it to learn it",
        "body": (
            "New week, fresh chance, friend.\n\n"
            "This week's tip: after any lesson, explain the topic out loud "
            "as if you were teaching a younger student. Where your "
            "explanation breaks down is exactly what to revise next.\n\n"
            "1. Listen to one topic.\n"
            "2. Teach it back in your own words for two minutes.\n"
            "3. Note the gaps, then practise those parts.\n\n"
            "{offers}"
        ),
        "cta_label": "Choose this week's topic", "cta_path": "/topics",
        "offers": ["normal_audio"],
    },
    "weekly_exam_skill": {
        "sequence": "weekly_value", "category": "weekly_value",
        "subject": "Exam skill of the week: read the question twice",
        "body": (
            "Small habit, big marks, friend.\n\n"
            "Most lost marks are not from not knowing. They come from "
            "answering the question you expected instead of the one on "
            "the paper.\n\n"
            "1. Read the question twice before writing anything.\n"
            "2. Underline the command word: explain, list, calculate.\n"
            "3. Check your answer against that word before moving on.\n\n"
            "{offers}"
        ),
        "cta_label": "Practise under timing", "cta_path": "/test-centre.html",
        "offers": ["exam_pass"],
    },
    "weekly_memory": {
        "sequence": "weekly_value", "category": "weekly_value",
        "subject": "Remember more: revise at 1 day, 3 days, 7 days",
        "body": (
            "Your brain is not the problem, friend. Timing is.\n\n"
            "Memory fades fast, then slower each time you revisit. Use "
            "that:\n"
            "1. Revise a new topic after 1 day.\n"
            "2. Revise it again after 3 days.\n"
            "3. Revise once more after 7 days, then test yourself.\n\n"
            "{offers}"
        ),
        "cta_label": "Revisit a topic today", "cta_path": "/topics",
        "offers": ["podcast_audio"],
    },
    "weekly_motivation": {
        "sequence": "weekly_value", "category": "weekly_value",
        "subject": "For the days reading feels hard, {first_name}",
        "body": (
            "Some days the book just stares back, friend. That is "
            "normal, and it passes.\n\n"
            "On hard days, shrink the task:\n"
            "1. One short lesson instead of a full chapter.\n"
            "2. Five practice questions instead of fifty.\n"
            "3. Stop while you still have strength for tomorrow.\n\n"
            "{offers}\n\n"
            "Consistency beats intensity. We see your effort."
        ),
        "cta_label": "Do one small thing now", "cta_path": "/topics",
        "offers": ["fun_service", "all_access"],
    },
    "abandoned_checkout": {
        "sequence": "trigger", "trigger": "abandoned_checkout",
        "category": "engagement",
        "subject": "You left something behind, {first_name}",
        "body": (
            "No wahala, friend - life happens, and your place is "
            "still here.\n\n"
            "You were looking at {product_label}. If the topic is still "
            "giving you trouble, finishing takes a minute, and the "
            "lesson stays ready for you to stream whenever you return.\n\n"
            "{offers}\n\n"
            "If now is not the right time, that is fine too. The free "
            "topic pages are always open to you."
        ),
        "cta_label": "Continue where you stopped",
        "cta_path": "/account.html",
        "offers": [],  # filled from the abandoned product at render time
    },
    "streak_at_risk": {
        "sequence": "trigger", "trigger": "streak_at_risk",
        "category": "engagement",
        "subject": "Your {streak_days}-day streak needs you today, {first_name}",
        "body": (
            "Your padi, you have kept this going for {streak_days} days. "
            "Do not let today be the day it slips.\n\n"
            "It does not need to be big:\n"
            "1. One short lesson, or\n"
            "2. Five practice questions, or\n"
            "3. A quick revision of yesterday's topic.\n\n"
            "{offers}\n\n"
            "Five minutes protects everything you have built."
        ),
        "cta_label": "Keep the streak alive", "cta_path": "/topics",
        "offers": [],
    },
    "streak_milestone": {
        "sequence": "trigger", "trigger": "streak_milestone",
        "category": "engagement",
        "subject": "{streak_days} days straight - well done, {first_name}",
        "body": (
            "See you, friend. {streak_days} days of showing up is "
            "not luck; that is character.\n\n"
            "Students who keep a streak like this usually find that:\n"
            "1. Topics stop feeling strange in class.\n"
            "2. Practice scores climb without extra cramming.\n"
            "3. Exam fear gets smaller, because preparation is real.\n\n"
            "{offers}\n\n"
            "Proud of you. Same time tomorrow?"
        ),
        "cta_label": "See your progress", "cta_path": "/account.html",
        "offers": ["all_access"],
    },
    "exam_countdown": {
        "sequence": "trigger", "trigger": "exam_countdown",
        "category": "exam_campaign",
        "subject": "{exam}: {days_left} days to go, {first_name}",
        "body": (
            "Counting down together, friend. {days_left} days to "
            "your {exam} target date - enough time to do this properly, "
            "small small.\n\n"
            "A calm way to use the days left:\n"
            "1. List your weakest topics first, not your favourites.\n"
            "2. One timed practice set every other day.\n"
            "3. Review every wrong answer the same day.\n\n"
            "{offers}\n\n"
            "Practice here uses original exam-style questions, not past "
            "questions of any examination body. Please confirm your "
            "exact exam date with your school or the exam body."
        ),
        "cta_label": "Open your exam plan", "cta_path": "/test-centre.html",
        "offers": ["exam_pass", "all_access"],
    },
    "winback_14": {
        "sequence": "trigger", "trigger": "winback",
        "category": "engagement",
        "subject": "We miss you small, {first_name} - pick up where you left off",
        "body": (
            "It has been a little while, friend. No guilt here - "
            "school, family and life can all demand attention at once.\n\n"
            "When you are ready, restarting is gentle:\n"
            "1. Reopen the last topic you studied.\n"
            "2. Do five easy questions to warm up.\n"
            "3. Set one small goal for this week only.\n\n"
            "{offers}\n\n"
            "Your progress is saved, exactly where you left it."
        ),
        "cta_label": "Pick up where you left off",
        "cta_path": "/account.html",
        "offers": ["normal_audio", "podcast_audio"],
    },
    "winback_30": {
        "sequence": "trigger", "trigger": "winback",
        "category": "engagement",
        "subject": "Still in your corner, {first_name}",
        "body": (
            "Your padi, it has been about a month. We are still here, "
            "and so is everything you built.\n\n"
            "If the old plan felt too heavy, try a lighter one:\n"
            "1. Two short sessions a week, on days you choose.\n"
            "2. Topics that match what your class is doing now.\n"
            "3. Practice questions only when you feel ready.\n\n"
            "{offers}\n\n"
            "And if you would rather not hear from us, the unsubscribe "
            "link below works immediately. No hard feelings."
        ),
        "cta_label": "Restart gently", "cta_path": "/account.html",
        "offers": ["all_access"],
    },
    "expiry_soon": {
        "sequence": "trigger", "trigger": "expiry_soon",
        "category": "engagement",
        "subject": "Your access ends in {days_left} day(s), {first_name}",
        "body": (
            "Quick heads-up, friend - your current access ends in "
            "{days_left} day(s). No panic, and nothing you have "
            "learned disappears.\n\n"
            "Renewing keeps your topics, audio and exam practice "
            "open without a break:\n\n{offers}\n\n"
            "If money is tight this week, the free topic pages stay "
            "open and we will be here when you return."
        ),
        "cta_label": "Renew my access", "cta_path": "/account.html",
        "offers": ["all_access", "exam_pass"],
    },
    "expired_winback": {
        "sequence": "trigger", "trigger": "expired_winback",
        "category": "engagement",
        "subject": "Your Think Tank door is still open, {first_name}",
        "body": (
            "Your access ended recently, friend, but your progress "
            "is saved exactly where you left it.\n\n"
            "Come back gently:\n"
            "1. Reopen your weakest topic first.\n"
            "2. Listen once, then test yourself.\n"
            "3. Small small, the confidence returns.\n\n{offers}"
        ),
        "cta_label": "Come back and continue", "cta_path": "/account.html",
        "offers": ["normal_audio", "podcast_audio", "all_access"],
    },
    "weak_subject_upsell": {
        "sequence": "trigger", "trigger": "weak_subject_upsell",
        "category": "engagement",
        "subject": "{weak_subject} can get easier, {first_name}",
        "body": (
            "You told us {weak_subject} is one of the subjects "
            "giving you trouble, friend. That honesty is exactly "
            "how improvement starts.\n\n"
            "A focused way through it:\n"
            "1. Start with the topic your class is doing now.\n"
            "2. Hear it explained slowly, then practise.\n"
            "3. Check your score and revisit what you missed.\n\n"
            "{offers}"
        ),
        "cta_label": "Work on my weak subject", "cta_path": "/topics",
        "offers": ["podcast_audio", "normal_audio"],
    },
    "parent_report_ready": {
        "sequence": "trigger", "trigger": "parent_report_ready",
        "category": "engagement",
        "subject": "Your progress report is ready to share, {first_name}",
        "body": (
            "Well done, friend - your recent effort is worth "
            "showing. If you invited a parent for progress "
            "reports, this week's summary is ready: topics "
            "completed, streak and practice average.\n\n"
            "You stay in control: only a parent you invited, who "
            "accepted, receives it, and you can revoke anytime.\n\n"
            "{offers}"
        ),
        "cta_label": "See my progress", "cta_path": "/account.html",
        "offers": [],
    },
}

WELCOME_SEQUENCE = ["welcome_1", "welcome_2", "welcome_3"]
WEEKLY_SEQUENCE = ["weekly_study_tip", "weekly_exam_skill",
                   "weekly_memory", "weekly_motivation"]
COUNTDOWN_MILESTONES = (90, 60, 30, 14, 7, 3, 1)
STREAK_MILESTONES = (7, 14, 30, 60, 100)


def _footer(unsubscribe_url):
    if unsubscribe_url:
        link = _clean(unsubscribe_url, limit=300)
        if not (link.startswith("https://") or link.startswith("/")):
            raise GrowthError("invalid_unsubscribe_url")
    else:
        link = "[unsubscribe link added when sending is enabled]"
    return ("\n\n---\nYou are receiving this because you have a Think "
            "Tank account.\nUnsubscribe: {}\n".format(link) + _SIGNOFF)


def render_email(template_id, context=None, owned=None,
                 unsubscribe_url=None):
    """Render one email template. Preview only; nothing is sent."""
    template = TEMPLATES.get(template_id)
    if template is None:
        raise GrowthError("unknown_template", 404)
    context = dict(context or {})
    context.setdefault("first_name", "friend")
    candidates = list(template["offers"])
    if template_id == "abandoned_checkout" and context.get("product_key"):
        candidates = [context["product_key"]]
        product = PRODUCTS.get(context["product_key"], {})
        context.setdefault("product_label", product.get("label", "a lesson"))
    lines = offer_lines(owned, candidates)
    if lines:
        offers_text = "If it helps, here is what is available:\n" + \
            "\n".join(lines)
    elif candidates:
        offers_text = ("You already have access to what this email "
                       "mentions, so there is nothing to buy here. "
                       "Just use it well.")
    else:
        offers_text = "Nothing to buy in this email. Just keep learning."
    body = _fill(template["body"].replace("{offers}", offers_text), context)
    return {
        "template_id": template_id,
        "sequence": template["sequence"],
        "category": template["category"],
        "subject": _fill(template["subject"], context),
        "body": body + _footer(unsubscribe_url),
        "html": ('<p><img src="/assets/think-tank-logo.png" alt="Think Tank" '
                 'width="240" height="48"></p>' + "".join(
                     "<p>{}</p>".format(__import__("html").escape(p))
                     for p in (body + _footer(unsubscribe_url)).split("\n\n"))),
        "logo_path": "/assets/think-tank-logo.png",
        "cta_label": template["cta_label"],
        "cta_path": template["cta_path"],
        "offers_shown": [line.split(" - ")[0].split(". ", 1)[-1]
                         for line in lines],
        "preview_only": True,
        "sending_enabled": SENDING_ENABLED,
        "approved_defaults": dict(APPROVED_DEFAULTS),
    }


def weekly_template_for(on_date):
    """Rotate the weekly-value email by ISO week number."""
    week = on_date.isocalendar()[1]
    return WEEKLY_SEQUENCE[(week - 1) % len(WEEKLY_SEQUENCE)]


# --------------------------------------------------------------------------
# Unsubscribe / preferences. Pure logic over a plain dict; persistence is
# the caller's job when sending is eventually enabled.
# --------------------------------------------------------------------------
def normalize_preferences(preferences):
    prefs = {"unsubscribed_all": False}
    source = preferences or {}
    prefs["unsubscribed_all"] = source.get("unsubscribed_all") is True
    for category in CATEGORIES:
        prefs[category] = source.get(category) is not False
    return prefs


def is_suppressed(preferences, category):
    prefs = normalize_preferences(preferences)
    if prefs["unsubscribed_all"]:
        return True
    return prefs.get(category, True) is False


def apply_unsubscribe(preferences, scope="all"):
    """Return updated preferences after an unsubscribe. Idempotent."""
    prefs = normalize_preferences(preferences)
    if scope == "all":
        prefs["unsubscribed_all"] = True
        for category in CATEGORIES:
            prefs[category] = False
    elif scope in CATEGORIES:
        prefs[scope] = False
    else:
        raise GrowthError("invalid_unsubscribe_scope")
    return prefs


def apply_resubscribe(preferences, scope="all"):
    prefs = normalize_preferences(preferences)
    if scope == "all":
        prefs["unsubscribed_all"] = False
        for category in CATEGORIES:
            prefs[category] = True
    elif scope in CATEGORIES:
        prefs["unsubscribed_all"] = False
        prefs[scope] = True
    else:
        raise GrowthError("invalid_unsubscribe_scope")
    return prefs


def _b64encode(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64decode(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def make_unsubscribe_token(student_id, secret, scope="all", expires_at=None):
    """Signed unsubscribe token. Secret must come from server config."""
    if not isinstance(secret, str) or len(secret) < 16:
        raise GrowthError("unsubscribe_secret_required", 503)
    if scope != "all" and scope not in CATEGORIES:
        raise GrowthError("invalid_unsubscribe_scope")
    payload = {"sid": _clean(student_id, limit=64), "scope": scope}
    if not payload["sid"]:
        raise GrowthError("student_id_required")
    if expires_at is not None:
        payload["exp"] = int(_parse_dt(expires_at).timestamp())
    body = _b64encode(json.dumps(payload, separators=(",", ":"),
                                 sort_keys=True).encode("utf-8"))
    signature = hmac.new(secret.encode("utf-8"), body.encode("ascii"),
                         hashlib.sha256).digest()
    return body + "." + _b64encode(signature)


def verify_unsubscribe_token(token, secret, now=None):
    if not isinstance(secret, str) or len(secret) < 16:
        raise GrowthError("unsubscribe_secret_required", 503)
    try:
        body, signature = str(token).split(".", 1)
        expected = hmac.new(secret.encode("utf-8"), body.encode("ascii"),
                            hashlib.sha256).digest()
        if not hmac.compare_digest(_b64decode(signature), expected):
            raise GrowthError("invalid_unsubscribe_token", 403)
        payload = json.loads(_b64decode(body).decode("utf-8"))
    except GrowthError:
        raise
    except Exception:
        raise GrowthError("invalid_unsubscribe_token", 403)
    if payload.get("exp") is not None:
        current = _parse_dt(now) if now else datetime.now(timezone.utc)
        if current.timestamp() > payload["exp"]:
            raise GrowthError("expired_unsubscribe_token", 403)
    return {"student_id": payload.get("sid"),
            "scope": payload.get("scope", "all")}


def list_unsubscribe_headers(unsubscribe_url):
    """RFC 8058 one-click headers for when a sender is enabled."""
    url = _clean(unsubscribe_url, limit=300)
    if not url.startswith("https://"):
        raise GrowthError("invalid_unsubscribe_url")
    return {"List-Unsubscribe": "<{}>".format(url),
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}


def is_one_click_unsubscribe(form):
    return (form or {}).get("List-Unsubscribe") == "One-Click"


# --------------------------------------------------------------------------
# Scheduling. Decides what would be due; sends nothing.
# --------------------------------------------------------------------------
def _parse_dt(value):
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, date):
        parsed = datetime(value.year, value.month, value.day)
    elif isinstance(value, str) and value.strip():
        text = value.strip().replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            try:
                only = date.fromisoformat(text[:10])
            except ValueError:
                raise GrowthError("invalid_datetime")
            parsed = datetime(only.year, only.month, only.day)
    else:
        raise GrowthError("invalid_datetime")
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _parse_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value).strip()[:10])
    except (ValueError, AttributeError):
        raise GrowthError("invalid_date")


def _optional_dt(value):
    if value in (None, ""):
        return None
    try:
        return _parse_dt(value)
    except GrowthError:
        return None


def _sent_index(state):
    sent = []
    for entry in state.get("sent_history") or []:
        when = _optional_dt(entry.get("sent_at"))
        if when is None:
            continue
        sent.append({"template_id": entry.get("template_id"),
                     "dedupe_key": entry.get("dedupe_key")
                     or entry.get("template_id"),
                     "sent_at": when})
    return sent


def _recently_sent(sent, dedupe_key, now, cooldown_days):
    return any(item["dedupe_key"] == dedupe_key
               and now - item["sent_at"] < timedelta(days=cooldown_days)
               for item in sent)


def evaluate_triggers(state, now):
    """Trigger emails due right now, highest priority first."""
    now = _parse_dt(now)
    state = state or {}
    owned = normalize_owned(state.get("owned"))
    sent = _sent_index(state)
    due = []

    exam = state.get("exam") or {}
    if exam.get("name") and exam.get("date"):
        status = countdown_status(exam["name"], exam["date"],
                                  now.astimezone(LAGOS).date())
        days_left = status["days_left"]
        if days_left in COUNTDOWN_MILESTONES:
            key = "exam_countdown:{}:{}".format(status["exam"], days_left)
            if not _recently_sent(sent, key, now, 30):
                due.append({
                    "template_id": "exam_countdown", "priority": 10,
                    "reason": "{} countdown milestone: {} days left".format(
                        status["exam"], days_left),
                    "dedupe_key": key,
                    "expires_at": now + timedelta(days=1),
                    "context": {"exam": status["exam"],
                                "days_left": days_left},
                })

    abandoned = state.get("abandoned") or {}
    started = _optional_dt(abandoned.get("started_at"))
    product_key = _OWNED_ALIASES.get(
        str(abandoned.get("product_key") or "").strip().lower())
    if (started and product_key and not abandoned.get("completed")
            and product_key not in owned
            and timedelta(hours=20) <= now - started <= timedelta(days=7)
            and not _recently_sent(sent, "abandoned_checkout", now, 7)):
        due.append({
            "template_id": "abandoned_checkout", "priority": 20,
            "reason": "checkout started over 20 hours ago, not completed",
            "dedupe_key": "abandoned_checkout",
            "expires_at": started + timedelta(days=7),
            "context": {"product_key": product_key,
                        "product_label": PRODUCTS[product_key]["label"]},
        })

    streak = state.get("streak_days") or 0
    local_now = now.astimezone(LAGOS)
    if (isinstance(streak, int) and streak in STREAK_MILESTONES
            and state.get("studied_today")
            and not _recently_sent(
                sent, "streak_milestone:{}".format(streak), now, 30)):
        due.append({
            "template_id": "streak_milestone", "priority": 30,
            "reason": "{}-day streak milestone reached".format(streak),
            "dedupe_key": "streak_milestone:{}".format(streak),
            "expires_at": now + timedelta(days=2),
            "context": {"streak_days": streak},
        })
    elif (isinstance(streak, int) and streak >= 3
            and not state.get("studied_today")
            and local_now.hour >= 16
            and not _recently_sent(sent, "streak_at_risk", now, 1)):
        due.append({
            "template_id": "streak_at_risk", "priority": 30,
            "reason": "{}-day streak, no study yet today".format(streak),
            "dedupe_key": "streak_at_risk",
            "expires_at": datetime.combine(
                local_now.date(), time(23, 59), tzinfo=LAGOS
            ).astimezone(timezone.utc),
            "context": {"streak_days": streak},
        })

    last_active = _optional_dt(state.get("last_active_at"))
    joined = _optional_dt(state.get("joined_at"))
    if last_active and joined and now - joined >= timedelta(days=14):
        inactive_days = (now - last_active).days
        template_id = None
        if inactive_days >= 30:
            template_id = "winback_30"
        elif inactive_days >= 14:
            template_id = "winback_14"
        if template_id and not _recently_sent(sent, template_id, now, 30):
            due.append({
                "template_id": template_id, "priority": 50,
                "reason": "inactive for {} days".format(inactive_days),
                "dedupe_key": template_id,
                "expires_at": now + timedelta(days=14),
                "context": {},
            })


    # Upscale triggers: expiry winback, weak-subject upsell, parent
    # report. Preview only while SENDING_ENABLED is False.
    expires_at = _optional_dt(state.get("entitlement_expires_at"))
    if expires_at:
        days_left = (expires_at - now).days
        if 0 <= days_left <= 3 and not _recently_sent(
                sent, "expiry_soon", now, 7):
            due.append({
                "template_id": "expiry_soon", "priority": 15,
                "reason": "access expires in {} day(s)".format(days_left),
                "dedupe_key": "expiry_soon",
                "expires_at": expires_at,
                "context": {"days_left": days_left},
            })
        elif -14 <= days_left < 0 and not _recently_sent(
                sent, "expired_winback", now, 30):
            due.append({
                "template_id": "expired_winback", "priority": 40,
                "reason": "access expired {} day(s) ago".format(-days_left),
                "dedupe_key": "expired_winback",
                "expires_at": now + timedelta(days=14),
                "context": {},
            })

    weak_subjects = [str(x).strip() for x in
                     (state.get("weak_subjects") or []) if str(x).strip()]
    if weak_subjects and "podcast_audio" not in owned and \
            not _recently_sent(sent, "weak_subject_upsell", now, 14):
        due.append({
            "template_id": "weak_subject_upsell", "priority": 35,
            "reason": "declared weak subject: {}".format(weak_subjects[0]),
            "dedupe_key": "weak_subject_upsell",
            "expires_at": now + timedelta(days=7),
            "context": {"weak_subject": weak_subjects[0][:60]},
        })

    if parent_report_allowed(state.get("parent_consent")) and \
            state.get("parent_report_due") and not _recently_sent(
                sent, "parent_report_ready", now, 7):
        due.append({
            "template_id": "parent_report_ready", "priority": 45,
            "reason": "weekly parent progress report due (consented)",
            "dedupe_key": "parent_report_ready",
            "expires_at": now + timedelta(days=7),
            "context": {},
        })

    return sorted(due, key=lambda item: item["priority"])


def _respect_quiet_hours(moment):
    local = moment.astimezone(LAGOS)
    if local.time() >= QUIET_START:
        local = datetime.combine(local.date() + timedelta(days=1),
                                 QUIET_END, tzinfo=LAGOS)
    elif local.time() < QUIET_END:
        local = datetime.combine(local.date(), QUIET_END, tzinfo=LAGOS)
    return local.astimezone(timezone.utc)


def _earliest_slot(due_at, taken):
    """Earliest time >= due_at honouring gap, weekly cap, quiet hours."""
    slot = _respect_quiet_hours(due_at)
    for _ in range(60):
        moved = False
        for other in taken:
            if abs(slot - other) < MIN_GAP:
                slot = _respect_quiet_hours(
                    max(slot, other + MIN_GAP))
                moved = True
        window = sorted(t for t in taken
                        if slot - timedelta(days=7) < t <= slot)
        if len(window) >= MAX_EMAILS_PER_WEEK:
            slot = _respect_quiet_hours(window[0] + timedelta(days=7))
            moved = True
        if not moved:
            return slot
    return slot


def plan_schedule(state, now, horizon_days=14):
    """Plan engagement emails for the horizon. Preview only.

    Honours unsubscribe preferences, the rolling cap of 3 per 7 days,
    the 48-hour minimum gap and quiet hours. Stale triggers (a streak
    warning after the day has passed, say) are dropped, not sent late.
    """
    now = _parse_dt(now)
    state = state or {}
    horizon_days = max(1, min(int(horizon_days or 14), 60))
    horizon_end = now + timedelta(days=horizon_days)
    preferences = state.get("preferences")
    sent = _sent_index(state)
    taken = [item["sent_at"] for item in sent]
    candidates = []

    joined = _optional_dt(state.get("joined_at"))
    if joined:
        for template_id in WELCOME_SEQUENCE:
            delay = TEMPLATES[template_id]["delay_days"]
            due_at = joined + timedelta(days=delay)
            if due_at > horizon_end:
                continue
            if any(item["template_id"] == template_id for item in sent):
                continue
            candidates.append({
                "template_id": template_id, "priority": 40,
                "due_at": max(due_at, now),
                "reason": "welcome sequence day {}".format(delay),
                "expires_at": due_at + timedelta(days=7),
                "context": {},
            })
        # Weekly value starts after the welcome week, Tuesdays 16:00 Lagos.
        if now - joined >= timedelta(days=7):
            day = now.astimezone(LAGOS).date()
            for offset in range(horizon_days + 1):
                candidate_day = day + timedelta(days=offset)
                if candidate_day.weekday() not in (1, 3):
                    continue  # Tuesday value, Thursday feature spotlight
                due_at = datetime.combine(
                    candidate_day, time(16, 0), tzinfo=LAGOS
                ).astimezone(timezone.utc)
                if due_at < now or due_at > horizon_end:
                    continue
                if candidate_day.weekday() == 1:
                    template_id = weekly_template_for(candidate_day)
                    reason = "weekly value email"
                else:
                    template_id = feature_template_for(candidate_day)
                    reason = "feature spotlight email"
                if _recently_sent(sent, template_id, now, 6):
                    continue
                candidates.append({
                    "template_id": template_id, "priority": 60,
                    "due_at": due_at,
                    "reason": reason,
                    "expires_at": due_at + timedelta(days=3),
                    "context": {},
                })

    for trigger in evaluate_triggers(state, now):
        candidates.append(dict(trigger, due_at=now))

    planned, dropped = [], []
    for candidate in sorted(candidates,
                            key=lambda item: (item["priority"],
                                              item["due_at"])):
        category = TEMPLATES[candidate["template_id"]]["category"]
        if is_suppressed(preferences, category):
            dropped.append({"template_id": candidate["template_id"],
                            "reason": "unsubscribed from " + category})
            continue
        slot = _earliest_slot(candidate["due_at"], taken)
        if slot > candidate["expires_at"] or slot > horizon_end:
            dropped.append({"template_id": candidate["template_id"],
                            "reason": "no slot within cap before expiry"})
            continue
        taken.append(slot)
        planned.append({
            "template_id": candidate["template_id"],
            "category": category,
            "send_at": slot.astimezone(LAGOS).isoformat(),
            "reason": candidate["reason"],
            "dedupe_key": candidate.get("dedupe_key",
                                        candidate["template_id"]),
            "context": candidate.get("context", {}),
        })

    planned.sort(key=lambda item: item["send_at"])
    return {
        "planned": planned,
        "dropped": dropped,
        "max_emails_per_week": MAX_EMAILS_PER_WEEK,
        "min_gap_hours": int(MIN_GAP.total_seconds() // 3600),
        "quiet_hours_lagos": "21:00-07:00",
        "preview_only": True,
        "sending_enabled": SENDING_ENABLED,
        "approved_defaults": dict(APPROVED_DEFAULTS),
    }


# --------------------------------------------------------------------------
# Referral copy generation (push + email + share text). Copy only.
# Reward matches gamification.claim_referral: both students earn a
# free-week credit.
# --------------------------------------------------------------------------
_REFERRAL_CODE_RE = re.compile(r"^[A-Z0-9]{4,16}$")


def _referral_reward_text(owned):
    if "all_access" in normalize_owned(owned):
        return ("you both earn a free-week credit on your weekly "
                "services")
    return ("you both earn a free-week credit - a weekly service "
            "({} value) or All-Access ({} value)".format(
                PRICES["fun_service"], PRICES["all_access"]))


def generate_referral_copy(first_name, referral_code, base_url=None,
                           owned=None, unsubscribe_url=None):
    code = _clean(referral_code, limit=16).upper()
    if not _REFERRAL_CODE_RE.match(code):
        raise GrowthError("invalid_referral_code")
    name = _clean(first_name, "friend", limit=40)
    base = _clean(base_url, limit=200).rstrip("/")
    if base and not base.startswith("https://"):
        raise GrowthError("invalid_base_url")
    share_url = "{}/account.html?ref={}".format(base, code)
    reward = _referral_reward_text(owned)
    push_title = "Bring your study padi along"
    push_body = ("Share your code {} - when a friend joins, {}.".format(
        code, reward))
    email_body = (
        "Good news travels fast, friend.\n\n"
        "If Think Tank has helped you, one friend probably needs the "
        "same help - the one who keeps saying a topic is too hard, or "
        "who is quietly worried about exams.\n\n"
        "Share your referral code {code} or this link:\n{url}\n\n"
        "1. Your friend joins with your code.\n"
        "2. {reward_cap}.\n"
        "3. You can even become study partners and keep each other "
        "consistent.\n\n"
        "No pressure on them and no spam from us. Just a kind nudge "
        "from someone they trust."
    ).format(code=code, url=share_url,
             reward_cap=reward[0].upper() + reward[1:])
    share_text = (
        "I am learning small small on Think Tank and it is helping me. "
        "Join with my code {} and we both earn a free-week credit: {}"
        .format(code, share_url))
    return {
        "referral_code": code,
        "share_url": share_url,
        "push": {"title": push_title, "body": push_body[:180],
                 "link_path": "/account.html"},
        "email": {
            "subject": "{}, your friends can earn a free week too".format(
                name),
            "body": email_body + _footer(unsubscribe_url),
            "cta_label": "Share your code",
            "cta_path": "/account.html",
        },
        "whatsapp_text": share_text,
        "telegram_text": share_text,
        "preview_only": True,
        "sending_enabled": SENDING_ENABLED,
        "approved_defaults": dict(APPROVED_DEFAULTS),
    }


_REFERRAL_EVENTS = {
    "friend_joined": (
        "Your friend just joined",
        "Your study padi is in, {first_name}. {reward_cap} - check "
        "your account to see it."),
    "credit_earned": (
        "Free-week credit earned",
        "Well done, {first_name}. Your referral credit is ready to "
        "use on your weekly services."),
    "milestone_5": (
        "Five friends brought along",
        "{first_name}, five friends are learning because you shared. "
        "That is real impact, and your credits keep stacking."),
}


def referral_event_copy(event, first_name=None, owned=None):
    if event not in _REFERRAL_EVENTS:
        raise GrowthError("unknown_referral_event", 404)
    title, body = _REFERRAL_EVENTS[event]
    reward = _referral_reward_text(owned)
    context = {"first_name": _clean(first_name, "friend", limit=40),
               "reward_cap": reward[0].upper() + reward[1:]}
    rendered = _fill(body, context)
    return {
        "event": event,
        "push": {"title": title, "body": rendered[:180],
                 "link_path": "/account.html"},
        "email": {"subject": title,
                  "body": "Good news, friend.\n\n" + rendered
                  + _footer(None)},
        "preview_only": True,
        "sending_enabled": SENDING_ENABLED,
        "approved_defaults": dict(APPROVED_DEFAULTS),
    }


# --------------------------------------------------------------------------
# Exam-season campaigns. Dates are configurable, never invented: the
# defaults below are all None, and an unconfigured exam has no campaign.
# --------------------------------------------------------------------------
EXAMS = {
    "JAMB": {"label": "JAMB", "audience": "SS3 and resit candidates"},
    "WAEC": {"label": "WAEC", "audience": "SS3 candidates"},
    "BECE": {"label": "BECE", "audience": "JSS3 candidates"},
}
EXAM_DATE_ENV_KEYS = {name: "THINKTANK_{}_DATE".format(name)
                      for name in EXAMS}


def load_exam_dates(environ=None, overrides=None):
    """Exam dates from config/env/overrides; unset stays None."""
    environ = environ or {}
    dates = {}
    for name, env_key in EXAM_DATE_ENV_KEYS.items():
        raw = (overrides or {}).get(name, environ.get(env_key))
        dates[name] = _parse_date(raw).isoformat() if raw else None
    return dates


def _exam_name(exam):
    name = _clean(exam, limit=10).upper()
    if name not in EXAMS:
        raise GrowthError("unknown_exam", 404)
    return name


def countdown_status(exam, exam_date, today=None):
    name = _exam_name(exam)
    if not exam_date:
        return {"exam": name, "configured": False, "exam_date": None,
                "days_left": None, "phase": "not_configured",
                "note": "No date configured. Set one from the official "
                        "announcement before running a campaign."}
    target = _parse_date(exam_date)
    current = _parse_date(today) if today else \
        datetime.now(LAGOS).date()
    days_left = (target - current).days
    if days_left < 0:
        phase = "past"
    elif days_left == 0:
        phase = "today"
    elif days_left == 1:
        phase = "eve"
    elif days_left <= 7:
        phase = "last_week"
    elif days_left <= 14:
        phase = "final"
    elif days_left <= 30:
        phase = "sprint"
    elif days_left <= 60:
        phase = "focus"
    elif days_left <= 90:
        phase = "build"
    else:
        phase = "far"
    return {"exam": name, "configured": True,
            "exam_date": target.isoformat(), "days_left": days_left,
            "phase": phase,
            "note": "Confirm the exact date with your school or the "
                    "exam body."}


_CAMPAIGN_COPY = {
    "far": ("{exam} is coming - start calm, start early",
            "You have time, friend, and time used well is the "
            "biggest advantage there is.\n\n"
            "1. Cover the syllabus topic by topic, weakest first.\n"
            "2. Two or three short sessions a week is enough for now.\n"
            "3. Keep a notebook of mistakes to revisit later."),
    "build": ("{days_left} days to {exam}: build the base",
              "The base you build now carries you later, friend.\n\n"
              "1. Finish first passes through your core topics.\n"
              "2. Add one timed practice set each week.\n"
              "3. Revise at 1 day, 3 days and 7 days so it sticks."),
    "focus": ("{days_left} days to {exam}: focus on weak topics",
              "This is the season to be honest, friend - weak "
              "topics first.\n\n"
              "1. Rank topics by your practice scores.\n"
              "2. Spend most sessions on the bottom third.\n"
              "3. Review every wrong answer the same day."),
    "sprint": ("{days_left} days to {exam}: timed practice time",
               "Speed and calm are trainable, friend.\n\n"
               "1. Practise under real timing, phone away.\n"
               "2. Learn when to skip and return to a question.\n"
               "3. Sleep properly - a tired brain drops easy marks."),
    "final": ("{days_left} days to {exam}: sharpen, do not cram",
              "Almost there, friend. Sharpen what you know.\n\n"
              "1. Mixed practice sets across subjects.\n"
              "2. Revisit your mistakes notebook daily.\n"
              "3. No brand-new heavy topics this week."),
    "last_week": ("{days_left} days to {exam}: steady does it",
                  "Final week, friend. Steady beats panic.\n\n"
                  "1. Light revision and short timed sets.\n"
                  "2. Prepare your materials and know your centre.\n"
                  "3. Rest well the night before each paper."),
    "eve": ("Tomorrow is {exam} - you are ready, {first_name}",
            "Deep breath, friend. The work is done; tomorrow you "
            "simply show it.\n\n"
            "1. Glance through key formulas and definitions only.\n"
            "2. Pack everything you need tonight.\n"
            "3. Sleep early. No all-night reading."),
    "today": ("Today is {exam} day - go well, {first_name}",
              "Today is the day, friend. Walk in calm.\n\n"
              "1. Read each question twice.\n"
              "2. Answer the easy ones first.\n"
              "3. Trust your preparation."),
}


def render_exam_campaign(exam, exam_date, today=None, context=None,
                         owned=None, unsubscribe_url=None):
    status = countdown_status(exam, exam_date, today)
    if not status["configured"] or status["phase"] == "past":
        return {"status": status, "email": None, "push": None,
                "preview_only": True,
                "sending_enabled": SENDING_ENABLED}
    subject, body = _CAMPAIGN_COPY[status["phase"]]
    context = dict(context or {})
    context.setdefault("first_name", "friend")
    context.update({"exam": status["exam"],
                    "days_left": status["days_left"]})
    lines = offer_lines(owned, ["exam_pass", "all_access"])
    offers_text = ("\n\nIf it helps, here is what is available:\n"
                   + "\n".join(lines)) if lines else (
        "\n\nYou already have access to the exam support mentioned "
        "here, so there is nothing to buy. Just use it well.")
    email_body = _fill(body, context) + offers_text + (
        "\n\nPractice here uses original exam-style questions, not "
        "past questions of any examination body. Please confirm your "
        "exact exam date with your school or the exam body.")
    return {
        "status": status,
        "email": {"subject": _fill(subject, context),
                  "body": email_body + _footer(unsubscribe_url),
                  "cta_label": "Open your exam plan",
                  "cta_path": "/test-centre.html"},
        "push": {"title": _fill(subject, context)[:60],
                 "body": "{} days to {}. One focused session today "
                         "keeps you on track.".format(
                             status["days_left"], status["exam"]),
                 "link_path": "/test-centre.html"},
        "preview_only": True,
        "sending_enabled": SENDING_ENABLED,
        "approved_defaults": dict(APPROVED_DEFAULTS),
    }


def campaign_plan(exam, exam_date, today=None, owned=None):
    """Upcoming countdown milestone dates for a configured exam."""
    status = countdown_status(exam, exam_date, today)
    milestones = []
    if status["configured"] and status["phase"] != "past":
        target = _parse_date(status["exam_date"])
        current = _parse_date(today) if today else \
            datetime.now(LAGOS).date()
        for days_before in COUNTDOWN_MILESTONES:
            send_on = target - timedelta(days=days_before)
            if send_on >= current:
                milestones.append({
                    "days_before": days_before,
                    "send_on": send_on.isoformat(),
                    "template_id": "exam_countdown",
                })
    return {"status": status, "milestones": milestones,
            "offers_shown": offer_lines(owned, ["exam_pass",
                                                "all_access"]),
            "preview_only": True,
            "sending_enabled": SENDING_ENABLED}


# --------------------------------------------------------------------------
# Daily tips: content bank + WhatsApp/Telegram formatting. Preparation
# only -- building a batch marks every item draft_not_sent.
# --------------------------------------------------------------------------
_DAILY_TIPS = [
    ("Study skills", "The two-minute teach-back",
     "After a lesson, explain the topic out loud for two minutes as if "
     "teaching a younger student. Where you get stuck is what to revise."),
    ("Mathematics", "Show your working, earn your marks",
     "In exams, method marks are real marks. Write each step neatly, "
     "even when the final answer feels uncertain."),
    ("English Language", "One new word a day",
     "Pick one unfamiliar word from your reading, learn its meaning, "
     "and use it in a sentence before the day ends."),
    ("Biology", "Draw it to remember it",
     "Sketch and label diagrams from memory, then compare with your "
     "notes. The gaps you notice are the marks you were about to lose."),
    ("Chemistry", "Balance before you calculate",
     "In stoichiometry questions, balance the equation first and write "
     "the mole ratio down. Most errors start before the arithmetic."),
    ("Physics", "Units tell the truth",
     "Write the unit beside every number. If the units do not match "
     "the answer expected, the method is wrong somewhere."),
    ("Study skills", "Revise at 1, 3 and 7 days",
     "Memory fades fastest in the first day. A short revisit after "
     "1 day, 3 days and 7 days makes it stick far longer."),
    ("Mathematics", "Estimate before you solve",
     "Guess the rough size of the answer first. If your final answer "
     "is wildly different, check your working before moving on."),
    ("English Language", "Read the passage, then the questions",
     "For comprehension, skim the questions first so you know what to "
     "look for, then read the passage with purpose."),
    ("Geography", "Maps are marks",
     "Practise sketch maps with a title, key, scale and north point. "
     "Examiners award those details every single time."),
    ("Economics", "Define, explain, give an example",
     "Structure answers in three moves: define the term, explain how "
     "it works, then give a Nigerian example."),
    ("Study skills", "Sleep is part of revision",
     "A rested brain recalls more than a tired one. Stop reading in "
     "time to sleep properly before any test."),
    ("Biology", "Learn processes as stories",
     "For processes like photosynthesis, learn the sequence as a "
     "story with a beginning, middle and end, not as loose facts."),
    ("Chemistry", "Know your tests cold",
     "Memorise the standard tests for common gases and ions. They are "
     "short questions with dependable marks."),
    ("Physics", "Formula first, numbers second",
     "Write the formula, rearrange it for what you need, then "
     "substitute numbers. It prevents most careless errors."),
    ("Literature", "Quote short, explain well",
     "One short, accurate quotation explained properly beats a long "
     "one dropped in without comment."),
    ("Government", "Compare, do not just list",
     "When asked to compare systems, use the same points for both "
     "sides. Examiners reward the matching structure."),
    ("Study skills", "Five questions beat fifty worries",
     "On a hard day, do five practice questions. Small progress "
     "protects your streak and your confidence."),
    ("Mathematics", "Check with substitution",
     "After solving an equation, substitute your answer back in. "
     "Thirty seconds of checking saves whole questions."),
    ("English Language", "Summary means shorter, not copied",
     "In summary writing, use your own words and keep only the main "
     "points. Copied sentences rarely earn full marks."),
    ("Agricultural Science", "Link theory to the farm",
     "For every practice you learn, name one local example. Concrete "
     "examples make theory answers convincing."),
    ("Civic Education", "Rights come with duties",
     "When discussing citizens' rights, always pair them with the "
     "matching responsibilities. Balanced answers score higher."),
    ("Computer Studies", "Know input, process, output",
     "Sort every device and step into input, processing, storage or "
     "output. Many objective questions test exactly that."),
    ("Study skills", "Plan tomorrow tonight",
     "Before bed, write tomorrow's one study goal. Waking up knowing "
     "the plan removes the hardest decision."),
    ("Biology", "Definitions are free marks",
     "Learn precise definitions for key terms. In objective and "
     "theory papers alike, they are the easiest marks available."),
    ("Chemistry", "Periodic trends, one direction at a time",
     "Learn trends across a period and down a group separately. "
     "Mixing the two directions causes most trend errors."),
    ("Physics", "Draw the diagram first",
     "For mechanics and optics, sketch the setup and label forces or "
     "rays before calculating. The picture shows the method."),
    ("Study skills", "Mistakes notebook",
     "Keep one notebook only for mistakes and their corrections. "
     "Reviewing it weekly is revision with no wasted effort."),
]

DAILY_TIPS = [
    {"id": "tip_{:02d}".format(index + 1), "subject": subject,
     "title": title, "body": body}
    for index, (subject, title, body) in enumerate(_DAILY_TIPS)
]

TIP_CHANNELS = ("whatsapp", "telegram", "plain")


def tip_for_date(on_date, subject=None):
    """Deterministic daily tip; cycles through the bank without repeats."""
    day = _parse_date(on_date)
    pool = [tip for tip in DAILY_TIPS
            if subject is None
            or tip["subject"].lower() == str(subject).strip().lower()]
    if not pool:
        raise GrowthError("unknown_tip_subject", 404)
    return dict(pool[day.toordinal() % len(pool)])


def tips_for_range(start_date, days=7, subject=None):
    start = _parse_date(start_date)
    days = max(1, min(int(days or 7), 366))
    return [{"date": (start + timedelta(days=offset)).isoformat(),
             "tip": tip_for_date(start + timedelta(days=offset), subject)}
            for offset in range(days)]


def _escape_telegram(text):
    return re.sub(r"([_*\[\]()~`>#+\-=|{}.!\\])", r"\\\1", text)


def format_daily_tip(tip, channel="whatsapp", on_date=None):
    if channel not in TIP_CHANNELS:
        raise GrowthError("unknown_tip_channel")
    heading = "Think Tank daily tip - {}".format(tip["subject"])
    title, body = tip["title"], tip["body"]
    closing = "Small small, every day. Your Realest Gee, Think Tank."
    if channel == "whatsapp":
        text = "*{}*\n*{}*\n{}\n{}".format(heading, title, body, closing)
    elif channel == "telegram":
        text = "*{}*\n*{}*\n{}\n{}".format(
            _escape_telegram(heading), _escape_telegram(title),
            _escape_telegram(body), _escape_telegram(closing))
    else:
        text = "{}\n{}\n{}\n{}".format(heading, title, body, closing)
    return {"channel": channel,
            "date": _parse_date(on_date).isoformat() if on_date else None,
            "tip_id": tip["id"], "subject": tip["subject"],
            "text": text, "status": "draft_not_sent",
            "sending_enabled": SENDING_ENABLED}


def build_daily_tip_batch(on_date, channels=("whatsapp", "telegram"),
                          subject=None):
    """Prepare (never send) one day's tip for each requested channel."""
    tip = tip_for_date(on_date, subject)
    return {"date": _parse_date(on_date).isoformat(), "tip": tip,
            "drafts": [format_daily_tip(tip, channel, on_date)
                       for channel in channels],
            "preview_only": True,
            "sending_enabled": SENDING_ENABLED}


def catalog(exam_dates=None):
    """Admin-facing summary of everything growth can preview."""
    dates = load_exam_dates(overrides=exam_dates)
    return {
        "prices": dict(PRICES),
        "products": {key: dict(value) for key, value in PRODUCTS.items()},
        "templates": [
            {"template_id": template_id,
             "sequence": template["sequence"],
             "category": template["category"],
             "subject": template["subject"],
             "delay_days": template.get("delay_days"),
             "trigger": template.get("trigger")}
            for template_id, template in sorted(TEMPLATES.items())
        ],
        "welcome_sequence": list(WELCOME_SEQUENCE),
        "weekly_sequence": list(WEEKLY_SEQUENCE),
        "triggers": ["abandoned_checkout", "streak_at_risk",
                     "streak_milestone", "exam_countdown",
                     "winback_14", "winback_30"],
        "max_emails_per_week": MAX_EMAILS_PER_WEEK,
        "min_gap_hours": int(MIN_GAP.total_seconds() // 3600),
        "exams": {name: {"audience": EXAMS[name]["audience"],
                         "configured_date": dates[name]}
                  for name in EXAMS},
        "feature_sequence": list(FEATURE_SEQUENCE),
        "feature_flags": dict(FEATURE_FLAGS),
        "ambassador_tiers": [dict(tier) for tier in AMBASSADOR_TIERS],
        "parent_reports": {
            "model": "student-invited optional parent email only",
            "requires_student_invitation": True,
            "requires_parent_consent": True,
            "unsubscribe_and_student_revoke": True,
        },
        "low_data_levels": sorted(LOW_DATA_PLANS),
        "prize_rules": PRIZE_RULES,
        "subject_bundles": {key: dict(value) for key, value
                            in SUBJECT_BUNDLES.items()},
        "daily_tips_count": len(DAILY_TIPS),
        "tip_channels": list(TIP_CHANNELS),
        "preview_only": True,
        "sending_enabled": SENDING_ENABLED,
        "approved_defaults": dict(APPROVED_DEFAULTS),
    }


# --------------------------------------------------------------------------
# Feature spotlights: ambassadors, parent reports, low-data mode,
# streak/leaderboard prizes and subject bundles. Same rules as above:
# mostly clear English, small pidgin flavour in the hook only, no
# emojis, never sell owned, preview only -- nothing is sent or awarded.
# --------------------------------------------------------------------------
FEATURE_FLAGS = {
    "ambassadors_enabled": False,
    "parent_reports_enabled": False,
    "prizes_enabled": False,
    "subject_bundles_enabled": False,
}

TEMPLATES.update({
    "ambassador_invite": {
        "sequence": "feature_spotlight", "category": "weekly_value",
        "subject": "Become a Think Tank ambassador, {first_name}",
        "body": (
            "You already help your friends learn, friend. Why not "
            "get recognised for it?\n\n"
            "Think Tank ambassadors share their referral code, support "
            "new students, and earn non-cash rewards as they grow:\n"
            "1. Free-week credits on weekly services.\n"
            "2. Ambassador badges on your profile.\n"
            "3. Optional shoutouts, only with your permission.\n\n"
            "{offers}\n\n"
            "No selling pressure and no spam. Just share when it "
            "genuinely helps somebody."
        ),
        "cta_label": "See ambassador tiers", "cta_path": "/account.html",
        "offers": [],
    },
    "parent_report_invite": {
        "sequence": "feature_spotlight", "category": "weekly_value",
        "subject": "Let your people see how far you have come, {first_name}",
        "body": (
            "You are putting in the work - let your people see "
            "it, friend. Small small, your effort is showing.\n\n"
            "A parent who sees your progress can encourage you, "
            "support your study time, and celebrate every win "
            "with you. That kind of backing makes hard topics "
            "easier to face.\n\n"
            "Invite your parent, step by step:\n"
            "1. Type their name and email in My Space. Tap Invite.\n"
            "2. Tell them yourself: please check your email. Many "
            "parents do not check email every day.\n"
            "3. They tap the link and type the code. No password.\n"
            "4. They get your free deeper weekly report, encourage "
            "you, can pay Fun Zone or All-Access directly for you "
            "with receipt to both of you, gift one month, learn "
            "Refinery tech skills themselves, and Write Admin.\n"
            "5. You can cancel access anytime.\n\n"
            "{offers}\n\n"
            "Completely optional. Your account stays yours."
        ),
        "cta_label": "Invite a parent", "cta_path": "/my-ai-twin.html",
        "offers": [],
    },
    "alive_me": {
        "sequence": "feature_spotlight", "category": "weekly_value",
        "subject": "Meet yourself inside Think Tank, {first_name}",
        "body": (
            "New: My AI Twin, your own face inside Think Tank.\n\n"
            "1. Upload your own decent photo, with your consent.\n"
            "2. Pick exact-professional or playful style, and your voice.\n"
            "3. Free plan: your twin is not moving yet, silent.\n"
            "4. Fun Zone: it moves, gestures and speaks -- greeting you, "
            "celebrating your streak, encouraging you.\n"
            "5. Parents oversee your progress with a code you share. "
            "Private by default, delete anytime.\n\n"
            "Others read alone. You learn with yourself cheering you on.\n\n"
            "{offers}"
        ),
        "cta_label": "Meet my My AI Twin", "cta_path": "/my-ai-twin.html",
        "offers": ["all_access", "fun_service"],
    },
    "offline_low_data": {
        "sequence": "feature_spotlight", "category": "weekly_value",
        "subject": "Low data? Keep learning anyway, {first_name}",
        "body": (
            "Data finished? That is not the end, friend. Here is "
            "how to "
            "keep going on very little data:\n\n"
            "1. Turn on data-light mode so pages load lean.\n"
            "2. Choose audio over video; it uses far less data.\n"
            "3. Read transcripts and study notes on site, and copy "
            "key points into your notebook for offline revision.\n"
            "4. Practise from your notebook when you are offline, "
            "then test yourself when you are back online.\n\n"
            "{offers}"
        ),
        "cta_label": "Open data-light tips", "cta_path": "/topics",
        "offers": ["podcast_audio"],
    },
    "streak_prizes": {
        "sequence": "feature_spotlight", "category": "weekly_value",
        "subject": "Your streak can earn free weeks, {first_name}",
        "body": (
            "Consistency pays here, friend - in learning first, "
            "and in rewards too.\n\n"
            "Streak and leaderboard prizes are non-cash, always:\n"
            "1. Streak badges at 7 and 14 days.\n"
            "2. A free-week credit at a 30-day streak.\n"
            "3. Free-week credits for top leaderboard places each "
            "week.\n\n"
            "{offers}\n\n"
            "No cash, no airtime, no gambling. Just learning, "
            "recognised."
        ),
        "cta_label": "See your streak", "cta_path": "/account.html",
        "offers": ["all_access", "fun_service"],
    },
    "subject_bundle": {
        "sequence": "feature_spotlight", "category": "weekly_value",
        "subject": "Study your subjects as a bundle, {first_name}",
        "body": (
            "Subjects make more sense together, friend.\n\n"
            "Subject bundles group related topics into one clear path "
            "- for example Biology, Chemistry and Physics for science "
            "students:\n"
            "1. Follow topics in a sensible order.\n"
            "2. See progress across the whole bundle at once.\n"
            "3. Pay per topic as usual; no surprise bundle fee.\n\n"
            "{offers}"
        ),
        "cta_label": "Browse subject bundles", "cta_path": "/topics",
        "offers": ["normal_audio", "podcast_audio"],
    },
})

FEATURE_SEQUENCE = ["alive_me", "parent_report_invite", "ambassador_invite",
                    "parent_report_invite", "offline_low_data",
                    "parent_report_invite", "streak_prizes",
                    "parent_report_invite", "subject_bundle"]


def feature_template_for(on_date):
    """Rotate feature spotlights fortnightly (Thursday emails)."""
    week = on_date.isocalendar()[1]
    return FEATURE_SEQUENCE[(week // 2) % len(FEATURE_SEQUENCE)]


# --- Ambassadors -----------------------------------------------------------
AMBASSADOR_TIERS = [
    {"tier": "starter", "label": "Starter Ambassador",
     "referrals_required": 1,
     "perks": ["Ambassador badge", "Free-week credit per referral"]},
    {"tier": "rising", "label": "Rising Ambassador",
     "referrals_required": 5,
     "perks": ["Rising badge", "One extra free-week credit",
               "Optional shoutout with your permission"]},
    {"tier": "star", "label": "Star Ambassador",
     "referrals_required": 15,
     "perks": ["Star badge", "Two extra free-week credits",
               "Early look at new features"]},
    {"tier": "champion", "label": "Champion Ambassador",
     "referrals_required": 30,
     "perks": ["Champion badge", "Four extra free-week credits",
               "Optional shoutout with your permission"]},
]


def ambassador_status(referrals_joined, opted_in=False):
    count = max(0, int(referrals_joined or 0))
    current = None
    for tier in AMBASSADOR_TIERS:
        if count >= tier["referrals_required"]:
            current = tier
    next_tier = next((tier for tier in AMBASSADOR_TIERS
                      if count < tier["referrals_required"]), None)
    return {
        "opted_in": opted_in is True,
        "referrals_joined": count,
        "current_tier": dict(current) if current else None,
        "next_tier": dict(next_tier) if next_tier else None,
        "referrals_to_next_tier": (
            next_tier["referrals_required"] - count if next_tier else 0),
        "rewards_are_non_cash": True,
        "enabled": FEATURE_FLAGS["ambassadors_enabled"],
        "preview_only": True,
        "sending_enabled": SENDING_ENABLED,
        "approved_defaults": dict(APPROVED_DEFAULTS),
    }


def generate_ambassador_copy(first_name, referral_code,
                             referrals_joined=0, base_url=None,
                             owned=None, unsubscribe_url=None):
    referral = generate_referral_copy(first_name, referral_code,
                                      base_url, owned, unsubscribe_url)
    status = ambassador_status(referrals_joined, opted_in=True)
    name = _clean(first_name, "friend", limit=40)
    tier_label = (status["current_tier"] or {}).get(
        "label", "future Ambassador")
    email_body = (
        "You are already the friend people ask for help, friend. "
        "Ambassador status simply recognises it.\n\n"
        "Your current standing: {} ({} friends joined so far).\n\n"
        "1. Share your code {} or your link: {}\n"
        "2. Earn badges and free-week credits as friends join.\n"
        "3. Shoutouts only ever happen with your permission.\n\n"
        "Rewards are non-cash: badges and free-week credits on "
        "weekly services. No selling pressure, ever."
    ).format(tier_label, status["referrals_joined"],
             referral["referral_code"], referral["share_url"])
    return {
        "status": status,
        "share_url": referral["share_url"],
        "push": {"title": "Ambassador rewards await",
                 "body": "{}, share your code {} and earn badges "
                         "plus free-week credits.".format(
                             name, referral["referral_code"])[:180],
                 "link_path": "/account.html"},
        "email": {"subject": "{}, your ambassador journey".format(name),
                  "body": email_body + _footer(unsubscribe_url),
                  "cta_label": "Share your code",
                  "cta_path": "/account.html"},
        "whatsapp_text": referral["whatsapp_text"],
        "telegram_text": referral["telegram_text"],
        "preview_only": True,
        "sending_enabled": SENDING_ENABLED,
        "approved_defaults": dict(APPROVED_DEFAULTS),
    }


# --- Parent progress reports (student-invited, consent-gated) --------------
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _valid_email(email):
    text = _clean(email, limit=254).lower()
    if not _EMAIL_RE.match(text):
        raise GrowthError("invalid_email")
    return text


def new_parent_consent(student_id, parent_email, student_invited):
    """Consent record. Nothing may be sent from this alone: the parent
    must also accept, and the student may revoke at any time."""
    if student_invited is not True:
        raise GrowthError("student_invitation_required", 403)
    return {
        "student_id": _clean(student_id, limit=64),
        "parent_email": _valid_email(parent_email),
        "student_invited": True,
        "parent_consented": False,
        "unsubscribed": False,
        "revoked_by_student": False,
    }


def parent_accept_invite(consent):
    updated = dict(consent or {})
    if not updated.get("student_invited"):
        raise GrowthError("student_invitation_required", 403)
    updated["parent_consented"] = True
    updated["unsubscribed"] = False
    return updated


def parent_unsubscribe(consent):
    updated = dict(consent or {})
    updated["unsubscribed"] = True
    return updated


def student_revoke_parent(consent):
    updated = dict(consent or {})
    updated["revoked_by_student"] = True
    updated["parent_consented"] = False
    return updated


def parent_report_allowed(consent):
    consent = consent or {}
    return (consent.get("student_invited") is True
            and consent.get("parent_consented") is True
            and not consent.get("unsubscribed")
            and not consent.get("revoked_by_student"))


def parent_invite_copy(student_name, invite_url):
    url = _clean(invite_url, limit=300)
    if not url.startswith("https://"):
        raise GrowthError("invalid_invite_url")
    name = _clean(student_name, "your child", limit=40)
    body = (
        "Good day. {} has invited you to receive simple progress "
        "reports from Think Tank, the learning platform they use for "
        "school revision.\n\n"
        "1. Reports summarise topics completed, study streaks and "
        "practice scores.\n"
        "2. Nothing is sent unless you accept this invitation.\n"
        "3. You can unsubscribe in one click at any time, and {} "
        "can revoke access whenever they choose.\n\n"
        "Accept here: {}\n\n"
        "If you do not recognise this invitation, please ignore "
        "this email and nothing further will be sent."
    ).format(name, name, url)
    return {"subject": "{} invited you to see their Think Tank "
                       "progress".format(name),
            "body": body + "\n\n" + _SIGNOFF,
            "preview_only": True,
            "sending_enabled": SENDING_ENABLED}


def _clamp_number(value, low, high):
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        return low


def build_parent_report(student_name, progress, consent, owned=None,
                        unsubscribe_url=None):
    """Progress report email. Refuses without full consent."""
    if not parent_report_allowed(consent):
        raise GrowthError("parent_consent_required", 403)
    progress = progress or {}
    name = _clean(student_name, "your child", limit=40)
    topics = _clamp_number(progress.get("topics_completed"), 0, 100000)
    streak = _clamp_number(progress.get("streak_days"), 0, 10000)
    average = progress.get("practice_average_percent")
    subjects = [_clean(item, limit=40)
                for item in (progress.get("subjects") or [])[:8]
                if _clean(item, limit=40)]
    lines = [
        "Good day. Here is a short progress update for {}, who "
        "invited you to receive these reports.".format(name),
        "",
        "1. Topics completed: {}".format(topics),
        "2. Current study streak: {} day(s)".format(streak),
    ]
    if average is not None:
        lines.append("3. Recent practice average: {}%".format(
            _clamp_number(average, 0, 100)))
    if subjects:
        lines.append("Subjects in focus: {}.".format(
            ", ".join(subjects)))
    lines += [
        "",
        "Small, steady effort like this is what builds exam "
        "confidence. A word of encouragement from you goes a long "
        "way.",
    ]
    offers = offer_lines(owned, ["normal_audio", "podcast_audio",
                                 "all_access"])
    if offers:
        lines += ["", "If you would like to support further "
                  "learning, these are available on Think Tank:"]
        lines += offers
    footer = _footer(unsubscribe_url).replace(
        "because you have a Think Tank account",
        "because {} invited you and you accepted".format(name))
    return {
        "to": consent.get("parent_email"),
        "subject": "{}'s Think Tank progress update".format(name),
        "body": "\n".join(lines) + footer,
        "consent_checked": True,
        "preview_only": True,
        "sending_enabled": SENDING_ENABLED,
        "approved_defaults": dict(APPROVED_DEFAULTS),
    }


# --- Offline / low-data mode -----------------------------------------------
LOW_DATA_PLANS = {
    "very_low": {
        "label": "Very low data",
        "settings": ["data_light_on", "audio_only", "notes_first",
                     "defer_video"],
        "guidance": "Read notes and transcripts on site, listen to "
                    "audio instead of video, and copy key points "
                    "into your notebook for offline revision.",
    },
    "low": {
        "label": "Low data",
        "settings": ["data_light_on", "audio_preferred",
                     "short_video_only"],
        "guidance": "Audio first, Short videos when needed, and "
                    "save Medium and Long videos for when data is "
                    "plenty.",
    },
    "normal": {
        "label": "Normal data",
        "settings": ["data_light_optional", "all_video_bands"],
        "guidance": "Use the full experience, including Medium and "
                    "Long videos with Podcast audio.",
    },
}


def low_data_plan(level="low", owned=None):
    if level not in LOW_DATA_PLANS:
        raise GrowthError("unknown_data_level")
    plan = LOW_DATA_PLANS[level]
    return {
        "level": level,
        "label": plan["label"],
        "settings": list(plan["settings"]),
        "guidance": plan["guidance"],
        "offline_revision": [
            "Copy key points and worked examples into your notebook "
            "while online.",
            "Revise from the notebook offline: teach each topic back "
            "in your own words.",
            "Write down questions as they come, then test yourself "
            "on Think Tank when you are back online.",
        ],
        "note": "Lessons stream on Think Tank; offline study uses "
                "your notebook notes, not downloads.",
        "offers_shown": offer_lines(owned, ["podcast_audio"]),
        "preview_only": True,
        "sending_enabled": SENDING_ENABLED,
        "approved_defaults": dict(APPROVED_DEFAULTS),
    }


def low_data_copy(first_name=None, level="low", owned=None,
                  unsubscribe_url=None):
    plan = low_data_plan(level, owned)
    name = _clean(first_name, "friend", limit=40)
    body = (
        "Data wahala should not stop your learning, friend.\n\n"
        "Your {} plan:\n{}\n\n"
        "Offline, your notebook becomes the classroom:\n"
        "1. {}\n2. {}\n3. {}"
    ).format(plan["label"].lower(), plan["guidance"],
             *plan["offline_revision"])
    if plan["offers_shown"]:
        body += ("\n\nIf it helps, here is what is available:\n"
                 + "\n".join(plan["offers_shown"]))
    return {
        "plan": plan,
        "push": {"title": "Low-data mode is ready",
                 "body": "{}, keep learning on little data: audio "
                         "first, notes on site, notebook offline."
                         .format(name)[:180],
                 "link_path": "/topics"},
        "email": {"subject": "Keep learning on low data, {}"
                             .format(name),
                  "body": body + _footer(unsubscribe_url),
        "html": ('<p><img src="/assets/think-tank-logo.png" alt="Think Tank" '
                 'width="240" height="48"></p>' + "".join(
                     "<p>{}</p>".format(__import__("html").escape(p))
                     for p in (body + _footer(unsubscribe_url)).split("\n\n"))),
        "logo_path": "/assets/think-tank-logo.png",
                  "cta_label": "Open low-data tips",
                  "cta_path": "/topics"},
        "preview_only": True,
        "sending_enabled": SENDING_ENABLED,
        "approved_defaults": dict(APPROVED_DEFAULTS),
    }


# --- Streak / leaderboard prizes (non-cash only) ---------------------------
PRIZE_RULES = {
    "streak": [
        {"streak_days": 7, "prize": "streak_badge_7",
         "label": "7-day streak badge", "free_week_credits": 0},
        {"streak_days": 14, "prize": "streak_badge_14",
         "label": "14-day streak badge", "free_week_credits": 0},
        {"streak_days": 30, "prize": "streak_free_week_30",
         "label": "30-day streak free-week credit",
         "free_week_credits": 1},
        {"streak_days": 60, "prize": "streak_free_week_60",
         "label": "60-day streak free-week credit",
         "free_week_credits": 1},
        {"streak_days": 100, "prize": "streak_free_weeks_100",
         "label": "100-day streak two free-week credits",
         "free_week_credits": 2},
    ],
    "leaderboard_weekly": [
        {"max_rank": 1, "prize": "leaderboard_first",
         "label": "Weekly leaderboard first place free-week credit",
         "free_week_credits": 1},
        {"max_rank": 3, "prize": "leaderboard_top_3",
         "label": "Weekly leaderboard top-3 free-week credit",
         "free_week_credits": 1},
        {"max_rank": 10, "prize": "leaderboard_top_10",
         "label": "Weekly leaderboard top-10 badge",
         "free_week_credits": 0},
    ],
    "cash_prizes": False,
    "note": "Prizes are badges and free-week credits only. No cash, "
            "no airtime, no gambling.",
}


def prize_eligibility(streak_days=0, leaderboard_rank=None,
                      already_awarded=None):
    awarded = set(already_awarded or [])
    streak = _clamp_number(streak_days, 0, 10000)
    earned = []
    for rule in PRIZE_RULES["streak"]:
        if streak >= rule["streak_days"] \
                and rule["prize"] not in awarded:
            earned.append(dict(rule, source="streak"))
    if leaderboard_rank is not None:
        rank = _clamp_number(leaderboard_rank, 1, 1000000)
        for rule in PRIZE_RULES["leaderboard_weekly"]:
            if rank <= rule["max_rank"]:
                if rule["prize"] not in awarded:
                    earned.append(dict(rule, source="leaderboard"))
                break
    return {
        "earned": earned,
        "total_free_week_credits": sum(
            item["free_week_credits"] for item in earned),
        "cash_prizes": False,
        "enabled": FEATURE_FLAGS["prizes_enabled"],
        "status": "preview_not_awarded",
        "preview_only": True,
        "sending_enabled": SENDING_ENABLED,
        "approved_defaults": dict(APPROVED_DEFAULTS),
    }


def prize_copy(first_name, streak_days=0, leaderboard_rank=None,
               already_awarded=None, owned=None,
               unsubscribe_url=None):
    eligibility = prize_eligibility(streak_days, leaderboard_rank,
                                    already_awarded)
    name = _clean(first_name, "friend", limit=40)
    if eligibility["earned"]:
        prize_lines = "\n".join(
            "{}. {}".format(index + 1, item["label"])
            for index, item in enumerate(eligibility["earned"]))
        intro = ("Your consistency is showing, friend. Here is "
                 "what you have earned:\n" + prize_lines)
    else:
        intro = ("Keep going, friend. Badges start at a 7-day "
                 "streak, and a free-week credit waits at 30 days.")
    body = intro + ("\n\nPrizes here are badges and free-week "
                    "credits only - no cash, no airtime.")
    offers = offer_lines(owned, ["all_access", "fun_service"])
    if offers:
        body += ("\n\nIf it helps, here is what is available:\n"
                 + "\n".join(offers))
    return {
        "eligibility": eligibility,
        "push": {"title": "Streak rewards update",
                 "body": "{}, {} prize(s) earned so far. Keep the "
                         "streak alive.".format(
                             name, len(eligibility["earned"]))[:180],
                 "link_path": "/account.html"},
        "email": {"subject": "Your streak rewards, {}".format(name),
                  "body": body + _footer(unsubscribe_url),
        "html": ('<p><img src="/assets/think-tank-logo.png" alt="Think Tank" '
                 'width="240" height="48"></p>' + "".join(
                     "<p>{}</p>".format(__import__("html").escape(p))
                     for p in (body + _footer(unsubscribe_url)).split("\n\n"))),
        "logo_path": "/assets/think-tank-logo.png",
                  "cta_label": "See your streak",
                  "cta_path": "/account.html"},
        "preview_only": True,
        "sending_enabled": SENDING_ENABLED,
        "approved_defaults": dict(APPROVED_DEFAULTS),
    }


# --- Subject bundles ---------------------------------------------------------
SUBJECT_BUNDLES = {
    "science": {"label": "Science bundle",
                "subjects": ["Biology", "Chemistry", "Physics"],
                "audience": "SS science students"},
    "core": {"label": "Core bundle",
             "subjects": ["English Language", "Mathematics"],
             "audience": "Every JSS and SS student"},
    "commercial": {"label": "Commercial bundle",
                   "subjects": ["Economics", "Commerce",
                                "Financial Accounting"],
                   "audience": "SS commercial students"},
    "arts": {"label": "Arts bundle",
             "subjects": ["Literature in English", "Government",
                          "History"],
             "audience": "SS arts students"},
    "jss_core": {"label": "JSS core bundle",
                 "subjects": ["English Language", "Mathematics",
                              "Basic Science", "Social Studies"],
                 "audience": "JSS1-JSS3 students"},
}

_BUNDLE_UNIT_KOBO = {"normal_audio": 99900, "podcast_audio": 199900}


def _naira(kobo):
    return "\u20a6{:,}".format(kobo // 100)


def subject_bundle_quote(bundle_id, topic_count, owned=None,
                         style="normal_audio"):
    """Bundle quote at normal per-topic prices; no invented discount."""
    bundle = SUBJECT_BUNDLES.get(str(bundle_id or "").strip().lower())
    if bundle is None:
        raise GrowthError("unknown_subject_bundle", 404)
    if style not in _BUNDLE_UNIT_KOBO:
        raise GrowthError("unknown_audio_style")
    topics = _clamp_number(topic_count, 0, 10000)
    owned_set = normalize_owned(owned)
    already_owned = style in owned_set
    total_kobo = 0 if already_owned else \
        _BUNDLE_UNIT_KOBO[style] * topics
    return {
        "bundle_id": str(bundle_id).strip().lower(),
        "label": bundle["label"],
        "subjects": list(bundle["subjects"]),
        "audience": bundle["audience"],
        "style": style,
        "topic_count": topics,
        "unit_price": PRICES[style],
        "total": _naira(total_kobo),
        "already_owned": already_owned,
        "discount_applied": False,
        "note": "Priced per topic at the normal rate; no bundle "
                "discount is promised.",
        "enabled": FEATURE_FLAGS["subject_bundles_enabled"],
        "preview_only": True,
        "sending_enabled": SENDING_ENABLED,
        "approved_defaults": dict(APPROVED_DEFAULTS),
    }


def subject_bundle_copy(first_name, bundle_id, topic_count,
                        owned=None, style="normal_audio",
                        unsubscribe_url=None):
    quote = subject_bundle_quote(bundle_id, topic_count, owned, style)
    name = _clean(first_name, "friend", limit=40)
    subjects = ", ".join(quote["subjects"])
    if quote["already_owned"]:
        price_line = ("You already have {} access for these topics, "
                      "so there is nothing to buy here. Just follow "
                      "the bundle path.".format(
                          PRODUCTS[style]["label"]))
    else:
        price_line = ("{} topics at {} each comes to {} in total, "
                      "paid per topic as you go.".format(
                          quote["topic_count"], quote["unit_price"],
                          quote["total"]))
    body = (
        "Subjects make more sense together, friend.\n\n"
        "The {} covers {} in one clear path:\n"
        "1. Follow topics in a sensible order.\n"
        "2. See progress across the bundle at once.\n"
        "3. {}\n\n"
        "No surprise bundle fee and no pressure to buy everything "
        "at once."
    ).format(quote["label"], subjects, price_line)
    return {
        "quote": quote,
        "push": {"title": quote["label"],
                 "body": "{}, study {} as one path, small small."
                         .format(name, subjects)[:180],
                 "link_path": "/topics"},
        "email": {"subject": "The {}: one clear path, {}".format(
                      quote["label"], name),
                  "body": body + _footer(unsubscribe_url),
        "html": ('<p><img src="/assets/think-tank-logo.png" alt="Think Tank" '
                 'width="240" height="48"></p>' + "".join(
                     "<p>{}</p>".format(__import__("html").escape(p))
                     for p in (body + _footer(unsubscribe_url)).split("\n\n"))),
        "logo_path": "/assets/think-tank-logo.png",
                  "cta_label": "Browse the bundle",
                  "cta_path": "/topics"},
        "preview_only": True,
        "sending_enabled": SENDING_ENABLED,
        "approved_defaults": dict(APPROVED_DEFAULTS),
    }


# Parent-section reminders: frequent, never a nuisance.
# Email: parent spotlight every other week inside the existing
# max-3/week, 48h-gap, quiet-hours scheduler (no extra emails).
# Notifications: rotate below, at most twice a week, stop once a
# parent is invited/consented or the student dismisses twice.
PARENT_REMINDER_NOTIFICATIONS = [
    {"title": "Let your people see your progress",
     "body": "You are trying, friend. Invite a parent to receive "
             "your progress report - you choose, you control it, "
             "and their encouragement can carry you further."},
    {"title": "Your effort deserves a witness",
     "body": "Small small, you are improving. Share that win: "
             "invite a parent for simple progress reports. "
             "Optional, revocable any time."},
    {"title": "Support makes study lighter",
     "body": "When a parent sees your streak and scores, "
             "support comes easier. Invite them to your "
             "progress reports - only with your permission."},
    {"title": "Show them how far you have come",
     "body": "Do not hide your progress, friend. A parent "
             "report turns your hard work into encouragement "
             "at home. You invite; they must accept first."},
]
PARENT_REMINDER_POLICY = {
    "email": "every_other_week_within_weekly_cap",
    "notification_max_per_week": 2,
    "stop_when": ["parent_invited", "parent_consented",
                  "dismissed_twice"],
    "sending_enabled": True,
}
