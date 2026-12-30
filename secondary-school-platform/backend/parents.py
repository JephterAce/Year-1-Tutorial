"""Parent section: invite, home screen, Parent Pay, free deeper weekly
report, encouragement, gift month, Refinery for parents, Write Admin.

Plain terms for both parties. Assume nobody is tech savvy: every step
says what to do next, including "tell your parent to check their email".

Parent Pay rule (Emmanuel): no errors, no stories. The parent pays,
the money goes directly on the child's behalf, access lands on the
child's account by deterministic fulfilment, receipt goes to parent
and child. Amounts are server-priced only; fulfilment is idempotent
(webhook replay grants nothing twice).
"""
import hashlib
import json
import re
import secrets

from database import connection

FUN_ZONE_KOBO = 199900        # NGN 1,999/week
ALL_ACCESS_KOBO = 399900      # NGN 3,999/week, recommended
GIFT_WEEKS = 4
TWIN_NOT_MOVING = "Your twin is not moving yet. Make your twin alive."

# Three clear options, middle recommended. Deeper weekly report is FREE.
PARENT_OPTIONS = [
    {"id": "fun_zone", "label": "Fun Zone for your child",
     "amount_kobo": FUN_ZONE_KOBO, "service_code": "study_partners",
     "note": "NGN 1,999 for 7 days. Your child's twin comes alive: "
             "moving, gesturing, speaking. Battles, streaks, joy."},
    {"id": "all_access", "label": "All-Access for your child",
     "amount_kobo": ALL_ACCESS_KOBO, "service_code": "all_access",
     "recommended": True,
     "note": "NGN 3,999 for 7 days. Recommended. Fun Zone plus a "
             "daily study plan, so your child always knows what next."},
    {"id": "gift_month", "label": "Gift one month of All-Access",
     "amount_kobo": ALL_ACCESS_KOBO * GIFT_WEEKS,
     "service_code": "all_access", "weeks": GIFT_WEEKS,
     "note": "NGN 15,996 for 4 weeks. A birthday or exam-season gift "
             "that keeps working after the cake is finished."},
]
OPTION_IDS = tuple(o["id"] for o in PARENT_OPTIONS)

CHILD_INVITE_STEPS = [
    "Step 1: Type your parent's name and email below. Tap Invite.",
    "Step 2: Tell your parent, with your mouth or by WhatsApp: "
    "\"Please check your email. Think Tank sent you my invite.\" "
    "Many parents do not check email every day, so tell them yourself.",
    "Step 3: Your parent opens the email, taps the link, and types "
    "the code. No password. That is all.",
    "Step 4: Your parent can now see your progress, encourage you, "
    "get your free weekly report, and pay for you if they wish.",
    "You stay in control. You can remove your parent anytime.",
]
PARENT_HOME_STEPS = [
    "Welcome. This is your child's progress, plain and clear.",
    "Tap Encourage to send your child a kind message today.",
    "Your deeper weekly report is free. It comes to your email "
    "every week. Please check your email.",
    "To pay for your child, pick one option below and tap Pay. "
    "Access goes straight to your child. Receipt comes to you "
    "and to your child. No stories.",
    "Questions? Tap Write Admin. Your message reaches Emmanuel. "
    "His email stays private; your reply comes back here and "
    "to your email.",
]
WRITE_ADMIN_NOTE = ("Write to Emmanuel here. You do not need his email "
                    "address; this form delivers your message safely "
                    "and his reply comes back to you.")
REFINERY_FOR_PARENTS = (
    "Parents, you can learn tech skills too: Graphic Design, Data "
    "Analysis, Video Editing, Virtual Assistance, AI Automation. "
    "Basic NGN 9,999, Advanced NGN 24,999, Pro NGN 49,999, one-time "
    "per skill. Advanced and Pro earn double certificate. "
    "Your child is rising; rise with them.")
# Emmanuel asked to be reminded from time to time about parents paying
# for tech skills; control room carries this reminder every load.
EMMANUEL_REMINDER = ("Reminder for Emmanuel: parents can pay for "
                     "Refinery tech skills for themselves. Mention it "
                     "in posts, videos and parent emails from time "
                     "to time; do not let parents forget.")
SIBLING_NOTE = ("More than one child on Think Tank? Invite each child "
                "separately so every report is correct. Ask Admin "
                "about sibling support before paying twice.")


class ParentError(ValueError):
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code, self.status = code, status


def _hash(code):
    return hashlib.sha256(str(code).encode()).hexdigest()


def _email(value):
    value = str(value or "").strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
        raise ParentError("invalid_email",
                          "Type a correct email address, like "
                          "mama@example.com. Check it well; the "
                          "invite and reports go there.")
    return value


