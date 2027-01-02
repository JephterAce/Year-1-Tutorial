"""Think Tank freebie engine (Emmanuel, 2026-12-31).

Combo freebies must be granted automatically after verified payment,
shown in a clear My Freebies wallet on the first interface / perk
board, announced more than once (immediately, again in perk teaching,
plus notification and email), reminded frequently while unused
(reminders stop once used), and freebies NEVER expire -- there is no
expiry column and no expiry code path.

Generic engine only: no combo pack, price or checkout lives here.
Grant rules ship inactive. When Emmanuel approves exact packs and
prices, REFINERY switches a rule on (trigger = product / service /
pack key) and verified-payment fulfilment grants automatically.
Server-created orders may also carry provider_payload freebie_keys.
"""
import re
import uuid
from datetime import datetime, timedelta, timezone

REMINDER_EVERY_DAYS = 2
FIRST_REMINDER_AFTER_DAYS = 1
ANNOUNCE_CHANNELS = ("immediate", "perk_board", "notification", "email")
NEVER_EXPIRES = "Your freebies never expire. Use them when you are ready."


class FreebieError(Exception):
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code, self.status = code, status


def clean_key(value):
    key = re.sub(r"[^a-z0-9_]+", "_", str(value or "").strip().lower())
    return key.strip("_")[:64]


def validate_quantity(value):
    if isinstance(value, bool) or not isinstance(value, int) \
            or not 1 <= value <= 20:
        raise FreebieError("invalid_quantity",
                           "Quantity must be a whole number, 1 to 20.")
    return value


def trigger_keys(payment):
    """Keys a grant rule may match for one verified payment. Pure."""
    payment = payment or {}
    payload = payment.get("provider_payload")
    payload = payload if isinstance(payload, dict) else {}
    keys = []
    for value in (payment.get("product_code"),
                  payment.get("service_code"),
                  payload.get("combo_pack_key"),
                  payload.get("pack_key"),
                  payload.get("product_code"),
                  payload.get("service_code")):
        key = clean_key(value)
        if key and key not in keys:
            keys.append(key)
    return keys


def explicit_freebies(payment):
    """Server-stored order freebies: ['extra_topic'] or
    [{'key': 'mock_session', 'quantity': 2}]. Pure, defensive."""
    payload = (payment or {}).get("provider_payload")
    raw = payload.get("freebie_keys") if isinstance(payload, dict) else None
    out = []
    for item in raw or []:
        if isinstance(item, dict):
            key, qty = clean_key(item.get("key")), item.get("quantity", 1)
        else:
            key, qty = clean_key(item), 1
        if not key:
            continue
        try:
            qty = validate_quantity(qty)
        except FreebieError:
            continue
        out.append({"freebie_key": key, "quantity": qty,
                    "trigger_key": "order_freebies"})
    return out


def announcement_texts(title, quantity=1):
    """Repeated announcement copy: immediate, perk board, notification,
    email. Plain terms, never-expire said every time."""
    what = title if quantity == 1 else f"{quantity} x {title}"
    return {
        "immediate": ("You have a freebie!",
                      f"{what} is now in your My Freebies wallet. "
                      f"{NEVER_EXPIRES} Tap My Freebies on your first "
                      "page to use it."),
        "perk_board": ("My Freebies: something is waiting for you",
                       f"{what} sits in your My Freebies wallet on "
                       f"your first page. {NEVER_EXPIRES} Out of "
                       "sight is out of mind, so we keep it in front "
                       "of you."),
        "notification": ("Your freebie is waiting",
                         f"{what} is unused in My Freebies. "
                         f"{NEVER_EXPIRES} Tap to open your wallet."),
        "email": ("Your Think Tank freebie is waiting",
                  f"Good news: {what} was added to your My Freebies "
                  f"wallet automatically. {NEVER_EXPIRES} Open Think "
                  "Tank, tap My Freebies on your first page, and use "
                  "it when you are ready."),
    }


def reminder_text(title, unused):
    return ("Do not forget your freebie",
            f"You still have {unused} unused {title} in My "
            f"Freebies. {NEVER_EXPIRES} Tap My Freebies on your "
            "first page when you are ready. We remind you so it "
            "does not hide.")


def reminder_due(granted_at, last_reminded_at, status, now=None):
    """Frequent reminders while unused; stop the moment it is used."""
    if status != "unused":
        return False
    now = now or datetime.now(timezone.utc)
    if granted_at and now - granted_at < timedelta(
            days=FIRST_REMINDER_AFTER_DAYS):
        return False
    if last_reminded_at and now - last_reminded_at < timedelta(
            days=REMINDER_EVERY_DAYS):
        return False
    return True


def _conn():
    from database import connection
    return connection()


