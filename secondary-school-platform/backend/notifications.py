"""Notification Centre: student inbox, on/off preference, admin broadcast.

A broadcast is fanned out to one row per eligible student at send time.
Eligible = active, non-synthetic student whose notification preference is
on (no preference row means on, the default). Students who opted out get
no row, so re-enabling later does not replay broadcasts they declined.
"""
import json
import re

from database import connection

MAX_TITLE = 120
MAX_BODY = 1000
# Internal paths only: no scheme, no protocol-relative //, no backslash or
# whitespace tricks, so a broadcast can never bounce a student off-site.
_LINK_RE = re.compile(r"^/(?!/)[^\s\\]{0,299}$")


class NotificationError(ValueError):
    def __init__(self, code, status=400):
        super().__init__(code)
        self.code = code
        self.status = status


def validate_broadcast(title, body, link_url=None):
    title = title.strip() if isinstance(title, str) else ""
    body = body.strip() if isinstance(body, str) else ""
    if not 3 <= len(title) <= MAX_TITLE:
        raise NotificationError("invalid_title")
    if not 3 <= len(body) <= MAX_BODY:
        raise NotificationError("invalid_body")
    link = link_url.strip() if isinstance(link_url, str) else None
    if link == "":
        link = None
    if link is not None and not _LINK_RE.match(link):
        raise NotificationError("invalid_link_url")
    return title, body, link


def _iso(value):
    return value.isoformat() if value is not None and hasattr(value, "isoformat") else value


def get_preference(student_id):
    with connection() as conn:
        row = conn.execute(
            """SELECT notifications_enabled FROM student_notification_preferences
               WHERE student_id=%s""",
            (student_id,),
        ).fetchone()
    return {"notifications_enabled": True if row is None
            else bool(row["notifications_enabled"])}


def set_preference(student_id, enabled):
    if not isinstance(enabled, bool):
        raise NotificationError("enabled_required")
    with connection() as conn:
        conn.execute(
            """INSERT INTO student_notification_preferences
                 (student_id, notifications_enabled)
               VALUES (%s,%s)
               ON CONFLICT (student_id) DO UPDATE
                 SET notifications_enabled=EXCLUDED.notifications_enabled,
                     updated_at=now()""",
            (student_id, enabled),
        )
    return {"notifications_enabled": enabled}


def list_notifications(student_id, limit=50, unread_only=False):
    limit = max(1, min(int(limit or 50), 100))
    clause = " AND read_at IS NULL" if unread_only else ""
    with connection() as conn:
        rows = conn.execute(
            f"""SELECT id,kind,title,body,link_url,read_at,created_at
                FROM student_notifications
                WHERE student_id=%s{clause}
                ORDER BY created_at DESC LIMIT %s""",
            (student_id, limit),
        ).fetchall()
        unread = conn.execute(
            """SELECT count(*) AS n FROM student_notifications
               WHERE student_id=%s AND read_at IS NULL""",
            (student_id,),
        ).fetchone()
        pref = conn.execute(
            """SELECT notifications_enabled FROM student_notification_preferences
               WHERE student_id=%s""",
            (student_id,),
        ).fetchone()
    return {
        "items": [{
            "id": str(row["id"]), "kind": row["kind"], "title": row["title"],
            "body": row["body"], "link_url": row["link_url"],
            "read": row["read_at"] is not None,
            "read_at": _iso(row["read_at"]), "created_at": _iso(row["created_at"]),
        } for row in rows],
        "unread_count": int(unread["n"]) if unread else 0,
        "notifications_enabled": True if pref is None
        else bool(pref["notifications_enabled"]),
    }


def mark_read(student_id, notification_id):
    with connection() as conn:
        row = conn.execute(
            """UPDATE student_notifications SET read_at=COALESCE(read_at, now())
               WHERE id=%s AND student_id=%s RETURNING id, read_at""",
            (notification_id, student_id),
        ).fetchone()
        if not row:
            raise NotificationError("notification_not_found", 404)
        unread = conn.execute(
            """SELECT count(*) AS n FROM student_notifications
               WHERE student_id=%s AND read_at IS NULL""",
            (student_id,),
        ).fetchone()
    return {"id": str(row["id"]), "read": True,
            "unread_count": int(unread["n"]) if unread else 0}