def _audit(conn, student_id, action, detail=None):
    try:
        with conn.transaction():
            conn.execute(
                "INSERT INTO parent_audit(student_id,action,detail) "
                "VALUES(%s,%s,%s)", (student_id, action, detail))
    except Exception:
        pass


def _student(conn, student_id):
    row = conn.execute(
        "SELECT id, display_name, class_level, email FROM students "
        "WHERE id=%s AND is_synthetic_qa=false", (student_id,)).fetchone()
    if not row:
        raise ParentError("not_found", "Student not found.", 404)
    return row


def invite_parent(student_id, parent_name, parent_email):
    """Child invites parent. Code + ready message + email queue row."""
    email = _email(parent_email)
    name = str(parent_name or "").strip()[:80] or "Parent"
    code = secrets.token_urlsafe(9)
    with connection() as conn:
        student = _student(conn, student_id)
        row = conn.execute(
            """INSERT INTO parent_links(student_id,parent_name,
                 parent_email,code_hash,status)
               VALUES(%s,%s,%s,%s,'invited')
               ON CONFLICT(student_id,parent_email) DO UPDATE SET
                 parent_name=EXCLUDED.parent_name,
                 code_hash=EXCLUDED.code_hash, status='invited',
                 updated_at=now()
               RETURNING id""",
            (student_id, name, email, _hash(code))).fetchone()
        link_id = row["id"]
        message = (
            f"Hello {name}, {student.get('display_name') or 'your child'} "
            f"invited you to Think Tank. Please check your email, tap "
            f"the Think Tank link, and type this code: {code}. "
            "No password needed. You will see progress, get a free "
            "deeper weekly report, encourage your child, and you can "
            "pay for Fun Zone or All-Access for them if you wish.")
        # Email is queued, never faked as sent; sender worker delivers.
        conn.execute(
            """INSERT INTO parent_email_queue(link_id,to_email,subject,
                 body,kind) VALUES(%s,%s,%s,%s,'invite')""",
            (link_id, email,
             "Your child invited you to Think Tank - please open this",
             message))
        _audit(conn, student_id, "parent_invited", email)
    return {"parent_code": code, "parent_email": email,
            "steps": CHILD_INVITE_STEPS,
            "tell_your_parent": "Tell your parent now: \"Please check "
                                "your email. Think Tank sent you my "
                                "invite.\" Do not assume they saw it.",
            "ready_message": message,
            "message": "Invite sent to the email queue. Now tell your "
                       "parent to check their email."}


def _link_by_code(conn, code):
    if not code or len(str(code)) < 8:
        raise ParentError("invalid_code",
                          "Type the code from your email exactly. "
                          "If you lost it, ask your child to invite "
                          "you again.", 403)
    row = conn.execute(
        """SELECT l.*, s.display_name, s.class_level
           FROM parent_links l JOIN students s ON s.id=l.student_id
           WHERE l.code_hash=%s AND l.status IN('invited','active')
             AND s.is_synthetic_qa=false""", (_hash(code),)).fetchone()
    if not row:
        raise ParentError("invalid_code",
                          "That code did not match. Check your email "
                          "for the newest code, or ask your child to "
                          "invite you again.", 403)
    return row


def _progress(student_id):
    out = {"xp": None, "level": None, "streak_days": None,
           "weak_areas": [], "subjects_done": [],
           "fun_zone_active": False, "access_expires_at": None}
    try:
        from gamification import ensure_profile, streak
        p = ensure_profile(student_id)
        out.update(xp=p.get("xp"), level=p.get("level"),
                   streak_days=streak(student_id))
    except Exception:
        pass
    try:
        from live_avatar import is_fun_zone_paid
        out["fun_zone_active"] = bool(is_fun_zone_paid(student_id))
    except Exception:
        pass
    with connection() as conn:
        for key, sql in (
            ("access_expires_at",
             "SELECT max(expires_at) v FROM bundle_entitlements "
             "WHERE student_id=%s AND expires_at>now()"),
        ):
            try:
                with conn.transaction():
                    r = conn.execute(sql, (student_id,)).fetchone()
                    out[key] = str(r["v"]) if r and r.get("v") else None
            except Exception:
                pass
        # Weak areas: lowest recent assessment scores, best-effort.
        try:
            with conn.transaction():
                rows = conn.execute(
                    """SELECT subject, round(avg(score_percent)) avg_score
                       FROM assessment_attempts
                       WHERE student_id=%s AND score_percent IS NOT NULL
                         AND created_at>now()-interval '30 days'
                       GROUP BY subject ORDER BY avg_score ASC LIMIT 3""",
                    (student_id,)).fetchall()
                out["weak_areas"] = [dict(r) for r in rows]
        except Exception:
            pass
    return out


