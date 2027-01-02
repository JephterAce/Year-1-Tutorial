"""Refinery Moderator: the bot that acts in Emmanuel's stead.

Like the PSB Telegram bot, and more: it watches the Refinery
community (Advanced and Pro students only) around the clock,
auto-moderates abuse, spam, phone numbers, passwords, payment
details, DM-moving and external links (warn -> mute -> report to
Emmanuel), auto-answers common questions, escalates what it cannot
answer to the Ask Emmanuel queue, and prepares Emmanuel's weekly
digest. Emmanuel stays admin: REFINERY admin shows flagged posts,
muted/banned students and unanswered questions with one-tap
hide/restore/pin/ban. No private DM between students, by design.

Weekly Ask Emmanuel session: Wednesdays 7:00-8:00pm WAT.
Emmanuel is busy Mon/Thu/Fri/Sat 6-8/9pm, so Wednesday evening is
his community hour; the moderator carries every other hour.
"""
import re
from datetime import datetime, timedelta, timezone

WAT = timezone(timedelta(hours=1), "WAT")
SESSION_WEEKDAY = 2  # Wednesday (Mon=0)
SESSION_START_HOUR = 19  # 7:00pm WAT
SESSION_END_HOUR = 20  # 8:00pm WAT

MODERATOR_NAME = "Refinery Moderator"

# warn -> mute -> report ladder (offence count -> consequence)
LADDER = {
    1: {"action": "warn", "mute_hours": 0,
        "message": "Warning from the Refinery Moderator. That message "
                   "broke a community rule, so it was not posted. "
                   "Please keep the room safe and kind."},
    2: {"action": "mute", "mute_hours": 24,
        "message": "You are muted for 24 hours by the Refinery "
                   "Moderator for breaking a community rule again. "
                   "You can still read and learn."},
    3: {"action": "report", "mute_hours": 24 * 7,
        "message": "This has been reported to Emmanuel. You are "
                   "muted for 7 days while he reviews it."},
}


def ladder_step(offence_count):
    """Consequence for the student's Nth offence (1-based)."""
    return dict(LADDER[min(max(int(offence_count or 1), 1), 3)])


_PATTERNS = [
    ("phone_number", re.compile(
        r"(\+?234[\s\-]?[789]\d{9}\b|\b0[789]\d{9}\b|"
        r"\b(?:\d[\s\-]){9,}\d\b)")),
    ("password_sharing", re.compile(
        r"\b(password|passcode|otp|pin code|login details)\b", re.I)),
    ("payment_details", re.compile(
        r"(\b\d{10}\b.*\b(bank|account|transfer)\b|"
        r"\b(bank|account number|transfer to|send me money|"
        r"pay me|payment details)\b)", re.I)),
    ("dm_moving", re.compile(
        r"\b(whatsapp|telegram|dm me|inbox me|private message|"
        r"chat me privately|message me privately|move to dm|"
        r"my number is|call me on)\b", re.I)),
    ("external_link", re.compile(
        r"(https?://|www\.|\b[a-z0-9\-]+\.(com|ng|net|org|io|me|"
        r"link|xyz|top)\b)", re.I)),
    ("spam", re.compile(
        r"\b(free money|crypto|bitcoin|forex|betting|bet9ja|"
        r"make money fast|work from home earn|airtime giveaway|"
        r"click here to win|investment doubling)\b", re.I)),
    ("abuse", re.compile(
        r"\b(idiot|stupid fool|useless person|shut up|hate you|"
        r"kill yourself|bastard|nonsense person)\b", re.I)),
]

_REASON_COPY = {
    "phone_number": "phone numbers are not shared here",
    "password_sharing": "passwords and codes are never shared here",
    "payment_details": "payment and bank details are not shared here",
    "dm_moving": "chats stay in the open room, no private messages "
                 "between students",
    "external_link": "external links are not posted here; use the "
                     "course links Emmanuel curated in your lessons",
    "spam": "adverts and money schemes are not allowed here",
    "abuse": "insults are not allowed here; be kind",
}


