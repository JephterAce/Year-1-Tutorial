"""My AI Twin: your own face, alive inside Think Tank.

Plain terms: a student uploads their own decent photo, with consent.
Free plan: a neat static avatar, silent, text only.
Fun Zone paid: the avatar comes alive -- it moves, gestures and speaks
(greet, celebrate, encourage, explain, react, quiz battle, waiting,
thinking, waking) with a voice the student
chooses. Parents can view their child's avatar and progress with a code
the student shares. Safety first, always (see RESTRICTIONS).

Free-plan friendly: no paid AI. Movement is an in-browser canvas mesh rig on the
student's own image: the photo itself blinks, breathes, bends its
head, opens its mouth while speaking and gestures with its arms; voice is the browser's built-in speech synthesis.
"""
import base64
import binascii
import hashlib
import secrets
import struct

from database import connection
from profile_photo import validate_photo, detect_image_type, ProfilePhotoError

# One config string: rename the whole section here.
SECTION_NAME = "My AI Twin"  # Emmanuel chose this name
FUN_ZONE_PRICE_KOBO = 199900  # Fun Zone from NGN 1,999/week

STYLES = [
    {"id": "exact_professional", "label": "Exact and professional",
     "note": "Neat, sharp, like a school portrait. Your face, respected.",
     "frame": "navy", "css": "alive-exact"},
    {"id": "exact_professional_green", "label": "Exact, Think Tank green",
     "note": "Exact and professional, in Think Tank green.",
     "frame": "green", "css": "alive-exact-green"},
    {"id": "playful_student", "label": "Playful student",
     "note": "Bright and friendly. Learning with a smile.",
     "frame": "gold", "css": "alive-playful"},
    {"id": "playful_champion", "label": "Playful champion",
     "note": "Bold champion energy for streaks and wins.",
     "frame": "purple", "css": "alive-champion"},
]
STYLE_IDS = tuple(s["id"] for s in STYLES)

VOICES = [
    {"id": "warm_teacher", "label": "Warm teacher",
     "note": "Calm and kind, like a teacher who believes in you.",
     "rate": 0.95, "pitch": 1.0, "prefer": ["en-NG", "en-GB", "en"]},
    {"id": "playful_friend", "label": "Playful friend",
     "note": "Light and fun, like your reading partner.",
     "rate": 1.05, "pitch": 1.2, "prefer": ["en-NG", "en", "en-GB"]},
    {"id": "calm_coach", "label": "Calm coach",
     "note": "Steady and clear. No panic, just the next step.",
     "rate": 0.9, "pitch": 0.9, "prefer": ["en-NG", "en-GB", "en"]},
    {"id": "energetic_champion", "label": "Energetic champion",
     "note": "Big energy for wins, streaks and battle days.",
     "rate": 1.12, "pitch": 1.1, "prefer": ["en-NG", "en", "en-US"]},
    {"id": "nigerian_friendly", "label": "Nigerian-friendly",
     "note": "Uses a Nigerian English voice when your phone has one.",
     "rate": 1.0, "pitch": 1.0, "prefer": ["en-NG", "en"]},
]
VOICE_IDS = tuple(v["id"] for v in VOICES)
VOICE_SAMPLE = ("Hello champion, I am your AI Twin. "
                "We learn small small, and we win big.")

ANIMATIONS = {
    "greet": {"label": "Greet", "css": "alive-greet",
              "speech": "Hello champion. Good to see you. Let us learn."},
    "celebrate": {"label": "Celebrate streak or win", "css": "alive-celebrate",
                  "speech": "Yes! You did it. Your streak is shining."},
    "encourage": {"label": "Encourage", "css": "alive-encourage",
                  "speech": "No wahala. One more try. I believe in you."},
    "explain": {"label": "Explain pointer", "css": "alive-explain",
                "speech": "Look here. This is the key point. Watch it well."},
    "react": {"label": "React", "css": "alive-react",
              "speech": "Sharp! See how far you have come."},
    "battle": {"label": "Quiz battle ready", "css": "alive-battle",
               "speech": "Battle time. Fast brain, sharp answers. Bring it on."},
    "waiting": {"label": "Waiting with you", "css": "alive-waiting",
                "speech": "I am here with you. Take your time, then we move."},
    "thinking": {"label": "Thinking it out", "css": "alive-thinking",
                 "speech": "Hmm, let us think it out together, step by step."},
    "waking": {"label": "Waking up", "css": "alive-waking",
               "speech": "Good morning champion. Stretch small, then we learn."},
}

