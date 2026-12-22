"""Admin moderation controls: suspend/reactivate students, withdraw/restore topics.

Every action is capability-gated, CSRF-protected, atomic and audited. Students and
topics are never deleted. Suspension blocks sign-in and revokes live sessions;
withdrawal archives a published topic so students no longer see or open it.
"""
from uuid import UUID

from flask import Blueprint, current_app, jsonify, request
from psycopg.types.json import Jsonb

from admin_policy import require
from database import connection

admin_moderation = Blueprint("admin_moderation", __name__)

_REASON_MIN = 10
_REASON_MAX = 500


def _admin(capability, csrf=False):
    from admin_auth import authenticate_admin, validate_admin_csrf
    session = authenticate_admin(request.cookies.get("learnwise_admin_session"))
    if not session:
        return None, (jsonify({"error": "unauthenticated"}), 401)
    if csrf and not validate_admin_csrf(session, request.headers.get("X-CSRF-Token", "")):
        return None, (jsonify({"error": "csrf_failed"}), 401)
    try:
        require(session["principal"], capability)
    except PermissionError:
        return None, (jsonify({"error": "forbidden"}), 403)
    return session, None


def _uuid(value):
    try:
        return str(UUID(str(value)))
    except (TypeError, ValueError, AttributeError):
        return None


def _reason():
    data = request.get_json(silent=True) or {}
    reason = data.get("reason")
    if not isinstance(reason, str):
        return None
    reason = reason.strip()
    if not _REASON_MIN <= len(reason) <= _REASON_MAX:
        return None
    return reason


def _limit():
    try:
        return max(1, min(int(request.args.get("limit", "50")), 100))
    except (TypeError, ValueError):
        return None


@admin_moderation.get("/api/v1/admin/moderation/students")
def list_students():
    session, error = _admin("student.support")
    if error:
        return error
    limit = _limit()
    if limit is None:
        return jsonify({"error": "invalid_limit"}), 400
    try:
        with connection() as conn:
            rows = conn.execute(
                """SELECT id,display_name,class_level,account_status,updated_at
                   FROM students
                   WHERE is_synthetic_qa=false AND account_status IN ('active','suspended')
                   ORDER BY updated_at DESC LIMIT %s""",
                (limit,),
            ).fetchall()
            conn.execute(
                """INSERT INTO audit_events(actor_admin_id,event_type,entity_type,entity_id,details)
                   VALUES (%s,'admin.moderation.students_viewed','students','list-view',%s)""",
                (session["admin_id"], Jsonb({"returned_count": len(rows)})),
            )
        return jsonify({"items": [{
            "id": str(r["id"]), "display_name": r["display_name"],
            "class_level": r["class_level"], "account_status": r["account_status"],
            "updated_at": r["updated_at"].isoformat(),
        } for r in rows]}), 200
    except Exception:
        current_app.logger.exception("Moderation student list failed")
        return jsonify({"error": "admin_moderation_unavailable"}), 503


@admin_moderation.post("/api/v1/admin/moderation/students/<student_id>/suspend")
def suspend_student(student_id):
    session, error = _admin("student.support", csrf=True)
    if error:
        return error
    student_id = _uuid(student_id)
    if not student_id:
        return jsonify({"error": "invalid_student_id"}), 400
    reason = _reason()
    if not reason:
        return jsonify({"error": "reason_required"}), 400
    try:
        with connection() as conn:
            row = conn.execute(
                """UPDATE students SET account_status='suspended',updated_at=now()
                   WHERE id=%s AND is_synthetic_qa=false AND account_status='active'
                   RETURNING id""",
                (student_id,),
            ).fetchone()
            if not row:
                return jsonify({"error": "student_not_suspendable"}), 409
            conn.execute(
                """UPDATE student_sessions SET revoked_at=now()
                   WHERE student_id=%s AND revoked_at IS NULL""",
                (student_id,),
            )
            conn.execute(
                """INSERT INTO audit_events(actor_admin_id,student_id,event_type,entity_type,entity_id,details)
                   VALUES (%s,%s,'admin.student.suspended','student',%s,%s)""",
                (session["admin_id"], student_id, student_id, Jsonb({"reason": reason})),
            )
        return jsonify({"student_id": student_id, "account_status": "suspended"}), 200
    except Exception:
        current_app.logger.exception("Student suspension failed")
        return jsonify({"error": "admin_moderation_unavailable"}), 503


@admin_moderation.post("/api/v1/admin/moderation/students/<student_id>/reactivate")
def reactivate_student(student_id):
    session, error = _admin("student.support", csrf=True)
    if error:
        return error
    student_id = _uuid(student_id)
    if not student_id:
        return jsonify({"error": "invalid_student_id"}), 400
    reason = _reason()
    if not reason:
        return jsonify({"error": "reason_required"}), 400
    try:
        with connection() as conn:
            row = conn.execute(
                """UPDATE students SET account_status='active',updated_at=now()
                   WHERE id=%s AND is_synthetic_qa=false AND account_status='suspended'
                     AND email_verified_at IS NOT NULL
                   RETURNING id""",
                (student_id,),
            ).fetchone()
            if not row:
                return jsonify({"error": "student_not_reactivatable"}), 409
            conn.execute(
                """INSERT INTO audit_events(actor_admin_id,student_id,event_type,entity_type,entity_id,details)
                   VALUES (%s,%s,'admin.student.reactivated','student',%s,%s)""",
                (session["admin_id"], student_id, student_id, Jsonb({"reason": reason})),
            )
        return jsonify({"student_id": student_id, "account_status": "active"}), 200
    except Exception:
        current_app.logger.exception("Student reactivation failed")
        return jsonify({"error": "admin_moderation_unavailable"}), 503


