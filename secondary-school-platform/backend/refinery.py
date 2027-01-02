"""REFINERY: guided interactive admin assistant for Think Tank.

Tap-button wizards + plain English, no syntax codes. Deterministic only:
no AI decides payment or access. Reuses admin session/CSRF, capability
policy, bundle entitlements (advanced.grant_bundle, expiry-based),
topic entitlements, in-app broadcast, finance and suggestions.
Growth email stays OFF: email audience is prepared, never sent/faked.
Every grant/revoke/broadcast writes an audit_events row.
"""
import json
import re
import uuid
from datetime import datetime, timedelta, timezone

from flask import Blueprint, jsonify, request

refinery = Blueprint("refinery", __name__)

CLASSES = ("JSS1", "JSS2", "JSS3", "SS1", "SS2", "SS3")
DURATIONS = (7, 30, 120, 365)
# package code -> (label, kind)  kind: bundle service_code | topic style
PACKAGES = {
    "all_access": ("All Access (Study Partners + Exam Plan)", "bundle"),
    "study_partners": ("Study Partners", "bundle"),
    "exam_plan": ("Exam Plan", "bundle"),
    "jamb_test": ("TEST DRILLER - JAMB", "bundle"),
    "waec_test": ("TEST DRILLER - WAEC", "bundle"),
    "bece_test": ("TEST DRILLER - BECE", "bundle"),
    "neco_test": ("TEST DRILLER - NECO", "bundle"),
    "class_normal": ("All topics in a class - Normal audio", "topic"),
    "class_podcast": ("All topics in a class - Podcast audio", "topic"),
}
MENU = [
    {"action": "grant", "label": "Give free access"},
    {"action": "revoke", "label": "Remove access"},
    {"action": "find", "label": "Find a person"},
    {"action": "stats", "label": "Stats and money"},
    {"action": "members", "label": "Students"},
    {"action": "expiring", "label": "Expiring soon"},
    {"action": "broadcast", "label": "Message students"},
    {"action": "suggestions", "label": "Suggestions"},
    {"action": "export", "label": "Export database"},
]


def _session(capability, csrf=False):
    from admin_auth import authenticate_admin, validate_admin_csrf
    from admin_policy import require
    session = authenticate_admin(request.cookies.get("learnwise_admin_session"))
    if not session:
        return None, (jsonify({"error": "unauthenticated",
                                "message": "Please sign in as admin first."}), 401)
    if csrf and not validate_admin_csrf(
            session, request.headers.get("X-CSRF-Token", "")):
        return None, (jsonify({"error": "csrf_failed",
                                "message": "Session check failed. Refresh and try again."}), 401)
    try:
        require(session.get("principal"), capability)
    except PermissionError:
        return None, (jsonify({"error": "forbidden",
                                "message": "Your admin role cannot do this."}), 403)
    return session, None


def _audit(conn, session, event, entity_id, details):
    conn.execute(
        """INSERT INTO audit_events(actor_admin_id,event_type,entity_type,entity_id,details)
           VALUES (%s,%s,'refinery',%s,%s::jsonb)""",
        (session["admin_id"], event, str(entity_id), json.dumps(details)))


# --- plain-English parsing (pure, unit-tested) ------------------------------
def parse_command(text):
    """Return {action, email, days, class_level, package} - missing pieces
    stay None so the wizard asks for them step by step. Never dead-ends."""
    t = " " + re.sub(r"\s+", " ", (text or "").strip().lower()) + " "
    out = {"action": "menu", "email": None, "days": None,
           "class_level": None, "package": None, "query": None}
    m = re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", t)
    if m:
        out["email"] = out["query"] = m.group(0)
    m = re.search(r"\b(\d{1,3})\s*(day|days)\b", t)
    if m and 1 <= int(m.group(1)) <= 730:
        out["days"] = int(m.group(1))
    elif "semester" in t:
        out["days"] = 120
    elif "one year" in t or "1 year" in t:
        out["days"] = 365
    elif "one month" in t or "1 month" in t:
        out["days"] = 30
    elif "one week" in t or "1 week" in t:
        out["days"] = 7
    m = re.search(r"\b(jss|ss)\s?([123])\b", t)
    if m:
        out["class_level"] = (m.group(1) + m.group(2)).upper()
    for code, words in [
            ("all_access", ("all access", "all-access", "everything")),
            ("study_partners", ("study partner",)),
            ("exam_plan", ("exam plan",)),
            ("jamb_test", ("jamb",)), ("waec_test", ("waec",)),
            ("bece_test", ("bece",)), ("neco_test", ("neco",)),
            ("class_podcast", ("podcast",)), ("class_normal", ("normal audio",))]:
        if any(w in t for w in words):
            out["package"] = code
            break
    if any(w in t for w in ("give free", "grant", "free access", "unlock for",
                            "give access", "add access")):
        out["action"] = "grant"
    elif any(w in t for w in ("remove access", "revoke", "take away", "cancel access")):
        out["action"] = "revoke"
    elif any(w in t for w in ("expir", "running out", "about to end")):
        out["action"] = "expiring"
    elif any(w in t for w in ("how many student", "members", "student list",
                              "list student", "show student")):
        out["action"] = "members"
    elif any(w in t for w in ("stats", "money", "earning", "revenue",
                              "how much have", "payments")):
        out["action"] = "stats"
    elif any(w in t for w in ("broadcast", "message student", "announce",
                              "send message")):
        out["action"] = "broadcast"
    elif "suggestion" in t:
        out["action"] = "suggestions"
    elif "export" in t or "download database" in t:
        out["action"] = "export"
    elif any(w in t for w in ("find", "search", "look up", "who is")) or out["email"]:
        out["action"] = "find"
    return out