def _announce(conn, student_id, batch_id, freebie_key, title, quantity):
    for channel, (t, body) in announcement_texts(title, quantity).items():
        conn.execute(
            """INSERT INTO freebie_announcements
               (student_id,batch_id,freebie_key,channel,kind,title,body)
               VALUES(%s,%s,%s,%s,'announcement',%s,%s)
               ON CONFLICT DO NOTHING""",
            (student_id, batch_id, freebie_key, channel, t, body))


def grant(conn, student_id, freebie_key, quantity=1,
          source="verified_payment", source_ref=None, trigger_key=None):
    """Grant units idempotently; announce repeatedly. Inside caller's
    transaction. Returns granted unit count (0 on replay)."""
    quantity = validate_quantity(quantity)
    freebie_key = clean_key(freebie_key)
    definition = conn.execute(
        "SELECT key,title FROM freebie_definitions "
        "WHERE key=%s AND active", (freebie_key,)).fetchone()
    if not definition:
        return 0
    source_ref = str(source_ref or uuid.uuid4())
    batch_id = str(uuid.uuid4())
    granted = 0
    for unit in range(quantity):
        row = conn.execute(
            """INSERT INTO student_freebies
               (student_id,freebie_key,batch_id,unit_index,source,
                source_ref,trigger_key)
               VALUES(%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT DO NOTHING RETURNING id""",
            (student_id, freebie_key, batch_id, unit, source,
             source_ref, trigger_key)).fetchone()
        granted += 1 if row else 0
    if granted:
        _announce(conn, student_id, batch_id, freebie_key,
                  definition["title"], granted)
        conn.execute(
            "INSERT INTO freebie_audit(student_id,action,detail) "
            "VALUES(%s,'granted',%s)",
            (student_id, f"{granted} x {freebie_key} via {source} "
                         f"{source_ref} trigger={trigger_key}"))
    return granted


def grant_for_verified_payment(conn, payment):
    """Called inside fulfil_verified_payment (savepoint-protected by
    the caller, like Side Hustle, so a missing 051 cannot break a
    verified payment). Active rules + server-stored order freebies.
    Replay-safe: same payment id grants nothing twice."""
    keys = trigger_keys(payment)
    wanted = list(explicit_freebies(payment))
    if keys:
        rules = conn.execute(
            """SELECT trigger_key,freebie_key,quantity
               FROM freebie_grant_rules
               WHERE active AND trigger_key = ANY(%s)""",
            (keys,)).fetchall()
        wanted += [dict(r) for r in rules or []]
    total = 0
    seen = set()
    for item in wanted:
        marker = (item["freebie_key"], item.get("trigger_key"))
        if marker in seen:
            continue
        seen.add(marker)
        total += grant(conn, payment["student_id"], item["freebie_key"],
                       int(item.get("quantity") or 1),
                       source="verified_payment",
                       source_ref=str(payment["id"]),
                       trigger_key=item.get("trigger_key"))
    return {"granted": total, "triggers": keys}


def wallet(student_id):
    with _conn() as conn:
        rows = conn.execute(
            """SELECT f.id::text,f.freebie_key,f.status,f.source,
                      f.granted_at,f.used_at,f.reminder_count,
                      d.title,d.plain,d.category,d.how_to_use
               FROM student_freebies f
               JOIN freebie_definitions d ON d.key=f.freebie_key
               WHERE f.student_id=%s
               ORDER BY (f.status='unused') DESC,f.granted_at DESC""",
            (student_id,)).fetchall()
        announcements = conn.execute(
            """SELECT id::text,channel,title,body,created_at
               FROM freebie_announcements
               WHERE student_id=%s AND status='queued'
                 AND channel IN('immediate','perk_board','notification')
               ORDER BY created_at DESC LIMIT 10""",
            (student_id,)).fetchall()
    items = []
    for r in rows or []:
        item = dict(r)
        item["granted_at"] = str(item["granted_at"])
        item["used_at"] = str(item["used_at"]) if item["used_at"] else None
        item["expires_at"] = None
        item["never_expires"] = True
        items.append(item)
    unused = [i for i in items if i["status"] == "unused"]
    return {
        "title": "My Freebies",
        "plain": ("Everything free that Think Tank gave you, in one "
                  "wallet. " + NEVER_EXPIRES),
        "never_expires": True,
        "unused_count": len(unused),
        "used_count": len(items) - len(unused),
        "items": items,
        "announcements": [{**dict(a), "created_at": str(a["created_at"])}
                          for a in announcements or []],
        "steps": ["Tap My Freebies on your first page.",
                  "See what is unused. It never expires.",
                  "Tap Use when you are ready. We stop reminding "
                  "you about that one."],
    }


