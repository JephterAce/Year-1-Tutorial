"""Database-backed student identity service.

Raw verification/reset tokens and session identifiers are returned only to the
caller for delivery/cookie issuance. Only SHA-256 digests are persisted.
"""
import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone

from psycopg.types.json import Jsonb

from identity_policy import (
    AGE_BAND_13_17, AGE_BAND_18_PLUS, AGE_BAND_UNDER_13,
    age_band_for, create_guardian_code, create_one_time_token,
    hash_guardian_code, hash_password, hash_session_id,
    normalise_guardian_code,
    needs_manual_age_review, normalise_email, parse_birth_year_month,
    validate_username, verify_password,
)
from database import connection, table_columns

SESSION_COOKIE = "learnwise_session"
SESSION_TTL = timedelta(hours=12)
VERIFY_TTL = timedelta(hours=24)
RESET_TTL = timedelta(minutes=30)
RATE_WINDOW = timedelta(minutes=15)
GUARDIAN_CONSENT_TTL = timedelta(days=7)
GUARDIAN_WITHDRAW_TTL = timedelta(days=365)
PENDING_GUARDIAN_RETENTION = timedelta(days=14)
# Pilot cap: at most 199 real (non-synthetic) student accounts until the
# NDPC position is checked (plan sections 5-6). Closed/anonymised accounts
# no longer count; synthetic QA identities never count.
PILOT_STUDENT_CAP = 199


class IdentityError(Exception):
    pass


def _digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _rate_limit(action, subject, limit=8):
    """Atomic fixed-window limit keyed by an HMAC of the supplied subject."""
    pepper = os.environ.get("AUTH_RATE_LIMIT_PEPPER", "")
    if len(pepper) < 32:
        raise RuntimeError("AUTH_RATE_LIMIT_PEPPER must contain at least 32 characters")
    key = hmac.new(pepper.encode(), subject.encode(), hashlib.sha256).hexdigest()
    with connection() as limiter_conn:
        row = limiter_conn.execute(
        """INSERT INTO auth_rate_limits(action_key,subject_hash,window_started_at,attempts)
           VALUES (%s,%s,now(),1)
           ON CONFLICT(action_key,subject_hash) DO UPDATE SET
             window_started_at=CASE
               WHEN auth_rate_limits.window_started_at < now() - interval '15 minutes'
               THEN now() ELSE auth_rate_limits.window_started_at END,
             attempts=CASE
               WHEN auth_rate_limits.window_started_at < now() - interval '15 minutes'
               THEN 1 ELSE auth_rate_limits.attempts + 1 END,
             blocked_until=CASE
               WHEN auth_rate_limits.window_started_at < now() - interval '15 minutes'
               THEN NULL
               WHEN auth_rate_limits.attempts >= %s
               THEN now() + interval '15 minutes'
               ELSE auth_rate_limits.blocked_until END
           RETURNING attempts,blocked_until""",
        (action, key, limit),
    ).fetchone()
    if row["blocked_until"] and row["blocked_until"] > datetime.now(timezone.utc):
        raise IdentityError("Please wait a moment before trying again - this protects your account.")
    if row["attempts"] > limit:
        raise IdentityError("Please wait a moment before trying again - this protects your account.")


def _guardian_notice_version():
    return os.environ.get("GUARDIAN_NOTICE_VERSION", "draft-1")


def _enforce_pilot_cap(conn):
    """Reject registration once 199 real students exist (generic message).

    An advisory transaction lock serialises concurrent registrations so the
    cap cannot be raced past. Synthetic QA and closed accounts do not count.
    """
    conn.execute("SELECT pg_advisory_xact_lock(hashtext('think_tank_pilot_cap'))")
    row = conn.execute(
        """SELECT count(*) AS total FROM students
           WHERE is_synthetic_qa=false AND account_status <> 'closed'"""
    ).fetchone()
    if row["total"] >= PILOT_STUDENT_CAP:
        raise IdentityError(
            "Registration is not available right now. Please try again later.")