def parent_home(code):
    """Parent home screen: crucial things first, plain steps."""
    with connection() as conn:
        link = _link_by_code(conn, code)
        conn.execute(
            """UPDATE parent_links SET status='active', linked_at=
               COALESCE(linked_at,now()), last_view_at=now(),
               updated_at=now() WHERE id=%s""", (link["id"],))
        _audit(conn, link["student_id"], "parent_home_view")
        twin = conn.execute(
            "SELECT style,voice FROM student_live_avatars "
            "WHERE student_id=%s AND moderation_status='approved'",
            (link["student_id"],)).fetchone() \
            if _table(conn, "student_live_avatars") else None
    progress = _progress(link["student_id"])
    return {
        "parent_name": link.get("parent_name"),
        "student_name": link.get("display_name"),
        "class_level": link.get("class_level"),
        "steps": __import__("tech_level").adapt_steps(
            PARENT_HOME_STEPS, link.get("tech_level")),
        "tech_level": __import__("tech_level").clean_tech_level(
            link.get("tech_level")),
        "tech_question": __import__("tech_level").question_payload(
            link.get("tech_level")),
        "tech_guidance": __import__("tech_level").guidance(
            link.get("tech_level")),
        "twin": {"style": twin.get("style") if twin else None,
                 "voice": twin.get("voice") if twin else None,
                 "live": progress["fun_zone_active"],
                 "note": None if progress["fun_zone_active"]
                         else TWIN_NOT_MOVING},
        "progress": progress,
        "weekly_report": {"free": True, "deeper": True,
                          "note": "Your deeper weekly report is free. "
                                  "It comes to your email every week. "
                                  "Please check your email."},
        "pay_options": PARENT_OPTIONS,
        "refinery_for_parents": REFINERY_FOR_PARENTS,
        "write_admin": {"label": "Write Admin", "note": WRITE_ADMIN_NOTE},
        "parent_twin": {"free": True, "live": True,
                        "guide": PARENT_TWIN_GUIDE},
        "notifications_button": NOTIFICATION_BUTTON,
        "chat": {"label": "Chat my child",
                 "note": "Only you and your child. Nobody else."},
        "sibling_note": SIBLING_NOTE,
        "cannot": ["You cannot change your child's work.",
                   "You cannot read private community chats.",
                   "You cannot spend your child's Side Hustle money."],
        "cancel": "You or your child can cancel this access anytime.",
    }


def _table(conn, name):
    try:
        r = conn.execute("SELECT to_regclass(%s) AS t",
                         ("public." + name,)).fetchone()
        return bool(r and r.get("t"))
    except Exception:
        return False


def revoke_parent(student_id=None, code=None):
    with connection() as conn:
        if code:
            link = _link_by_code(conn, code)
            conn.execute("UPDATE parent_links SET status='revoked',"
                         "updated_at=now() WHERE id=%s", (link["id"],))
            _audit(conn, link["student_id"], "parent_revoked_by_parent")
        else:
            _student(conn, student_id)
            conn.execute("UPDATE parent_links SET status='revoked',"
                         "updated_at=now() WHERE student_id=%s",
                         (student_id,))
            _audit(conn, student_id, "parent_revoked_by_child")
    return {"message": "Parent access cancelled. The code will not "
                       "work again. Invite again anytime."}


def encourage(code, message=None):
    text = str(message or "").strip()[:300] or \
        "I am proud of you. Keep going, champion. I believe in you."
    with connection() as conn:
        link = _link_by_code(conn, code)
        conn.execute(
            "INSERT INTO parent_encouragements(link_id,student_id,message) "
            "VALUES(%s,%s,%s)", (link["id"], link["student_id"], text))
        conn.execute(
            "INSERT INTO parent_child_messages(link_id,student_id,"
            "sender,body) VALUES(%s,%s,'parent',%s)",
            (link["id"], link["student_id"], text))
        _notify(conn, "child", link, "encouragement",
                "Encouragement from your parent", text[:160])
        _audit(conn, link["student_id"], "encouragement_sent")
    return {"message": "Sent. Your child will see it in My Space, "
                       "with a notification badge and email nudge. "
                       "Your twin can speak it. Kind words build "
                       "champions.", "speak": text}


def child_encouragements(student_id):
    with connection() as conn:
        _student(conn, student_id)
        rows = conn.execute(
            """SELECT message, created_at FROM parent_encouragements
               WHERE student_id=%s ORDER BY created_at DESC LIMIT 10""",
            (student_id,)).fetchall()
        conn.execute(
            "UPDATE parent_encouragements SET seen_at=now() "
            "WHERE student_id=%s AND seen_at IS NULL", (student_id,))
    return {"encouragements": [
        {"message": r["message"],
         "created_at": str(r["created_at"])} for r in rows]}