@refinery.post("/api/v1/admin/refinery/command")
def command():
    session, error = _session("student.support", csrf=True)
    if error:
        return error
    parsed = parse_command((request.get_json(silent=True) or {}).get("text"))
    replies = {
        "grant": "Let us give free access. First, who is it for?",
        "revoke": "Let us remove access. First, who is it?",
        "find": "Who should I find? Type a name, email or student ID.",
        "stats": "Here is the money and student picture.",
        "members": "Here are your students.",
        "expiring": "Here is who expires soon.",
        "broadcast": "Write the message, then choose who receives it.",
        "suggestions": "Here are student suggestions, ranked.",
        "export": "Choose Excel or CSV. The file downloads to your phone.",
        "menu": "Welcome to REFINERY. Tap what you want to do, or type it "
                "in plain English - for example: give free access to "
                "student@email.com for 30 days.",
    }
    return jsonify({"parsed": parsed, "reply": replies[parsed["action"]],
                    "menu": MENU}), 200


@refinery.get("/api/v1/admin/refinery/menu")
def menu():
    session, error = _session("student.support")
    if error:
        return error
    return jsonify({"section": "REFINERY", "menu": MENU,
                    "packages": [{"code": c, "label": v[0], "kind": v[1]}
                                 for c, v in PACKAGES.items()],
                    "durations": list(DURATIONS), "classes": list(CLASSES)}), 200


def _student_row(conn, student_id):
    return conn.execute(
        """SELECT id,display_name,email,class_level,account_status,created_at
           FROM students WHERE id=%s AND is_synthetic_qa=false""",
        (student_id,)).fetchone()


def _public_student(r):
    return {"id": str(r["id"]), "display_name": r["display_name"],
            "email": r["email"], "class_level": r["class_level"],
            "account_status": r["account_status"],
            "created_at": str(r["created_at"])[:10]}


@refinery.get("/api/v1/admin/refinery/search")
def search():
    session, error = _session("student.read_private")
    if error:
        return error
    q = (request.args.get("q") or "").strip()
    if len(q) < 2:
        return jsonify({"items": [], "message":
                        "Type at least 2 letters of a name, or a full email."}), 200
    from database import connection
    try:
        with connection() as conn:
            rows = conn.execute(
                """SELECT id,display_name,email,class_level,account_status,created_at
                   FROM students WHERE is_synthetic_qa=false AND (
                     lower(email)=lower(%s) OR display_name ILIKE %s
                     OR email ILIKE %s OR id::text=%s)
                   ORDER BY created_at DESC LIMIT 20""",
                (q, "%" + q + "%", "%" + q + "%", q)).fetchall()
    except Exception:
        return jsonify({"error": "search_unavailable"}), 503
    items = [_public_student(r) for r in rows]
    msg = None if items else (
        "Nobody found with that. If they have not registered yet, ask them "
        "to open Think Tank, tap Account and register first - then come "
        "back here and I will grant it straight away.")
    return jsonify({"items": items, "message": msg}), 200


@refinery.get("/api/v1/admin/refinery/student/<student_id>")
def student_detail(student_id):
    session, error = _session("student.read_private")
    if error:
        return error
    try:
        sid = str(uuid.UUID(student_id))
    except Exception:
        return jsonify({"error": "not_found"}), 404
    from database import connection
    with connection() as conn:
        row = _student_row(conn, sid)
        if not row:
            return jsonify({"error": "not_found",
                            "message": "Student not found."}), 404
        bundles = conn.execute(
            """SELECT service_code,starts_at,expires_at,source FROM bundle_entitlements
               WHERE student_id=%s AND expires_at>now() ORDER BY expires_at""",
            (sid,)).fetchall()
        topics = conn.execute(
            """SELECT count(*) n FROM entitlements
               WHERE student_id=%s AND revoked_at IS NULL""", (sid,)).fetchone()
    return jsonify({"student": _public_student(row),
                    "active_services": [
                        {"service_code": b["service_code"],
                         "label": PACKAGES.get(b["service_code"],
                                               (b["service_code"],))[0],
                         "expires_at": str(b["expires_at"])[:10],
                         "source": b["source"]} for b in bundles],
                    "topic_entitlements": int(topics["n"])}), 200