def mark_all_read(student_id):
    with connection() as conn:
        rows = conn.execute(
            """UPDATE student_notifications SET read_at=now()
               WHERE student_id=%s AND read_at IS NULL RETURNING id""",
            (student_id,),
        ).fetchall()
    return {"marked_read": len(rows), "unread_count": 0}


def broadcast_to_students(admin_id, title, body, link_url=None):
    """Create a broadcast and deliver it to opted-in active students only."""
    title, body, link = validate_broadcast(title, body, link_url)
    with connection() as conn:
        eligible = conn.execute(
            """SELECT count(*) AS total,
                      count(*) FILTER (
                        WHERE COALESCE(p.notifications_enabled, true)) AS opted_in
               FROM students s
               LEFT JOIN student_notification_preferences p
                 ON p.student_id=s.id
               WHERE s.account_status='active' AND s.is_synthetic_qa=false""",
        ).fetchone()
        total = int(eligible["total"]) if eligible else 0
        opted_in = int(eligible["opted_in"]) if eligible else 0
        broadcast = conn.execute(
            """INSERT INTO notification_broadcasts
                 (title,body,link_url,created_by_admin_id,
                  delivered_count,skipped_opted_out_count)
               VALUES (%s,%s,%s,%s,%s,%s)
               RETURNING id,created_at""",
            (title, body, link, admin_id, opted_in, total - opted_in),
        ).fetchone()
        delivered = conn.execute(
            """INSERT INTO student_notifications
                 (student_id,broadcast_id,kind,title,body,link_url)
               SELECT s.id,%s,'broadcast',%s,%s,%s
               FROM students s
               LEFT JOIN student_notification_preferences p
                 ON p.student_id=s.id
               WHERE s.account_status='active' AND s.is_synthetic_qa=false
                 AND COALESCE(p.notifications_enabled, true)
               ON CONFLICT (student_id,broadcast_id) DO NOTHING
               RETURNING id""",
            (broadcast["id"], title, body, link),
        ).fetchall()
        delivered_count = len(delivered)
        if delivered_count != opted_in:
            conn.execute(
                """UPDATE notification_broadcasts
                   SET delivered_count=%s, skipped_opted_out_count=%s
                   WHERE id=%s""",
                (delivered_count, total - delivered_count, broadcast["id"]),
            )
        conn.execute(
            """INSERT INTO audit_events
                 (actor_admin_id,event_type,entity_type,entity_id,details)
               VALUES (%s,'admin.notification_broadcast.sent',
                       'notification_broadcast',%s,%s::jsonb)""",
            (admin_id, str(broadcast["id"]), json.dumps({
                "title": title, "delivered_count": delivered_count,
                "skipped_opted_out_count": total - delivered_count,
            })),
        )
    return {
        "id": str(broadcast["id"]), "title": title, "body": body,
        "link_url": link, "delivered_count": delivered_count,
        "skipped_opted_out_count": total - delivered_count,
        "created_at": _iso(broadcast["created_at"]),
    }


def list_broadcasts(limit=20):
    limit = max(1, min(int(limit or 20), 100))
    with connection() as conn:
        rows = conn.execute(
            """SELECT b.id,b.title,b.body,b.link_url,b.delivered_count,
                      b.skipped_opted_out_count,b.created_at,
                      (SELECT count(*) FROM student_notifications n
                        WHERE n.broadcast_id=b.id AND n.read_at IS NOT NULL)
                        AS read_count
               FROM notification_broadcasts b
               ORDER BY b.created_at DESC LIMIT %s""",
            (limit,),
        ).fetchall()
    return {"items": [{
        "id": str(row["id"]), "title": row["title"], "body": row["body"],
        "link_url": row["link_url"],
        "delivered_count": int(row["delivered_count"]),
        "skipped_opted_out_count": int(row["skipped_opted_out_count"]),
        "read_count": int(row["read_count"]),
        "created_at": _iso(row["created_at"]),
    } for row in rows]}