def weekly_report(code=None, link_id=None):
    """Deeper weekly report. FREE for every linked parent."""
    with connection() as conn:
        if code:
            link = _link_by_code(conn, code)
        else:
            link = conn.execute(
                "SELECT l.*, s.display_name, s.class_level FROM "
                "parent_links l JOIN students s ON s.id=l.student_id "
                "WHERE l.id=%s", (link_id,)).fetchone()
            if not link:
                raise ParentError("not_found", "Parent link not found.", 404)
    progress = _progress(link["student_id"])
    weak = progress.get("weak_areas") or []
    report = {
        "free": True, "deeper": True,
        "student_name": link.get("display_name"),
        "class_level": link.get("class_level"),
        "progress": progress,
        "what_to_do_at_home": [
            "Ask your child to teach you one thing they learned. "
            "Teaching makes it stick.",
            ("Give extra love to these weak areas: " +
             ", ".join(str(w.get("subject")) for w in weak) + "."
             if weak else
             "No weak area is shouting this week. Keep the rhythm."),
            "Protect 30 quiet minutes daily for Think Tank. "
            "Small daily beats big cramming.",
            "Encourage first, correct after. Your voice is fuel.",
        ],
        "note": "This deeper weekly report is free, always. "
                "It is also sent to your email; please check your email.",
    }
    return report


def queue_weekly_reports():
    """Queue this week's free deeper report email per active parent.
    Idempotent per link per week; honest queued, never faked sent."""
    queued = 0
    with connection() as conn:
        links = conn.execute(
            "SELECT id, student_id, parent_email FROM parent_links "
            "WHERE status='active' AND weekly_report_enabled=true"
        ).fetchall()
        for link in links:
            report = weekly_report(link_id=link["id"])
            row = conn.execute(
                """INSERT INTO parent_weekly_reports(link_id,student_id,
                     week_start,report,email_status)
                   VALUES(%s,%s,date_trunc('week',now())::date,%s,'queued')
                   ON CONFLICT(link_id,week_start) DO NOTHING
                   RETURNING id""",
                (link["id"], link["student_id"],
                 json.dumps(report))).fetchone()
            if row:
                conn.execute(
                    """INSERT INTO parent_email_queue(link_id,to_email,
                         subject,body,kind) VALUES(%s,%s,%s,%s,
                         'weekly_report')""",
                    (link["id"], link["parent_email"],
                     "Your child's free weekly Think Tank report",
                     _report_text(report)))
                queued += 1
    return {"queued": queued}


def _report_text(report):
    p = report["progress"]
    lines = [f"Hello, here is {report['student_name']}'s free deeper "
             "weekly Think Tank report.",
             f"Class: {report['class_level']}. Streak: "
             f"{p.get('streak_days')} day(s). XP: {p.get('xp')}. "
             f"Level: {p.get('level')}.",
             "What to do at home:"]
    lines += ["- " + x for x in report["what_to_do_at_home"]]
    lines.append("Parents oversee progress; your support builds "
                 "champions. " + REFINERY_FOR_PARENTS)
    return "\n".join(lines)


def write_admin(code, subject, body):
    """Parent writes Emmanuel. His email is never shown to parents."""
    subject = str(subject or "").strip()[:160]
    body = str(body or "").strip()[:4000]
    if len(body) < 5:
        raise ParentError("message_too_short",
                          "Write your message well, then tap Send. "
                          "Tell us what you need, plain and clear.")
    with connection() as conn:
        link = _link_by_code(conn, code)
        row = conn.execute(
            """INSERT INTO parent_admin_messages(link_id,student_id,
                 parent_email,subject,body,status,email_relay_status)
               VALUES(%s,%s,%s,%s,%s,'new','queued') RETURNING id""",
            (link["id"], link["student_id"], link["parent_email"],
             subject or "Message from a Think Tank parent", body)
        ).fetchone()
        # Relay queue: worker emails Emmanuel; address never exposed here.
        conn.execute(
            """INSERT INTO parent_email_queue(link_id,to_email,subject,
                 body,kind) VALUES(%s,'admin-relay',%s,%s,'write_admin')""",
            (link["id"], subject or "Message from a Think Tank parent",
             body))
        _audit(conn, link["student_id"], "write_admin_sent")
    return {"message_id": str(row["id"]),
            "message": "Sent to Emmanuel. His reply will come back "
                       "here and to your email. Please check your "
                       "email from time to time."}