@refinery.post("/api/v1/admin/refinery/grant")
def grant():
    session, error = _session("student.support", csrf=True)
    if error:
        return error
    data = request.get_json(silent=True) or {}
    package = data.get("package")
    if package not in PACKAGES:
        return jsonify({"error": "choose_package",
                        "message": "Choose what to give first."}), 400
    try:
        sid = str(uuid.UUID(str(data.get("student_id"))))
        days = int(data.get("days") or 30)
    except Exception:
        return jsonify({"error": "invalid",
                        "message": "Choose the student and number of days."}), 400
    if not 1 <= days <= 730:
        return jsonify({"error": "invalid_days",
                        "message": "Days must be between 1 and 730."}), 400
    from database import connection
    with connection() as conn:
        row = _student_row(conn, sid)
    if not row:
        return jsonify({"error": "not_found", "message":
                        "That student is not registered yet. Ask them to "
                        "register on Think Tank first, then grant here."}), 404
    label, kind = PACKAGES[package]
    if kind == "bundle":
        from advanced import grant_bundle
        result = grant_bundle(sid, "admin_refinery",
                              "refinery-" + uuid.uuid4().hex, days=days,
                              service_code=package)
        until = (result.get("granted_expires_at") or "")[:10]
        with connection() as conn:
            _audit(conn, session, "refinery.access.granted", sid,
                   {"package": package, "days": days, "until": until})
        return jsonify({"ok": True, "message":
                        f"Done. {row['display_name']} now has {label} "
                        f"until {until}.", "until": until}), 200
    # Topic grant: whole class, one audio style. Topic entitlements have
    # no expiry column, so this is permanent until removed in REFINERY.
    class_level = str(data.get("class_level") or row["class_level"]).upper()
    if class_level not in CLASSES:
        return jsonify({"error": "choose_class",
                        "message": "Choose the class for these topics."}), 400
    style = "podcast" if package == "class_podcast" else "normal"
    with connection() as conn:
        inserted = conn.execute(
            """INSERT INTO entitlements(id,student_id,topic_id,payment_id,
                 grant_reason,audio_style)
               SELECT gen_random_uuid(),%s,t.id,NULL,'admin_refinery',%s
               FROM topics t WHERE t.class_level=%s AND t.status='published'
                 AND NOT EXISTS (SELECT 1 FROM entitlements e
                   WHERE e.student_id=%s AND e.topic_id=t.id
                     AND e.revoked_at IS NULL
                     AND (e.audio_style IS NULL OR e.audio_style=%s))
               RETURNING id""",
            (sid, style, class_level, sid, style)).fetchall()
        _audit(conn, session, "refinery.access.granted", sid,
               {"package": package, "class_level": class_level,
                "topics_granted": len(inserted)})
    return jsonify({"ok": True, "topics_granted": len(inserted), "message":
                    f"Done. {row['display_name']} now has {len(inserted)} "
                    f"new {class_level} topics ({style} audio). Topic access "
                    "does not expire; remove it here anytime."}), 200


@refinery.post("/api/v1/admin/refinery/revoke")
def revoke():
    session, error = _session("student.support", csrf=True)
    if error:
        return error
    data = request.get_json(silent=True) or {}
    package = data.get("package")
    if package not in PACKAGES and package != "all_services":
        return jsonify({"error": "choose_package",
                        "message": "Choose what to remove first."}), 400
    try:
        sid = str(uuid.UUID(str(data.get("student_id"))))
    except Exception:
        return jsonify({"error": "invalid",
                        "message": "Choose the student first."}), 400
    from database import connection
    with connection() as conn:
        row = _student_row(conn, sid)
        if not row:
            return jsonify({"error": "not_found",
                            "message": "Student not found."}), 404
        if package == "all_services" or PACKAGES[package][1] == "bundle":
            # End started grants now; delete queued free REFINERY grants
            # (expires_at>starts_at check forbids expiring future rows).
            svc = "" if package == "all_services" else " AND service_code=%s"
            params = (sid,) if package == "all_services" else (sid, package)
            changed = conn.execute(
                f"""UPDATE bundle_entitlements SET expires_at=now()
                   WHERE student_id=%s{svc} AND starts_at<=now()
                     AND expires_at>now() RETURNING id""", params).fetchall()
            changed += conn.execute(
                f"""DELETE FROM bundle_entitlements
                   WHERE student_id=%s{svc} AND starts_at>now()
                     AND source='admin_refinery' RETURNING id""", params).fetchall()
            what = ("all weekly services" if package == "all_services"
                    else PACKAGES[package][0])
        else:
            # Only free REFINERY topic grants - never paid entitlements.
            style = "podcast" if package == "class_podcast" else "normal"
            changed = conn.execute(
                """UPDATE entitlements SET revoked_at=now()
                   WHERE student_id=%s AND grant_reason='admin_refinery'
                     AND audio_style=%s AND revoked_at IS NULL
                   RETURNING id""", (sid, style)).fetchall()
            what = PACKAGES[package][0]
        _audit(conn, session, "refinery.access.revoked", sid,
               {"package": package, "rows_changed": len(changed)})
    return jsonify({"ok": True, "rows_changed": len(changed), "message":
                    f"Done. Removed {what} from {row['display_name']} "
                    f"({len(changed)} active grant(s) ended). Paid topic "
                    "access was not touched."}), 200