def register_student(email, username, display_name, class_level, password,
                     birth_year_month=None, guardian_name=None,
                     guardian_relationship=None, guardian_email=None,
                     full_name=None, gender=None, date_of_birth=None,
                     age_years=None, school_name=None, phone_number=None,
                     parent_email=None, require_profile=False, state=None,
                     weak_subjects=None, target_exam=None,
                     target_exam_year=None, referral_source=None, tech_level=None):
    """Register a student, applying the age screen when birth month is given.

    18+ follows the existing email-verification flow. 13-17 accounts are
    created as pending_guardian and cannot activate until a guardian grants
    consent through the emailed one-time link. Under-13 is not registered in
    the pilot. Without birth_year_month the legacy flow is unchanged (the
    registration route requires it once GUARDIAN_CONSENT_ENABLED is on).
    """
    email = normalise_email(email)
    username = validate_username(username)
    display_name = " ".join(str(display_name or "").split())
    if not 2 <= len(display_name) <= 80:
        raise ValueError("Display name must be between 2 and 80 characters.")
    if class_level not in ("JSS1","JSS2","JSS3","SS1", "SS2", "SS3"):
        raise ValueError("Choose your class: JSS1-JSS3 or SS1-SS3, so we show you the right topics.")
    password_hash = hash_password(password)

    # Registration profile (migration 041): full name, gender, DOB/age and
    # school are required for new registrations (require_profile, set by
    # the route); phone and parent email are optional. Legacy/internal
    # callers without the fields keep working, but any field supplied is
    # validated. The help-bot avatar set is auto-assigned from gender.
    profile = None
    if require_profile or any(
            value is not None and str(value).strip() != ""
            for value in (full_name, gender, date_of_birth, age_years,
                          school_name, phone_number, parent_email)):
        from registration_profile import validate_registration_profile
        profile = validate_registration_profile(
            full_name=full_name or display_name, gender=gender,
            date_of_birth=date_of_birth, age_years=age_years,
            school_name=school_name, phone_number=phone_number,
            parent_email=parent_email, student_email=email,
            tech_level=tech_level)

    age_band = None
    manual_age_review = False
    clean_guardian_name = clean_relationship = clean_guardian_email = None
    if birth_year_month is not None:
        parse_birth_year_month(birth_year_month)
        age_band = age_band_for(birth_year_month)
        if age_band == AGE_BAND_UNDER_13:
            raise ValueError(
                "Think Tank is for SS1-SS3 students aged 13 or over.")
        manual_age_review = needs_manual_age_review(birth_year_month)
        if age_band == AGE_BAND_13_17:
            clean_guardian_name = " ".join(str(guardian_name or "").split())
            if not 2 <= len(clean_guardian_name) <= 80:
                raise ValueError("Parent/guardian name is required.")
            clean_relationship = " ".join(str(guardian_relationship or "").split())
            if not 2 <= len(clean_relationship) <= 50:
                raise ValueError("Parent/guardian relationship is required.")
            clean_guardian_email = normalise_email(guardian_email)
            if clean_guardian_email == email:
                raise ValueError(
                    "Parent/guardian email must be different from the student email.")
        # For 18+ any guardian fields supplied are ignored, not stored
        # (data minimisation).

    is_minor = age_band == AGE_BAND_13_17
    account_status = "pending_guardian" if is_minor else "pending"
    guardian_status = (
        "pending" if is_minor
        else "not_required" if age_band == AGE_BAND_18_PLUS
        else "not_assessed"
    )
    raw_token, token_hash = create_one_time_token()
    guardian_raw_token = guardian_token_hash = guardian_code = None
    guardian_code_hash = None
    if is_minor:
        guardian_raw_token, guardian_token_hash = create_one_time_token()
        guardian_code = create_guardian_code()
        guardian_code_hash = hash_guardian_code(clean_guardian_email, guardian_code)
    with connection() as conn:
        _rate_limit("register", email, limit=5)
        _enforce_pilot_cap(conn)
        # Column-tolerant insert: migration 041 columns are only referenced
        # once they exist (the app role may lack CREATE/ALTER, so an owner
        # must apply 040). Until then core registration still succeeds and
        # the result flags registration_profile_stored=False so the student
        # can complete the profile after the migration lands.
        student_columns = table_columns(conn, "students")["students"]
        columns_known = bool(student_columns)
        insert_columns = ["email", "username", "display_name", "class_level",
                          "password_hash", "account_status",
                          "profile_visibility", "marketing_opt_in"]
        insert_values = [email, username, display_name, class_level,
                         password_hash, account_status, "private", False]
        if birth_year_month is not None and (
                not columns_known or "birth_year_month" in student_columns):
            insert_columns += [
                "birth_year_month", "age_band", "guardian_name",
                "guardian_relationship", "guardian_email",
                "guardian_consent_status", "guardian_notice_version"]
            insert_values += [
                birth_year_month, age_band, clean_guardian_name,
                clean_relationship, clean_guardian_email, guardian_status,
                _guardian_notice_version() if is_minor else None]
        elif profile and profile["birth_year_month"] and \
                "birth_year_month" in student_columns:
            # DOB collected for the profile; no guardian gate is applied
            # (owner decision 2026-12-22), so age_band stays NULL.
            insert_columns.append("birth_year_month")
            insert_values.append(profile["birth_year_month"])
        # Optional upscale fields (migration 042): validated, stored
        # only where columns exist; never block registration.
        from upscale import UPSCALE_COLUMNS, validate_upscale_profile
        upscale_values = validate_upscale_profile({
            "state": state, "weak_subjects": weak_subjects,
            "target_exam": target_exam,
            "target_exam_year": target_exam_year,
            "referral_source": referral_source})
        for column in UPSCALE_COLUMNS:
            if column in student_columns and upscale_values.get(column) is not None:
                insert_columns.append(column)
                insert_values.append(upscale_values[column])
        registration_profile_stored = False
        if profile:
            from registration_profile import PROFILE_COLUMNS
            stored = [c for c in PROFILE_COLUMNS if c in student_columns]
            registration_profile_stored = len(stored) == len(PROFILE_COLUMNS)
            for column in stored:
                insert_columns.append(column)
                insert_values.append(profile[column])
            from registration_profile import SYNC_COLUMNS
            for source, alias in SYNC_COLUMNS.items():
                if alias in student_columns and alias not in insert_columns:
                    insert_columns.append(alias)
                    insert_values.append(profile[source])
        placeholders = ",".join(["%s"] * len(insert_columns))
        try:
            student = conn.execute(
                f"""INSERT INTO students({",".join(insert_columns)})
                   VALUES ({placeholders})
                   RETURNING id,email,username,display_name,class_level""",
                tuple(insert_values),
            ).fetchone()
        except Exception as exc:
            # Do not leak which identifier already exists.
            if getattr(exc, "sqlstate", None) == "23505":
                raise IdentityError("We could not create that account - check your details, or sign in if you already have one.") from None
            raise
        conn.execute(
            """INSERT INTO identity_tokens(student_id,purpose,token_hash,expires_at)
               VALUES (%s,'verify_email',%s,now() + interval '24 hours')""",
            (student["id"], token_hash),
        )
        if is_minor:
            conn.execute(
                """INSERT INTO identity_tokens(student_id,purpose,token_hash,code_hash,expires_at)
                   VALUES (%s,'guardian_consent',%s,%s,now() + interval '7 days')""",
                (student["id"], guardian_token_hash, guardian_code_hash),
            )
        conn.execute(
            """INSERT INTO student_consent_records(student_id,consent_type,policy_version,granted,metadata)
               VALUES (%s,'privacy_notice',%s,true,%s),(%s,'terms_of_service',%s,true,'{}'::jsonb)""",
            (student["id"], os.environ.get("PRIVACY_NOTICE_VERSION", "draft-1"),
             Jsonb({"age_band": age_band, "manual_age_review": manual_age_review}),
             student["id"], os.environ.get("TERMS_VERSION", "draft-1")),
        )
        if is_minor:
            conn.execute(
                """INSERT INTO student_consent_records(student_id,consent_type,policy_version,granted,metadata)
                   VALUES (%s,'guardian_consent',%s,false,%s)""",
                (student["id"], _guardian_notice_version(),
                 Jsonb({"event": "invited", "method": "email_link_declaration"})),
            )
    return {
        "student": dict(student),
        "verification_token": raw_token,
        "guardian_token": guardian_raw_token,
        "guardian_code": guardian_code,
        "guardian_email": clean_guardian_email,
        "age_band": age_band,
        "account_status": account_status,
        "gender": profile["gender"] if profile else None,
        "help_bot_avatar": profile["help_bot_avatar"] if profile else None,
        "registration_profile_stored": registration_profile_stored,
        "tech_level": profile.get("tech_level") if profile else None,
    }