def admin_inbox():
    with connection() as conn:
        rows = conn.execute(
            """SELECT m.id,m.subject,m.body,m.status,m.parent_email,
                      m.reply_body,m.created_at,s.display_name
               FROM parent_admin_messages m
               JOIN students s ON s.id=m.student_id
               ORDER BY (m.status='new') DESC, m.created_at DESC
               LIMIT 100""").fetchall()
    return {"messages": [{**dict(r), "id": str(r["id"]),
                          "created_at": str(r["created_at"])}
                         for r in rows],
            "reminder": EMMANUEL_REMINDER}


def admin_reply(message_id, reply):
    reply = str(reply or "").strip()[:4000]
    if len(reply) < 2:
        raise ParentError("reply_too_short", "Write the reply first.")
    with connection() as conn:
        row = conn.execute(
            """UPDATE parent_admin_messages SET reply_body=%s,
                 status='replied', replied_at=now()
               WHERE id=%s RETURNING link_id,parent_email,subject,
                 student_id""",
            (reply, message_id)).fetchone()
        if not row:
            raise ParentError("not_found", "Message not found.", 404)
        conn.execute(
            """INSERT INTO parent_email_queue(link_id,to_email,subject,
                 body,kind) VALUES(%s,%s,%s,%s,'admin_reply')""",
            (row["link_id"], row["parent_email"],
             "Reply from Think Tank Admin", reply))
        _notify(conn, "parent",
                {"id": row["link_id"], "student_id": row["student_id"],
                 "parent_email": row["parent_email"]},
                "admin_reply", "Reply from Think Tank Admin",
                reply[:160])
    return {"message": "Reply sent to the parent email queue. "
                       "Tell them to check their email."}


def refinery_interest(code, skill, plan, note=None):
    from refinery_skills import plan_terms, RefineryError
    try:
        terms = plan_terms(plan, skill)
    except RefineryError as exc:
        raise ParentError(exc.code, str(exc), exc.status)
    with connection() as conn:
        link = _link_by_code(conn, code)
        conn.execute(
            """INSERT INTO parent_refinery_interest(link_id,parent_email,
                 skill,plan,note,status) VALUES(%s,%s,%s,%s,%s,'interested')
               ON CONFLICT(link_id,skill,plan) DO UPDATE SET
                 note=EXCLUDED.note, updated_at=now()""",
            (link["id"], link["parent_email"], terms["skill"],
             terms["plan"], str(note or "")[:500] or None))
        _audit(conn, link["student_id"], "parent_refinery_interest",
               f"{terms['skill']}/{terms['plan']}")
    return {"message": "Saved. You can pay for your own Refinery "
                       "skill now from your parent home screen, or "
                       "Admin will guide you. " + REFINERY_FOR_PARENTS,
            "amount_kobo": terms["amount_kobo"]}


def option_terms(option_id):
    for o in PARENT_OPTIONS:
        if o["id"] == option_id:
            return dict(o)
    raise ParentError("invalid_option",
                      "Pick one option shown: Fun Zone, All-Access "
                      "(recommended), or Gift one month.")