def use_freebie(student_id, freebie_id):
    with _conn() as conn:
        row = conn.execute(
            """UPDATE student_freebies
               SET status='used',used_at=now()
               WHERE id=%s AND student_id=%s AND status='unused'
               RETURNING freebie_key""",
            (freebie_id, student_id)).fetchone()
        if not row:
            existing = conn.execute(
                "SELECT status FROM student_freebies "
                "WHERE id=%s AND student_id=%s",
                (freebie_id, student_id)).fetchone()
            if not existing:
                raise FreebieError("not_found",
                                   "That freebie is not in your wallet.",
                                   404)
            return {"ok": True, "already_used": True,
                    "message": "Already used. Well done."}
        # Reminders stop once used: cancel queued reminders when no
        # unused unit of this freebie remains for the student.
        left = conn.execute(
            "SELECT count(*) n FROM student_freebies WHERE student_id=%s "
            "AND freebie_key=%s AND status='unused'",
            (student_id, row["freebie_key"])).fetchone()["n"]
        if not left:
            conn.execute(
                """UPDATE freebie_announcements SET status='cancelled'
                   WHERE student_id=%s AND freebie_key=%s
                     AND kind='reminder' AND status='queued'""",
                (student_id, row["freebie_key"]))
        conn.execute(
            "INSERT INTO freebie_audit(student_id,action,detail) "
            "VALUES(%s,'used',%s)", (student_id, row["freebie_key"]))
    return {"ok": True, "already_used": False,
            "message": "Used. Enjoy it. Your other freebies never expire."}


def ack_announcements(student_id):
    with _conn() as conn:
        conn.execute(
            """UPDATE freebie_announcements
               SET status='shown',shown_at=now()
               WHERE student_id=%s AND status='queued'
                 AND channel IN('immediate','perk_board','notification')""",
            (student_id,))
    return {"ok": True}


def queue_reminders(conn=None, now=None):
    """Frequent reminders while unused (every 2 days from day 1),
    notification + email queued for the sender worker. Used freebies
    are never scanned, so reminders stop once used."""
    if conn is None:
        with _conn() as owned:
            return queue_reminders(owned, now)
    if True:
        groups = conn.execute(
            """SELECT f.student_id,f.freebie_key,count(*) unused,
                      min(f.granted_at) first_granted,
                      max(f.last_reminded_at) last_reminded,
                      d.title
               FROM student_freebies f
               JOIN freebie_definitions d ON d.key=f.freebie_key
               WHERE f.status='unused'
               GROUP BY f.student_id,f.freebie_key,d.title""").fetchall()
        queued = reminded = 0
        for g in groups or []:
            if not reminder_due(g["first_granted"], g["last_reminded"],
                                "unused", now):
                continue
            title, body = reminder_text(g["title"], int(g["unused"]))
            batch = str(uuid.uuid4())
            for channel in ("notification", "email"):
                row = conn.execute(
                    """INSERT INTO freebie_announcements
                       (student_id,batch_id,freebie_key,channel,kind,
                        title,body)
                       VALUES(%s,%s,%s,%s,'reminder',%s,%s)
                       ON CONFLICT DO NOTHING RETURNING id""",
                    (g["student_id"], batch, g["freebie_key"], channel,
                     title, body)).fetchone()
                queued += 1 if row else 0
            conn.execute(
                """UPDATE student_freebies
                   SET last_reminded_at=now(),
                       reminder_count=reminder_count+1
                   WHERE student_id=%s AND freebie_key=%s
                     AND status='unused'""",
                (g["student_id"], g["freebie_key"]))
            reminded += 1
        return {"students_freebies_reminded": reminded,
                "messages_queued": queued,
                "note": "Queued for notification + email sender worker; "
                        "not faked as sent. Used freebies get no "
                        "reminders. Freebies never expire."}