def verify_student_email(raw_token):
    if not isinstance(raw_token, str) or not 32 <= len(raw_token) <= 200:
        raise IdentityError("This verification link is invalid or has expired - request a fresh one and we will get you learning.")
    token_hash = _digest(raw_token)
    with connection() as conn:
        token = conn.execute(
            """SELECT t.id,t.student_id,t.purpose,s.is_synthetic_qa,s.synthetic_qa_expires_at
               FROM identity_tokens t JOIN students s ON s.id=t.student_id
               WHERE t.token_hash=%s
                 AND t.purpose IN ('verify_email','verify_qa_email')
                 AND t.consumed_at IS NULL AND t.expires_at > now()
                 AND ((t.purpose='verify_email' AND s.is_synthetic_qa=false)
                   OR (t.purpose='verify_qa_email' AND s.is_synthetic_qa=true
                       AND s.synthetic_qa_expires_at > now()))
               FOR UPDATE OF t,s""", (token_hash,)
        ).fetchone()
        if not token:
            raise IdentityError("This verification link is invalid or has expired - request a fresh one and we will get you learning.")
        conn.execute("UPDATE identity_tokens SET consumed_at=now() WHERE id=%s", (token["id"],))
        # A minor awaiting guardian consent stays locked in pending_guardian:
        # verifying the student's own email never activates them. Activation
        # happens only when guardian_consent_status is granted/not_required
        # (or legacy not_assessed / synthetic QA, which have no guardian step).
        conn.execute(
            """UPDATE students SET email_verified_at=now(),
                      account_status=CASE
                        WHEN guardian_consent_status='pending' THEN 'pending_guardian'
                        WHEN account_status='pending' THEN 'active'
                        ELSE account_status END,
                      updated_at=now()
               WHERE id=%s AND account_status IN ('pending','pending_guardian')""",
            (token["student_id"],),
        )
    return True


