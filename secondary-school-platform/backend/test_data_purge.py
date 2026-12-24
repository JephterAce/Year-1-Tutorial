"""TEMPORARY staging-only purge of test student/payment data (2026-12-24).

Owner-directed cleanup: remove every student except Emmanuel's owner record
and every payment record, keeping his admin account and entitlements.
Token-guarded (SHA-256 hash only), dry-run capable, removed after use.
"""
import hashlib
import hmac
import os

from flask import Blueprint, jsonify, request
from psycopg import sql

from database import connection

test_data_purge = Blueprint("test_data_purge", __name__)

_TOKEN_HASH = "96cde551b599fa120b5db6584a96fb867377945a0def156e53e221c0de9e0be1"
_OWNER_EMAIL = "emmanuelbjephter@gmail.com"
# FK columns that identify the row's own student: delete non-owner rows.
_OWN_COLUMNS = {
    "student_id", "creator_id", "opponent_id", "requester_id",
    "addressee_id", "sender_id", "recipient_id", "target_student_id",
}


def _counts(conn, owner_id):
    row = conn.execute(
        """SELECT
          (SELECT count(*) FROM students) AS students_total,
          (SELECT count(*) FROM students WHERE id <> %s) AS students_non_owner,
          (SELECT count(*) FROM students
             WHERE id <> %s AND is_synthetic_qa = false) AS students_visible_non_owner,
          (SELECT count(*) FROM students WHERE id = %s) AS owner_student,
          (SELECT count(*) FROM payment_transactions) AS payments,
          (SELECT count(*) FROM admin_users
             WHERE lower(email) = %s AND role = 'owner' AND is_active) AS owner_admin,
          (SELECT count(*) FROM bundle_entitlements WHERE student_id = %s) AS owner_bundle_entitlements,
          (SELECT count(*) FROM entitlements WHERE student_id = %s) AS owner_topic_entitlements""",
        (owner_id, owner_id, owner_id, _OWNER_EMAIL, owner_id, owner_id),
    ).fetchone()
    return {k: int(v) for k, v in row.items()}


def _fk_children(conn, referenced_table):
    return conn.execute(
        """SELECT DISTINCT child.relname AS table_name, att.attname AS column_name
           FROM pg_constraint con
           JOIN pg_class child ON child.oid = con.conrelid
           JOIN pg_class parent ON parent.oid = con.confrelid
           JOIN pg_namespace ns ON ns.oid = child.relnamespace
           JOIN pg_attribute att
             ON att.attrelid = child.oid AND att.attnum = ANY (con.conkey)
           WHERE con.contype = 'f'
             AND ns.nspname = 'public'
             AND parent.relname = %s""",
        (referenced_table,),
    ).fetchall()