RESTRICTIONS = [
    "Only your own photo. No impersonation of another person, "
    "a celebrity, a teacher or a classmate.",
    "Decent and befitting for students only. No sexualised photos, "
    "outfits, poses or gestures. Ever.",
    "No other child in the photo. Your face only, clearly yours.",
    "Your avatar is private by default. It is never shared publicly "
    "without your clear consent, and you can switch sharing off anytime.",
    "Parents see your avatar and progress only with the code you share. "
    "You can change or revoke that code anytime.",
    "If you are under 18, a parent or guardian must agree before upload.",
    "Delete your photo and avatar anytime, in one tap. Gone is gone.",
    "Flagged or indecent uploads are hidden at once, checked by admin, "
    "and removed if they break these rules. Every action is logged.",
]

# Plain terms, brief, master salesman. Show what they are missing.
PERK_SUMMARY = (
    f"{SECTION_NAME}: your own face, alive inside Think Tank. "
    "Free plan: a neat static avatar. Fun Zone: it moves, gestures "
    "and speaks to you -- greeting you, celebrating your streak, "
    "encouraging you, pointing at the key point, standing ready in "
    "quiz battle and waiting with you. Parents can watch "
    "your progress with it too. Others are reading alone. "
    "You will learn with yourself cheering you on."
)
UPSELL = (
    "Your twin is not moving yet. Make your twin alive. "
    "Switch on Fun Zone from NGN 1,999/week and watch yourself "
    "come alive: moving, gesturing, speaking in a voice you choose. "
    "Do not just read. Learn with your AI Twin beside you."
)
NOTIFICATION_TEXTS = [
    f"Your {SECTION_NAME} is waiting. Free: static and neat. "
    "Fun Zone: alive, moving and speaking. Come and see yourself.",
    "Your streak deserves a celebration from your own face. "
    "Fun Zone makes your avatar jump, gesture and cheer for you.",
    "Parents love seeing progress. Share your parent code and let "
    "them watch your avatar and your growth, with your permission. "
    "In Fun Zone it even moves and speaks for them.",
    "Still reading alone? Your AI Twin can greet you, encourage "
    "you and point at the key point. That is Fun Zone power.",
]
GROUP_TEXT = (
    f"New in Think Tank: {SECTION_NAME}. Upload your own decent photo, "
    "pick exact-professional or playful style, pick your voice. "
    "Free twin is not moving yet. Fun Zone twin moves, "
    "gestures and speaks. Parents can follow progress with your code. "
    "Private by default, delete anytime. Come alive inside your learning."
)
EMAIL_SNIPPET = (
    f"Meet {SECTION_NAME}: your own face inside Think Tank. "
    "Static and neat on free plan. Alive, moving and speaking "
    "in Fun Zone, in a voice you choose. Parents oversee your "
    "progress with the code you share. You stay in control."
)


class LiveAvatarError(ValueError):
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code, self.status = code, status


def image_dimensions(data, mime):
    """(width, height) from PNG/JPEG/WebP headers, stdlib only."""
    try:
        if mime == "image/png" and len(data) > 24:
            return struct.unpack(">II", data[16:24])
        if mime == "image/jpeg":
            i = 2
            while i + 9 < len(data):
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                if marker in (0xC0, 0xC1, 0xC2):
                    h, w = struct.unpack(">HH", data[i + 5:i + 9])
                    return w, h
                length = struct.unpack(">H", data[i + 2:i + 4])[0]
                i += 2 + length
        if mime == "image/webp" and len(data) > 30:
            kind = data[12:16]
            if kind == b"VP8X":
                w = int.from_bytes(data[24:27], "little") + 1
                h = int.from_bytes(data[27:30], "little") + 1
                return w, h
            if kind == b"VP8L":
                bits = int.from_bytes(data[21:25], "little")
                return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
            if kind == b"VP8 ":
                w = struct.unpack("<H", data[26:28])[0] & 0x3FFF
                h = struct.unpack("<H", data[28:30])[0] & 0x3FFF
                return w, h
    except Exception:
        return None
    return None