def record_parent_fulfilment(conn, payment, product_label):
    """Inside fulfil_verified_payment's transaction. Idempotent.

    Returns receipt dict or None for non-parent payments. Gift month:
    normal bundle fulfilment grants week 1; here weeks 2-4 stack with
    unique source_refs, so replay inserts nothing. Receipts queue to
    parent and child exactly once (status guard).
    """
    if not _table(conn, "parent_payments"):
        return None
    row = conn.execute(
        "SELECT * FROM parent_payments WHERE provider_reference=%s "
        "FOR UPDATE", (payment["provider_reference"],)).fetchone()
    if not row:
        return None
    if row["amount_kobo"] != payment["amount_kobo"]:
        raise ValueError("Parent payment amount does not match order")
    if row["kind"] == "gift_month":
        weeks = int(row.get("weeks") or GIFT_WEEKS)
        service = row.get("service_code") or "all_access"
        for i in range(2, weeks + 1):
            conn.execute(
                """INSERT INTO bundle_entitlements
                     (student_id,source,source_ref,service_code,
                      starts_at,expires_at)
                   SELECT %s,'paystack',%s,%s,
                     GREATEST(now(),COALESCE((SELECT max(expires_at)
                       FROM bundle_entitlements WHERE student_id=%s
                         AND expires_at>now()
                         AND COALESCE(service_code,'all_access')
                             IN(%s,'all_access')),now())),
                     GREATEST(now(),COALESCE((SELECT max(expires_at)
                       FROM bundle_entitlements WHERE student_id=%s
                         AND expires_at>now()
                         AND COALESCE(service_code,'all_access')
                             IN(%s,'all_access')),now()))
                     + interval '7 days'
                   ON CONFLICT DO NOTHING""",
                (row["student_id"], f"{payment['id']}:gift{i}", service,
                 row["student_id"], service, row["student_id"], service))
    if row["kind"] == "parent_refinery":
        conn.execute(
            """INSERT INTO parent_refinery_entitlements
                 (link_id,parent_email,skill,plan,source_ref)
               VALUES(%s,%s,%s,%s,%s) ON CONFLICT(source_ref) DO NOTHING""",
            (row["link_id"], row["payer_email"], row.get("skill"),
             row.get("plan"), str(payment["id"])))
    if row["status"] != "successful":
        conn.execute(
            """UPDATE parent_payments SET status='successful',
                 fulfilled_at=now(), receipt_parent_status='queued',
                 receipt_child_status='queued' WHERE id=%s""",
            (row["id"],))
        child = conn.execute(
            "SELECT display_name,email FROM students WHERE id=%s",
            (row["student_id"],)).fetchone() or {}
        receipt = (f"Receipt: {product_label}. Amount NGN "
                   f"{row['amount_kobo']//100:,}. Paid by parent for "
                   f"{child.get('display_name') or 'your child'}. "
                   "Access is now on the child's account directly. "
                   "No stories. Thank you for believing in them.")
        conn.execute(
            """INSERT INTO parent_email_queue(link_id,to_email,subject,
                 body,kind) VALUES(%s,%s,'Your Think Tank receipt',%s,
                 'receipt_parent')""",
            (row["link_id"], row["payer_email"], receipt))
        if child.get("email"):
            conn.execute(
                """INSERT INTO parent_email_queue(link_id,to_email,
                     subject,body,kind) VALUES(%s,%s,
                     'Your parent paid for you on Think Tank',%s,
                     'receipt_child')""",
                (row["link_id"], child["email"],
                 receipt + " Please check your email and thank your "
                           "parent. Now go and shine."))
        _audit(conn, row["student_id"], "parent_pay_fulfilled",
               row["kind"])
    return {"parent_payment": True, "kind": row["kind"],
            "receipt": "queued_to_parent_and_child"}


# --- Parent FREE live AI Twin, parent-child chat, notifications ---
PARENT_TWIN_GUIDE = [
    "Welcome, parent. Your own AI Twin is FREE and alive for you. "
    "Children pay Fun Zone for theirs; yours is free, to encourage you.",
    "Step 1: Choose your best photo. Face the camera, good light, "
    "smile small. Only you in the photo. Decent and neat.",
    "Step 2: Tap Choose photo, pick that photo from your phone.",
    "Step 3: Tick the boxes: this is my photo, it is decent.",
    "Step 4: Pick your style and voice. Tap a voice to hear it first.",
    "Step 5: Tap Create my free live twin. It will move, gesture "
    "and speak for you, free.",
    "Your twin can speak your encouragement to your child. "
    "Private by default. Delete anytime.",
]
NOTIFICATION_BUTTON = {"label": "Notifications", "icon": "bell",
                       "note": "Tap the bell. The number shows how "
                               "many new things are waiting for you."}


def _notify(conn, audience, link, kind, title, body):
    """Notification row + email nudge with one-click deep link.

    Email says plainly: you have received a message/notification,
    tap to open. Parent deep link carries their code so one tap
    opens their page; child link opens My Space after sign-in.
    """
    if audience == "parent":
        deep = "/parents.html"
        to_email = link["parent_email"]
    else:
        deep = "/my-ai-twin.html#notifications"
        row = conn.execute("SELECT email FROM students WHERE id=%s",
                           (link["student_id"],)).fetchone() or {}
        to_email = row.get("email")
    conn.execute(
        """INSERT INTO parent_notifications(audience,link_id,student_id,
             kind,title,body,deep_link) VALUES(%s,%s,%s,%s,%s,%s,%s)""",
        (audience, link["id"], link["student_id"], kind, title, body,
         deep))
    if to_email:
        conn.execute(
            """INSERT INTO parent_email_queue(link_id,to_email,subject,
                 body,kind) VALUES(%s,%s,%s,%s,'notification')""",
            (link["id"], to_email,
             "Think Tank: you have received a message",
             f"You have received a message/notification on Think Tank: "
             f"{title}. {body} Tap to open: {deep} "
             "Please check your email and tap the link; it opens "
             "straight to it."))