def login_student(email, password):
    try:
        email = normalise_email(email)
    except ValueError:
        email = "invalid"
    with connection() as conn:
        _rate_limit("login", email, limit=8)
        student = conn.execute(
            """SELECT id,password_hash,account_status,guardian_consent_status FROM students
               WHERE lower(email)=%s
                 AND (is_synthetic_qa=false OR synthetic_qa_expires_at > now())""", (email,)
        ).fetchone()
        # Constant-work fallback reduces account-enumeration timing differences.
        if not student:
            verify_password("scrypt:32768:8:1$invalid$invalid", password or "")
            raise IdentityError("Email or password is incorrect - check them and try again.")
        if not verify_password(student["password_hash"], password):
            raise IdentityError("Email or password is incorrect - check them and try again.")
        if student["account_status"] != "active":
            raise IdentityError("Email or password is incorrect - check them and try again.")
        # Defence in depth: even if account_status were wrong, a minor whose
        # guardian consent is pending/denied/withdrawn can never log in.
        if student.get("guardian_consent_status") in ("pending", "denied", "withdrawn"):
            raise IdentityError("Email or password is incorrect - check them and try again.")
        session_id = secrets.token_urlsafe(32)
        csrf_token = secrets.token_urlsafe(32)
        conn.execute(
            """UPDATE student_sessions SET revoked_at=now()
               WHERE student_id=%s AND revoked_at IS NULL""", (student["id"],)
        )
        conn.execute(
            """INSERT INTO student_sessions(student_id,session_id_hash,csrf_token_hash,expires_at)
               VALUES (%s,%s,%s,now() + interval '12 hours')""",
            (student["id"], hash_session_id(session_id), _digest(csrf_token)),
        )
        conn.execute("UPDATE students SET last_login_at=now() WHERE id=%s", (student["id"],))
        return {"session_id": session_id, "csrf_token": csrf_token, "student_id": str(student["id"])}


def authenticate_session(session_id):
    if not isinstance(session_id, str) or not 32 <= len(session_id) <= 200:
        return None
    with connection() as conn:
        row = conn.execute(
            """SELECT s.id AS student_id,s.email,s.username,s.display_name,s.class_level,
                      s.is_synthetic_qa,s.synthetic_qa_expires_at,
                      ss.csrf_token_hash,ss.id AS session_row_id
               FROM student_sessions ss JOIN students s ON s.id=ss.student_id
               WHERE ss.session_id_hash=%s AND ss.revoked_at IS NULL
                 AND ss.expires_at > now() AND s.account_status='active'
                 AND s.guardian_consent_status NOT IN ('pending','denied','withdrawn')
                 AND s.email_verified_at IS NOT NULL
                 AND (s.is_synthetic_qa=false OR s.synthetic_qa_expires_at > now())""",
            (hash_session_id(session_id),),
        ).fetchone()
        if row:
            conn.execute("UPDATE student_sessions SET last_seen_at=now() WHERE id=%s",
                         (row["session_row_id"],))
        return dict(row) if row else None


def validate_csrf(session, csrf_token):
    return bool(
        session and isinstance(csrf_token, str) and
        hmac.compare_digest(session["csrf_token_hash"], _digest(csrf_token))
    )


def logout_student(session_id):
    if not isinstance(session_id, str) or not session_id:
        return
    with connection() as conn:
        conn.execute(
            "UPDATE student_sessions SET revoked_at=now() WHERE session_id_hash=%s AND revoked_at IS NULL",
            (hash_session_id(session_id),),
        )


def request_password_reset(email):
    try:
        email = normalise_email(email)
    except ValueError:
        email = "invalid"
    raw_token = None
    with connection() as conn:
        _rate_limit("password_reset", email, limit=5)
        student = conn.execute(
            "SELECT id FROM students WHERE lower(email)=%s AND account_status='active' AND is_synthetic_qa=false",
            (email,),
        ).fetchone()
        if student:
            raw_token, token_hash = create_one_time_token()
            conn.execute(
                """UPDATE identity_tokens SET consumed_at=now()
                   WHERE student_id=%s AND purpose='reset_student_password' AND consumed_at IS NULL""",
                (student["id"],),
            )
            conn.execute(
                """INSERT INTO identity_tokens(student_id,purpose,token_hash,expires_at)
                   VALUES (%s,'reset_student_password',%s,now() + interval '30 minutes')""",
                (student["id"], token_hash),
            )
    # Caller always returns the same public response; only deliver if token exists.
    return raw_token