@admin_moderation.get("/api/v1/admin/moderation/topics")
def list_topics():
    session, error = _admin("curriculum.read")
    if error:
        return error
    limit = _limit()
    if limit is None:
        return jsonify({"error": "invalid_limit"}), 400
    try:
        with connection() as conn:
            rows = conn.execute(
                """SELECT t.id,t.title,t.class_level,t.status,t.updated_at,
                          COALESCE((SELECT a.event_type='admin.topic.withdrawn' FROM audit_events a
                                    WHERE a.entity_type='topic' AND a.entity_id=t.id::text
                                      AND a.event_type IN ('admin.topic.withdrawn','admin.topic.restored')
                                    ORDER BY a.id DESC LIMIT 1), false) AS restorable
                   FROM topics t WHERE t.status IN ('published','archived')
                   ORDER BY t.updated_at DESC LIMIT %s""",
                (limit,),
            ).fetchall()
            conn.execute(
                """INSERT INTO audit_events(actor_admin_id,event_type,entity_type,entity_id,details)
                   VALUES (%s,'admin.moderation.topics_viewed','topics','list-view',%s)""",
                (session["admin_id"], Jsonb({"returned_count": len(rows)})),
            )
        return jsonify({"items": [{
            "id": str(r["id"]), "title": r["title"], "class_level": r["class_level"],
            "status": r["status"], "restorable": bool(r["restorable"]) and r["status"] == "archived",
            "updated_at": r["updated_at"].isoformat(),
        } for r in rows]}), 200
    except Exception:
        current_app.logger.exception("Moderation topic list failed")
        return jsonify({"error": "admin_moderation_unavailable"}), 503


@admin_moderation.post("/api/v1/admin/moderation/topics/<topic_id>/withdraw")
def withdraw_topic(topic_id):
    session, error = _admin("curriculum.publish", csrf=True)
    if error:
        return error
    topic_id = _uuid(topic_id)
    if not topic_id:
        return jsonify({"error": "invalid_topic_id"}), 400
    reason = _reason()
    if not reason:
        return jsonify({"error": "reason_required"}), 400
    try:
        with connection() as conn:
            row = conn.execute(
                """UPDATE topics SET status='archived',curriculum_status='approved',updated_at=now()
                   WHERE id=%s AND status='published' AND curriculum_status='published'
                   RETURNING id""",
                (topic_id,),
            ).fetchone()
            if not row:
                return jsonify({"error": "topic_not_withdrawable"}), 409
            conn.execute(
                """INSERT INTO audit_events(actor_admin_id,event_type,entity_type,entity_id,details)
                   VALUES (%s,'admin.topic.withdrawn','topic',%s,%s)""",
                (session["admin_id"], topic_id, Jsonb({"reason": reason})),
            )
        return jsonify({"topic_id": topic_id, "status": "archived"}), 200
    except Exception:
        current_app.logger.exception("Topic withdrawal failed")
        return jsonify({"error": "admin_moderation_unavailable"}), 503


@admin_moderation.post("/api/v1/admin/moderation/topics/<topic_id>/restore")
def restore_topic(topic_id):
    session, error = _admin("curriculum.publish", csrf=True)
    if error:
        return error
    topic_id = _uuid(topic_id)
    if not topic_id:
        return jsonify({"error": "invalid_topic_id"}), 400
    reason = _reason()
    if not reason:
        return jsonify({"error": "reason_required"}), 400
    try:
        with connection() as conn:
            # Only a topic last withdrawn through this workflow may be restored here.
            row = conn.execute(
                """UPDATE topics SET status='published',curriculum_status='published',updated_at=now()
                   WHERE id=%s AND status='archived'
                     AND (SELECT a.event_type FROM audit_events a
                          WHERE a.entity_type='topic' AND a.entity_id=%s
                            AND a.event_type IN ('admin.topic.withdrawn','admin.topic.restored')
                          ORDER BY a.id DESC LIMIT 1)='admin.topic.withdrawn'
                   RETURNING id""",
                (topic_id, topic_id),
            ).fetchone()
            if not row:
                return jsonify({"error": "topic_not_restorable"}), 409
            conn.execute(
                """INSERT INTO audit_events(actor_admin_id,event_type,entity_type,entity_id,details)
                   VALUES (%s,'admin.topic.restored','topic',%s,%s)""",
                (session["admin_id"], topic_id, Jsonb({"reason": reason})),
            )
        return jsonify({"topic_id": topic_id, "status": "published"}), 200
    except Exception:
        current_app.logger.exception("Topic restore failed")
        return jsonify({"error": "admin_moderation_unavailable"}), 503