def parent_twin_state(code):
    from live_avatar import STYLES, VOICES, VOICE_SAMPLE, ANIMATIONS
    with connection() as conn:
        link = _link_by_code(conn, code)
        row = conn.execute("SELECT style,voice,moderation_status FROM "
                           "parent_twins WHERE link_id=%s",
                           (link["id"],)).fetchone()
    has = bool(row) and row.get("moderation_status") == "approved"
    return {"free": True, "live": has, "has_twin": has,
            "guide": PARENT_TWIN_GUIDE, "styles": STYLES,
            "voices": VOICES, "voice_sample": VOICE_SAMPLE,
            "animations": [{"id": k, **v} for k, v in ANIMATIONS.items()],
            "style": row.get("style") if row else "exact_professional",
            "voice": row.get("voice") if row else "warm_teacher",
            "message": ("Your free live twin is alive. It moves, "
                        "gestures and speaks for you."
                        if has else
                        "Set up your free live twin below, step by step.")}


def save_parent_twin(code, data, style="exact_professional",
                     voice="warm_teacher", **attest):
    import base64 as _b64
    from live_avatar import (STYLE_IDS, VOICE_IDS, moderate_upload,
                             LiveAvatarError)
    if style not in STYLE_IDS:
        raise ParentError("invalid_style", "Pick one style shown.")
    if voice not in VOICE_IDS:
        raise ParentError("invalid_voice", "Pick one voice shown.")
    try:
        raw, mime, flags = moderate_upload(data, **attest)
    except LiveAvatarError as exc:
        raise ParentError(exc.code, str(exc), exc.status)
    status = "flagged_review" if flags else "approved"
    with connection() as conn:
        link = _link_by_code(conn, code)
        conn.execute(
            """INSERT INTO parent_twins(link_id,photo_data,photo_mime,
                 style,voice,moderation_status,flag_reason)
               VALUES(%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT(link_id) DO UPDATE SET
                 photo_data=EXCLUDED.photo_data,
                 photo_mime=EXCLUDED.photo_mime, style=EXCLUDED.style,
                 voice=EXCLUDED.voice,
                 moderation_status=EXCLUDED.moderation_status,
                 flag_reason=EXCLUDED.flag_reason, updated_at=now()""",
            (link["id"], _b64.b64encode(raw).decode("ascii"), mime,
             style, voice, status, ",".join(flags) or None))
        _audit(conn, link["student_id"], "parent_twin_saved", status)
    out = parent_twin_state(code)
    out["message"] = ("Your free live twin is ready and alive."
                      if status == "approved" else
                      "Photo received for a quick safety check. "
                      "It stays hidden until Admin clears it.")
    return out


def parent_twin_photo(code):
    import base64 as _b64
    with connection() as conn:
        link = _link_by_code(conn, code)
        row = conn.execute("SELECT photo_data,photo_mime FROM "
                           "parent_twins WHERE link_id=%s AND "
                           "moderation_status='approved'",
                           (link["id"],)).fetchone()
    if not row:
        raise ParentError("photo_not_found", "No twin photo yet.", 404)
    return _b64.b64decode(row["photo_data"]), row["photo_mime"]


def parent_twin_animation(code, name, speech=None):
    """Free live movement + speech for parents. No Fun Zone gate."""
    from live_avatar import ANIMATIONS, VOICES
    if name not in ANIMATIONS:
        raise ParentError("invalid_animation", "Pick a movement shown.")
    state = parent_twin_state(code)
    if not state["has_twin"]:
        raise ParentError("no_twin",
                          "Create your free live twin first, step by "
                          "step above.", 404)
    voice = next(v for v in VOICES if v["id"] == state["voice"])
    return {"animation": name, **ANIMATIONS[name], "voice": voice,
            "live": True, "free": True,
            "speech": str(speech or ANIMATIONS[name]["speech"])[:300]}


def delete_parent_twin(code):
    with connection() as conn:
        link = _link_by_code(conn, code)
        conn.execute("DELETE FROM parent_twins WHERE link_id=%s",
                     (link["id"],))
        _audit(conn, link["student_id"], "parent_twin_deleted")
    return {"message": "Deleted. Your photo and twin are gone."}


def _chat_body(body):
    body = str(body or "").strip()[:1000]
    if len(body) < 1:
        raise ParentError("message_empty",
                          "Write your message first, then tap Send.")
    # Safety: no phone/password/payment details in family chat either.
    if re.search(r"(\+?\d[\d\s-]{8,}\d|password|otp|pin\b)", body, re.I):
        raise ParentError("unsafe_message",
                          "Keep it safe: no phone numbers, passwords, "
                          "OTP or PIN here. Just kind words.", 403)
    return body