def moderate_text(body):
    """Pure auto-moderation. Returns allow/block + reasons.

    Blocked posts never reach the room; the caller applies the
    warn -> mute -> report ladder and records the event.
    """
    text = re.sub(r"\s+", " ", str(body or "")).strip()
    reasons = [name for name, pattern in _PATTERNS
               if pattern.search(text)]
    # Shouting/repeat spam: same word hammered or long caps run.
    words = text.lower().split()
    if len(words) >= 8 and len(set(words)) <= max(2, len(words) // 4):
        reasons.append("spam")
    reasons = sorted(set(reasons))
    if not reasons:
        return {"action": "allow", "reasons": [], "message": ""}
    detail = "; ".join(_REASON_COPY[r] for r in reasons)
    return {"action": "block", "reasons": reasons,
            "message": "The Refinery Moderator stopped that message: "
                       + detail + ". Please rewrite it safely and "
                       "post again."}


_AUTO_ANSWERS = [
    (re.compile(r"\b(price|cost|how much|pay|payment|fee)\b", re.I),
     "Refinery prices, one-time per skill: Basic NGN 9,999 "
     "(foundation, no community), Advanced "
     "NGN 24,999 (external certificates/badges where marked, community, a few of Emmanuel's "
     "curated links), Pro NGN 49,999 best value (everything, all "
     "curated links in the bonus section, external certificates/badges where marked, portfolio proof, "
     "community). Pay with the Start button on your plan; payment is "
     "confirmed automatically."),
    (re.compile(r"\b(how (do i|to) start|begin|join|register|"
                r"get started)\b", re.I),
     "Start like this: taste the free Basic lessons first, pick "
     "your skill and plan, pay, then learn level by level: Basic, "
     "Advanced, Pro. Your lessons open immediately after payment is "
     "confirmed."),
    (re.compile(r"\b(lesson|audio|video|notes|course content|"
                r"what will i learn)\b", re.I),
     "Every lesson has deep notes with practice and a self-check. "
     "Audio and video recordings stream in the lesson as each one is "
     "ready; a lesson never pretends a recording exists before it "
     "does. You also get a multi-app bundle of external course "
     "links for your level, each labelled Certificate, Badge or "
     "Learning only."),
    (re.compile(r"\b(certificate|certified|diploma)\b", re.I),
     "Advanced and Pro include external certificates/badges where "
     "marked in your bundle, plus portfolio proof, a completion "
     "record and CV help. Basic bundle links are labelled "
     "Certificate, Badge or Learning only, so you can see what "
     "each provider gives."),
    (re.compile(r"\b(when|schedule|emmanuel|live|session|wednesday|"
                r"ask)\b", re.I),
     "Emmanuel meets Refinery students live here every Wednesday, "
     "7:00 to 8:00pm. Ask your question in Ask Emmanuel any time; "
     "the Refinery Moderator answers common questions at once, and "
     "the rest wait for Emmanuel in his Wednesday hour."),
    (re.compile(r"\b(community|rules|dm|private message|group)\b",
                re.I),
     "The community is for Advanced and Pro students. Talk in the "
     "open skill rooms or Ask Emmanuel. No private messages between "
     "students, no phone numbers, passwords, payment details or "
     "external links. The Refinery Moderator watches the room and "
     "Emmanuel reviews anything flagged."),
    (re.compile(r"\b(which skill|choose|graphic|data analysis|"
                r"video editing|virtual assistant|ai automation)\b",
                re.I),
     "Pick by the work you want: Graphic Design for visuals, Data "
     "Analysis for numbers and decisions, Video Editing for content, "
     "Virtual Assistance for remote support work, AI Automation for "
     "building systems like Emmanuel. Taste the free Basic lessons "
     "of each before you pay."),
]


def auto_answer(body):
    """Answer a common question, or None to escalate to Emmanuel."""
    text = str(body or "")
    for pattern, answer in _AUTO_ANSWERS:
        if pattern.search(text):
            return {"answered_by": MODERATOR_NAME, "answer": answer}
    return None


def next_ask_session(now=None):
    """Next/current Wednesday 7:00-8:00pm WAT Ask Emmanuel session."""
    now = now or datetime.now(WAT)
    if now.tzinfo is None:
        now = now.replace(tzinfo=WAT)
    now_wat = now.astimezone(WAT)
    days_ahead = (SESSION_WEEKDAY - now_wat.weekday()) % 7
    start = (now_wat + timedelta(days=days_ahead)).replace(
        hour=SESSION_START_HOUR, minute=0, second=0, microsecond=0)
    end = start.replace(hour=SESSION_END_HOUR)
    if now_wat >= end:
        start += timedelta(days=7)
        end += timedelta(days=7)
    live = start <= now_wat < end
    return {
        "title": "Ask Emmanuel live",
        "day": "Wednesday",
        "time_label": "Wednesdays, 7:00 to 8:00pm (WAT)",
        "starts_at": start.isoformat(),
        "ends_at": end.isoformat(),
        "is_live": live,
        "countdown_seconds": max(
            0, int((start - now_wat).total_seconds())) if not live else 0,
        "note": ("Emmanuel is live now. Ask your question."
                 if live else
                 "Ask any time. The Refinery Moderator answers common "
                 "questions at once; Emmanuel answers the rest live "
                 "on Wednesday, 7:00 to 8:00pm."),
    }


def weekly_digest(posts=None, events=None, unanswered=None,
                  muted=None):
    """Emmanuel's weekly digest data, from rows the caller fetched.

    Pure aggregation so it is testable without a database.
    """
    posts = list(posts or [])
    events = list(events or [])
    unanswered = list(unanswered or [])
    muted = list(muted or [])
    by_kind = {}
    for post in posts:
        kind = post.get("kind") or "community"
        by_kind[kind] = by_kind.get(kind, 0) + 1
    by_reason = {}
    for event in events:
        for reason in event.get("reasons") or []:
            by_reason[reason] = by_reason.get(reason, 0) + 1
    pinned = [p for p in posts if p.get("is_pinned")]
    return {
        "posts_total": len(posts),
        "posts_by_kind": by_kind,
        "moderator_blocks": len(events),
        "blocks_by_reason": by_reason,
        "unanswered_count": len(unanswered),
        "unanswered": unanswered[:20],
        "muted_or_banned_count": len(muted),
        "pinned_count": len(pinned),
        "summary": (
            "This week in Refinery: %d posts, %d blocked by the "
            "moderator, %d questions waiting for Emmanuel, %d "
            "students muted or banned."
            % (len(posts), len(events), len(unanswered), len(muted))),
    }


# --- Maximum upscale: triage, duplicates, drafts, care, growth ---

URGENT = re.compile(
    r"\b(hurt myself|suicide|abuse|beaten|unsafe|threat|bully|"
    r"scam|stole|fraud|emergency|help me please urgent)\b", re.I)
HEATED = re.compile(
    r"\b(angry|frustrated|annoyed|rubbish|useless|waste of|"
    r"disappointed|never works|always failing|fed up)\b", re.I)
POSITIVE = re.compile(
    r"\b(thank|great|helpful|well done|congratulations|proud|"
    r"finished|completed|achieved)\b", re.I)


def sentiment(body):
    text = str(body or "")
    if URGENT.search(text):
        return {"tone": "urgent", "escalate_alert": True,
                "deescalation": ("We hear you, and your safety matters "
                                 "most. Emmanuel has been alerted. "
                                 "Please also tell a trusted adult "
                                 "near you right now.")}
    if HEATED.search(text):
        return {"tone": "heated", "escalate_alert": False,
                "deescalation": ("We hear you, and we are sorry it "
                                 "feels frustrating. Let us solve it "
                                 "step by step here. Tell us exactly "
                                 "where it stopped working.")}
    if POSITIVE.search(text):
        return {"tone": "positive", "escalate_alert": False,
                "deescalation": ""}
    return {"tone": "neutral", "escalate_alert": False,
            "deescalation": ""}


def triage_priority(body, kind="ask_emmanuel", waiting_hours=0):
    """Smart triage: safeguarding first, then payment/access blocks,
    then learning questions, then general. Older waits rise."""
    text = str(body or "")
    score, reasons = 10, []
    if URGENT.search(text):
        score += 100; reasons.append("safeguarding")
    if re.search(r"\b(paid|payment|charged|access|locked out|"
                 r"cannot open|not opening)\b", text, re.I):
        score += 50; reasons.append("payment_or_access")
    if re.search(r"\b(exam|deadline|tomorrow|urgent|stuck)\b",
                 text, re.I):
        score += 25; reasons.append("time_sensitive")
    if kind == "ask_emmanuel":
        score += 10; reasons.append("ask_emmanuel")
    score += min(30, int(waiting_hours or 0))
    label = ("urgent" if score >= 100 else
             "high" if score >= 60 else
             "normal" if score >= 25 else "low")
    return {"score": score, "label": label, "reasons": reasons,
            "alert_emmanuel": label == "urgent"}


def _tokens(text):
    stop = {"the", "a", "an", "is", "are", "how", "do", "i", "to",
            "my", "me", "please", "what", "when", "can", "you"}
    return {w for w in re.findall(r"[a-z0-9]+", str(text or "").lower())
            if w not in stop and len(w) > 2}


def duplicate_of(body, existing, threshold=0.6):
    """Return the existing question this duplicates, or None."""
    mine = _tokens(body)
    if not mine:
        return None
    best, best_score = None, 0.0
    for item in existing or []:
        theirs = _tokens(item.get("body"))
        if not theirs:
            continue
        score = len(mine & theirs) / max(1, len(mine | theirs))
        if score > best_score:
            best, best_score = item, score
    if best is not None and best_score >= threshold:
        return {"id": best.get("id"), "similarity": round(best_score, 2),
                "message": ("Good question. Another student asked "
                            "almost the same thing, so Emmanuel will "
                            "answer both together in Ask Emmanuel.")}
    return None


def draft_answer(body):
    """Suggested draft for Emmanuel's one-tap approve/edit."""
    auto = auto_answer(body)
    if auto:
        return {"draft": auto["answer"], "source": "moderator",
                "needs_emmanuel_voice": False}
    text = str(body or "").strip()
    return {"draft": ("Thank you for asking. On \"%s\": start from "
                      "the lesson for that topic, do the practice, "
                      "then post what you tried here and I will "
                      "correct it step by step on Wednesday."
                      % text[:120]),
            "source": "template", "needs_emmanuel_voice": True}


RATE_LIMITS = {"posts_per_hour": 10, "ask_per_day": 5,
               "duplicate_posts": 3}


def rate_limit_check(recent_posts_last_hour=0, asks_today=0,
                     identical_recent=0):
    if identical_recent >= RATE_LIMITS["duplicate_posts"]:
        return {"allowed": False, "reason": "repeated_post",
                "message": "You have posted that same message "
                           "several times. Please wait for an answer "
                           "instead of repeating it."}
    if recent_posts_last_hour >= RATE_LIMITS["posts_per_hour"]:
        return {"allowed": False, "reason": "too_fast",
                "message": "Slow down small small. You have posted "
                           "many messages this hour; read replies "
                           "and continue in a little while."}
    if asks_today >= RATE_LIMITS["ask_per_day"]:
        return {"allowed": False, "reason": "ask_limit",
                "message": "You have asked Emmanuel many questions "
                           "today. He answers live Wednesdays 7:00 "
                           "to 8:00pm; add detail to your earlier "
                           "question instead."}
    return {"allowed": True, "reason": "", "message": ""}


def fraud_patterns(body, recent_bodies=None):
    """Spam/fraud pattern detection beyond single-message rules."""
    text = str(body or "")
    flags = []
    if re.search(r"\b(double your|guaranteed profit|send .* get .*"
                 r"back|investment platform|trading signal)\b",
                 text, re.I):
        flags.append("money_scheme")
    if re.search(r"\b(answers for sale|exam answers|expo|leak)\b",
                 text, re.I):
        flags.append("exam_fraud")
    if re.search(r"\b(sell my account|buy account|login for sale)\b",
                 text, re.I):
        flags.append("account_trading")
    identical = sum(1 for b in (recent_bodies or [])
                    if _tokens(b) == _tokens(text) and _tokens(text))
    if identical >= 2:
        flags.append("repeated_spam")
    return {"flags": flags, "block": bool(flags)}


def onboarding_nudge(plan, lessons_done=0, posted=False):
    if plan not in ("advanced", "pro"):
        return ""
    if not posted:
        return ("Welcome to the Refinery community. Introduce "
                "yourself in your skill room: your name, your skill, "
                "and one goal. No private messages; we learn in the "
                "open and stay safe.")
    if lessons_done == 0:
        return ("You are in. Now open your first Advanced lesson and "
                "post one thing you learnt. Small steps daily.")
    return ""


def reengagement_nudge(days_inactive, skill_title="your skill"):
    if days_inactive is None or days_inactive < 3:
        return ""
    if days_inactive < 7:
        return ("We missed you in Refinery. One lesson in %s today "
                "keeps your streak and your portfolio close."
                % skill_title)
    return ("Welcome back whenever you are ready. Your Refinery "
            "lessons are waiting, and Emmanuel is live Wednesdays "
            "7:00 to 8:00pm if you are stuck.")


def streak_prompt(streak_days, lessons_this_week=0):
    if streak_days and streak_days % 7 == 0:
        return ("Seven-day streak. Well done. Post your best work "
                "in Showcase so others can learn from you.")
    if lessons_this_week == 0:
        return ("New week, fresh start: finish one lesson and post "
                "your practice in your skill room.")
    return ("Keep going: one more lesson today protects your "
            "streak.")


SHOWCASE_STATES = ("submitted", "featured", "needs_work", "hidden")


def showcase_transition(current, action):
    allowed = {"submitted": {"feature": "featured",
                             "needs_work": "needs_work",
                             "hide": "hidden"},
               "featured": {"hide": "hidden"},
               "needs_work": {"feature": "featured",
                              "hide": "hidden"},
               "hidden": {"restore": "submitted"}}
    nxt = allowed.get(current, {}).get(action)
    if not nxt:
        raise ValueError("Cannot %s a showcase that is %s."
                         % (action, current))
    return nxt


BADGES = [(50, "Refinery Legend"), (25, "Top Helper"),
          (10, "Community Helper"), (3, "Rising Helper")]


def helper_leaderboard(helpers):
    """helpers: [{student_id, author, helpful_answers, featured}]"""
    rows = []
    for h in helpers or []:
        points = (int(h.get("helpful_answers") or 0) * 2
                  + int(h.get("featured") or 0) * 5)
        badge = next((name for need, name in BADGES
                      if points >= need), "")
        rows.append(dict(h, points=points, badge=badge))
    return sorted(rows, key=lambda r: -r["points"])[:20]