def moderate_upload(data, *, consent, own_photo, decent,
                    no_impersonation, parent_consent=False, is_minor=False):
    """Automated safety checks. Returns (raw, mime, flags).

    Honest limit: free-plan checks verify file truth, size, shape and
    the student's sworn attestations. Indecent content that is flagged
    (admin/student report) is hidden at once and removed on review;
    no paid AI moderation is claimed.
    """
    if not consent:
        raise LiveAvatarError(
            "consent_required",
            "Please agree first: this is your photo, for your avatar.")
    if not own_photo or not no_impersonation:
        raise LiveAvatarError(
            "own_photo_required",
            "Only your own photo. No other person, no celebrity, "
            "no classmate. That keeps everybody safe.", 403)
    if not decent:
        raise LiveAvatarError(
            "decent_required",
            "Decent and befitting for students only. "
            "No sexualised photo, outfit or pose.", 403)
    if is_minor and not parent_consent:
        raise LiveAvatarError(
            "parent_consent_required",
            "Under 18? A parent or guardian must agree first. "
            "Ask them, then tick the box together.", 403)
    try:
        raw, mime = validate_photo(data)
    except ProfilePhotoError as exc:
        raise LiveAvatarError(exc.code, str(exc), exc.status)
    dims = image_dimensions(raw, mime)
    flags = []
    if dims is None:
        raise LiveAvatarError(
            "unreadable_image",
            "We could not read that image clearly. "
            "Try a clear PNG, JPEG or WebP photo.", 415)
    w, h = dims
    if w < 200 or h < 200:
        raise LiveAvatarError(
            "image_too_small",
            "Photo is too small to look neat. "
            "Use a clear photo, at least 200 by 200.")
    if w > 6000 or h > 6000:
        flags.append("oversize_dimensions")
    if max(w, h) / max(1, min(w, h)) > 3:
        raise LiveAvatarError(
            "image_shape",
            "That shape will not sit neat as an avatar. "
            "Use a portrait or square photo of your face.")
    return raw, mime, flags


def _audit(conn, student_id, action, detail=None):
    try:
        conn.execute(
            "INSERT INTO live_avatar_audit(student_id,action,detail) "
            "VALUES(%s,%s,%s)", (student_id, action, detail))
    except Exception:
        pass


def _row(conn, student_id):
    return conn.execute(
        "SELECT * FROM student_live_avatars WHERE student_id=%s",
        (student_id,)).fetchone()


def _student(conn, student_id):
    row = conn.execute(
        "SELECT id, display_name, class_level, guardian_consent_status "
        "FROM students WHERE id=%s AND is_synthetic_qa=false",
        (student_id,)).fetchone()
    if not row:
        raise LiveAvatarError("not_found", "Student not found.", 404)
    return row


def is_fun_zone_paid(student_id):
    """Fun Zone paid = Study Partners, Exam Plan or All-Access active."""
    try:
        from advanced import has_service
        return any(has_service(student_id, code) for code in
                   ("study_partners", "exam_plan", "all_access"))
    except Exception:
        return False