def admin_dashboard():
    with _conn() as conn:
        definitions = [dict(r) for r in conn.execute(
            "SELECT * FROM freebie_definitions ORDER BY category,title"
        ).fetchall()]
        rules = [dict(r) for r in conn.execute(
            """SELECT r.id::text,r.trigger_key,r.freebie_key,
                      r.quantity,r.active,r.note,d.title
               FROM freebie_grant_rules r
               JOIN freebie_definitions d ON d.key=r.freebie_key
               ORDER BY r.active DESC,r.trigger_key""").fetchall()]
        grants = [dict(r) for r in conn.execute(
            """SELECT f.id::text,f.freebie_key,f.status,f.source,
                      f.trigger_key,f.granted_at,f.used_at,
                      f.reminder_count,s.display_name,s.email,d.title
               FROM student_freebies f
               JOIN students s ON s.id=f.student_id
               JOIN freebie_definitions d ON d.key=f.freebie_key
               ORDER BY f.granted_at DESC LIMIT 100""").fetchall()]
        counts = conn.execute(
            """SELECT count(*) granted,
                      count(*) FILTER(WHERE status='unused') unused,
                      count(*) FILTER(WHERE status='used') used,
                      count(DISTINCT student_id) students
               FROM student_freebies""").fetchone()
        queued = conn.execute(
            "SELECT count(*) n FROM freebie_announcements "
            "WHERE status='queued'").fetchone()["n"]
    for g in grants:
        g["granted_at"] = str(g["granted_at"])
        g["used_at"] = str(g["used_at"]) if g["used_at"] else None
    for d in definitions:
        d.pop("created_at", None)
        d.pop("updated_at", None)
    return {"definitions": definitions, "rules": rules,
            "grants": grants,
            "counts": {k: int(v or 0) for k, v in dict(counts).items()},
            "announcements_queued": int(queued),
            "never_expires": True,
            "warning": ("No combo pack or price is live. Rules ship "
                        "inactive; switch one on only after Emmanuel "
                        "approves the exact pack and price. Grants "
                        "then happen automatically after verified "
                        "payment and never expire.")}


def admin_action(action, data):
    data = data or {}
    with _conn() as conn:
        if action == "create_definition":
            key = clean_key(data.get("key"))
            title = str(data.get("title") or "").strip()[:120]
            plain = str(data.get("plain") or "").strip()[:300]
            category = str(data.get("category") or "learn").lower()
            if not key or not title or category not in (
                    "learn", "fun", "proof", "other"):
                raise FreebieError("bad_definition",
                                   "Give key, title and a valid category.")
            conn.execute(
                """INSERT INTO freebie_definitions
                   (key,title,plain,category,how_to_use)
                   VALUES(%s,%s,%s,%s,%s)
                   ON CONFLICT(key) DO UPDATE SET title=EXCLUDED.title,
                     plain=EXCLUDED.plain,category=EXCLUDED.category,
                     how_to_use=EXCLUDED.how_to_use,updated_at=now()""",
                (key, title, plain, category,
                 str(data.get("how_to_use") or "")[:300]))
            return {"ok": True, "action": action, "key": key}
        if action == "create_rule":
            trigger = clean_key(data.get("trigger_key"))
            freebie_key = clean_key(data.get("freebie_key"))
            quantity = validate_quantity(data.get("quantity", 1))
            if not trigger or not freebie_key:
                raise FreebieError("bad_rule",
                                   "Give trigger key and freebie key.")
            row = conn.execute(
                """INSERT INTO freebie_grant_rules
                   (trigger_key,freebie_key,quantity,active,note)
                   VALUES(%s,%s,%s,%s,%s)
                   ON CONFLICT(trigger_key,freebie_key) DO UPDATE SET
                     quantity=EXCLUDED.quantity,active=EXCLUDED.active,
                     note=EXCLUDED.note,updated_at=now()
                   RETURNING id::text,active""",
                (trigger, freebie_key, quantity,
                 bool(data.get("active")),
                 str(data.get("note") or "")[:200] or None)).fetchone()
            return {"ok": True, "action": action, **dict(row)}
        if action in ("toggle_rule", "toggle_definition"):
            if action == "toggle_rule":
                row = conn.execute(
                    """UPDATE freebie_grant_rules
                       SET active=NOT active,updated_at=now()
                       WHERE id=%s RETURNING id::text,active""",
                    (data.get("rule_id"),)).fetchone()
            else:
                row = conn.execute(
                    """UPDATE freebie_definitions
                       SET active=NOT active,updated_at=now()
                       WHERE key=%s RETURNING key,active""",
                    (clean_key(data.get("key")),)).fetchone()
            if not row:
                raise FreebieError("not_found", "Not found.", 404)
            return {"ok": True, "action": action, **dict(row)}
        if action == "manual_grant":
            student = conn.execute(
                "SELECT id FROM students WHERE id::text=%s OR "
                "lower(email)=lower(%s)",
                (str(data.get("student_id") or ""),
                 str(data.get("email") or ""))).fetchone()
            if not student:
                raise FreebieError("student_not_found",
                                   "Student not found.", 404)
            granted = grant(conn, student["id"],
                            data.get("freebie_key"),
                            data.get("quantity", 1), source="admin",
                            source_ref=str(uuid.uuid4()),
                            trigger_key="manual")
            if not granted:
                raise FreebieError("bad_freebie",
                                   "That freebie is not active.")
            return {"ok": True, "action": action, "granted": granted}
        if action == "queue_reminders":
            return {"ok": True, "action": action,
                    **queue_reminders(conn)}
    raise FreebieError("bad_action", "Unknown freebie action.")