def reset_student_password(raw_token, new_password):
    password_hash = hash_password(new_password)
    if not isinstance(raw_token, str) or not 32 <= len(raw_token) <= 200:
        raise IdentityError("This reset link is invalid or has expired - request a fresh one.")
    with connection() as conn:
        token = conn.execute(
            """SELECT id,student_id FROM identity_tokens
               WHERE token_hash=%s AND purpose='reset_student_password'
                 AND consumed_at IS NULL AND expires_at > now() FOR UPDATE""",
            (_digest(raw_token),),
        ).fetchone()
        if not token:
            raise IdentityError("This reset link is invalid or has expired - request a fresh one.")
        conn.execute("UPDATE identity_tokens SET consumed_at=now() WHERE id=%s", (token["id"],))
        conn.execute("UPDATE students SET password_hash=%s,updated_at=now() WHERE id=%s",
                     (password_hash, token["student_id"]))
        conn.execute("UPDATE student_sessions SET revoked_at=now() WHERE student_id=%s AND revoked_at IS NULL",
                     (token["student_id"],))
    return True



def provision_synthetic_qa_student():
    """Create one short-lived synthetic identity without writing consent records."""
    if (
        os.environ.get("APP_ENV", "").strip().lower() != "staging"
        or os.environ.get("STAGING_QA_IDENTITY_ENABLED", "").strip().lower() not in {"1", "true", "yes", "on"}
        or os.environ.get("STUDENT_REGISTRATION_ENABLED", "").strip().lower() in {"1", "true", "yes", "on"}
    ):
        raise IdentityError("Synthetic QA provisioning is unavailable.")
    email = normalise_email(os.environ.get("STAGING_QA_EMAIL", ""))
    username = "qa_" + secrets.token_hex(8)
    temporary_password = secrets.token_urlsafe(24)
    password_hash = hash_password(temporary_password)
    raw_token, token_hash = create_one_time_token()
    with connection() as conn:
        _rate_limit("synthetic_qa_provision", email, limit=1)
        try:
            student = conn.execute(
                """INSERT INTO students(
                       email,username,display_name,class_level,password_hash,
                       account_status,profile_visibility,marketing_opt_in,
                       is_synthetic_qa,synthetic_qa_expires_at
                   )
                   VALUES (%s,%s,'Synthetic QA Student','SS1',%s,
                           'pending','private',false,true,now()+interval '24 hours')
                   RETURNING id,email,username,display_name,class_level,synthetic_qa_expires_at""",
                (email, username, password_hash),
            ).fetchone()
        except Exception as exc:
            if getattr(exc, "sqlstate", None) == "23505":
                raise IdentityError("A synthetic QA identity already exists or the configured mailbox is in use.") from None
            raise
        conn.execute(
            """INSERT INTO identity_tokens(student_id,purpose,token_hash,expires_at)
               VALUES (%s,'verify_qa_email',%s,now()+interval '30 minutes')""",
            (student["id"], token_hash),
        )
    return {
        "student": dict(student),
        "verification_token": raw_token,
        "temporary_password": temporary_password,
    }


def current_synthetic_qa_student():
    """Return the single pending/active synthetic QA identity, if any."""
    with connection() as conn:
        row = conn.execute(
            """SELECT id,account_status,synthetic_qa_expires_at FROM students
               WHERE is_synthetic_qa=true AND account_status IN ('pending','active')
               ORDER BY created_at DESC LIMIT 1"""
        ).fetchone()
    return dict(row) if row else None

def verify_synthetic_qa_student(student_id):
    """Staging bypass: mark a pending synthetic QA identity email-verified.

    Only an unexpired, explicitly synthetic, still-pending identity can be
    verified this way; real students are never affected.
    """
    with connection() as conn:
        student = conn.execute(
            """SELECT id FROM students
               WHERE id=%s AND is_synthetic_qa=true
                 AND account_status='pending'
                 AND synthetic_qa_expires_at > now()
               FOR UPDATE""",
            (student_id,),
        ).fetchone()
        if not student:
            raise IdentityError("Pending synthetic QA identity was not found.")
        conn.execute(
            """UPDATE identity_tokens SET consumed_at=now()
               WHERE student_id=%s AND consumed_at IS NULL
                 AND purpose IN ('verify_email','verify_qa_email')""",
            (student_id,),
        )
        conn.execute(
            """UPDATE students SET email_verified_at=now(),account_status='active',
                      updated_at=now()
               WHERE id=%s AND is_synthetic_qa=true AND account_status='pending'""",
            (student_id,),
        )
    return True


def revoke_synthetic_qa_student(student_id):
    """Revoke an explicitly marked QA identity and all its sessions/tokens."""
    with connection() as conn:
        student = conn.execute(
            """SELECT id FROM students
               WHERE id=%s AND is_synthetic_qa=true
               FOR UPDATE""",
            (student_id,),
        ).fetchone()
        if not student:
            raise IdentityError("Synthetic QA identity was not found.")
        conn.execute(
            "UPDATE student_sessions SET revoked_at=now() WHERE student_id=%s AND revoked_at IS NULL",
            (student_id,),
        )
        conn.execute(
            "UPDATE identity_tokens SET consumed_at=now() WHERE student_id=%s AND consumed_at IS NULL",
            (student_id,),
        )
        conn.execute(
            """UPDATE students SET account_status='closed',email=NULL,email_verified_at=NULL,
                      updated_at=now()
               WHERE id=%s AND is_synthetic_qa=true""",
            (student_id,),
        )
    return True