def chat_send_parent(code, body):
    """Parent chats ONLY their own child. Twin can speak it."""
    body = _chat_body(body)
    with connection() as conn:
        link = _link_by_code(conn, code)
        conn.execute(
            """INSERT INTO parent_child_messages(link_id,student_id,
                 sender,body) VALUES(%s,%s,'parent',%s)""",
            (link["id"], link["student_id"], body))
        _notify(conn, "child", link, "parent_message",
                "Message from your parent", body[:160])
        _audit(conn, link["student_id"], "parent_chat_sent")
    return {"message": "Sent to your child only. Your twin can speak "
                       "it to them in Fun Zone; they also get a "
                       "notification and an email nudge.",
            "speak": body}


def chat_send_child(student_id, body):
    body = _chat_body(body)
    with connection() as conn:
        _student(conn, student_id)
        link = conn.execute(
            "SELECT * FROM parent_links WHERE student_id=%s AND "
            "status='active' ORDER BY linked_at DESC LIMIT 1",
            (student_id,)).fetchone()
        if not link:
            raise ParentError("no_parent_linked",
                              "Invite your parent first, then tell "
                              "them to check their email.", 404)
        conn.execute(
            """INSERT INTO parent_child_messages(link_id,student_id,
                 sender,body) VALUES(%s,%s,'child',%s)""",
            (link["id"], student_id, body))
        _notify(conn, "parent", link, "child_message",
                "Message from your child", body[:160])
    return {"message": "Sent to your parent only. They get a "
                       "notification and an email: tap to open."}


def _chat_list(conn, student_id, viewer):
    rows = conn.execute(
        """SELECT sender,body,created_at FROM parent_child_messages
           WHERE student_id=%s ORDER BY created_at DESC LIMIT 50""",
        (student_id,)).fetchall()
    other = "child" if viewer == "parent" else "parent"
    conn.execute(
        "UPDATE parent_child_messages SET seen_at=now() WHERE "
        "student_id=%s AND sender=%s AND seen_at IS NULL",
        (student_id, other))
    return [{"sender": r["sender"], "body": r["body"],
             "created_at": str(r["created_at"])}
            for r in reversed(rows)]


def chat_list_parent(code):
    with connection() as conn:
        link = _link_by_code(conn, code)
        return {"messages": _chat_list(conn, link["student_id"],
                                       "parent"),
                "note": "Only you and your child see this chat."}


def chat_list_child(student_id):
    with connection() as conn:
        _student(conn, student_id)
        return {"messages": _chat_list(conn, student_id, "child"),
                "note": "Only you and your parent see this chat."}


def _notifications(conn, audience, student_id):
    rows = conn.execute(
        """SELECT id,kind,title,body,deep_link,seen_at,created_at
           FROM parent_notifications WHERE audience=%s AND student_id=%s
           ORDER BY created_at DESC LIMIT 30""",
        (audience, student_id)).fetchall()
    unread = sum(1 for r in rows if not r.get("seen_at"))
    return {"button": NOTIFICATION_BUTTON, "unread_count": unread,
            "badge": unread,
            "notifications": [{**dict(r), "id": str(r["id"]),
                               "seen_at": str(r["seen_at"]) if r.get("seen_at") else None,
                               "created_at": str(r["created_at"])}
                              for r in rows]}


def notifications_parent(code, mark_seen=False):
    with connection() as conn:
        link = _link_by_code(conn, code)
        out = _notifications(conn, "parent", link["student_id"])
        if mark_seen:
            conn.execute(
                "UPDATE parent_notifications SET seen_at=now() WHERE "
                "audience='parent' AND student_id=%s AND seen_at IS NULL",
                (link["student_id"],))
            out["unread_count"] = out["badge"] = 0
        return out


def notifications_child(student_id, mark_seen=False):
    with connection() as conn:
        _student(conn, student_id)
        out = _notifications(conn, "child", student_id)
        if mark_seen:
            conn.execute(
                "UPDATE parent_notifications SET seen_at=now() WHERE "
                "audience='child' AND student_id=%s AND seen_at IS NULL",
                (student_id,))
            out["unread_count"] = out["badge"] = 0
        return out


def set_parent_tech_level(code, tech_level):
    from tech_level import clean_tech_level, guidance, question_payload
    try:
        level = clean_tech_level(tech_level, required=True)
    except ValueError as exc:
        raise ParentError("invalid_tech_level", str(exc))
    with connection() as conn:
        link = _link_by_code(conn, code)
        conn.execute("UPDATE parent_links SET tech_level=%s, "
                     "updated_at=now() WHERE id=%s", (level, link["id"]))
        _audit(conn, link["student_id"], "parent_tech_level", level)
    return {"tech_level": level, "tech_guidance": guidance(level),
            "tech_question": question_payload(level),
            "message": "Saved. We will guide you that way from now. "
                       "Change it anytime here."}