@test_data_purge.post("/api/v1/admin/staging-test-data-purge")
def purge():
    if os.environ.get("APP_ENV", "").strip().lower() != "staging":
        return jsonify({"error": "not_found"}), 404
    token = request.headers.get("X-Purge-Token", "")
    if not hmac.compare_digest(hashlib.sha256(token.encode()).hexdigest(), _TOKEN_HASH):
        return jsonify({"error": "unauthenticated"}), 401
    dry_run = bool((request.get_json(silent=True) or {}).get("dry_run"))
    try:
        with connection() as conn:
            owner = conn.execute(
                "SELECT id FROM students WHERE lower(email) = %s", (_OWNER_EMAIL,)
            ).fetchone()
            if not owner:
                return jsonify({"error": "owner_student_missing"}), 409
            owner_id = owner["id"]
            before = _counts(conn, owner_id)
            if before["owner_admin"] < 1:
                return jsonify({"error": "owner_admin_missing", "before": before}), 409
            # Safety caps: this is test-data cleanup, not a bulk wipe of a
            # live student body. Abort if counts look like real registrations.
            if before["students_non_owner"] > 50 or before["payments"] > 200:
                return jsonify({"error": "counts_too_large", "before": before}), 409
            if dry_run:
                tables = sorted({c["table_name"] for c in
                                 _fk_children(conn, "payment_transactions")
                                 + _fk_children(conn, "students")}
                                | {"students", "payment_transactions",
                                   "payment_webhook_events", "student_suggestions"})
                privileges = {}
                for table in tables:
                    row = conn.execute(
                        """SELECT has_table_privilege(current_user, %s, 'DELETE') AS can_delete,
                                  has_table_privilege(current_user, %s, 'UPDATE') AS can_update""",
                        (f"public.{table}", f"public.{table}"),
                    ).fetchone()
                    privileges[table] = {k: bool(v) for k, v in row.items()}
                return jsonify({"dry_run": True, "before": before,
                                "privileges": privileges}), 200

            deleted = {}
            # 1. Rows referencing payments: keep owner topic entitlements
            #    (admin grants) with the payment link nulled; delete the rest.
            for child in _fk_children(conn, "payment_transactions"):
                table, column = child["table_name"], child["column_name"]
                if table == "entitlements":
                    conn.execute(
                        "UPDATE entitlements SET payment_id = NULL WHERE student_id = %s",
                        (owner_id,),
                    )
                    cur = conn.execute(
                        "DELETE FROM entitlements WHERE student_id IS DISTINCT FROM %s",
                        (owner_id,),
                    )
                else:
                    cur = conn.execute(
                        sql.SQL("DELETE FROM {}").format(sql.Identifier(table))
                    )
                deleted[table] = deleted.get(table, 0) + max(cur.rowcount, 0)
            # 2. Rows referencing students: delete non-owner-owned rows;
            #    null out mere references (referred_by, winner, ...) so
            #    owner rows that mention a test student survive.
            for child in _fk_children(conn, "students"):
                table, column = child["table_name"], child["column_name"]
                if table in ("students", "payment_transactions", "audit_events"):
                    # audit_events is immutable for the app role by design.
                    continue
                if column in _OWN_COLUMNS:
                    cur = conn.execute(
                        sql.SQL("DELETE FROM {} WHERE {} IS DISTINCT FROM %s").format(
                            sql.Identifier(table), sql.Identifier(column)
                        ),
                        (owner_id,),
                    )
                    deleted[table] = deleted.get(table, 0) + max(cur.rowcount, 0)
                else:
                    conn.execute(
                        sql.SQL("UPDATE {} SET {} = NULL WHERE {} <> %s").format(
                            sql.Identifier(table), sql.Identifier(column),
                            sql.Identifier(column),
                        ),
                        (owner_id,),
                    )
            # Any entitlement still pointing at a payment is not an owner
            # admin grant (those were nulled above); remove it so payments go.
            cur = conn.execute(
                "DELETE FROM entitlements WHERE payment_id IS NOT NULL"
            )
            deleted["entitlements"] = deleted.get("entitlements", 0) + max(cur.rowcount, 0)
            # 3. All payment records + webhook log + test suggestions.
            for table in ("payment_notification_outbox", "payment_transactions",
                          "payment_webhook_events", "student_suggestions"):
                exists = conn.execute(
                    "SELECT to_regclass(%s) AS t", (f"public.{table}",)
                ).fetchone()["t"]
                if exists:
                    cur = conn.execute(
                        sql.SQL("DELETE FROM {}").format(sql.Identifier(table))
                    )
                    deleted[table] = deleted.get(table, 0) + max(cur.rowcount, 0)
            # 4. Non-owner students themselves. Immutable audit rows may
            #    reference them and block hard deletion for the app role;
            #    then blank every personal detail, close the accounts and
            #    flag them synthetic so every student list/count is empty.
            anonymised = 0
            try:
                with conn.transaction():
                    cur = conn.execute(
                        "DELETE FROM students WHERE id <> %s", (owner_id,))
                    deleted["students"] = max(cur.rowcount, 0)
            except Exception:
                deleted["students"] = 0
                columns = {r["column_name"] for r in conn.execute(
                    """SELECT column_name FROM information_schema.columns
                       WHERE table_schema = 'public' AND table_name = 'students'"""
                ).fetchall()}
                assignments = [
                    "display_name = 'Removed test student'",
                    "email = 'removed-' || id::text || '@invalid.local'",
                    "account_status = 'closed'",
                    "is_synthetic_qa = true",
                    "synthetic_qa_expires_at = now()",
                ]
                for column in (
                    "username", "first_name", "last_name", "phone",
                    "parent_email", "guardian_email", "school", "school_name",
                    "gender", "date_of_birth", "state", "weak_subjects",
                    "target_exam", "target_exam_year", "referral_source",
                    "telegram_user_id", "password_hash", "email_verified_at",
                    "profile_photo_key", "profile_photo_url", "avatar_url",
                    "help_bot_avatar_gender", "help_bot_avatar_index",
                    "guardian_name", "guardian_phone",
                ):
                    if column in columns:
                        assignments.append(f"{column} = NULL")
                cur = conn.execute(
                    "UPDATE students SET " + ", ".join(assignments)
                    + " WHERE id <> %s",
                    (owner_id,),
                )
                anonymised = max(cur.rowcount, 0)

            after = _counts(conn, owner_id)
            if (after["students_visible_non_owner"] != 0 or after["payments"] != 0
                    or after["owner_student"] != 1 or after["owner_admin"] < 1
                    or after["owner_bundle_entitlements"] < 1
                    or after["owner_topic_entitlements"] < 1):
                raise RuntimeError(f"post-purge verification failed: {after}")
        return jsonify({"dry_run": False, "before": before,
                        "deleted": deleted, "anonymised_students": anonymised,
                        "after": after}), 200
    except Exception as exc:  # transaction rolls back on connection exit
        diag = getattr(exc, "diag", None)
        return jsonify({"error": "purge_failed", "detail": type(exc).__name__,
                        "constraint": getattr(diag, "constraint_name", None),
                        "table": getattr(diag, "table_name", None)}), 503