def expire_synthetic_qa_students():
    """Close expired QA identities and revoke all associated credentials."""
    with connection() as conn:
        rows = conn.execute(
            """SELECT id FROM students
               WHERE is_synthetic_qa=true AND synthetic_qa_expires_at<=now()
                 AND account_status IN ('pending','active')
               FOR UPDATE"""
        ).fetchall()
        ids = [row["id"] for row in rows]
        if not ids:
            return 0
        conn.execute(
            "UPDATE student_sessions SET revoked_at=now() WHERE student_id=ANY(%s) AND revoked_at IS NULL",
            (ids,),
        )
        conn.execute(
            "UPDATE identity_tokens SET consumed_at=now() WHERE student_id=ANY(%s) AND consumed_at IS NULL",
            (ids,),
        )
        conn.execute(
            """UPDATE students SET account_status='closed',email=NULL,email_verified_at=NULL,
                      updated_at=now()
               WHERE id=ANY(%s) AND is_synthetic_qa=true""",
            (ids,),
        )
    return len(ids)


# --- Guardian consent (13-17) ------------------------------------------------
# Email-link + declaration baseline: this proves control of the guardian
# mailbox, not real-world parenthood (residual risk, plan section 6).

def _valid_raw_token(raw_token):
    return isinstance(raw_token, str) and 32 <= len(raw_token) <= 200


def _minimised_metadata(metadata):
    """Keep only bounded, non-identifying decision metadata for evidence."""
    clean = {}
    if isinstance(metadata, dict):
        for key in ("method", "declaration_accepted", "marketing_opt_in",
                    "actor", "reason"):
            value = metadata.get(key)
            if isinstance(value, bool):
                clean[key] = value
            elif isinstance(value, str) and value.strip():
                clean[key] = value.strip()[:200]
    return clean


def guardian_consent_decision(raw_token, granted, notice_version=None,
                              metadata=None):
    """Consume a guardian_consent token and record grant/deny evidence.

    Grant activates the account only if the student's email is already
    verified; otherwise it returns to pending until verification. Deny locks
    the account (suspended) and revokes any sessions/tokens. On grant a
    guardian_withdraw token is issued so consent can be withdrawn later.
    """
    if not _valid_raw_token(raw_token) or not isinstance(granted, bool):
        raise IdentityError("This guardian consent link is invalid or has expired.")
    return _guardian_decision_by_token_hash(
        _digest(raw_token), granted, notice_version=notice_version,
        metadata=metadata)


def _guardian_decision_by_token_hash(token_hash, granted, notice_version=None,
                                     metadata=None):
    if not isinstance(granted, bool):
        raise IdentityError("This guardian consent link is invalid or has expired.")
    version = notice_version or _guardian_notice_version()
    withdraw_raw = withdraw_hash = None
    if granted:
        withdraw_raw, withdraw_hash = create_one_time_token()
    with connection() as conn:
        token = conn.execute(
            """SELECT t.id,t.student_id,s.email_verified_at,s.guardian_email,
                      s.display_name,s.class_level
               FROM identity_tokens t JOIN students s ON s.id=t.student_id
               WHERE t.token_hash=%s AND t.purpose='guardian_consent'
                 AND t.consumed_at IS NULL AND t.expires_at > now()
                 AND s.is_synthetic_qa=false
                 AND s.account_status='pending_guardian'
                 AND s.guardian_consent_status='pending'
               FOR UPDATE OF t,s""", (token_hash,),
        ).fetchone()
        if not token:
            raise IdentityError("This guardian consent link is invalid or has expired.")
        conn.execute("UPDATE identity_tokens SET consumed_at=now() WHERE id=%s",
                     (token["id"],))
        evidence = _minimised_metadata(metadata)
        evidence.setdefault("method", "email_link_declaration")
        evidence["event"] = "granted" if granted else "denied"
        conn.execute(
            """INSERT INTO student_consent_records(student_id,consent_type,policy_version,granted,metadata)
               VALUES (%s,'guardian_consent',%s,%s,%s)""",
            (token["student_id"], version, granted, Jsonb(evidence)),
        )
        if granted:
            conn.execute(
                """UPDATE students SET guardian_consent_status='granted',
                          guardian_consent_at=now(),
                          guardian_consent_method=%s,
                          guardian_notice_version=%s,
                          account_status=CASE WHEN email_verified_at IS NOT NULL
                                              THEN 'active' ELSE 'pending' END,
                          updated_at=now()
                   WHERE id=%s AND account_status='pending_guardian'""",
                (evidence.get("method", "email_link_declaration"), version, token["student_id"]),
            )
            conn.execute(
                """INSERT INTO identity_tokens(student_id,purpose,token_hash,expires_at)
                   VALUES (%s,'guardian_withdraw',%s,now() + interval '365 days')""",
                (token["student_id"], withdraw_hash),
            )
            status = "active" if token["email_verified_at"] else "pending"
        else:
            conn.execute(
                """UPDATE students SET guardian_consent_status='denied',
                          guardian_notice_version=%s,account_status='suspended',
                          updated_at=now()
                   WHERE id=%s AND account_status='pending_guardian'""",
                (version, token["student_id"]),
            )
            conn.execute(
                """UPDATE student_sessions SET revoked_at=now()
                   WHERE student_id=%s AND revoked_at IS NULL""",
                (token["student_id"],),
            )
            conn.execute(
                """UPDATE identity_tokens SET consumed_at=now()
                   WHERE student_id=%s AND consumed_at IS NULL""",
                (token["student_id"],),
            )
            status = "suspended"
    return {
        "granted": granted,
        "account_status": status,
        "guardian_email": token["guardian_email"],
        "display_name": token["display_name"],
        "class_level": token["class_level"],
        "withdraw_token": withdraw_raw,
    }