def state(student_id, paid=None):
    if paid is None:
        paid = is_fun_zone_paid(student_id)
    with connection() as conn:
        _student(conn, student_id)
        row = _row(conn, student_id)
    has = bool(row) and row.get("moderation_status") == "approved"
    return {
        "section_name": SECTION_NAME,
        "has_avatar": has,
        "style": row.get("style") if row else "exact_professional",
        "voice": row.get("voice") if row else "warm_teacher",
        "styles": STYLES, "voices": VOICES,
        "voice_sample": VOICE_SAMPLE,
        "animations": [{"id": k, **v} for k, v in ANIMATIONS.items()],
        "live": bool(has and paid),
        "paid_fun_zone": bool(paid),
        "silent": not paid,
        "photo_url": "/api/v1/live-avatar/photo" if has else None,
        "share_public": bool(row.get("share_public")) if row else False,
        "parent_view_enabled": bool(row.get("parent_code_hash")) if row else False,
        "moderation_status": row.get("moderation_status") if row else None,
        "perk_summary": PERK_SUMMARY,
        "upsell": None if paid else UPSELL,
        "upsell_price_kobo": FUN_ZONE_PRICE_KOBO,
        "restrictions": RESTRICTIONS,
        "notifications": NOTIFICATION_TEXTS,
        "group_text": GROUP_TEXT, "email_snippet": EMAIL_SNIPPET,
    }


def save_photo(student_id, data, style="exact_professional",
               voice="warm_teacher", **attest):
    if style not in STYLE_IDS:
        raise LiveAvatarError("invalid_style", "Pick one of the styles shown.")
    if voice not in VOICE_IDS:
        raise LiveAvatarError("invalid_voice", "Pick one of the voices shown.")
    with connection() as conn:
        student = _student(conn, student_id)
        is_minor = student.get("guardian_consent_status") == "granted"
        raw, mime, flags = moderate_upload(data, is_minor=is_minor, **attest)
        status = "flagged_review" if flags else "approved"
        conn.execute(
            """INSERT INTO student_live_avatars
               (student_id,photo_data,photo_mime,style,voice,consent_at,
                parent_consent_confirmed,moderation_status,flag_reason)
               VALUES(%s,%s,%s,%s,%s,now(),%s,%s,%s)
               ON CONFLICT(student_id) DO UPDATE SET
                photo_data=EXCLUDED.photo_data, photo_mime=EXCLUDED.photo_mime,
                style=EXCLUDED.style, voice=EXCLUDED.voice,
                consent_at=now(),
                parent_consent_confirmed=EXCLUDED.parent_consent_confirmed,
                moderation_status=EXCLUDED.moderation_status,
                flag_reason=EXCLUDED.flag_reason, updated_at=now()""",
            (student_id, base64.b64encode(raw).decode("ascii"), mime,
             style, voice, bool(attest.get("parent_consent")), status,
             ",".join(flags) or None))
        _audit(conn, student_id, "upload",
               f"style={style} voice={voice} status={status}")
    out = state(student_id)
    out["message"] = (
        "Your AI Twin is ready, not moving yet. Switch on Fun Zone "
        "and it comes alive: moving, gesturing and speaking."
        if status == "approved" else
        "Photo received and held for a quick safety check. "
        "It stays hidden until admin clears it.")
    return out


def choose(student_id, style=None, voice=None):
    if style is not None and style not in STYLE_IDS:
        raise LiveAvatarError("invalid_style", "Pick one of the styles shown.")
    if voice is not None and voice not in VOICE_IDS:
        raise LiveAvatarError("invalid_voice", "Pick one of the voices shown.")
    with connection() as conn:
        _student(conn, student_id)
        row = conn.execute(
            """UPDATE student_live_avatars SET
               style=COALESCE(%s,style), voice=COALESCE(%s,voice),
               updated_at=now() WHERE student_id=%s RETURNING student_id""",
            (style, voice, student_id)).fetchone()
        if not row:
            raise LiveAvatarError(
                "no_avatar", "Upload your photo first, then choose.", 404)
        _audit(conn, student_id, "choose", f"style={style} voice={voice}")
    return state(student_id)


def set_sharing(student_id, share_public, consent=False):
    if share_public and not consent:
        raise LiveAvatarError(
            "share_consent_required",
            "Sharing is your choice. Tick consent to share publicly; "
            "private is the safe default.", 403)
    with connection() as conn:
        row = conn.execute(
            """UPDATE student_live_avatars SET share_public=%s,
               updated_at=now() WHERE student_id=%s RETURNING student_id""",
            (bool(share_public), student_id)).fetchone()
        if not row:
            raise LiveAvatarError("no_avatar", "No avatar yet.", 404)
        _audit(conn, student_id,
               "share_on" if share_public else "share_off")
    return state(student_id)