@refinery.get("/api/v1/admin/refinery/expiring")
def expiring():
    session, error = _session("student.read_private")
    if error:
        return error
    try:
        days = max(1, min(int(request.args.get("days", 7)), 90))
    except Exception:
        days = 7
    from database import connection
    with connection() as conn:
        rows = conn.execute(
            """SELECT s.id,s.display_name,s.email,s.class_level,
                      b.service_code,b.expires_at
               FROM bundle_entitlements b JOIN students s ON s.id=b.student_id
               WHERE s.is_synthetic_qa=false AND b.expires_at>now()
                 AND b.expires_at<=now()+(%s||' days')::interval
               ORDER BY b.expires_at LIMIT 100""", (str(days),)).fetchall()
    return jsonify({"days": days, "items": [
        {"student_id": str(r["id"]), "display_name": r["display_name"],
         "email": r["email"], "class_level": r["class_level"],
         "service": PACKAGES.get(r["service_code"], (r["service_code"],))[0],
         "expires_at": str(r["expires_at"])[:10]} for r in rows]}), 200


@refinery.get("/api/v1/admin/refinery/stats")
def stats():
    session, error = _session("payment.read")
    if error:
        return error
    from database import connection
    from finance import finance_summary
    with connection() as conn:
        counts = conn.execute(
            """SELECT (SELECT count(*) FROM students
                        WHERE is_synthetic_qa=false) students,
                      (SELECT count(DISTINCT student_id) FROM bundle_entitlements
                        WHERE expires_at>now()) active_services,
                      (SELECT count(*) FROM bundle_entitlements
                        WHERE expires_at>now()
                          AND expires_at<=now()+interval '7 days') expiring_7d"""
        ).fetchone()
    return jsonify({"counts": {k: int(v) for k, v in counts.items()},
                    "finance": finance_summary(30),
                    "pilot_cap": 199}), 200


@refinery.get("/api/v1/admin/refinery/broadcast-preview")
def broadcast_preview():
    session, error = _session("student.support")
    if error:
        return error
    from database import connection
    with connection() as conn:
        row = conn.execute(
            """SELECT count(*) total,
                      count(*) FILTER (WHERE COALESCE(p.notifications_enabled,true)) opted_in
               FROM students s
               LEFT JOIN student_notification_preferences p ON p.student_id=s.id
               WHERE s.account_status='active' AND s.is_synthetic_qa=false"""
        ).fetchone()
    return jsonify({"in_app_recipients": int(row["opted_in"]),
                    "active_students": int(row["total"]),
                    "email_sending": "off",
                    "email_note": "Growth email is OFF (Brevo/domain not "
                                  "ready), so email is prepared only and "
                                  "NOT sent. In-app notification sends now."}), 200


@refinery.post("/api/v1/admin/refinery/broadcast")
def broadcast():
    session, error = _session("student.support", csrf=True)
    if error:
        return error
    data = request.get_json(silent=True) or {}
    title = str(data.get("title") or "").strip()
    body = str(data.get("body") or "").strip()
    audience = data.get("audience") or "in_app"
    if not title or not body:
        return jsonify({"error": "empty",
                        "message": "Write a title and message first."}), 400
    if audience == "email":
        return jsonify({"ok": False, "sent": False, "message":
                        "Prepared, but NOT sent: growth email is OFF until "
                        "Brevo sender/domain verification. Use in-app "
                        "notification to reach students now."}), 200
    from notifications import broadcast_to_students, NotificationError
    try:
        result = broadcast_to_students(session["admin_id"], title, body, None)
    except NotificationError as exc:
        return jsonify({"error": exc.code}), exc.status
    return jsonify({"ok": True, "sent": True, "result": result, "message":
                    f"Sent in-app to {result['delivered_count']} student(s)."}), 201