def guardian_consent_decision_by_code(guardian_email, code, granted,
                                      notice_version=None, metadata=None):
    """Grant/deny using guardian email + 8-char code (link alternative).

    Rate-limited per guardian mailbox; every failure is the same generic
    error so pending accounts/codes cannot be probed. Consumes the same
    one-time token row as the link flow, so link and code cannot both be used.
    """
    generic = "That email and code do not match a pending approval, or the code has expired."
    if not isinstance(granted, bool):
        raise IdentityError(generic)
    try:
        email = normalise_email(guardian_email)
    except ValueError:
        email = "invalid"
    clean_code = normalise_guardian_code(code)
    with connection() as conn:
        _rate_limit("guardian_code", email, limit=5)
    if email == "invalid" or clean_code is None:
        raise IdentityError(generic)
    with connection() as conn:
        row = conn.execute(
            """SELECT t.token_hash FROM identity_tokens t
               JOIN students s ON s.id=t.student_id
               WHERE t.code_hash=%s AND t.purpose='guardian_consent'
                 AND t.consumed_at IS NULL AND t.expires_at > now()
                 AND lower(s.guardian_email)=%s
                 AND s.is_synthetic_qa=false
                 AND s.account_status='pending_guardian'
                 AND s.guardian_consent_status='pending'""",
            (hash_guardian_code(email, clean_code), email),
        ).fetchone()
    if not row:
        raise IdentityError(generic)
    # token_hash is the stored digest; decision() digests its input, so pass
    # through a lookup by digest instead: temporarily reuse by monkey-free path
    return _guardian_decision_by_token_hash(
        row["token_hash"], granted, notice_version=notice_version,
        metadata={**(metadata or {}), "method": "email_code_declaration"})


def _apply_guardian_withdrawal(conn, student_id, version, evidence):
    conn.execute(
        """INSERT INTO student_consent_records(student_id,consent_type,policy_version,granted,withdrawn_at,metadata)
           VALUES (%s,'guardian_consent',%s,false,now(),%s)""",
        (student_id, version, Jsonb(evidence)),
    )
    conn.execute(
        """UPDATE students SET guardian_consent_status='withdrawn',
                  account_status='suspended',updated_at=now()
           WHERE id=%s AND is_synthetic_qa=false
             AND guardian_consent_status IN ('pending','granted')""",
        (student_id,),
    )
    conn.execute(
        """UPDATE student_sessions SET revoked_at=now()
           WHERE student_id=%s AND revoked_at IS NULL""", (student_id,))
    conn.execute(
        """UPDATE identity_tokens SET consumed_at=now()
           WHERE student_id=%s AND consumed_at IS NULL""", (student_id,))


def withdraw_guardian_consent(raw_token, metadata=None):
    """Withdraw consent via the guardian_withdraw link; locks the account."""
    if not _valid_raw_token(raw_token):
        raise IdentityError("This guardian consent link is invalid or has expired.")
    with connection() as conn:
        token = conn.execute(
            """SELECT t.id,t.student_id,s.guardian_email,s.guardian_notice_version,
                      s.display_name,s.class_level
               FROM identity_tokens t JOIN students s ON s.id=t.student_id
               WHERE t.token_hash=%s AND t.purpose='guardian_withdraw'
                 AND t.consumed_at IS NULL AND t.expires_at > now()
                 AND s.is_synthetic_qa=false
                 AND s.guardian_consent_status='granted'
               FOR UPDATE OF t,s""", (_digest(raw_token),),
        ).fetchone()
        if not token:
            raise IdentityError("This guardian consent link is invalid or has expired.")
        conn.execute("UPDATE identity_tokens SET consumed_at=now() WHERE id=%s",
                     (token["id"],))
        evidence = _minimised_metadata(metadata)
        evidence.setdefault("method", "email_link_declaration")
        evidence["event"] = "withdrawn"
        _apply_guardian_withdrawal(
            conn, token["student_id"],
            token["guardian_notice_version"] or _guardian_notice_version(),
            evidence)
    return {
        "withdrawn": True,
        "account_status": "suspended",
        "guardian_email": token["guardian_email"],
        "display_name": token["display_name"],
        "class_level": token["class_level"],
    }