def delete_avatar(student_id):
    with connection() as conn:
        _student(conn, student_id)
        conn.execute("DELETE FROM student_live_avatars WHERE student_id=%s",
                     (student_id,))
        _audit(conn, student_id, "delete", "photo and avatar deleted")
    out = state(student_id)
    out["message"] = "Deleted. Your photo and avatar are gone."
    return out


def get_photo(student_id):
    with connection() as conn:
        row = _row(conn, student_id)
    if not row or row.get("moderation_status") != "approved":
        raise LiveAvatarError("photo_not_found", "No avatar photo saved.", 404)
    try:
        raw = base64.b64decode(row["photo_data"], validate=True)
    except (binascii.Error, ValueError):
        raise LiveAvatarError("photo_not_found", "No avatar photo saved.", 404)
    if detect_image_type(raw) != row.get("photo_mime"):
        raise LiveAvatarError("photo_not_found", "No avatar photo saved.", 404)
    return raw, row["photo_mime"]


def animation(student_id, name, paid=None):
    """Live movement + speech. Fun Zone paid only, enforced server-side."""
    if name not in ANIMATIONS:
        raise LiveAvatarError("invalid_animation", "Pick a movement shown.")
    if paid is None:
        paid = is_fun_zone_paid(student_id)
    if not paid:
        raise LiveAvatarError("fun_zone_required", UPSELL, 402)
    with connection() as conn:
        row = _row(conn, student_id)
    if not row or row.get("moderation_status") != "approved":
        raise LiveAvatarError(
            "no_avatar", "Upload your photo first, then come alive.", 404)
    voice = next(v for v in VOICES if v["id"] == row.get("voice"))
    return {"section_name": SECTION_NAME, "animation": name,
            **ANIMATIONS[name], "voice": voice, "live": True,
            "photo_url": "/api/v1/live-avatar/photo",
            "style": row.get("style")}


def new_parent_code(student_id):
    code = secrets.token_urlsafe(9)
    digest = hashlib.sha256(code.encode()).hexdigest()
    with connection() as conn:
        row = conn.execute(
            """UPDATE student_live_avatars SET parent_code_hash=%s,
               updated_at=now() WHERE student_id=%s RETURNING student_id""",
            (digest, student_id)).fetchone()
        if not row:
            raise LiveAvatarError(
                "no_avatar", "Create your avatar first, then share "
                "a parent code.", 404)
        _audit(conn, student_id, "parent_code_created")
    return {"parent_code": code,
            "message": "Give this code to your parent only. "
                       "They can view your avatar and progress. "
                       "Create a new code anytime to revoke the old one."}


def revoke_parent_code(student_id):
    with connection() as conn:
        conn.execute(
            """UPDATE student_live_avatars SET parent_code_hash=NULL,
               updated_at=now() WHERE student_id=%s""", (student_id,))
        _audit(conn, student_id, "parent_code_revoked")
    return {"message": "Parent code revoked. Nobody can use it again."}


def parent_view(code):
    """Parent sees avatar + progress only with the student's code."""
    if not code or len(str(code)) < 8:
        raise LiveAvatarError("invalid_code", "Enter the code your "
                              "child shared with you.", 403)
    digest = hashlib.sha256(str(code).encode()).hexdigest()
    with connection() as conn:
        row = conn.execute(
            """SELECT a.*, s.display_name, s.class_level
               FROM student_live_avatars a JOIN students s
                 ON s.id=a.student_id
               WHERE a.parent_code_hash=%s
                 AND a.moderation_status='approved'
                 AND s.is_synthetic_qa=false""", (digest,)).fetchone()
        if not row:
            raise LiveAvatarError(
                "invalid_code", "That code did not match. "
                "Ask your child for a fresh code.", 403)
        _audit(conn, row["student_id"], "parent_view")
    progress = {}
    try:
        from gamification import ensure_profile, streak
        profile = ensure_profile(row["student_id"])
        progress = {"xp": profile.get("xp"), "level": profile.get("level"),
                    "streak_days": streak(row["student_id"])}
    except Exception:
        progress = {"note": "Progress summary will appear here."}
    paid = is_fun_zone_paid(row["student_id"])
    return {"section_name": SECTION_NAME,
            "student_name": row.get("display_name"),
            "class_level": row.get("class_level"),
            "style": row.get("style"), "voice": row.get("voice"),
            "live": paid, "progress": progress,
            "message": "You are overseeing your child's progress. "
                       "Encourage them; your support builds champions."}