def withdraw_guardian_consent_by_admin(student_id, reason):
    """Admin-recorded withdrawal/lock (e.g. safeguarding request by phone)."""
    reason = " ".join(str(reason or "").split())[:200]
    if not reason:
        raise ValueError("A reason is required.")
    with connection() as conn:
        student = conn.execute(
            """SELECT id,guardian_notice_version FROM students
               WHERE id=%s AND is_synthetic_qa=false
                 AND guardian_consent_status IN ('pending','granted')
               FOR UPDATE""", (student_id,),
        ).fetchone()
        if not student:
            raise IdentityError("Guardian consent record was not found.")
        _apply_guardian_withdrawal(
            conn, student_id,
            student["guardian_notice_version"] or _guardian_notice_version(),
            {"event": "withdrawn", "actor": "admin", "reason": reason})
    return True


def resend_guardian_invite(student_email):
    """Issue a fresh guardian invite for a pending_guardian account.

    Returns delivery details or None; callers must respond generically so
    account existence is not revealed. Rate-limited per student email.
    """
    try:
        email = normalise_email(student_email)
    except ValueError:
        email = "invalid"
    with connection() as conn:
        _rate_limit("guardian_resend", email, limit=3)
        student = conn.execute(
            """SELECT id,guardian_email,display_name,class_level FROM students
               WHERE lower(email)=%s AND is_synthetic_qa=false
                 AND account_status='pending_guardian'
                 AND guardian_consent_status='pending'
                 AND guardian_email IS NOT NULL
               FOR UPDATE""", (email,),
        ).fetchone()
        if not student:
            return None
        conn.execute(
            """UPDATE identity_tokens SET consumed_at=now()
               WHERE student_id=%s AND purpose='guardian_consent'
                 AND consumed_at IS NULL""", (student["id"],),
        )
        raw_token, token_hash = create_one_time_token()
        code = create_guardian_code()
        conn.execute(
            """INSERT INTO identity_tokens(student_id,purpose,token_hash,code_hash,expires_at)
               VALUES (%s,'guardian_consent',%s,%s,now() + interval '7 days')""",
            (student["id"], token_hash,
             hash_guardian_code(student["guardian_email"], code)),
        )
    return {
        "guardian_email": student["guardian_email"],
        "guardian_token": raw_token,
        "guardian_code": code,
        "display_name": student["display_name"],
        "class_level": student["class_level"],
    }


def expire_pending_guardian():
    """Anonymise stale pending-guardian and denied/withdrawn accounts.

    Pending-guardian accounts older than 14 days, and denied/withdrawn
    accounts locked for more than 14 days, are anonymised (identifiers and
    guardian details cleared, credentials revoked). Consent evidence rows are
    retained against the now-anonymous student id. Returns the count.
    """
    with connection() as conn:
        rows = conn.execute(
            """SELECT id FROM students
               WHERE is_synthetic_qa=false AND (
                 (account_status='pending_guardian'
                    AND created_at < now() - interval '14 days')
                 OR (guardian_consent_status IN ('denied','withdrawn')
                    AND account_status='suspended'
                    AND updated_at < now() - interval '14 days')
               )
               FOR UPDATE"""
        ).fetchall()
        ids = [row["id"] for row in rows]
        if not ids:
            return 0
        conn.execute(
            "UPDATE student_sessions SET revoked_at=now() WHERE student_id=ANY(%s) AND revoked_at IS NULL",
            (ids,),
        )
        conn.execute(
            "UPDATE identity_tokens SET consumed_at=now() WHERE student_id=ANY(%s) AND consumed_at IS NULL",
            (ids,),
        )
        # Also clear migration-041 profile fields when those columns exist.
        from registration_profile import PROFILE_COLUMNS
        known = table_columns(conn, "students")["students"]
        clear_profile = "".join(
            f",{column}=NULL" for column in PROFILE_COLUMNS if column in known)
        conn.execute(
            f"""UPDATE students SET account_status='closed',email=NULL,username=NULL,
                      display_name='Former student',password_hash=NULL,
                      email_verified_at=NULL,bio=NULL,profile_photo_key=NULL,
                      birth_year_month=NULL,age_band=NULL,guardian_name=NULL,
                      guardian_relationship=NULL,guardian_email=NULL{clear_profile},
                      updated_at=now()
               WHERE id=ANY(%s) AND is_synthetic_qa=false""",
            (ids,),
        )
    return len(ids)