def admin_flag(student_id, action, reason=None):
    """Admin: flag (hide), clear, or remove. Always logged."""
    if action not in ("flag", "clear", "remove"):
        raise LiveAvatarError("invalid_action", "Flag, clear or remove.")
    with connection() as conn:
        if action == "remove":
            conn.execute(
                "DELETE FROM student_live_avatars WHERE student_id=%s",
                (student_id,))
        else:
            status = "flagged_review" if action == "flag" else "approved"
            row = conn.execute(
                """UPDATE student_live_avatars SET moderation_status=%s,
                   flag_reason=%s, share_public=false, updated_at=now()
                   WHERE student_id=%s RETURNING student_id""",
                (status, reason, student_id)).fetchone()
            if not row:
                raise LiveAvatarError("no_avatar", "No avatar found.", 404)
        _audit(conn, student_id, f"admin_{action}", reason)
    return {"ok": True, "action": action}


def my_space(student_id):
    """My Space: the student's own him/her corner, homepage first screen.

    Avatar/twin, name, class, streak, progress, settings, voice and
    style choice, parent view. Guided tap, plain English.
    """
    twin = state(student_id)
    with connection() as conn:
        student = _student(conn, student_id)
    progress = {}
    try:
        from gamification import ensure_profile, streak
        profile = ensure_profile(student_id)
        progress = {"xp": profile.get("xp"), "level": profile.get("level"),
                    "streak_days": streak(student_id)}
    except Exception:
        progress = {"xp": None, "level": None, "streak_days": None}
    name = student.get("display_name") or "Champion"
    tech = "beginner"
    try:
        with connection() as conn:
            r = conn.execute("SELECT tech_level FROM students WHERE id=%s",
                             (student_id,)).fetchone()
            tech = (r or {}).get("tech_level") or tech
    except Exception:
        pass
    from tech_level import guidance as _tg, question_payload as _tq
    return {
        "tech_level": tech, "tech_guidance": _tg(tech),
        "tech_question": _tq(tech),
        "section_name": "My Space",
        "twin_name": SECTION_NAME,
        "name": name, "class_level": student.get("class_level"),
        "greeting": f"Welcome back, {name}. This is your space.",
        "progress": progress,
        "twin": {k: twin[k] for k in
                 ("has_avatar", "style", "voice", "live", "paid_fun_zone",
                  "silent", "photo_url", "share_public",
                  "parent_view_enabled")},
        "upsell": twin["upsell"],
        "actions": [
            {"label": "Open My AI Twin", "href": "/my-ai-twin.html",
             "note": "Your face, your style, your voice."},
            {"label": "Make my twin come alive", "href": "fun.html",
             "note": "Fun Zone from NGN 1,999/week: it moves, "
                     "gestures and speaks."},
            {"label": "Choose style and voice", "href": "/my-ai-twin.html",
             "note": "Exact-professional or playful. Your prerogative."},
            {"label": "Invite my parent", "href": "/my-ai-twin.html",
             "note": "Step by step. Then tell your parent to check "
                     "their email. Free deeper weekly report for them."},
            {"label": "My settings and profile", "href": "#profile",
             "note": "Name, class and account settings."},
            {"label": "Side Hustle wallet", "href": "side-hustle.html",
             "note": "Earn 10% even if not currently subscribed."},
        ],
    }
