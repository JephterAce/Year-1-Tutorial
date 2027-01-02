"""Isolated Flask API for the senior-secondary learning platform.

Without DATABASE_URL this serves clearly-labelled demo catalogue data.
With DATABASE_URL it enables the database-backed student, assessment,
admin-review, payment-webhook and protected-media routes. Provider credentials
and production infrastructure remain explicit deployment prerequisites.
"""
import os
from decimal import Decimal
from uuid import UUID

from flask import Flask, jsonify, request, send_from_directory, Response, stream_with_context, redirect

app = Flask(__name__)
app.config["JSON_SORT_KEYS"] = False
# 512 KB profile-photo cap (profile_photo.py) plus multipart overhead.
app.config["MAX_CONTENT_LENGTH"] = 640 * 1024


def _secure_cookie():
    """Require Secure cookies in staging and production deployments."""
    return os.environ.get("APP_ENV", "development").strip().lower() in {"staging", "production"}

DEMO_CATALOGUE = [
    {"subject": "English Language", "title": "Reading comprehension and inference", "term": "Term allocation pending", "demo": True},
    {"subject": "General Mathematics", "title": "Quadratic equations", "term": "Term allocation pending", "demo": True},
    {"subject": "Biology", "title": "Cell structure and organisation", "term": "Term allocation pending", "demo": True},
    {"subject": "Chemistry", "title": "Atomic structure", "term": "Term allocation pending", "demo": True},
    {"subject": "Physics", "title": "Motion and linear kinematics", "term": "Term allocation pending", "demo": True},
    {"subject": "Further Mathematics", "title": "Functions and mappings", "term": "Term allocation pending", "demo": True},
]


def serialise_topic(row):
    result = dict(row)
    for key, value in result.items():
        if isinstance(value, (UUID, Decimal)):
            result[key] = str(value) if isinstance(value, UUID) else int(value)
    return result


@app.get("/health")
def health():
    if not os.environ.get("DATABASE_URL"):
        return jsonify({"status": "ok", "service": "secondary-school-api", "mode": "demo"})
    import time as _time
    _hc = globals().setdefault("_HEALTH_CACHE", {})
    if _time.monotonic() - _hc.get("at", 0) >= 60:
        from database import database_ready
        _hc.update(ok=bool(database_ready()), at=_time.monotonic())
    if not _hc.get("ok"):
        return jsonify({"status": "degraded", "service": "secondary-school-api", "database": "unavailable"}), 503
    return jsonify({"status": "ok", "service": "secondary-school-api", "mode": "database"})


@app.get("/api/v1/catalogue")
def catalogue():
    class_level = request.args.get("class")
    subject_slug = request.args.get("subject")
    term_raw = request.args.get("term")
    search = request.args.get("q", "").strip()[:100] or None

    if class_level and class_level not in ("JSS1","JSS2","JSS3","SS1", "SS2", "SS3"):
        return jsonify({"error": "invalid_class", "message": "Choose your class: JSS1-JSS3 or SS1-SS3, so we show you the right topics."}), 400
    term_number = None
    if term_raw:
        try:
            term_number = int(term_raw)
        except ValueError:
            return jsonify({"error": "invalid_term", "message": "Choose Term 1, 2 or 3 - just pick the one you are in now."}), 400
        if term_number not in (1, 2, 3):
            return jsonify({"error": "invalid_term", "message": "Choose Term 1, 2 or 3 - just pick the one you are in now."}), 400

    if not os.environ.get("DATABASE_URL"):
        items = DEMO_CATALOGUE
        # Demo topics are deliberately not assigned to a class; class mapping requires curriculum verification.
        if subject_slug:
            items = [x for x in items if x["subject"].lower().replace(" ", "-") == subject_slug]
        if search:
            items = [x for x in items if search.lower() in (x["title"] + " " + x["subject"]).lower()]
        return jsonify({
            "items": items,
            "is_demo": True,
            "notice": "Illustrative sample data; not a verified curriculum or published lesson catalogue.",
        })

    try:
        from database import list_published_topics
        rows = list_published_topics(class_level, subject_slug, term_number, search)
        return jsonify({"items": [serialise_topic(row) for row in rows], "is_demo": False})
    except Exception:
        app.logger.exception("Catalogue query failed")
        return jsonify({"error": "catalogue_unavailable", "message": "Our topic list is temporarily unavailable - please try again in a moment."}), 503


@app.post("/api/v1/webhooks/paystack")
def paystack_webhook():
    """Public provider callback; authenticates raw body and verifies transaction."""
    from paystack_webhooks import PaystackWebhookError
    from payments import PaymentProcessingError, process_paystack_charge_success

    signature = request.headers.get("x-paystack-signature", "")
    raw_body = request.get_data(cache=False, as_text=False)
    try:
        result = process_paystack_charge_success(raw_body, signature)
        return jsonify({"received": True, "payment": result}), 200
    except PaystackWebhookError:
        return jsonify({"error": "invalid_webhook"}), 400
    except PaymentProcessingError:
        app.logger.exception("Paystack payment could not be safely fulfilled")
        return jsonify({"error": "payment_processing_unavailable"}), 503
    except Exception:
        app.logger.exception("Unexpected Paystack webhook failure")
        return jsonify({"error": "webhook_unavailable"}), 503


# Shared Think Tank features (day/night, notification centre, search,
# bookmarks, Continue Learning, weak-topic coach) live in
# frontend/think-tank-features.{css,js} and are injected into every HTML
# page here, so no page template needs its own copy of the toolbar.
_FEATURES_HEAD = (
    '<link rel="icon" type="image/png" href="/favicon.png">'
    "<script>(function(){try{var t=localStorage.getItem('tt-theme');"
    "if(t!=='dark'&&t!=='light'){t=window.matchMedia&&"
    "matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light';}"
    "document.documentElement.dataset.theme=t;"
    "document.documentElement.classList.add('tt-'+t);"
    "document.documentElement.style.colorScheme=t;}catch(e){}})();</script>"
    '<link rel="stylesheet" href="/assets/think-tank-features.css">'
)
_FEATURES_BODY = '<script src="/assets/think-tank-features.js" defer></script>'


@app.after_request
def inject_shared_features(response):
    if response.status_code == 200 and response.mimetype == "text/html":
        # send_from_directory streams files (direct passthrough); load the
        # page so the shared toolbar can be injected before it is sent.
        response.direct_passthrough = False
        html = response.get_data(as_text=True)
        if "think-tank-features" not in html and "</head>" in html:
            html = html.replace("</head>", _FEATURES_HEAD + "</head>", 1)
            if "</body>" in html:
                html = html.replace("</body>", _FEATURES_BODY + "</body>", 1)
            else:
                html += _FEATURES_BODY
            response.set_data(html)
    return response


@app.after_request
def security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    if request.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    if _secure_cookie():
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response


@app.errorhandler(404)
def not_found(_error):
    return jsonify({"error": "not_found", "message": "The requested resource was not found."}), 404



def _feature_enabled(name):
    value = os.environ.get(name)
    if value is not None:
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return os.environ.get("APP_ENV", "development").strip().lower() not in {"staging", "production"}


def _guardian_consent_enabled():
    """Guardian flow ships dark: explicit opt-in only, in every environment.

    Unlike _feature_enabled there is no development default, so the flow can
    never turn itself on. Registration keeps its own separate gate.
    """
    return os.environ.get("GUARDIAN_CONSENT_ENABLED", "").strip().lower() in {
        "1", "true", "yes", "on"}

@app.errorhandler(500)
def internal_error(_error):
    return jsonify({"error": "internal_error", "message": "An unexpected error occurred."}), 500



@app.post("/api/v1/auth/register")
def register():
    if not _feature_enabled("STUDENT_REGISTRATION_ENABLED"):
        return jsonify({"error":"registration_temporarily_disabled"}),503
    from identity_service import register_student, IdentityError
    from identity_email import send_identity_link, send_guardian_invite
    data = request.get_json(silent=True) or {}
    if data.get("accept_terms") is not True or data.get("accept_privacy") is not True:
        return jsonify({"error": "consent_required"}), 400
    # Owner decision 2026-12-22: no 18+ limit and no guardian approval gate.
    # Students register and activate on email verification. The guardian
    # flow stays in the code dormant behind GUARDIAN_CONSENT_ENABLED
    # (default off); only if it is explicitly switched on does the age
    # screen/guardian step apply again.
    guardian_on = _guardian_consent_enabled()
    # Registration collects full name, email, gender, DOB/age, class and
    # school (phone + parent email optional). Display name defaults to the
    # full name. DOB also supplies the guardian birth month if that dormant
    # flow is ever switched on; age alone cannot drive the guardian screen.
    date_of_birth = data.get("date_of_birth") or data.get("dob")
    birth_year_month = data.get("birth_year_month")
    if guardian_on and not birth_year_month and isinstance(date_of_birth, str) \
            and len(date_of_birth) >= 7:
        birth_year_month = date_of_birth[:7]
    if guardian_on and not birth_year_month:
        return jsonify({"error": "birth_year_month_required"}), 400
    try:
        result = register_student(
            data.get("email"), data.get("username"),
            data.get("display_name") or data.get("full_name"),
            data.get("class_level"), data.get("password"),
            birth_year_month=birth_year_month if guardian_on else None,
            guardian_name=data.get("guardian_name") if guardian_on else None,
            guardian_relationship=data.get("guardian_relationship") if guardian_on else None,
            guardian_email=(data.get("guardian_email") or data.get("parent_email")) if guardian_on else None,
            full_name=data.get("full_name"), gender=data.get("gender"),
            date_of_birth=date_of_birth,
            age_years=data.get("age_years", data.get("age")),
            school_name=data.get("school_name") or data.get("school"),
            phone_number=data.get("phone_number") or data.get("phone"),
            parent_email=data.get("parent_email"),
            state=data.get("state"), weak_subjects=data.get("weak_subjects"),
            target_exam=data.get("target_exam"),
            target_exam_year=data.get("target_exam_year"),
            referral_source=data.get("referral_source"),
            tech_level=data.get("tech_level"),
            require_profile=True,
        )
        try:
            from database import connection as _c
            from side_hustle import attribute as _attr
            with _c() as _conn:
                _attr(_conn, result["student"]["id"], data.get("ref") or data.get("referral_code"), result["student"]["email"])
        except Exception:
            pass  # Side Hustle attribution never blocks registration
        send_identity_link(result["student"]["email"], result["verification_token"], "verify")
        if result.get("guardian_token") and result.get("guardian_email"):
            send_guardian_invite(
                result["guardian_email"], result["guardian_token"],
                result["student"].get("display_name"),
                result["student"].get("class_level"),
                code=result.get("guardian_code"),
            )
        return jsonify({
            "message": "Welcome to Think Tank! If the details are eligible, a verification email will be sent - check your inbox (and spam folder) to confirm your account.",
            "gender": result.get("gender"),
            "help_bot_avatar": result.get("help_bot_avatar"),
            # False until an owner applies migration 041; the student can
            # then complete these profile details from My profile.
            "registration_profile_stored": bool(
                result.get("registration_profile_stored")),
        }), 202
    except (ValueError, IdentityError) as exc:
        return jsonify({"error": "registration_unavailable", "message": str(exc)}), 400
    except Exception:
        app.logger.exception("Student registration failed")
        return jsonify({"error": "registration_unavailable"}), 503


@app.post("/api/v1/auth/verify-email")
def verify_email():
    from identity_service import verify_student_email, IdentityError
    data = request.get_json(silent=True) or {}
    try:
        verify_student_email(data.get("token"))
        return jsonify({"verified": True}), 200
    except IdentityError:
        return jsonify({"error": "invalid_or_expired_link"}), 400
    except Exception:
        app.logger.exception("Email verification failed")
        return jsonify({"error": "verification_unavailable"}), 503


@app.post("/api/v1/auth/guardian-consent")
def guardian_consent():
    """Guardian grant/deny decision via one-time emailed token; no session."""
    if not _guardian_consent_enabled():
        return jsonify({"error": "not_found", "message": "The requested resource was not found."}), 404
    from identity_service import guardian_consent_decision, IdentityError
    from identity_email import send_guardian_decision_notice
    data = request.get_json(silent=True) or {}
    granted = data.get("granted")
    if not isinstance(granted, bool):
        return jsonify({"error": "decision_required"}), 400
    if granted and data.get("declaration_accepted") is not True:
        return jsonify({"error": "declaration_required"}), 400
    notice_version = data.get("notice_version")
    if notice_version is not None and (
            not isinstance(notice_version, str) or len(notice_version) > 50):
        return jsonify({"error": "invalid_notice_version"}), 400
    try:
        result = guardian_consent_decision(
            data.get("token"), granted, notice_version=notice_version,
            metadata={
                "declaration_accepted": data.get("declaration_accepted") is True,
                # Recorded as evidence only; marketing stays off for minors.
                "marketing_opt_in": data.get("marketing_opt_in") is True,
            },
        )
    except IdentityError:
        return jsonify({"error": "invalid_or_expired_link"}), 400
    except Exception:
        app.logger.exception("Guardian consent decision failed")
        return jsonify({"error": "guardian_consent_unavailable"}), 503
    if result.get("guardian_email"):
        try:
            send_guardian_decision_notice(
                result["guardian_email"], result["granted"],
                withdraw_token=result.get("withdraw_token"),
                display_name=result.get("display_name"),
            )
        except Exception:
            # Decision is already recorded; a notice failure must not undo it.
            app.logger.exception("Guardian decision notice failed")
    return jsonify({"granted": result["granted"],
                    "account_status": result["account_status"]}), 200


@app.post("/api/v1/auth/guardian-consent/code")
def guardian_consent_code():
    """Grant/deny with guardian email + 8-char code when the link fails."""
    if not _guardian_consent_enabled():
        return jsonify({"error": "not_found", "message": "The requested resource was not found."}), 404
    from identity_service import guardian_consent_decision_by_code, IdentityError
    from identity_email import send_guardian_decision_notice
    data = request.get_json(silent=True) or {}
    granted = data.get("granted")
    if not isinstance(granted, bool):
        return jsonify({"error": "decision_required"}), 400
    if granted and data.get("declaration_accepted") is not True:
        return jsonify({"error": "declaration_required"}), 400
    notice_version = data.get("notice_version")
    if notice_version is not None and (
            not isinstance(notice_version, str) or len(notice_version) > 50):
        return jsonify({"error": "invalid_notice_version"}), 400
    try:
        result = guardian_consent_decision_by_code(
            data.get("guardian_email"), data.get("code"), granted,
            notice_version=notice_version,
            metadata={"declaration_accepted": data.get("declaration_accepted") is True},
        )
    except IdentityError as exc:
        return jsonify({"error": "invalid_or_expired_code", "message": str(exc)}), 400
    except Exception:
        app.logger.exception("Guardian consent code decision failed")
        return jsonify({"error": "guardian_consent_unavailable"}), 503
    if result.get("guardian_email"):
        try:
            send_guardian_decision_notice(
                result["guardian_email"], result["granted"],
                withdraw_token=result.get("withdraw_token"),
                display_name=result.get("display_name"),
            )
        except Exception:
            app.logger.exception("Guardian decision notice failed")
    return jsonify({"granted": result["granted"],
                    "account_status": result["account_status"]}), 200


@app.post("/api/v1/auth/guardian-consent/resend")
def guardian_consent_resend():
    if not _guardian_consent_enabled():
        return jsonify({"error": "not_found", "message": "The requested resource was not found."}), 404
    from identity_service import resend_guardian_invite
    from identity_email import send_guardian_invite
    data = request.get_json(silent=True) or {}
    try:
        result = resend_guardian_invite(data.get("email"))
        if result:
            send_guardian_invite(
                result["guardian_email"], result["guardian_token"],
                result.get("display_name"), result.get("class_level"),
                code=result.get("guardian_code"),
            )
    except Exception:
        app.logger.exception("Guardian invite resend failed")
    # Generic response whether or not a pending account exists.
    return jsonify({"message": "If a pending guardian approval exists, a new invite will be sent to your parent or guardian. Please ask them to check their email."}), 202


@app.post("/api/v1/auth/guardian-consent/withdraw")
def guardian_consent_withdraw():
    if not _guardian_consent_enabled():
        return jsonify({"error": "not_found", "message": "The requested resource was not found."}), 404
    from identity_service import withdraw_guardian_consent, IdentityError
    from identity_email import send_guardian_withdrawn_notice
    data = request.get_json(silent=True) or {}
    try:
        result = withdraw_guardian_consent(data.get("token"))
    except IdentityError:
        return jsonify({"error": "invalid_or_expired_link"}), 400
    except Exception:
        app.logger.exception("Guardian consent withdrawal failed")
        return jsonify({"error": "guardian_consent_unavailable"}), 503
    if result.get("guardian_email"):
        try:
            send_guardian_withdrawn_notice(
                result["guardian_email"], display_name=result.get("display_name"))
        except Exception:
            app.logger.exception("Guardian withdrawn notice failed")
    return jsonify({"withdrawn": True,
                    "account_status": result["account_status"]}), 200


@app.post("/api/v1/auth/login")
def login():
    from identity_service import login_student, IdentityError
    data = request.get_json(silent=True) or {}
    try:
        result = login_student(data.get("email"), data.get("password"))
        response = jsonify({"authenticated": True})
        secure = _secure_cookie()
        response.set_cookie(
            "learnwise_session", result["session_id"], httponly=True, secure=secure,
            samesite="Lax", path="/", max_age=12 * 60 * 60,
        )
        response.set_cookie(
            "learnwise_csrf", result["csrf_token"], httponly=False, secure=secure,
            samesite="Lax", path="/", max_age=12 * 60 * 60,
        )
        return response
    except IdentityError:
        return jsonify({"error": "invalid_credentials_or_unverified"}), 401
    except Exception:
        app.logger.exception("Student login failed")
        return jsonify({"error": "login_unavailable"}), 503


def _current_student(require_csrf=False):
    from identity_service import authenticate_session, validate_csrf
    session = authenticate_session(request.cookies.get("learnwise_session"))
    if not session:
        return None
    # Synthetic QA sessions are default-deny: only identity confirmation and
    # logout are permitted. They cannot reach learner data or mutation routes.
    if session.get("is_synthetic_qa") is True and request.endpoint not in {"current_student", "logout"}:
        return None
    # CSRF guards state-changing requests only. Safe reads (GET/HEAD/
    # OPTIONS) must recognise a signed-in student without the header:
    # several pages fetch bundle/gamification status with plain GETs,
    # and requiring CSRF there made entitled students look signed out
    # ("Sign in first" / paywall) on /fun and /test-centre.
    if (require_csrf and request.method not in {"GET", "HEAD", "OPTIONS"}
            and not validate_csrf(session, request.headers.get("X-CSRF-Token", ""))):
        return None
    return session


def _owner_preview(student):
    """True for the signed-in owner/admin previewing draft lessons.

    Draft (AI-drafted, teacher-unverified) topics stay unpublished for
    students/public. The owner must still open them to verify: either an
    active admin session, or a student account whose email is an active
    admin_users row. Fail closed on any error.
    """
    if not student:
        return False
    try:
        from admin_auth import authenticate_admin
        if authenticate_admin(request.cookies.get("learnwise_admin_session")):
            return True
    except Exception:
        pass
    try:
        from database import connection
        with connection() as conn:
            row = conn.execute(
                "SELECT 1 FROM admin_users WHERE lower(email)=lower(%s) "
                "AND is_active=true LIMIT 1",
                (student.get("email") or "",)).fetchone()
        return bool(row)
    except Exception:
        return False


@app.get("/api/v1/auth/me")
def current_student():
    student = _current_student()
    if not student:
        return jsonify({"error": "unauthenticated"}), 401
    student.pop("csrf_token_hash", None)
    student.pop("session_row_id", None)
    student["id"] = str(student.pop("student_id"))
    return jsonify({"student": student})


@app.post("/api/v1/auth/logout")
def logout():
    from identity_service import logout_student
    if not _current_student(require_csrf=True):
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    logout_student(request.cookies.get("learnwise_session"))
    response = jsonify({"logged_out": True})
    response.delete_cookie("learnwise_session", path="/", samesite="Lax")
    response.delete_cookie("learnwise_csrf", path="/", samesite="Lax")
    return response


@app.post("/api/v1/auth/password-reset")
def password_reset_request():
    from identity_service import request_password_reset
    from identity_email import send_identity_link
    data = request.get_json(silent=True) or {}
    try:
        token = request_password_reset(data.get("email"))
        if token:
            # The database returns the associated address only after a matching active account.
            from database import connection
            import hashlib
            digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
            with connection() as conn:
                row = conn.execute(
                    """SELECT s.email FROM identity_tokens t JOIN students s ON s.id=t.student_id
                       WHERE t.token_hash=%s AND t.purpose='reset_student_password'""",
                    (digest,),
                ).fetchone()
            if row:
                send_identity_link(row["email"], token, "reset")
        return jsonify({"message": "Do not worry - if an eligible account exists, reset instructions will be sent to your email so you can get back to learning."}), 202
    except Exception:
        app.logger.exception("Password reset request could not be processed")
        return jsonify({"message": "Do not worry - if an eligible account exists, reset instructions will be sent to your email so you can get back to learning."}), 202


@app.post("/api/v1/auth/password-reset/complete")
def password_reset_complete():
    from identity_service import reset_student_password, IdentityError
    data = request.get_json(silent=True) or {}
    try:
        reset_student_password(data.get("token"), data.get("new_password"))
        return jsonify({"password_reset": True}), 200
    except (IdentityError, ValueError):
        return jsonify({"error": "invalid_or_expired_link_or_password"}), 400
    except Exception:
        app.logger.exception("Password reset failed")
        return jsonify({"error": "password_reset_unavailable"}), 503


# Assessment execution endpoints. All require a verified student session and CSRF.
def _assessment_student():
    student = _current_student(require_csrf=True)
    return student


@app.post("/api/v1/assessments/<assessment_id>/attempts")
def create_assessment_attempt(assessment_id):
    from assessment_attempts import create_attempt, AttemptError
    student = _assessment_student()
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    data = request.get_json(silent=True) or {}
    try:
        result = create_attempt(student["student_id"], assessment_id, data.get("question_count"))
        return jsonify(result), 201
    except AttemptError as exc:
        return jsonify({"error": exc.code, "message": str(exc)}), exc.status
    except Exception:
        app.logger.exception("Assessment attempt creation failed")
        return jsonify({"error": "assessment_unavailable"}), 503


@app.post("/api/v1/assessment-attempts/<attempt_id>/start")
def start_assessment_attempt(attempt_id):
    from assessment_attempts import start_attempt, AttemptError
    student = _assessment_student()
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    data = request.get_json(silent=True) or {}
    if data.get("kind") == "exam":
        from advanced import has_service
        from test_centre import EXAMS as _EXAMS
        _exam = _EXAMS.get(str(data.get("exam")).upper(), {})
        service = _exam.get("service_code", "waec_test")
        try:
            if not has_service(student_id, service):
                return jsonify({"error": "bundle_required",
                                "message": "This is TEST DRILLER - where you practise under real exam pressure before the real day, so you walk in calm and ready. This exam needs its own weekly pass: \u20a64,999/week for this exam. What you get: 1. Timed exam-style practice - feel the clock now, not for the first time in the hall. 2. Original practice questions in exam style - not past questions of any examination body. 3. Scores and review after every test - see exactly what to fix, one step at a time. Module after-tests stay free.",
                                "price_kobo": _exam.get("price_kobo", 499900), "service_code": service}), 402
        except Exception:
            app.logger.exception("Bundle check failed")
            return jsonify({"error": "bundle_unavailable"}), 503
    try:
        return jsonify(start_attempt(student["student_id"], attempt_id,
                                     data.get("accepted"), data.get("policy_version"))), 200
    except AttemptError as exc:
        return jsonify({"error": exc.code, "message": str(exc)}), exc.status
    except Exception:
        app.logger.exception("Assessment attempt start failed")
        return jsonify({"error": "assessment_start_unavailable"}), 503


@app.get("/api/v1/assessment-attempts/<attempt_id>")
def get_assessment_attempt(attempt_id):
    from assessment_attempts import get_attempt, AttemptError
    student = _assessment_student()
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    try:
        return jsonify(get_attempt(student["student_id"], attempt_id)), 200
    except AttemptError as exc:
        return jsonify({"error": exc.code, "message": str(exc)}), exc.status
    except Exception:
        app.logger.exception("Assessment attempt fetch failed")
        return jsonify({"error": "assessment_unavailable"}), 503


@app.put("/api/v1/assessment-attempts/<attempt_id>/answers/<question_id>")
def save_assessment_answer(attempt_id, question_id):
    from assessment_attempts import save_answer, AttemptError
    student = _assessment_student()
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    data = request.get_json(silent=True) or {}
    if "answer" not in data:
        return jsonify({"error": "answer_required"}), 400
    try:
        return jsonify(save_answer(student["student_id"], attempt_id, question_id, data["answer"])), 200
    except AttemptError as exc:
        return jsonify({"error": exc.code, "message": str(exc)}), exc.status
    except Exception:
        app.logger.exception("Assessment answer save failed")
        return jsonify({"error": "answer_save_unavailable"}), 503


@app.post("/api/v1/assessment-attempts/<attempt_id>/submit")
def submit_assessment_attempt(attempt_id):
    from assessment_attempts import submit_attempt, AttemptError
    student = _assessment_student()
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    try:
        return jsonify(submit_attempt(student["student_id"], attempt_id)), 200
    except AttemptError as exc:
        return jsonify({"error": exc.code, "message": str(exc)}), exc.status
    except Exception:
        app.logger.exception("Assessment submission failed")
        return jsonify({"error": "submission_unavailable"}), 503


@app.post("/api/v1/assessment-attempts/<attempt_id>/integrity-events")
def assessment_integrity_event(attempt_id):
    from assessment_attempts import record_integrity_event, AttemptError
    student = _assessment_student()
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    data = request.get_json(silent=True) or {}
    try:
        return jsonify(record_integrity_event(student["student_id"], attempt_id,
                                              data.get("event_type"))), 200
    except AttemptError as exc:
        return jsonify({"error": exc.code, "message": str(exc)}), exc.status
    except Exception:
        app.logger.exception("Assessment integrity event failed")
        return jsonify({"error": "integrity_event_unavailable"}), 503


@app.post("/api/v1/topics/<topic_id>/checkout")
def create_topic_checkout(topic_id):
    if not _feature_enabled("PAYMENTS_ENABLED"):
        return jsonify({"error":"payments_temporarily_disabled"}),503
    from payment_orders import create_topic_checkout, PaymentOrderError
    student = _assessment_student()
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    data = request.get_json(silent=True) or {}
    try:
        result = create_topic_checkout(student["student_id"], topic_id,
                                       audio_style=data.get("audio_style"))
        return jsonify(result), 201
    except PaymentOrderError as exc:
        return jsonify({"error": exc.code, "message": str(exc)}), exc.status
    except Exception:
        app.logger.exception("Topic checkout initialisation failed")
        return jsonify({"error": "checkout_unavailable"}), 503


@app.post("/api/v1/tutor/answer")
def answer_tutor_question():
    """Authenticated, CSRF-protected AI tutoring; disabled until explicitly configured."""
    if os.environ.get("AI_TUTOR_ENABLED", "").strip().lower() not in {"1", "true", "yes", "on"}:
        return jsonify({"error": "ai_tutor_temporarily_disabled"}), 503
    student = _current_student(require_csrf=True)
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401

    data = request.get_json(silent=True) or {}
    try:
        from ai_tutor import (
            generate_tutor_answer, build_tutor_messages,
            TutorConfigurationError, TutorProviderError
        )
        from ai_tutor_quota import reserve_tutor_usage, TutorQuotaError
        from lesson_content import get_tutor_context, LessonContentError
        lesson_context = None
        topic_id = data.get("topic_id")
        if topic_id:
            from uuid import UUID
            topic_id = str(UUID(topic_id))
            lesson_context = get_tutor_context(student["student_id"], topic_id)
        messages = build_tutor_messages(
            student.get("class_level"), data.get("question"), data.get("topic_context"),
            data.get("history"), lesson_context
        )
        bounded_prompt = "\n".join(item["content"] for item in messages)
        reserve_tutor_usage(student["student_id"], bounded_prompt)
        answer = generate_tutor_answer(
            student.get("class_level"),
            data.get("question"),
            data.get("topic_context"),
            data.get("history"),
            lesson_context,
        )
        return jsonify({"answer": answer}), 200
    except LessonContentError as exc:
        return jsonify({"error": exc.code, "message": str(exc)}), exc.status
    except TutorQuotaError as exc:
        return jsonify({"error": exc.code, "message": str(exc)}), exc.status
    except ValueError as exc:
        return jsonify({"error": "invalid_tutor_request", "message": str(exc)}), 400
    except TutorConfigurationError:
        app.logger.warning("AI tutor is enabled but provider configuration is incomplete or invalid")
        return jsonify({"error": "ai_tutor_unavailable"}), 503
    except TutorProviderError:
        app.logger.warning("AI tutor provider request failed")
        return jsonify({"error": "ai_tutor_unavailable"}), 503
    except Exception:
        app.logger.exception("AI tutor request failed unexpectedly")
        return jsonify({"error": "ai_tutor_unavailable"}), 503


@app.get("/api/v1/topics/<topic_id>/lesson-content")
def read_lesson_content(topic_id):
    from lesson_content import get_lesson_content, LessonContentError
    student = _current_student()
    if not student:
        return jsonify({"error": "unauthenticated"}), 401
    try:
        return jsonify(get_lesson_content(student["student_id"], topic_id, preview=_owner_preview(student))), 200
    except LessonContentError as exc:
        return jsonify({"error": exc.code, "message": str(exc)}), exc.status
    except Exception:
        app.logger.exception("Lesson content fetch failed")
        return jsonify({"error": "lesson_content_unavailable"}), 503


@app.post("/api/v1/topics/<topic_id>/practice/<question_id>")
def answer_lesson_practice(topic_id, question_id):
    from lesson_content import check_practice_answer, LessonContentError
    student = _current_student(require_csrf=True)
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    data = request.get_json(silent=True) or {}
    if "answer" not in data:
        return jsonify({"error": "answer_required"}), 400
    try:
        return jsonify(check_practice_answer(
            student["student_id"], topic_id, question_id, data["answer"],
            preview=_owner_preview(student)
        )), 200
    except LessonContentError as exc:
        return jsonify({"error": exc.code, "message": str(exc)}), exc.status
    except Exception:
        app.logger.exception("Lesson practice answer failed")
        return jsonify({"error": "practice_unavailable"}), 503


@app.post("/api/v1/topics/<topic_id>/progress/complete")
def complete_lesson_topic(topic_id):
    from lesson_content import mark_topic_complete, LessonContentError
    student = _current_student(require_csrf=True)
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    try:
        return jsonify(mark_topic_complete(student["student_id"], topic_id, preview=_owner_preview(student))), 200
    except LessonContentError as exc:
        return jsonify({"error": exc.code, "message": str(exc)}), exc.status
    except Exception:
        app.logger.exception("Lesson progress update failed")
        return jsonify({"error": "progress_unavailable"}), 503


@app.get("/api/v1/student/dashboard")
def student_dashboard():
    """Return authenticated, database-backed learning progress without invented metrics."""
    from database import connection
    student = _current_student()
    if not student:
        return jsonify({"error": "unauthenticated"}), 401
    try:
        with connection() as conn:
            summary = conn.execute(
                """SELECT
                     (SELECT count(DISTINCT lp.topic_id)
                        FROM student_topic_progress lp
                        JOIN topics t ON t.id=lp.topic_id
                       WHERE lp.student_id=%s AND lp.completed_at IS NOT NULL
                         AND t.status='published' AND t.curriculum_status='published') AS completed_lessons,
                     (SELECT count(*) FROM student_lesson_practice_attempts
                       WHERE student_id=%s) AS practice_attempts,
                     (SELECT count(*) FROM assessment_attempts
                       WHERE student_id=%s AND status <> 'briefing') AS assessment_attempts,
                     (SELECT count(*) FROM assessment_attempts
                       WHERE student_id=%s AND passed IS TRUE) AS assessments_passed,
                     (SELECT round(avg(percentage),1) FROM assessment_attempts
                       WHERE student_id=%s AND percentage IS NOT NULL) AS average_score""",
                (student["student_id"], student["student_id"], student["student_id"],
                 student["student_id"], student["student_id"]),
            ).fetchone()
            subjects = conn.execute(
                """SELECT s.slug,s.name,
                     count(DISTINCT t.id) AS published_lessons,
                     count(DISTINCT CASE WHEN lp.completed_at IS NOT NULL THEN t.id END) AS completed_lessons
                   FROM subjects s
                   LEFT JOIN topics t ON t.subject_id=s.id AND t.class_level=%s
                     AND t.status='published' AND t.curriculum_status='published'
                   LEFT JOIN student_topic_progress lp ON lp.topic_id=t.id
                     AND lp.student_id=%s AND lp.completed_at IS NOT NULL
                   WHERE s.is_active=true
                   GROUP BY s.id,s.slug,s.name,s.sort_order
                   ORDER BY s.sort_order,s.name""",
                (student["class_level"], student["student_id"]),
            ).fetchall()
            recent = conn.execute(
                """SELECT id,title,subject,updated_at FROM (
                     SELECT DISTINCT ON (t.id) t.id,t.title,s.name AS subject,lp.updated_at
                     FROM student_topic_progress lp
                     JOIN topics t ON t.id=lp.topic_id
                     JOIN subjects s ON s.id=t.subject_id
                     WHERE lp.student_id=%s AND t.status='published'
                       AND t.curriculum_status='published'
                     ORDER BY t.id,lp.updated_at DESC
                   ) recent_lessons
                   ORDER BY updated_at DESC LIMIT 8""",
                (student["student_id"],),
            ).fetchall()
        return jsonify({
            "student": {
                "display_name": student.get("display_name"),
                "class_level": student.get("class_level"),
            },
            "summary": {
                "completed_lessons": int(summary["completed_lessons"] or 0),
                "practice_attempts": int(summary["practice_attempts"] or 0),
                "assessment_attempts": int(summary["assessment_attempts"] or 0),
                "assessments_passed": int(summary["assessments_passed"] or 0),
                "average_score": str(summary["average_score"]) if summary["average_score"] is not None else None,
            },
            "subjects": [{
                "slug": row["slug"], "name": row["name"],
                "published_lessons": int(row["published_lessons"]),
                "completed_lessons": int(row["completed_lessons"]),
            } for row in subjects],
            "recent_lessons": [{
                "id": str(row["id"]), "title": row["title"],
                "subject": row["subject"], "updated_at": row["updated_at"].isoformat(),
            } for row in recent],
            "source": "database",
        }), 200
    except Exception:
        app.logger.exception("Student dashboard query failed")
        return jsonify({"error": "dashboard_unavailable"}), 503


@app.get("/api/v1/student/profile")
def read_student_profile():
    from student_profiles import get_profile, ProfileError
    student = _current_student()
    if not student:
        return jsonify({"error": "unauthenticated"}), 401
    try:
        return jsonify({"profile": get_profile(student["student_id"])}), 200
    except ProfileError as exc:
        return jsonify({"error": exc.code, "message": str(exc)}), exc.status
    except Exception:
        app.logger.exception("Student profile read failed")
        return jsonify({"error": "profile_unavailable"}), 503


@app.patch("/api/v1/student/profile")
def edit_student_profile():
    from student_profiles import update_profile, ProfileError
    student = _current_student(require_csrf=True)
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    data = request.get_json(silent=True) or {}
    try:
        return jsonify({"profile": update_profile(student["student_id"], data)}), 200
    except ProfileError as exc:
        return jsonify({"error": exc.code, "message": str(exc)}), exc.status
    except Exception:
        app.logger.exception("Student profile update failed")
        return jsonify({"error": "profile_update_unavailable"}), 503


@app.get("/api/v1/student/profile/avatar")
def read_student_avatar():
    from profile_photo import get_image_state, ProfilePhotoError
    student = _current_student()
    if not student:
        return jsonify({"error": "unauthenticated"}), 401
    try:
        return jsonify(get_image_state(student["student_id"])), 200
    except ProfilePhotoError as exc:
        return jsonify({"error": exc.code, "message": str(exc)}), exc.status
    except Exception:
        app.logger.exception("Student avatar read failed")
        return jsonify({"error": "profile_image_unavailable"}), 503


@app.put("/api/v1/student/profile/avatar")
def choose_student_avatar():
    from profile_photo import set_avatar, ProfilePhotoError
    student = _current_student(require_csrf=True)
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    data = request.get_json(silent=True) or {}
    try:
        return jsonify(set_avatar(student["student_id"], data.get("avatar_id"))), 200
    except ProfilePhotoError as exc:
        return jsonify({"error": exc.code, "message": str(exc)}), exc.status
    except Exception:
        app.logger.exception("Student avatar update failed")
        return jsonify({"error": "profile_image_unavailable"}), 503


@app.post("/api/v1/student/profile/photo")
def upload_student_photo():
    from profile_photo import save_photo, ProfilePhotoError, MAX_PHOTO_BYTES
    student = _current_student(require_csrf=True)
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    upload = request.files.get("photo")
    if upload is None:
        return jsonify({"error": "photo_required",
                        "message": "Choose a photo to upload, so your study partners can recognise you."}), 400
    try:
        # Read at most cap+1 so an oversize file is rejected, not buffered whole.
        return jsonify(save_photo(student["student_id"],
                                  upload.stream.read(MAX_PHOTO_BYTES + 1))), 200
    except ProfilePhotoError as exc:
        return jsonify({"error": exc.code, "message": str(exc)}), exc.status
    except Exception:
        app.logger.exception("Student photo upload failed")
        return jsonify({"error": "profile_image_unavailable"}), 503


@app.get("/api/v1/student/profile/photo")
def read_student_photo():
    """Serve the signed-in student's own photo only; never another student's."""
    from profile_photo import get_photo, ProfilePhotoError
    student = _current_student()
    if not student:
        return jsonify({"error": "unauthenticated"}), 401
    try:
        raw, mime = get_photo(student["student_id"])
    except ProfilePhotoError as exc:
        return jsonify({"error": exc.code, "message": str(exc)}), exc.status
    except Exception:
        app.logger.exception("Student photo read failed")
        return jsonify({"error": "profile_image_unavailable"}), 503
    response = Response(raw, content_type=mime)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Disposition"] = "inline"
    return response


@app.delete("/api/v1/student/profile/photo")
def remove_student_photo():
    from profile_photo import delete_photo, ProfilePhotoError
    student = _current_student(require_csrf=True)
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    try:
        return jsonify(delete_photo(student["student_id"])), 200
    except ProfilePhotoError as exc:
        return jsonify({"error": exc.code, "message": str(exc)}), exc.status
    except Exception:
        app.logger.exception("Student photo delete failed")
        return jsonify({"error": "profile_image_unavailable"}), 503


@app.get("/api/v1/assessments")
def list_student_assessments():
    from assessment_attempts import list_published_assessments, AttemptError
    student = _current_student()
    if not student:
        return jsonify({"error": "unauthenticated"}), 401
    try:
        return jsonify({"items": list_published_assessments(student["student_id"])}), 200
    except AttemptError as exc:
        return jsonify({"error": exc.code, "message": str(exc)}), exc.status
    except Exception:
        app.logger.exception("Published assessment catalogue failed")
        return jsonify({"error": "assessment_catalogue_unavailable"}), 503


@app.post("/api/v1/assessment-attempts/<attempt_id>/reports")
def submit_assessment_issue_report(attempt_id):
    from assessment_reports import submit_assessment_report, AssessmentReportError
    student = _assessment_student()
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    try:
        result = submit_assessment_report(student["student_id"], attempt_id,
                                          request.get_json(silent=True) or {})
        return jsonify({"report": result}), 201
    except AssessmentReportError as exc:
        return jsonify({"error": exc.code, "message": str(exc)}), exc.status
    except Exception:
        app.logger.exception("Assessment issue report submission failed")
        return jsonify({"error": "report_unavailable"}), 503


@app.get("/api/v1/assessment-attempts/<attempt_id>/reports")
def list_assessment_issue_reports(attempt_id):
    from assessment_reports import list_my_assessment_reports, AssessmentReportError
    student = _current_student()
    if not student:
        return jsonify({"error": "unauthenticated"}), 401
    try:
        return jsonify({"items": list_my_assessment_reports(student["student_id"], attempt_id)}), 200
    except AssessmentReportError as exc:
        return jsonify({"error": exc.code, "message": str(exc)}), exc.status
    except Exception:
        app.logger.exception("Assessment issue report listing failed")
        return jsonify({"error": "report_list_unavailable"}), 503


# Dedicated admin identity routes. Account provisioning is deliberately offline-only.
@app.post("/api/v1/admin/auth/login")
def admin_login():
    from admin_auth import login_admin, AdminAuthError
    data = request.get_json(silent=True) or {}
    try:
        result = login_admin(data.get("email"), data.get("password"))
        response = jsonify({"authenticated": True})
        secure = _secure_cookie()
        response.set_cookie("learnwise_admin_session", result["session_id"], httponly=True,
                            secure=secure, samesite="Strict", path="/", max_age=8 * 60 * 60)
        response.set_cookie("learnwise_admin_csrf", result["csrf_token"], httponly=False,
                            secure=secure, samesite="Strict", path="/", max_age=8 * 60 * 60)
        return response
    except AdminAuthError:
        return jsonify({"error": "invalid_credentials"}), 401
    except Exception:
        app.logger.exception("Admin login failed")
        return jsonify({"error": "admin_auth_unavailable"}), 503


def _current_admin(require_csrf=False):
    from admin_auth import authenticate_admin, validate_admin_csrf
    session = authenticate_admin(request.cookies.get("learnwise_admin_session"))
    if not session:
        return None
    if require_csrf and not validate_admin_csrf(session, request.headers.get("X-CSRF-Token", "")):
        return None
    return session


def _qa_identity_gate():
    return (
        os.environ.get("APP_ENV", "").strip().lower() == "staging"
        and _feature_enabled("STAGING_QA_IDENTITY_ENABLED")
        and not _feature_enabled("STUDENT_REGISTRATION_ENABLED")
    )


@app.get("/api/v1/admin/qa-identities/current")
def current_staging_qa_identity():
    if not _qa_identity_gate():
        return jsonify({"error": "not_found"}), 404
    session = _current_admin()
    if not session:
        return jsonify({"error": "unauthenticated"}), 401
    from admin_policy import require
    try:
        require(session.get("principal"), "settings.manage")
    except PermissionError:
        return jsonify({"error": "forbidden"}), 403
    from identity_service import current_synthetic_qa_student
    try:
        student = current_synthetic_qa_student()
    except Exception:
        app.logger.exception("Synthetic QA lookup failed")
        return jsonify({"error": "qa_identity_unavailable"}), 503
    if not student:
        return jsonify({"synthetic_qa": False, "student_id": None})
    expires = student.get("synthetic_qa_expires_at")
    return jsonify({
        "synthetic_qa": True,
        "student_id": str(student["id"]),
        "account_status": student.get("account_status"),
        "expires_at": expires.isoformat() if expires else None,
    })

@app.post("/api/v1/admin/qa-identities")
def provision_staging_qa_identity():
    if not _qa_identity_gate():
        return jsonify({"error": "not_found"}), 404
    payload = request.get_json(silent=True)
    if request.data and payload != {}:
        return jsonify({"error": "request_body_not_allowed"}), 400
    session = _current_admin(require_csrf=True)
    if not session:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    from admin_policy import require
    try:
        require(session.get("principal"), "settings.manage")
    except PermissionError:
        return jsonify({"error": "forbidden"}), 403
    from identity_service import provision_synthetic_qa_student, revoke_synthetic_qa_student, IdentityError
    from identity_email import send_synthetic_qa_invite
    from admin_auth import record_admin_audit
    try:
        result = provision_synthetic_qa_student()
        student = result["student"]
        try:
            record_admin_audit(
                session["admin_id"], "synthetic_qa_invitation_requested",
                "synthetic_qa_student", str(student["id"]),
                {"expires_at": student["synthetic_qa_expires_at"].isoformat()},
            )
            send_synthetic_qa_invite(
                student["email"], result["verification_token"], result["temporary_password"]
            )
            record_admin_audit(
                session["admin_id"], "synthetic_qa_invitation_sent",
                "synthetic_qa_student", str(student["id"]),
                {"expires_at": student["synthetic_qa_expires_at"].isoformat()},
            )
        except Exception as exc:
            # Fail closed even if Brevo API delivery or the audit trail fails after provisioning.
            try:
                revoke_synthetic_qa_student(student["id"])
            except Exception:
                app.logger.error("Synthetic QA rollback failed (%s)", type(exc).__name__)
            try:
                record_admin_audit(
                    session["admin_id"], "synthetic_qa_invitation_failed",
                    "synthetic_qa_student", str(student["id"]),
                    {"failure_class": type(exc).__name__[:80]},
                )
            except Exception:
                app.logger.error("Synthetic QA failure audit could not be recorded")
            app.logger.error("Synthetic QA invitation failed (%s)", type(exc).__name__)
            return jsonify({"error": "qa_invitation_delivery_failed"}), 503
        return jsonify({
            "created": True,
            "synthetic_qa": True,
            "student_id": str(student["id"]),
            "expires_at": student["synthetic_qa_expires_at"].isoformat(),
            "message": "A short-lived synthetic QA invitation was sent to the configured staging mailbox.",
        }), 201
    except IdentityError:
        return jsonify({"error": "qa_identity_unavailable"}), 409
    except Exception:
        app.logger.exception("Synthetic QA provisioning failed")
        return jsonify({"error": "qa_identity_unavailable"}), 503


@app.post("/api/v1/admin/qa-identities/<student_id>/verify")
def verify_staging_qa_identity(student_id):
    # Staging-only bypass of the email verification link for the synthetic
    # QA identity, owner-approved for Gate 1 acceptance. Same gate, session,
    # permission and audit pattern as revocation.
    if not _qa_identity_gate():
        return jsonify({"error": "not_found"}), 404
    session = _current_admin(require_csrf=True)
    if not session:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    from admin_policy import require
    try:
        require(session.get("principal"), "settings.manage")
    except PermissionError:
        return jsonify({"error": "forbidden"}), 403
    try:
        parsed_id = str(UUID(student_id))
    except (ValueError, TypeError):
        return jsonify({"error": "invalid_identity"}), 400
    from identity_service import verify_synthetic_qa_student, IdentityError
    from admin_auth import record_admin_audit
    try:
        verify_synthetic_qa_student(parsed_id)
        record_admin_audit(
            session["admin_id"], "synthetic_qa_identity_verified_bypass",
            "synthetic_qa_student", parsed_id, {},
        )
        return jsonify({"verified": True, "account_status": "active"}), 200
    except IdentityError:
        return jsonify({"error": "qa_identity_not_found"}), 404
    except Exception:
        app.logger.exception("Synthetic QA verification bypass failed")
        return jsonify({"error": "qa_identity_verify_unavailable"}), 503


@app.post("/api/v1/admin/qa-identities/<student_id>/revoke")
def revoke_staging_qa_identity(student_id):
    if not _qa_identity_gate():
        return jsonify({"error": "not_found"}), 404
    session = _current_admin(require_csrf=True)
    if not session:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    from admin_policy import require
    try:
        require(session.get("principal"), "settings.manage")
    except PermissionError:
        return jsonify({"error": "forbidden"}), 403
    try:
        parsed_id = str(UUID(student_id))
    except (ValueError, TypeError):
        return jsonify({"error": "invalid_identity"}), 400
    from identity_service import revoke_synthetic_qa_student, IdentityError
    from admin_auth import record_admin_audit
    try:
        revoke_synthetic_qa_student(parsed_id)
        record_admin_audit(
            session["admin_id"], "synthetic_qa_identity_revoked",
            "synthetic_qa_student", parsed_id, {},
        )
        return jsonify({"revoked": True}), 200
    except IdentityError:
        return jsonify({"error": "qa_identity_not_found"}), 404
    except Exception:
        app.logger.exception("Synthetic QA revocation failed")
        return jsonify({"error": "qa_identity_revoke_unavailable"}), 503


@app.post("/api/v1/admin/qa-identities/expire")
def expire_staging_qa_identities():
    if not _qa_identity_gate():
        return jsonify({"error": "not_found"}), 404
    session = _current_admin(require_csrf=True)
    if not session:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    from admin_policy import require
    try:
        require(session.get("principal"), "settings.manage")
    except PermissionError:
        return jsonify({"error": "forbidden"}), 403
    from identity_service import expire_synthetic_qa_students
    from admin_auth import record_admin_audit
    try:
        count = expire_synthetic_qa_students()
        record_admin_audit(
            session["admin_id"], "synthetic_qa_expiry_cleanup",
            "synthetic_qa_student", "expired_batch", {"closed_count": count},
        )
        return jsonify({"closed_count": count}), 200
    except Exception:
        app.logger.exception("Synthetic QA expiry cleanup failed")
        return jsonify({"error": "qa_identity_cleanup_unavailable"}), 503


@app.get("/api/v1/admin/guardian-consents")
def list_pending_guardian_consents():
    if not _guardian_consent_enabled():
        return jsonify({"error": "not_found"}), 404
    session = _current_admin()
    if not session:
        return jsonify({"error": "unauthenticated"}), 401
    from admin_policy import require
    try:
        require(session.get("principal"), "settings.manage")
    except PermissionError:
        return jsonify({"error": "forbidden"}), 403
    from database import connection
    try:
        with connection() as conn:
            rows = conn.execute(
                """SELECT s.display_name,s.class_level,s.guardian_email,
                          s.guardian_consent_status,s.created_at,
                          (SELECT max(t.expires_at) FROM identity_tokens t
                           WHERE t.student_id=s.id AND t.purpose='guardian_consent'
                             AND t.consumed_at IS NULL) AS invite_expires_at
                   FROM students s
                   WHERE s.account_status='pending_guardian'
                     AND s.is_synthetic_qa=false
                   ORDER BY s.created_at DESC LIMIT 199"""
            ).fetchall()
        items = [{k: (v.isoformat() if hasattr(v, "isoformat") else v)
                  for k, v in dict(r).items()} for r in rows]
        return jsonify({"items": items}), 200
    except Exception:
        app.logger.exception("Pending guardian list failed")
        return jsonify({"error": "guardian_list_unavailable"}), 503


@app.post("/api/v1/admin/guardian-consent/expire")
def expire_pending_guardian_accounts():
    """Anonymise stale pending-guardian/denied/withdrawn accounts (14 days)."""
    if not _guardian_consent_enabled():
        return jsonify({"error": "not_found", "message": "The requested resource was not found."}), 404
    session = _current_admin(require_csrf=True)
    if not session:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    from admin_policy import require
    try:
        require(session.get("principal"), "settings.manage")
    except PermissionError:
        return jsonify({"error": "forbidden"}), 403
    from identity_service import expire_pending_guardian
    from admin_auth import record_admin_audit
    try:
        count = expire_pending_guardian()
        record_admin_audit(
            session["admin_id"], "guardian_pending_expiry_cleanup",
            "student", "expired_batch", {"closed_count": count},
        )
        return jsonify({"closed_count": count}), 200
    except Exception:
        app.logger.exception("Guardian pending expiry cleanup failed")
        return jsonify({"error": "guardian_cleanup_unavailable"}), 503



@app.get("/api/v1/admin/staging-migrations")
def staging_migrations_status():
    if os.environ.get("APP_ENV", "").strip().lower() != "staging":
        return jsonify({"error": "not_found"}), 404
    session = _current_admin()
    if not session:
        return jsonify({"error": "unauthenticated"}), 401
    from admin_policy import require
    try:
        require(session.get("principal"), "settings.manage")
    except PermissionError:
        return jsonify({"error": "forbidden"}), 403
    from database import connection
    from staging_migrations import (migration_status, MigrationDiscoveryError,
                                    db_diagnostic, safe_sqlstate)
    try:
        with connection() as conn:
            return jsonify(migration_status(conn)), 200
    except MigrationDiscoveryError as exc:
        app.logger.warning("staging_migrations_status diagnostic=%s", exc.code)
        return jsonify({"error": "staging_migrations_unavailable",
                        "diagnostic": exc.code}), 503
    except Exception as exc:
        diagnostic = db_diagnostic(exc)
        app.logger.warning("staging_migrations_status diagnostic=%s sqlstate=%s",
                           diagnostic, safe_sqlstate(exc) or "none")
        return jsonify({"error": "staging_migrations_unavailable",
                        "diagnostic": diagnostic}), 503


@app.post("/api/v1/admin/staging-migrations/apply")
def apply_staging_migrations_route():
    if os.environ.get("APP_ENV", "").strip().lower() != "staging":
        return jsonify({"error": "not_found"}), 404
    payload = request.get_json(silent=True)
    if request.data and payload != {}:
        return jsonify({"error": "request_body_not_allowed"}), 400
    session = _current_admin(require_csrf=True)
    if not session:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    from admin_policy import require
    try:
        require(session.get("principal"), "settings.manage")
    except PermissionError:
        return jsonify({"error": "forbidden"}), 403
    from database import connection
    from staging_migrations import (apply_staging_migrations, MigrationApplyError,
                                    MigrationChecksumError, MigrationDiscoveryError,
                                    db_diagnostic, safe_sqlstate)
    try:
        with connection() as conn:
            result = apply_staging_migrations(conn, session["admin_id"])
        return jsonify(result), 200
    except MigrationChecksumError:
        return jsonify({"error": "migration_checksum_mismatch"}), 409
    except MigrationApplyError as exc:
        app.logger.warning("staging_migrations_apply diagnostic=%s sqlstate=%s",
                           exc.code, exc.sqlstate or "none")
        return jsonify({"error": "staging_migrations_unavailable",
                        "diagnostic": exc.code}), 503
    except MigrationDiscoveryError as exc:
        app.logger.warning("staging_migrations_apply diagnostic=%s", exc.code)
        return jsonify({"error": "staging_migrations_unavailable",
                        "diagnostic": exc.code}), 503
    except Exception as exc:
        diagnostic = db_diagnostic(exc)
        app.logger.warning("staging_migrations_apply diagnostic=%s sqlstate=%s",
                           diagnostic, safe_sqlstate(exc) or "none")
        return jsonify({"error": "staging_migrations_unavailable",
                        "diagnostic": diagnostic}), 503

@app.post("/api/v1/admin/staging-ai-drafted-topics/load")
def load_staging_ai_drafted_topics_route():
    if os.environ.get("APP_ENV", "").strip().lower() != "staging":
        return jsonify({"error": "not_found"}), 404
    payload = request.get_json(silent=True)
    if request.data and payload != {}:
        return jsonify({"error": "request_body_not_allowed"}), 400
    session = _current_admin(require_csrf=True)
    if not session:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    from admin_policy import require
    try:
        require(session.get("principal"), "settings.manage")
    except PermissionError:
        return jsonify({"error": "forbidden"}), 403
    from database import connection
    from staging_topic_loader import load_ai_drafted_topics
    try:
        with connection() as conn:
            result = load_ai_drafted_topics(conn, session["admin_id"])
        return jsonify(result), 200
    except Exception as exc:
        from staging_migrations import db_diagnostic, safe_sqlstate
        diagnostic = db_diagnostic(exc)
        app.logger.warning("staging_topics_load diagnostic=%s sqlstate=%s",
                           diagnostic, safe_sqlstate(exc) or "none")
        return jsonify({"error": "staging_topic_load_unavailable",
                        "diagnostic": diagnostic}), 503


@app.post("/api/v1/admin/staging-ai-drafted-lessons/load")
def load_staging_ai_drafted_lessons_route():
    if os.environ.get("APP_ENV", "").strip().lower() != "staging":
        return jsonify({"error": "not_found"}), 404
    payload = request.get_json(silent=True)
    if request.data and payload != {}:
        return jsonify({"error": "request_body_not_allowed"}), 400
    session = _current_admin(require_csrf=True)
    if not session:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    from admin_policy import require
    try:
        require(session.get("principal"), "settings.manage")
    except PermissionError:
        return jsonify({"error": "forbidden"}), 403
    from database import connection
    from staging_lesson_loader import load_ai_drafted_lessons
    try:
        with connection() as conn:
            result = load_ai_drafted_lessons(
                conn, session["admin_id"], session.get("email", ""))
        return jsonify(result), 200
    except Exception:
        app.logger.exception("staging_ai_drafted_lessons_load failed")
        return jsonify({"error": "staging_lesson_load_unavailable"}), 503


@app.post("/api/v1/admin/diagnostics/smtp")
def admin_smtp_diagnostic():
    # This endpoint is deliberately opt-in and staging-only. It sends only to
    # the authenticated administrator's own account address.
    if (os.environ.get("APP_ENV", "").strip().lower() != "staging" or
            not _feature_enabled("ADMIN_SMTP_DIAGNOSTIC_ENABLED")):
        return jsonify({"error": "not_found"}), 404
    session = _current_admin(require_csrf=True)
    if not session:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    from admin_policy import require
    try:
        require(session.get("principal"), "settings.manage")
    except PermissionError:
        return jsonify({"error": "forbidden"}), 403
    from admin_auth import reserve_admin_smtp_diagnostic, record_admin_audit
    from identity_email import send_admin_diagnostic
    phase = "rate_limit_reservation"
    try:
        reserve_admin_smtp_diagnostic(session["email"])
        phase = "brevo_api_submission"
        send_admin_diagnostic(session["email"])
        phase = "success_audit"
        record_admin_audit(
            session["admin_id"], "smtp_diagnostic_sent", "admin", session["admin_id"],
            {"channel": "brevo_api", "result": "accepted_by_brevo_api"},
        )
        return jsonify({"sent": True, "message": "Brevo accepted the diagnostic email. Check your inbox to confirm delivery."}), 202
    except Exception as exc:
        # Record only a bounded phase and exception class. Never log provider
        # response text, hostnames, addresses, credentials or message content.
        from identity_email import BrevoConfigurationError, BrevoDeliveryError
        diagnostic = {
            "phase": phase,
            "failure_category": "internal_error",
            "http_status": None,
            "provider_error_code": None,
            "missing_setting": None,
        }
        if isinstance(exc, BrevoDeliveryError):
            diagnostic.update({
                "failure_category": exc.category,
                "http_status": exc.http_status,
                "provider_error_code": exc.provider_error_code,
            })
        elif isinstance(exc, BrevoConfigurationError):
            diagnostic.update({
                "failure_category": exc.category,
                "missing_setting": exc.setting,
            })
        app.logger.warning(
            "Administrator Brevo API diagnostic failed; phase=%s category=%s http_status=%s provider_code=%s",
            phase, diagnostic["failure_category"], diagnostic["http_status"],
            diagnostic["provider_error_code"],
        )
        try:
            record_admin_audit(
                session["admin_id"], "smtp_diagnostic_failed", "admin", session["admin_id"],
                {"channel": "brevo_api", "result": "failed", **diagnostic},
            )
        except Exception:
            app.logger.error("Brevo API diagnostic failure could not be audited")
        return jsonify({
            "error": "smtp_diagnostic_unavailable",
            "message": "The diagnostic failed. The safe technical details below contain no credentials or message content.",
            "diagnostic": diagnostic,
        }), 503


@app.post("/api/v1/admin/diagnostics/storage")
def admin_private_storage_diagnostic():
    # Performs only synthetic PUT/GET/unsigned-denial/DELETE probes. Never uses learner data.
    if (os.environ.get("APP_ENV", "").strip().lower() != "staging" or
            not _feature_enabled("STAGING_STORAGE_DIAGNOSTICS_ENABLED")):
        return jsonify({"error": "not_found"}), 404
    payload = request.get_json(silent=True)
    if request.data and payload != {}:
        return jsonify({"error": "request_body_not_allowed"}), 400
    session = _current_admin(require_csrf=True)
    if not session:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    from admin_policy import require
    try:
        require(session.get("principal"), "settings.manage")
    except PermissionError:
        return jsonify({"error": "forbidden"}), 403
    from admin_auth import AdminAuthError, reserve_admin_storage_diagnostic, record_admin_audit
    phase = "rate_limit_reservation"
    try:
        reserve_admin_storage_diagnostic(session["email"])
    except AdminAuthError:
        # The one-run-per-15-minute guard is intentional. Report it as a
        # rate limit rather than disguising it as a storage-service outage.
        app.logger.info("Private storage diagnostic rate-limited")
        return jsonify({"error": "storage_diagnostic_rate_limited",
                        "message": "Please retry after the diagnostic cooldown."}), 429
    try:
        phase = "storage_probe"
        from storage_acceptance import run_private_storage_acceptance
        result = run_private_storage_acceptance()
        phase = "audit"
        record_admin_audit(
            session["admin_id"],
            "private_storage_acceptance_passed" if result["passed"] else "private_storage_acceptance_failed",
            "staging_storage", "synthetic_acceptance",
            {"passed": result["passed"], "results": result["results"]},
        )
        return jsonify(result), 200 if result["passed"] else 503
    except Exception as exc:
        app.logger.warning(
            "Private storage diagnostic failed; phase=%s exception_type=%s",
            phase, type(exc).__name__,
        )
        try:
            record_admin_audit(
                session["admin_id"], "private_storage_acceptance_failed",
                "staging_storage", "synthetic_acceptance",
                {"passed": False, "phase": phase, "exception_type": type(exc).__name__[:80]},
            )
        except Exception:
            app.logger.error("Private storage diagnostic failure could not be audited")
        return jsonify({"error": "storage_diagnostic_unavailable"}), 503


@app.get("/api/v1/admin/auth/me")
def admin_me():
    session = _current_admin()
    if not session:
        return jsonify({"error": "unauthenticated"}), 401
    return jsonify({"admin": {"id": session["admin_id"], "email": session["email"],
                              "role": session["role"]}})


@app.post("/api/v1/admin/auth/logout")
def admin_logout():
    from admin_auth import logout_admin
    if not _current_admin(require_csrf=True):
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    logout_admin(request.cookies.get("learnwise_admin_session"))
    response = jsonify({"logged_out": True})
    response.delete_cookie("learnwise_admin_session", path="/", samesite="Strict")
    response.delete_cookie("learnwise_admin_csrf", path="/", samesite="Strict")
    return response


# Protected admin assessment review endpoints.
from admin_assessment_reviews import admin_reviews
app.register_blueprint(admin_reviews)
from admin_data import admin_data
app.register_blueprint(admin_data)
from admin_assessments import admin_assessments
app.register_blueprint(admin_assessments)
from student_data_rights import data_rights
app.register_blueprint(data_rights)
from admin_data_exports import admin_exports
app.register_blueprint(admin_exports)
from admin_moderation import admin_moderation
app.register_blueprint(admin_moderation)
from student_database_export import student_database_export
app.register_blueprint(student_database_export)
from refinery import refinery as refinery_blueprint
app.register_blueprint(refinery_blueprint)


# Private lesson audio: signed access is scoped to an approved asset and active entitlement.
@app.post("/api/v1/topics/<topic_id>/audio/<asset_id>/access")
def create_private_audio_access(topic_id, asset_id):
    from audio_media import issue_audio_token, AudioAccessError
    from audio_lessons import entitlement_style_clause, podcast_gate_clause
    from database import connection
    student = _current_student(require_csrf=True)
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    preview = _owner_preview(student)
    try:
        with connection() as conn:
            row = conn.execute(
                f"""SELECT a.storage_key FROM lesson_assets a
                   JOIN topics t ON t.id=a.topic_id
                   WHERE a.id=%s AND a.topic_id=%s
                     AND (t.status='published' OR %s)
                     AND a.review_status='approved'
                     AND a.asset_type IN ('teacher_audio','podcast_audio')
                     AND {podcast_gate_clause(conn)}
                     AND (%s OR EXISTS (SELECT 1 FROM entitlements e
                                 WHERE e.student_id=%s AND e.topic_id=t.id
                                   AND e.revoked_at IS NULL
                                   {entitlement_style_clause(conn)}))""",
                (asset_id, topic_id, preview, preview, student["student_id"]),
            ).fetchone()
        if not row:
            return jsonify({"error": "audio_not_available"}), 404
        token = issue_audio_token(
            str(student["student_id"]), str(topic_id), row["storage_key"], True, ttl=180
        )
        response = jsonify({"audio_url": f"/api/v1/private-audio/{topic_id}/{asset_id}"})
        secure = _secure_cookie()
        response.set_cookie(
            "learnwise_audio_access", token, httponly=True, secure=secure,
            samesite="Strict", path=f"/api/v1/private-audio/{topic_id}/{asset_id}",
            max_age=180,
        )
        return response, 200
    except AudioAccessError:
        return jsonify({"error": "audio_access_unavailable"}), 503
    except Exception:
        app.logger.exception("Private audio authorisation failed")
        return jsonify({"error": "audio_access_unavailable"}), 503


@app.get("/api/v1/private-audio/<topic_id>/<asset_id>")
def stream_private_audio(topic_id, asset_id):
    from audio_media import verify_audio_token, resolve_private_audio_path, AudioAccessError
    from audio_lessons import entitlement_style_clause, podcast_gate_clause
    from database import connection
    from flask import send_file
    student = _current_student()
    if not student:
        return jsonify({"error": "unauthenticated"}), 401
    preview = _owner_preview(student)
    try:
        token = request.cookies.get("learnwise_audio_access", "")
        claims = verify_audio_token(token)
        if claims.get("sub") != str(student["student_id"]) or claims.get("topic") != str(topic_id):
            return jsonify({"error": "audio_access_denied"}), 403
        with connection() as conn:
            row = conn.execute(
                f"""SELECT a.storage_key,a.mime_type FROM lesson_assets a
                   JOIN topics t ON t.id=a.topic_id
                   WHERE a.id=%s AND a.topic_id=%s
                     AND (t.status='published' OR %s)
                     AND a.review_status='approved'
                     AND a.asset_type IN ('teacher_audio','podcast_audio')
                     AND {podcast_gate_clause(conn)}
                     AND (%s OR EXISTS (SELECT 1 FROM entitlements e
                                 WHERE e.student_id=%s AND e.topic_id=t.id
                                   AND e.revoked_at IS NULL
                                   {entitlement_style_clause(conn)}))""",
                (asset_id, topic_id, preview, preview, student["student_id"]),
            ).fetchone()
        if not row or claims.get("key") != row["storage_key"]:
            return jsonify({"error": "audio_access_denied"}), 403
        if os.environ.get("AUDIO_STORAGE_BACKEND", "local").strip().lower() == "neon_s3":
            from audio_storage import get_private_audio_object
            stored = get_private_audio_object(row["storage_key"], request.headers.get("Range"))
            body = stored["Body"]
            response = Response(
                stream_with_context(body.iter_chunks(chunk_size=64 * 1024)),
                status=206 if request.headers.get("Range") else 200,
                mimetype=stored.get("ContentType") or row["mime_type"] or "application/octet-stream",
            )
            response.headers["Content-Length"] = str(stored["ContentLength"])
            if stored.get("ContentRange"):
                response.headers["Content-Range"] = stored["ContentRange"]
            response.headers["Accept-Ranges"] = "bytes"
        else:
            media_path = resolve_private_audio_path(
                os.environ.get("AUDIO_STORAGE_ROOT", ""), row["storage_key"]
            )
            response = send_file(
                media_path, mimetype=row["mime_type"] or "application/octet-stream",
                conditional=True, etag=True, max_age=0,
            )
        response.headers["Content-Disposition"] = "inline"
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = "default-src 'none'"
        return response
    except AudioAccessError:
        return jsonify({"error": "audio_unavailable"}), 404
    except Exception:
        app.logger.exception("Private audio stream failed")
        return jsonify({"error": "audio_unavailable"}), 503


@app.route("/api/v1/topics/<topic_id>/audio/<audio_style>/request",
           methods=["GET", "POST"])
def request_topic_audio(topic_id, audio_style):
    """On-demand generation queue/cache for one entitled audio style.

    Cache hit (ready approved asset) -> 200 ready + asset_id for the
    signed player. Cache miss -> POST queues ONE deduped generation
    request (migration 032) and returns 202 audio pending; GET only
    reports status. Generation itself never runs here: the owner batch
    generates + uploads + approves (see AUDIO_GENERATION.md).
    """
    from audio_lessons import (AUDIO_PRODUCTS, AudioLessonError,
                               entitlement_style_clause, normalise_audio_style,
                               podcast_gate_clause)
    from database import connection, table_columns
    student = _current_student(require_csrf=(request.method == "POST"))
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    preview = _owner_preview(student)
    try:
        style = normalise_audio_style(audio_style, default=None)
    except AudioLessonError as exc:
        return jsonify({"error": exc.code, "message": str(exc)}), exc.status
    asset_type = AUDIO_PRODUCTS[style]["asset_type"]
    try:
        with connection() as conn:
            topic = conn.execute(
                """SELECT t.id,t.title,t.class_level,s.slug AS subject_slug
                   FROM topics t JOIN subjects s ON s.id=t.subject_id
                   WHERE t.id=%s AND ((t.status='published'
                     AND t.curriculum_status='published') OR %s)""",
                (topic_id, preview)).fetchone()
            if not topic:
                return jsonify({"error": "topic_not_found"}), 404
            entitled = conn.execute(
                f"""SELECT 1 FROM entitlements e
                    WHERE e.student_id=%s AND e.topic_id=%s
                      AND e.revoked_at IS NULL
                      {entitlement_style_clause(conn, "'" + asset_type + "'")}
                    LIMIT 1""",
                (student["student_id"], topic_id)).fetchone()
            if not entitled and not preview:
                return jsonify({
                    "error": "audio_not_entitled",
                    "message": f"This topic is still locked - unlock "
                               f"{AUDIO_PRODUCTS[style]['title'].lower()} for it first. "
                               "Normal audio is \u20a6999 (one clear voice + Short "
                               "video); Podcast audio is \u20a61,999 (two hosts + "
                               "Short, Medium and Long videos, notes and transcript). "
                               "Stream on Think Tank only - learn on your phone, "
                               "any time, even when class was rushed."}), 403
            ready = conn.execute(
                f"""SELECT a.id FROM lesson_assets a
                    JOIN topics t ON t.id=a.topic_id
                    WHERE a.topic_id=%s AND a.asset_type=%s
                      AND a.review_status='approved'
                      AND {podcast_gate_clause(conn)}
                    ORDER BY a.version DESC LIMIT 1""",
                (topic_id, asset_type)).fetchone()
            if ready:
                if table_columns(conn, "audio_generation_requests")[
                        "audio_generation_requests"]:
                    conn.execute(
                        """UPDATE audio_generation_requests
                           SET status='ready', updated_at=now()
                           WHERE topic_id=%s AND audio_style=%s
                             AND status <> 'ready'""", (topic_id, style))
                return jsonify({"status": "ready", "audio_status": "ready",
                                "audio_style": style,
                                "asset_id": str(ready["id"])}), 200
            queued = False
            if request.method == "POST" and table_columns(
                    conn, "audio_generation_requests")["audio_generation_requests"]:
                script_hash = None
                try:
                    from audio_scripts import find_script
                    record = find_script(topic["subject_slug"],
                                         topic["class_level"],
                                         topic["title"], style)
                    script_hash = record["script_sha256"] if record else None
                except Exception:
                    script_hash = None
                conn.execute(
                    """INSERT INTO audio_generation_requests
                         (topic_id,audio_style,script_sha256,first_requested_by)
                       VALUES (%s,%s,%s,%s)
                       ON CONFLICT (topic_id,audio_style) DO UPDATE
                         SET request_count =
                               audio_generation_requests.request_count + 1,
                             updated_at = now()""",
                    (topic_id, style, script_hash, student["student_id"]))
                queued = True
            return jsonify({
                "status": "queued" if queued else "pending",
                "audio_status": "pending", "audio_style": style,
                "message": "Your audio is being prepared. "
                           "It is in the generation queue and will appear here "
                           "as soon as it is ready; you will not pay again."}), 202
    except Exception:
        app.logger.exception("Audio generation request failed")
        return jsonify({"error": "audio_request_unavailable"}), 503


@app.get("/api/v1/topics/<topic_id>")
def get_student_topic(topic_id):
    from audio_lessons import (ASSET_TYPE_TO_STYLE, audio_options,
                               entitlement_style_clause, podcast_gate_clause)
    from database import connection, table_columns
    student = _current_student()
    if not student:
        return jsonify({"error": "unauthenticated"}), 401
    # Staging-only: a "[QA TEST]" fixture topic may be shown so the Paystack sandbox
    # purchase can be exercised. It is never honoured outside APP_ENV=staging.
    qa_fixture_allowed = (os.environ.get("APP_ENV", "").strip().lower() == "staging"
                          and _feature_enabled("STAGING_QA_TOPIC_ENABLED"))
    preview = _owner_preview(student)
    try:
        with connection() as conn:
            topic = conn.execute(
                """SELECT t.id,t.class_level,t.title,t.summary,t.learning_objectives,
                          t.price_kobo,t.currency,s.name AS subject,s.slug AS subject_slug
                   FROM topics t JOIN subjects s ON s.id=t.subject_id
                   LEFT JOIN curriculum_versions cv ON cv.id=t.curriculum_version_id
                   LEFT JOIN curriculum_source_records csr ON csr.id=t.curriculum_source_record_id
                   WHERE t.id=%s AND t.status<>'archived'
                     AND ((t.status='published' AND t.curriculum_status='published'
                           AND cv.version_code='nerdc_ssec_2025'
                           AND csr.verification_status='approved')
                          OR (%s AND t.title LIKE %s)
                          OR %s)""",
                (topic_id, qa_fixture_allowed, "[QA TEST]%", preview),
            ).fetchone()
            if not topic:
                return jsonify({"error": "topic_not_found"}), 404
            # Owned audio styles (legacy NULL style = both). Shown with the
            # choice cards BEFORE payment, plus honest ready/pending state.
            has_style = "audio_style" in table_columns(
                conn, "entitlements")["entitlements"]
            style_expr = "audio_style" if has_style else "NULL"
            entitlement_rows = conn.execute(
                f"""SELECT {style_expr} AS audio_style FROM entitlements
                   WHERE student_id=%s AND topic_id=%s AND revoked_at IS NULL""",
                (student["student_id"], topic_id),
            ).fetchall()
            entitlement = bool(entitlement_rows) or preview
            if preview:
                entitlement_rows = [{"audio_style": None}]
            if any(r["audio_style"] is None for r in entitlement_rows):
                owned_styles = ["normal", "podcast"]
            else:
                owned_styles = sorted({r["audio_style"] for r in entitlement_rows})
            ready_rows = conn.execute(
                f"""SELECT DISTINCT a.asset_type FROM lesson_assets a
                   JOIN topics t ON t.id=a.topic_id
                   WHERE a.topic_id=%s AND a.review_status='approved'
                     AND a.asset_type IN ('teacher_audio','podcast_audio')
                     AND {podcast_gate_clause(conn)}""",
                (topic_id,),
            ).fetchall()
            availability = {ASSET_TYPE_TO_STYLE[r["asset_type"]]: "ready"
                            for r in ready_rows}
            assets = []
            if entitlement:
                assets = conn.execute(
                    f"""SELECT a.id,a.asset_type,a.duration_seconds,a.mime_type
                       FROM lesson_assets a
                       JOIN topics t ON t.id=a.topic_id
                       WHERE a.topic_id=%s AND a.review_status='approved'
                         AND a.asset_type IN ('teacher_audio','podcast_audio','transcript','notes')
                         AND {podcast_gate_clause(conn)}
                         AND (a.asset_type NOT IN ('teacher_audio','podcast_audio')
                              OR EXISTS (SELECT 1 FROM entitlements e
                                         WHERE e.student_id=%s AND e.topic_id=t.id
                                           AND e.revoked_at IS NULL
                                           {entitlement_style_clause(conn)}))
                       ORDER BY a.asset_type,a.version DESC""",
                    (topic_id, student["student_id"]),
                ).fetchall()
            # Video recommendations by duration band (Short/Medium/Long).
            # Normal unlocks Short; Podcast unlocks all three. Locked bands
            # are shown as a preview (title/channel/duration, no embed) so
            # the upsell is clear before payment. Curated bundled links are
            # the base; admin DB slots override per band.
            from video_lessons import (BAND_ORDER, curated_recommendations,
                                       public_video, unlocked_bands)
            band_rows = curated_recommendations(
                topic["subject_slug"], topic["class_level"], topic["title"])
            slot_cols = table_columns(conn, "topic_video_slots")["topic_video_slots"]
            if slot_cols:
                extra = [c for c in ("band", "channel_name", "duration_seconds")
                         if c in slot_cols]
                vrows = conn.execute(
                    f"""SELECT audio_style,slot_index,provider,title,embed_url,
                              poster_url,status{''.join(',' + c for c in extra)}
                       FROM topic_video_slots
                       WHERE status='ready'
                         AND (topic_id=%s OR (subject_slug=%s AND class_level=%s
                              AND topic_title=%s))
                       ORDER BY slot_index""",
                    (topic_id, topic["subject_slug"],
                     topic["class_level"], topic["title"])).fetchall()
                for r in vrows:
                    row = dict(r)
                    band = row.get("band") or {1: "short", 2: "medium",
                                               3: "long"}.get(row["slot_index"])
                    if band:
                        row["band"] = band
                        band_rows[band] = row
            unlocked = set(unlocked_bands(owned_styles))
            videos = [public_video(band_rows[b], locked=b not in unlocked)
                      for b in BAND_ORDER if b in band_rows]
        result = {key: (str(value) if key == "id" else value)
                  for key, value in topic.items()}
        result["has_access"] = bool(entitlement)
        result["preview"] = bool(preview)
        if preview:
            result["preview_label"] = ("Owner preview - AI-drafted, unofficial, "
                                       "not NERDC-authorised; not published")
        result["owned_audio_styles"] = owned_styles
        result["audio_options"] = audio_options(owned_styles, availability)
        result["videos"] = videos
        result["video_bands"] = [
            {"band": "short", "label": "Short", "range": "≤8 min",
             "unlocked_by": "Normal or Podcast"},
            {"band": "medium", "label": "Medium", "range": "9–25 min",
             "unlocked_by": "Podcast"},
            {"band": "long", "label": "Long", "range": "26+ min",
             "unlocked_by": "Podcast"}]
        result["assets"] = [
            {"id": str(a["id"]), "asset_type": a["asset_type"],
             "duration_seconds": a["duration_seconds"], "mime_type": a["mime_type"]}
            for a in assets
        ]
        return jsonify({"topic": result}), 200
    except Exception:
        app.logger.exception("Student topic detail failed")
        return jsonify({"error": "topic_unavailable"}), 503


@app.get("/api/v1/topics/<topic_id>/podcast/transcript")
def podcast_transcript(topic_id):
    """Podcast perk: on-site transcript/notes, chapters, traps.

    Entitled Podcast buyers only. Stream/read on site only: no download
    or attachment variant is offered (owner instruction).
    """
    from database import connection, table_columns
    student = _current_student()
    if not student:
        return jsonify({"error": "unauthenticated"}), 401
    try:
        with connection() as conn:
            topic = conn.execute(
                """SELECT t.title,t.class_level,s.name AS subject,s.slug AS subject_slug
                   FROM topics t JOIN subjects s ON s.id=t.subject_id WHERE t.id=%s""",
                (topic_id,)).fetchone()
            if not topic:
                return jsonify({"error": "topic_not_found"}), 404
            has_style = "audio_style" in table_columns(conn, "entitlements")["entitlements"]
            clause = "AND (audio_style IS NULL OR audio_style='podcast')" if has_style else ""
            entitled = conn.execute(
                f"""SELECT 1 FROM entitlements WHERE student_id=%s AND topic_id=%s
                    AND revoked_at IS NULL {clause} LIMIT 1""",
                (student["student_id"], topic_id)).fetchone()
            if not entitled:
                return jsonify({"error": "podcast_not_entitled",
                                "message": "Transcript and study notes come with Podcast audio (\u20a61,999 for this topic): 1. Read the full transcript on site - revise quietly and save data. 2. Study notes with memory tricks and exam traps - the key points, without replaying everything. 3. Two hosts, basic to pro, plus Short + Medium + Long videos. Stream/read on Think Tank only - no downloads."}), 403
        from audio_scripts import find_script
        from video_lessons import build_podcast_notes
        record = find_script(topic["subject_slug"], topic["class_level"],
                             topic["title"], "podcast")
        if not record:
            return jsonify({"error": "transcript_pending"}), 404
        record = {**record, "subject": topic["subject"]}
        notes = build_podcast_notes(record)
        if request.args.get("download"):
            return jsonify({"error": "download_not_available",
                            "message": "Audio, video and notes stream on Think Tank only and cannot be downloaded - that is how your paid lesson stays safe in your account."}), 403
        return jsonify({"topic_title": topic["title"], **notes}), 200
    except Exception:
        app.logger.exception("Podcast transcript failed")
        return jsonify({"error": "transcript_unavailable"}), 503


@app.get("/api/v1/student/saved-lessons")
def student_saved_lessons_list():
    student = _current_student()
    if not student:
        return jsonify({"error": "unauthenticated"}), 401
    try:
        from student_saved_lessons import list_saved_lessons
        return jsonify(list_saved_lessons(student["student_id"])), 200
    except Exception:
        app.logger.exception("Student saved lessons list failed")
        return jsonify({"error": "saved_lessons_unavailable"}), 503


@app.post("/api/v1/student/saved-lessons/<topic_id>")
def student_save_lesson(topic_id):
    import uuid
    student = _current_student(require_csrf=True)
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    try:
        topic_id = str(uuid.UUID(topic_id))
    except (TypeError, ValueError, AttributeError):
        return jsonify({"error": "lesson_not_available"}), 404
    try:
        from student_saved_lessons import save_lesson, SavedLessonError
        result = save_lesson(student["student_id"], topic_id)
        return jsonify(result), 200 if result["already_saved"] else 201
    except SavedLessonError as exc:
        return jsonify({"error": exc.code}), exc.status
    except Exception:
        app.logger.exception("Student save lesson failed")
        return jsonify({"error": "save_lesson_unavailable"}), 503


@app.delete("/api/v1/student/saved-lessons/<topic_id>")
def student_remove_saved_lesson(topic_id):
    import uuid
    student = _current_student(require_csrf=True)
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    try:
        topic_id = str(uuid.UUID(topic_id))
    except (TypeError, ValueError, AttributeError):
        return jsonify({"error": "lesson_not_available"}), 404
    try:
        from student_saved_lessons import remove_saved_lesson
        return jsonify(remove_saved_lesson(student["student_id"], topic_id)), 200
    except Exception:
        app.logger.exception("Student remove saved lesson failed")
        return jsonify({"error": "remove_saved_lesson_unavailable"}), 503


# --- Think Tank features: bookmarks toggle, global search, Continue
# Learning, weak-topic coach, Notification Centre (migration 033) ---
@app.post("/api/v1/student/saved-lessons/<topic_id>/toggle")
def student_toggle_saved_lesson(topic_id):
    import uuid
    student = _current_student(require_csrf=True)
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    try:
        topic_id = str(uuid.UUID(topic_id))
    except (TypeError, ValueError, AttributeError):
        return jsonify({"error": "lesson_not_available"}), 404
    try:
        from student_saved_lessons import toggle_lesson, SavedLessonError
        return jsonify(toggle_lesson(student["student_id"], topic_id)), 200
    except SavedLessonError as exc:
        return jsonify({"error": exc.code}), exc.status
    except Exception:
        app.logger.exception("Student bookmark toggle failed")
        return jsonify({"error": "bookmark_unavailable"}), 503


@app.get("/api/v1/search")
def global_search():
    """Search Bank: topics, lessons, questions and subjects, exact first."""
    query = request.args.get("q", "").strip()[:100]
    try:
        from search_bank import search_bank
        result = search_bank(query)
    except Exception:
        app.logger.exception("Search Bank failed")
        return jsonify({"error": "search_unavailable"}), 503
    result["topics"] = result["exact"] + result["related"]
    result["subjects"] = [r for r in result["topics"]
                          if r["kind"] == "subject"]
    return jsonify(result), 200


@app.get("/payment-return")
@app.get("/payment-return.html")
def payment_return_page():
    return send_from_directory(_FRONTEND_DIR, "payment-return.html")


@app.get("/search")
@app.get("/search.html")
def search_bank_page():
    return send_from_directory(_FRONTEND_DIR, "search.html")


@app.get("/api/v1/student/continue-learning")
def student_continue_learning():
    student = _current_student()
    if not student:
        return jsonify({"error": "unauthenticated"}), 401
    try:
        from discovery import continue_learning
        return jsonify(continue_learning(student["student_id"])), 200
    except Exception:
        app.logger.exception("Continue learning failed")
        return jsonify({"error": "continue_learning_unavailable"}), 503


@app.get("/api/v1/student/weak-topics")
def student_weak_topics():
    student = _current_student()
    if not student:
        return jsonify({"error": "unauthenticated"}), 401
    try:
        from discovery import weak_topic_coach
        return jsonify(weak_topic_coach(
            student["student_id"], student.get("class_level"))), 200
    except Exception:
        app.logger.exception("Weak-topic coach failed")
        return jsonify({"error": "weak_topics_unavailable"}), 503


@app.get("/api/v1/student/notifications")
def student_notifications_list():
    student = _current_student()
    if not student:
        return jsonify({"error": "unauthenticated"}), 401
    try:
        from notifications import list_notifications
        limit = request.args.get("limit", 50)
        return jsonify(list_notifications(
            student["student_id"], limit=int(limit) if str(limit).isdigit() else 50,
            unread_only=request.args.get("unread_only") in ("1", "true"))), 200
    except Exception:
        app.logger.exception("Notification list failed")
        return jsonify({"error": "notifications_unavailable"}), 503


@app.put("/api/v1/student/notifications/preferences")
def student_notification_preferences():
    student = _current_student(require_csrf=True)
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    data = request.get_json(silent=True) or {}
    try:
        from notifications import set_preference, NotificationError
        return jsonify(set_preference(
            student["student_id"], data.get("notifications_enabled"))), 200
    except NotificationError as exc:
        return jsonify({"error": exc.code}), exc.status
    except Exception:
        app.logger.exception("Notification preference update failed")
        return jsonify({"error": "notifications_unavailable"}), 503


@app.post("/api/v1/student/notifications/read-all")
def student_notifications_read_all():
    student = _current_student(require_csrf=True)
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    try:
        from notifications import mark_all_read
        return jsonify(mark_all_read(student["student_id"])), 200
    except Exception:
        app.logger.exception("Notification read-all failed")
        return jsonify({"error": "notifications_unavailable"}), 503


@app.post("/api/v1/student/notifications/<notification_id>/read")
def student_notification_read(notification_id):
    import uuid
    student = _current_student(require_csrf=True)
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    try:
        notification_id = str(uuid.UUID(notification_id))
    except (TypeError, ValueError, AttributeError):
        return jsonify({"error": "notification_not_found"}), 404
    try:
        from notifications import mark_read, NotificationError
        return jsonify(mark_read(student["student_id"], notification_id)), 200
    except NotificationError as exc:
        return jsonify({"error": exc.code}), exc.status
    except Exception:
        app.logger.exception("Notification mark-read failed")
        return jsonify({"error": "notifications_unavailable"}), 503


def _broadcast_admin(require_csrf=False):
    """Admin session authorised to broadcast (owner/support), else None.
    Returns (session, error_response)."""
    session = _current_admin(require_csrf=require_csrf)
    if not session:
        return None, (jsonify({"error": "unauthenticated_or_csrf_failed"}), 401)
    from admin_policy import require
    try:
        require(session.get("principal"), "student.support")
    except PermissionError:
        return None, (jsonify({"error": "forbidden"}), 403)
    return session, None


@app.post("/api/v1/admin/notifications/broadcast")
def admin_notification_broadcast():
    session, error = _broadcast_admin(require_csrf=True)
    if error:
        return error
    data = request.get_json(silent=True) or {}
    try:
        from notifications import broadcast_to_students, NotificationError
        result = broadcast_to_students(
            session["admin_id"], data.get("title"), data.get("body"),
            data.get("link_url"))
        return jsonify(result), 201
    except NotificationError as exc:
        return jsonify({"error": exc.code}), exc.status
    except Exception:
        app.logger.exception("Admin broadcast failed")
        return jsonify({"error": "broadcast_unavailable"}), 503


@app.get("/api/v1/admin/notifications/broadcasts")
def admin_notification_broadcasts():
    session, error = _broadcast_admin()
    if error:
        return error
    try:
        from notifications import list_broadcasts
        return jsonify(list_broadcasts()), 200
    except Exception:
        app.logger.exception("Admin broadcast list failed")
        return jsonify({"error": "broadcast_unavailable"}), 503



# --- Student suggestions: every section -> ranked owner digest ---
@app.get("/assets/think-tank-logo.png")
@app.get("/favicon.png")
@app.get("/favicon.ico")
def think_tank_logo():
    import base64
    from flask import Response, request as _rq
    from logo_asset import LOGO_PNG_B64, FAVICON_PNG_B64
    data = FAVICON_PNG_B64 if "favicon" in _rq.path else LOGO_PNG_B64
    r = Response(base64.b64decode(data), mimetype="image/png")
    r.headers["Cache-Control"] = "public, max-age=604800"
    return r


@app.get("/assets/help-bot/<name>.jpg")
def help_bot_avatar(name):
    import base64
    from flask import Response
    from help_bot_avatars import AVATARS
    data = AVATARS.get(name)
    if not data:
        return jsonify({"error": "not_found"}), 404
    response = Response(base64.b64decode(data), mimetype="image/jpeg")
    response.headers["Cache-Control"] = "public, max-age=604800"
    return response


@app.post("/api/v1/help-bot/ask")
def help_bot_ask():
    data = request.get_json(silent=True) or {}
    try:
        from help_bot import answer
        return jsonify(answer(data.get("question"))), 200
    except Exception:
        app.logger.exception("Help bot failed")
        return jsonify({"error": "help_bot_unavailable"}), 503


@app.get("/api/v1/student/help-bot-avatar")
def read_help_bot_avatar():
    student = _current_student()
    if not student:
        return jsonify({"error": "unauthenticated"}), 401
    try:
        from help_bot_avatar_choice import get_choice, AvatarChoiceError
        return jsonify(get_choice(student["student_id"])), 200
    except AvatarChoiceError as exc:
        return jsonify({"error": exc.code}), exc.status
    except Exception:
        app.logger.exception("Help bot avatar read failed")
        return jsonify({"error": "help_bot_avatar_unavailable"}), 503


@app.put("/api/v1/student/help-bot-avatar")
def choose_help_bot_avatar():
    student = _current_student(require_csrf=True)
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    data = request.get_json(silent=True) or {}
    try:
        from help_bot_avatar_choice import save_choice, AvatarChoiceError
        return jsonify(save_choice(student["student_id"], data)), 200
    except AvatarChoiceError as exc:
        return jsonify({"error": exc.code}), exc.status
    except Exception:
        app.logger.exception("Help bot avatar save failed")
        return jsonify({"error": "help_bot_avatar_unavailable"}), 503


@app.post("/api/v1/student/suggestions")
def student_create_suggestion():
    student=_current_student(require_csrf=True)
    if not student: return jsonify({"error":"unauthenticated_or_csrf_failed"}),401
    data=request.get_json(silent=True) or {}
    try:
        from suggestions import create_suggestion,SuggestionError
        return jsonify(create_suggestion(student["student_id"],student.get("class_level"),data)),201
    except SuggestionError as e: return jsonify({"error":e.code}),e.status
    except Exception:
        app.logger.exception("Suggestion create failed"); return jsonify({"error":"suggestions_unavailable"}),503

@app.get("/api/v1/admin/suggestions/summary")
def admin_suggestions_summary():
    session,error=_broadcast_admin()
    if error: return error
    try:
        from suggestions import admin_summary
        return jsonify(admin_summary(request.args.get("days",30))),200
    except Exception:
        app.logger.exception("Suggestion summary failed"); return jsonify({"error":"suggestions_unavailable"}),503

@app.get("/api/v1/admin/suggestions/export.csv")
def admin_suggestions_export():
    session,error=_broadcast_admin()
    if error: return error
    from suggestions import export_csv
    return app.response_class(export_csv(),mimetype="text/csv",headers={"Content-Disposition":"attachment; filename=think-tank-suggestions.csv"})

@app.patch("/api/v1/admin/suggestions/<suggestion_id>")
def admin_suggestion_status(suggestion_id):
    import uuid
    session,error=_broadcast_admin(require_csrf=True)
    if error: return error
    try: suggestion_id=str(uuid.UUID(suggestion_id))
    except Exception: return jsonify({"error":"suggestion_not_found"}),404
    data=request.get_json(silent=True) or {}
    try:
        from suggestions import set_status,SuggestionError
        return jsonify(set_status(suggestion_id,data.get("status"))),200
    except SuggestionError as e: return jsonify({"error":e.code}),e.status

@app.post("/api/v1/student/behaviour")
def student_behaviour_event():
    student=_current_student(require_csrf=True)
    if not student: return jsonify({"error":"unauthenticated_or_csrf_failed"}),401
    data=request.get_json(silent=True) or {}
    try:
        from upscale import record_behaviour_event,UpscaleError
        return jsonify(record_behaviour_event(student["student_id"],data)),201
    except UpscaleError as e: return jsonify({"error":e.code}),e.status
    except Exception:
        app.logger.exception("Behaviour event failed"); return jsonify({"error":"behaviour_unavailable"}),503

@app.get("/api/v1/admin/analytics/summary")
def admin_analytics_summary():
    session,error=_broadcast_admin()
    if error: return error
    try:
        from upscale import admin_analytics
        return jsonify(admin_analytics(request.args.get("days",30))),200
    except Exception:
        app.logger.exception("Analytics summary failed"); return jsonify({"error":"analytics_unavailable"}),503

@app.get("/api/v1/admin/finance/summary")
def admin_finance_summary():
    session,error=_broadcast_admin()
    if error: return error
    from finance import finance_summary
    return jsonify(finance_summary(request.args.get("days",30))),200

@app.get("/api/v1/admin/finance/export.csv")
def admin_finance_csv():
    if not _current_admin(): return redirect("/admin/login")
    from finance import finance_csv
    from flask import Response
    return Response(finance_csv(request.args.get("days",30)),mimetype="text/csv",headers={"Content-Disposition":"attachment; filename=think-tank-earnings.csv","Cache-Control":"no-store"})

@app.get("/admin/finance")
def admin_finance_page():
    if not _current_admin(): return redirect("/admin/login")
    response=send_from_directory(_ADMIN_DIR,"finance.html")
    response.headers["Cache-Control"]="no-store"; return response

@app.get("/admin/refinery")
def admin_refinery_page():
    if not _current_admin(): return redirect("/admin/login")
    response=send_from_directory(_ADMIN_DIR,"refinery.html")
    response.headers["Cache-Control"]="no-store"; return response

@app.get("/admin/analytics")
def admin_analytics_page():
    if not _current_admin(): return redirect("/admin/login")
    response=send_from_directory(_ADMIN_DIR,"analytics.html")
    response.headers["Cache-Control"]="no-store"; return response

@app.get("/admin/suggestions")
def admin_suggestions_page():
    if not _current_admin(): return redirect("/admin/login")
    response=send_from_directory(_ADMIN_DIR,"suggestions.html")
    response.headers["Cache-Control"]="no-store"; return response



# --- Refinery: soft tech skills for Think Tank students only ---
# Student section "Refinery" (/refinery). Admin REFINERY stays
# /admin/refinery; curated course links are managed there via
# /api/v1/admin/refinery-links.
@app.get("/refinery")
@app.get("/refinery.html")
def refinery_skills_page():
    return send_from_directory(_FRONTEND_DIR, "refinery.html")

@app.get("/api/v1/refinery/catalog")
def refinery_catalog():
    from refinery_skills import (catalog, completed_for, curated_links,
                                 entitlements_for)
    student = _current_student()
    if not student:
        return jsonify({"error": "sign_in_first",
                        "message": "Sign in first. Refinery is for Think "
                                   "Tank students."}), 401
    sid = student["student_id"]
    return jsonify(catalog(entitlements_for(sid), completed_for(sid),
                           curated_links(), signed_in=True)), 200

@app.get("/api/v1/refinery/lessons/<lesson_id>")
def refinery_lesson(lesson_id):
    from refinery_skills import (RefineryError, entitlements_for,
                                 lesson_detail)
    student = _current_student()
    if not student:
        return jsonify({"error": "sign_in_first"}), 401
    try:
        return jsonify(lesson_detail(
            entitlements_for(student["student_id"]), lesson_id)), 200
    except RefineryError as exc:
        return jsonify({"error": exc.code, "message": str(exc)}), exc.status

@app.post("/api/v1/refinery/lessons/<lesson_id>/complete")
def refinery_lesson_complete(lesson_id):
    from refinery_skills import RefineryError, mark_complete
    student = _current_student(require_csrf=True)
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    try:
        return jsonify(mark_complete(student["student_id"], lesson_id)), 200
    except RefineryError as exc:
        return jsonify({"error": exc.code, "message": str(exc)}), exc.status
    except Exception:
        app.logger.exception("Refinery progress failed")
        return jsonify({"error": "refinery_unavailable"}), 503

@app.post("/api/v1/refinery/certificate")
def refinery_certificate():
    from refinery_skills import RefineryError, issue_certificate
    student = _current_student(require_csrf=True)
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    data = request.get_json(silent=True) or {}
    try:
        return jsonify(issue_certificate(
            student["student_id"], data.get("skill"),
            student.get("display_name"),
            level_slug=data.get("level") or "pro",
            email=student.get("email"))), 200
    except RefineryError as exc:
        return jsonify({"error": exc.code, "message": str(exc)}), exc.status
    except Exception:
        app.logger.exception("Refinery certificate failed")
        return jsonify({"error": "refinery_unavailable"}), 503

@app.post("/api/v1/refinery/checkout")
def refinery_checkout():
    if not _feature_enabled("PAYMENTS_ENABLED"):
        return jsonify({"error": "payments_temporarily_disabled"}), 503
    from payment_orders import PaymentOrderError, create_refinery_checkout
    student = _current_student(require_csrf=True)
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    data = request.get_json(silent=True) or {}
    try:
        return jsonify(create_refinery_checkout(
            student["student_id"], data.get("plan"),
            data.get("skill"))), 201
    except PaymentOrderError as exc:
        return jsonify({"error": exc.code, "message": str(exc)}), exc.status
    except Exception:
        app.logger.exception("Refinery checkout failed")
        return jsonify({"error": "checkout_unavailable"}), 503


@app.get("/api/v1/refinery/dashboard")
def refinery_dashboard():
    from refinery_capacity import dashboard
    from refinery_skills import completed_for, entitlements_for
    student=_current_student()
    if not student: return jsonify({"error":"sign_in_first"}),401
    sid=student["student_id"]
    return jsonify(dashboard(sid, entitlements_for(sid), completed_for(sid))),200

@app.post("/api/v1/refinery/checklist")
def refinery_checklist_tick():
    from refinery_capacity import tick_checklist
    student=_current_student(require_csrf=True)
    if not student: return jsonify({"error":"unauthenticated_or_csrf_failed"}),401
    d=request.get_json(silent=True) or {}
    try: return jsonify(tick_checklist(student["student_id"], d.get("enrollment_id"), d.get("item"), bool(d.get("done",True)))),200
    except Exception:
        app.logger.exception("Refinery checklist failed")
        return jsonify({"error":"refinery_unavailable"}),503

@app.post("/api/v1/refinery/proof")
def refinery_proof_submit():
    from refinery_capacity import submit_proof
    student=_current_student(require_csrf=True)
    if not student: return jsonify({"error":"unauthenticated_or_csrf_failed"}),401
    d=request.get_json(silent=True) or {}
    try: return jsonify(submit_proof(student["student_id"], d.get("skill"), student.get("display_name"), d.get("proof_name"), d.get("url"), d.get("provider") or "")),201
    except Exception:
        app.logger.exception("Refinery proof failed")
        return jsonify({"error":"refinery_unavailable"}),503

@app.post("/api/v1/refinery/receipt")
def refinery_receipt_submit():
    from refinery_capacity import submit_receipt
    student=_current_student(require_csrf=True)
    if not student: return jsonify({"error":"unauthenticated_or_csrf_failed"}),401
    d=request.get_json(silent=True) or {}
    try: return jsonify(submit_receipt(student["student_id"], d.get("enrollment_id"), student.get("display_name"), student.get("email"), d)),201
    except Exception:
        app.logger.exception("Refinery receipt failed")
        return jsonify({"error":"refinery_unavailable"}),503

@app.get("/api/v1/admin/refinery-problems")
def admin_refinery_problems():
    session,error=_broadcast_admin()
    if error: return error
    from refinery_capacity import admin_problems, queue_due_helps
    try:
        helps=queue_due_helps()
        return jsonify(dict(admin_problems(), helps_queued=helps)),200
    except Exception:
        app.logger.exception("Refinery problems failed")
        return jsonify({"error":"refinery_unavailable"}),503

@app.post("/api/v1/admin/refinery-receipts/<receipt_id>/decide")
def admin_refinery_receipt_decide(receipt_id):
    session,error=_broadcast_admin(require_csrf=True)
    if error: return error
    from refinery_capacity import admin_decide_receipt
    d=request.get_json(silent=True) or {}
    return jsonify(admin_decide_receipt(receipt_id, d.get("action"))),200

@app.get("/api/v1/admin/refinery-links")
def admin_refinery_links_list():
    session, error = _broadcast_admin()
    if error: return error
    from refinery_skills import curated_links
    return jsonify({"links": curated_links()}), 200

@app.post("/api/v1/admin/refinery-links")
def admin_refinery_links_create():
    session, error = _broadcast_admin(require_csrf=True)
    if error: return error
    from refinery_skills import RefineryError, add_curated_link
    data = request.get_json(silent=True) or {}
    try:
        return jsonify(add_curated_link(session["admin_id"], data)), 201
    except RefineryError as exc:
        return jsonify({"error": exc.code, "message": str(exc)}), exc.status
    except Exception:
        app.logger.exception("Refinery curated link failed")
        return jsonify({"error": "refinery_unavailable"}), 503

@app.delete("/api/v1/admin/refinery-links/<link_id>")
def admin_refinery_links_delete(link_id):
    import uuid
    session, error = _broadcast_admin(require_csrf=True)
    if error: return error
    try: link_id = str(uuid.UUID(link_id))
    except Exception: return jsonify({"error": "link_not_found"}), 404
    from refinery_skills import remove_curated_link
    return jsonify(remove_curated_link(link_id)), 200


@app.get("/api/v1/refinery/community")
def refinery_community_list():
    # Advanced + Pro only; Basic/free get the upsell, not the room.
    from refinery_skills import (RefineryError, community_list,
                                 entitlements_for)
    student = _current_student()
    if not student:
        return jsonify({"error": "sign_in_first"}), 401
    try:
        return jsonify(community_list(
            entitlements_for(student["student_id"]),
            request.args.get("limit", 50))), 200
    except RefineryError as exc:
        return jsonify({"error": exc.code, "message": str(exc)}), exc.status

@app.post("/api/v1/refinery/community")
def refinery_community_post():
    from refinery_skills import RefineryError, community_post
    student = _current_student(require_csrf=True)
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    data = request.get_json(silent=True) or {}
    try:
        from refinery_skills import entitlements_for
        return jsonify(community_post(
            student["student_id"], data.get("body"),
            data.get("kind") or "community",
            entitlements=entitlements_for(student["student_id"]),
            skill=data.get("skill"))), 201
    except RefineryError as exc:
        return jsonify({"error": exc.code, "message": str(exc)}), exc.status
    except Exception:
        app.logger.exception("Refinery community post failed")
        return jsonify({"error": "community_unavailable"}), 503

@app.post("/api/v1/admin/refinery-community/<post_id>/moderate")
def admin_refinery_community_moderate(post_id):
    import uuid
    session, error = _broadcast_admin(require_csrf=True)
    if error: return error
    try: post_id = str(uuid.UUID(post_id))
    except Exception: return jsonify({"error": "post_not_found"}), 404
    from refinery_skills import RefineryError, community_moderate
    data = request.get_json(silent=True) or {}
    try:
        return jsonify(community_moderate(
            post_id, data.get("action"),
            student_id=data.get("student_id"))), 200
    except RefineryError as exc:
        return jsonify({"error": exc.code, "message": str(exc)}), exc.status
    except Exception:
        app.logger.exception("Refinery moderation failed")
        return jsonify({"error": "moderation_unavailable"}), 503


# --- Side Hustle referrals: earn even if not currently subscribed ---
@app.get("/side-hustle")
@app.get("/wallet")
@app.get("/side-hustle.html")
def side_hustle_page():
    return send_from_directory(_FRONTEND_DIR, "side-hustle.html")

@app.get("/api/v1/side-hustle/wallet")
def side_hustle_wallet():
    student=_current_student()
    if not student: return jsonify({"error":"sign_in_first","message":"Sign in first. You earn even if you are not currently subscribed."}),401
    from side_hustle import wallet
    try: return jsonify(wallet(student["student_id"])),200
    except Exception:
        app.logger.exception("Side Hustle wallet failed")
        return jsonify({"error":"side_hustle_unavailable"}),503

@app.post("/api/v1/side-hustle/bank")
def side_hustle_bank():
    student=_current_student(require_csrf=True)
    if not student: return jsonify({"error":"unauthenticated_or_csrf_failed"}),401
    from side_hustle import SideHustleError, save_bank
    try: return jsonify(save_bank(student["student_id"], request.get_json(silent=True) or {})),200
    except SideHustleError as e: return jsonify({"error":e.code,"message":str(e)}),e.status

@app.post("/api/v1/side-hustle/payout")
def side_hustle_payout():
    student=_current_student(require_csrf=True)
    if not student: return jsonify({"error":"unauthenticated_or_csrf_failed"}),401
    from side_hustle import SideHustleError, request_payout
    data=request.get_json(silent=True) or {}
    amt=data.get("amount_kobo")
    if amt is None and data.get("amount_naira") is not None:
        amt=int(float(data["amount_naira"])*100)
    try: return jsonify(request_payout(student["student_id"], amt)),201
    except SideHustleError as e: return jsonify({"error":e.code,"message":str(e)}),e.status

@app.get("/api/v1/admin/side-hustle")
def admin_side_hustle():
    session,error=_broadcast_admin()
    if error: return error
    from side_hustle import admin_dashboard
    try: return jsonify(admin_dashboard()),200
    except Exception: return jsonify({"error":"side_hustle_unavailable","payouts":[],"flagged_earnings":[],"wallets":[]}),503

@app.post("/api/v1/admin/side-hustle/action")
def admin_side_hustle_action():
    session,error=_broadcast_admin(require_csrf=True)
    if error: return error
    from side_hustle import SideHustleError, admin_action
    data=request.get_json(silent=True) or {}
    try:
        return jsonify(admin_action(data.get("action"), payout_id=data.get("payout_id"),
            student_id=data.get("student_id"), note=data.get("note"))),200
    except SideHustleError as e: return jsonify({"error":e.code,"message":str(e)}),e.status


# --- My Freebies wallet: auto-granted, announced, never expires ---
@app.get("/my-freebies")
@app.get("/my-freebies.html")
def my_freebies_page():
    return send_from_directory(_FRONTEND_DIR, "my-freebies.html")

@app.get("/api/v1/my-freebies")
def my_freebies_wallet():
    student=_current_student()
    if not student: return jsonify({"error":"sign_in_first","message":"Sign in first. Your My Freebies wallet is waiting, and freebies never expire."}),401
    from freebies import wallet
    try: return jsonify(wallet(student["student_id"])),200
    except Exception:
        app.logger.exception("My Freebies wallet failed")
        return jsonify({"error":"freebies_unavailable"}),503

@app.post("/api/v1/my-freebies/use")
def my_freebies_use():
    student=_current_student(require_csrf=True)
    if not student: return jsonify({"error":"unauthenticated_or_csrf_failed"}),401
    from freebies import FreebieError, use_freebie
    data=request.get_json(silent=True) or {}
    try: return jsonify(use_freebie(student["student_id"], data.get("freebie_id"))),200
    except FreebieError as e: return jsonify({"error":e.code,"message":str(e)}),e.status

@app.post("/api/v1/my-freebies/ack")
def my_freebies_ack():
    student=_current_student(require_csrf=True)
    if not student: return jsonify({"error":"unauthenticated_or_csrf_failed"}),401
    from freebies import ack_announcements
    try: return jsonify(ack_announcements(student["student_id"])),200
    except Exception: return jsonify({"error":"freebies_unavailable"}),503

@app.get("/api/v1/admin/freebies")
def admin_freebies():
    session,error=_broadcast_admin()
    if error: return error
    from freebies import admin_dashboard
    try: return jsonify(admin_dashboard()),200
    except Exception: return jsonify({"error":"freebies_unavailable","definitions":[],"rules":[],"grants":[]}),503

@app.post("/api/v1/admin/freebies/action")
def admin_freebies_action():
    session,error=_broadcast_admin(require_csrf=True)
    if error: return error
    from freebies import FreebieError, admin_action
    data=request.get_json(silent=True) or {}
    try: return jsonify(admin_action(data.get("action"), data)),200
    except FreebieError as e: return jsonify({"error":e.code,"message":str(e)}),e.status


# --- ALIVE ME preset avatar: static free, live+speaking in Fun Zone ---
@app.get("/alive-me")
@app.get("/alive-me.html")
@app.get("/my-ai-twin")
@app.get("/my-ai-twin.html")
def alive_me_page():
    return send_from_directory(_FRONTEND_DIR, "my-ai-twin.html")

@app.get("/api/v1/my-space")
def my_space_state():
    student = _current_student()
    if not student:
        return jsonify({"error": "sign_in_first", "message":
            "Sign in first. Your My Space is waiting for you."}), 401
    from live_avatar import my_space, LiveAvatarError
    try: return jsonify(my_space(student["student_id"])), 200
    except LiveAvatarError as e: return _alive_error(e)
    except Exception:
        app.logger.exception("My Space failed")
        return jsonify({"error": "my_space_unavailable"}), 503

def _alive_error(e):
    return jsonify({"error": e.code, "message": str(e),
                    "upsell_price_kobo": 199900}), e.status

@app.get("/api/v1/live-avatar")
def live_avatar_state():
    student = _current_student()
    if not student:
        return jsonify({"error": "sign_in_first", "message":
            "Sign in first, then meet your Alive Me: your own face, "
            "alive inside Think Tank."}), 401
    from live_avatar import state, LiveAvatarError
    try: return jsonify(state(student["student_id"])), 200
    except LiveAvatarError as e: return _alive_error(e)
    except Exception:
        app.logger.exception("Alive Me state failed")
        return jsonify({"error": "alive_me_unavailable"}), 503

@app.post("/api/v1/live-avatar/photo")
def live_avatar_upload():
    student = _current_student(require_csrf=True)
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    from live_avatar import save_photo, LiveAvatarError
    from profile_photo import MAX_PHOTO_BYTES
    upload = request.files.get("photo")
    if upload is None:
        return jsonify({"error": "photo_required", "message":
            "Choose your own decent photo first."}), 400
    truth = lambda k: str(request.form.get(k, "")).lower() in ("true", "1", "yes", "on")
    try:
        return jsonify(save_photo(
            student["student_id"],
            upload.stream.read(MAX_PHOTO_BYTES + 1),
            style=request.form.get("style") or "exact_professional",
            voice=request.form.get("voice") or "warm_teacher",
            consent=truth("consent"), own_photo=truth("own_photo"),
            decent=truth("decent"),
            no_impersonation=truth("no_impersonation"),
            parent_consent=truth("parent_consent"))), 201
    except LiveAvatarError as e: return _alive_error(e)

@app.get("/api/v1/live-avatar/photo")
def live_avatar_photo():
    student = _current_student()
    if not student: return jsonify({"error": "unauthenticated"}), 401
    from live_avatar import get_photo, LiveAvatarError
    try:
        raw, mime = get_photo(student["student_id"])
    except LiveAvatarError as e: return _alive_error(e)
    resp = Response(raw, mimetype=mime)
    resp.headers["Cache-Control"] = "private, no-store"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp

@app.post("/api/v1/live-avatar/choose")
def live_avatar_choose():
    student = _current_student(require_csrf=True)
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    from live_avatar import choose, LiveAvatarError
    data = request.get_json(silent=True) or {}
    try:
        return jsonify(choose(student["student_id"],
                              style=data.get("style"),
                              voice=data.get("voice"))), 200
    except LiveAvatarError as e: return _alive_error(e)

@app.post("/api/v1/live-avatar/animation")
def live_avatar_animation():
    # Server-side Fun Zone gate: free/static can never animate or speak.
    student = _current_student(require_csrf=True)
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    from live_avatar import animation, LiveAvatarError
    data = request.get_json(silent=True) or {}
    try:
        return jsonify(animation(student["student_id"],
                                 data.get("animation"))), 200
    except LiveAvatarError as e: return _alive_error(e)

@app.post("/api/v1/live-avatar/sharing")
def live_avatar_sharing():
    student = _current_student(require_csrf=True)
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    from live_avatar import set_sharing, LiveAvatarError
    data = request.get_json(silent=True) or {}
    try:
        return jsonify(set_sharing(student["student_id"],
                                   bool(data.get("share_public")),
                                   consent=bool(data.get("consent")))), 200
    except LiveAvatarError as e: return _alive_error(e)

@app.delete("/api/v1/live-avatar")
def live_avatar_delete():
    student = _current_student(require_csrf=True)
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    from live_avatar import delete_avatar, LiveAvatarError
    try: return jsonify(delete_avatar(student["student_id"])), 200
    except LiveAvatarError as e: return _alive_error(e)

@app.post("/api/v1/live-avatar/parent-code")
def live_avatar_parent_code():
    student = _current_student(require_csrf=True)
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    from live_avatar import new_parent_code, LiveAvatarError
    try: return jsonify(new_parent_code(student["student_id"])), 201
    except LiveAvatarError as e: return _alive_error(e)

@app.delete("/api/v1/live-avatar/parent-code")
def live_avatar_parent_code_revoke():
    student = _current_student(require_csrf=True)
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    from live_avatar import revoke_parent_code
    return jsonify(revoke_parent_code(student["student_id"])), 200

@app.post("/api/v1/live-avatar/parent-view")
def live_avatar_parent_view():
    from live_avatar import parent_view, LiveAvatarError
    data = request.get_json(silent=True) or {}
    try: return jsonify(parent_view(data.get("code"))), 200
    except LiveAvatarError as e: return _alive_error(e)

@app.get("/parents")
@app.get("/parents.html")
def parents_page():
    return send_from_directory(_FRONTEND_DIR, "parents.html")

def _parent_error(e):
    return jsonify({"error": e.code, "message": str(e)}), e.status

@app.post("/api/v1/parents/invite")
def parents_invite():
    student = _current_student(require_csrf=True)
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    from parents import invite_parent, ParentError
    data = request.get_json(silent=True) or {}
    try:
        return jsonify(invite_parent(student["student_id"],
            data.get("parent_name"), data.get("parent_email"))), 201
    except ParentError as e: return _parent_error(e)

@app.post("/api/v1/parents/home")
def parents_home():
    from parents import parent_home, ParentError
    data = request.get_json(silent=True) or {}
    try: return jsonify(parent_home(data.get("code"))), 200
    except ParentError as e: return _parent_error(e)

@app.post("/api/v1/parents/encourage")
def parents_encourage():
    from parents import encourage, ParentError
    data = request.get_json(silent=True) or {}
    try: return jsonify(encourage(data.get("code"),
                                   data.get("message"))), 201
    except ParentError as e: return _parent_error(e)

@app.get("/api/v1/parents/encouragements")
def parents_encouragements():
    student = _current_student()
    if not student:
        return jsonify({"error": "sign_in_first"}), 401
    from parents import child_encouragements, ParentError
    try: return jsonify(child_encouragements(student["student_id"])), 200
    except ParentError as e: return _parent_error(e)

@app.post("/api/v1/parents/weekly-report")
def parents_weekly_report():
    from parents import weekly_report, ParentError
    data = request.get_json(silent=True) or {}
    try: return jsonify(weekly_report(code=data.get("code"))), 200
    except ParentError as e: return _parent_error(e)

@app.post("/api/v1/parents/write-admin")
def parents_write_admin():
    from parents import write_admin, ParentError
    data = request.get_json(silent=True) or {}
    try: return jsonify(write_admin(data.get("code"),
        data.get("subject"), data.get("body"))), 201
    except ParentError as e: return _parent_error(e)

@app.post("/api/v1/parents/refinery-interest")
def parents_refinery_interest():
    from parents import refinery_interest, ParentError
    data = request.get_json(silent=True) or {}
    try: return jsonify(refinery_interest(data.get("code"),
        data.get("skill"), data.get("plan"), data.get("note"))), 201
    except ParentError as e: return _parent_error(e)

@app.post("/api/v1/parents/checkout")
def parents_checkout():
    from payment_orders import PaymentOrderError, create_parent_checkout
    data = request.get_json(silent=True) or {}
    try:
        return jsonify(create_parent_checkout(data.get("code"),
            option_id=data.get("option"), plan=data.get("plan"),
            skill=data.get("skill"))), 201
    except PaymentOrderError as e:
        return jsonify({"error": e.code, "message": str(e)}), e.status

@app.post("/api/v1/parents/revoke")
def parents_revoke():
    from parents import revoke_parent, ParentError
    data = request.get_json(silent=True) or {}
    try: return jsonify(revoke_parent(code=data.get("code"))), 200
    except ParentError as e: return _parent_error(e)

@app.delete("/api/v1/parents/link")
def parents_link_revoke():
    student = _current_student(require_csrf=True)
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    from parents import revoke_parent, ParentError
    try: return jsonify(revoke_parent(
        student_id=student["student_id"])), 200
    except ParentError as e: return _parent_error(e)

@app.get("/api/v1/admin/parent-inbox")
def admin_parent_inbox():
    session, error = _broadcast_admin()
    if error: return error
    from parents import admin_inbox
    return jsonify(admin_inbox()), 200

@app.post("/api/v1/admin/parent-inbox/<message_id>/reply")
def admin_parent_reply(message_id):
    session, error = _broadcast_admin(require_csrf=True)
    if error: return error
    from parents import admin_reply, ParentError
    data = request.get_json(silent=True) or {}
    try: return jsonify(admin_reply(message_id, data.get("reply"))), 200
    except ParentError as e: return _parent_error(e)

@app.post("/api/v1/parents/twin")
def parents_twin_state():
    from parents import parent_twin_state, ParentError
    data = request.get_json(silent=True) or {}
    try: return jsonify(parent_twin_state(data.get("code"))), 200
    except ParentError as e: return _parent_error(e)

@app.post("/api/v1/parents/twin/photo")
def parents_twin_photo():
    from parents import save_parent_twin, ParentError
    from profile_photo import MAX_PHOTO_BYTES
    upload = request.files.get("photo")
    if upload is None:
        return jsonify({"error": "photo_required", "message":
            "Choose your best photo first: face the camera, good "
            "light, only you in the photo."}), 400
    truth = lambda k: str(request.form.get(k, "")).lower() in ("true", "1", "yes", "on")
    try:
        return jsonify(save_parent_twin(
            request.form.get("code"),
            upload.stream.read(MAX_PHOTO_BYTES + 1),
            style=request.form.get("style") or "exact_professional",
            voice=request.form.get("voice") or "warm_teacher",
            consent=truth("consent"), own_photo=truth("own_photo"),
            decent=truth("decent"),
            no_impersonation=truth("no_impersonation"))), 201
    except ParentError as e: return _parent_error(e)

@app.post("/api/v1/parents/twin/photo-view")
def parents_twin_photo_view():
    from parents import parent_twin_photo, ParentError
    data = request.get_json(silent=True) or {}
    try:
        raw, mime = parent_twin_photo(data.get("code"))
    except ParentError as e: return _parent_error(e)
    resp = Response(raw, mimetype=mime)
    resp.headers["Cache-Control"] = "private, no-store"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp

@app.post("/api/v1/parents/twin/animation")
def parents_twin_animation():
    # Parents: preset twin. No Fun Zone gate, by Emmanuel's order.
    from parents import parent_twin_animation, ParentError
    data = request.get_json(silent=True) or {}
    try: return jsonify(parent_twin_animation(
        data.get("code"), data.get("animation"),
        speech=data.get("speech"))), 200
    except ParentError as e: return _parent_error(e)

@app.post("/api/v1/parents/chat")
def parents_chat():
    from parents import chat_send_parent, chat_list_parent, ParentError
    data = request.get_json(silent=True) or {}
    try:
        if data.get("body"):
            return jsonify(chat_send_parent(data.get("code"),
                                            data.get("body"))), 201
        return jsonify(chat_list_parent(data.get("code"))), 200
    except ParentError as e: return _parent_error(e)

@app.post("/api/v1/parents/notifications")
def parents_notifications():
    from parents import notifications_parent, ParentError
    data = request.get_json(silent=True) or {}
    try: return jsonify(notifications_parent(
        data.get("code"), mark_seen=bool(data.get("mark_seen")))), 200
    except ParentError as e: return _parent_error(e)

@app.get("/api/v1/my-notifications")
def my_notifications():
    student = _current_student()
    if not student:
        return jsonify({"error": "sign_in_first", "unread_count": 0}), 401
    from parents import notifications_child, ParentError
    try: return jsonify(notifications_child(
        student["student_id"],
        mark_seen=request.args.get("mark_seen") == "1")), 200
    except ParentError as e: return _parent_error(e)

@app.post("/api/v1/my-parent-chat")
def my_parent_chat():
    student = _current_student(require_csrf=True)
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    from parents import chat_send_child, chat_list_child, ParentError
    data = request.get_json(silent=True) or {}
    try:
        if data.get("body"):
            return jsonify(chat_send_child(student["student_id"],
                                           data.get("body"))), 201
        return jsonify(chat_list_child(student["student_id"])), 200
    except ParentError as e: return _parent_error(e)

@app.post("/api/v1/parents/tech-level")
def parents_tech_level():
    from parents import set_parent_tech_level, ParentError
    data = request.get_json(silent=True) or {}
    try: return jsonify(set_parent_tech_level(
        data.get("code"), data.get("tech_level"))), 200
    except ParentError as e: return _parent_error(e)

# --- Homepage perk board: every perk first interface, teach + remind ---
def _perk_student_board(student):
    from perk_board import board, queue_daily_reminder, tour_state, used_scripts
    from database import connection
    level = "beginner"; state = None; used = []; unread = None
    try:
        with connection() as conn:
            try:
                r = conn.execute("SELECT tech_level,email FROM students "
                                 "WHERE id=%s",
                                 (student["student_id"],)).fetchone()
                level = (r or {}).get("tech_level") or level
                email = (r or {}).get("email") or student.get("email")
            except Exception:
                conn.rollback(); email = student.get("email")
            state = tour_state(conn, "student", student["student_id"])
            used = used_scripts(conn, "student", student["student_id"])
            try:
                queue_daily_reminder(conn, "student",
                                     student["student_id"], email, level)
            except Exception:
                conn.rollback()
    except Exception:
        pass
    try:
        from parents import notifications_child
        unread = notifications_child(student["student_id"])["unread_count"]
    except Exception:
        unread = None
    out = board("student", level, used_script_ids=used,
                tour_state=state, unread_count=unread)
    out["signed_in"] = True
    return out

@app.get("/api/v1/perk-board")
def perk_board_student():
    from perk_board import board
    student = _current_student()
    if not student:
        out = board("student", "beginner")
        out["signed_in"] = False
        out["sign_in_note"] = ("Sign in and this board becomes yours: "
                               "tour, reminders and your tech level.")
        return jsonify(out), 200
    try: return jsonify(_perk_student_board(student)), 200
    except Exception:
        app.logger.exception("Perk board failed")
        return jsonify(board("student", "beginner")), 200

@app.post("/api/v1/parents/perk-board")
def perk_board_parent():
    # Moment parents arrive: every perk available + welcome tour.
    from parents import _link_by_code, notifications_parent, ParentError
    from perk_board import board, queue_daily_reminder, tour_state, used_scripts
    from database import connection
    data = request.get_json(silent=True) or {}
    try:
        with connection() as conn:
            link = _link_by_code(conn, data.get("code"))
            level = link.get("tech_level") or "beginner"
            state = tour_state(conn, "parent", link["id"])
            used = used_scripts(conn, "parent", link["id"])
            try:
                queue_daily_reminder(conn, "parent", link["id"],
                                     link.get("parent_email"), level)
            except Exception:
                conn.rollback()
        unread = None
        try:
            unread = notifications_parent(
                data.get("code"))["unread_count"]
        except Exception:
            pass
        out = board("parent", level, used_script_ids=used,
                    tour_state=state, unread_count=unread)
        out["welcome"] = ("Welcome, parent. Everything available to "
                          "you is on this first page. We guide you "
                          "step by step.")
        return jsonify(out), 200
    except ParentError as e: return _parent_error(e)
    except Exception:
        app.logger.exception("Parent perk board failed")
        return jsonify({"error": "perk_board_unavailable"}), 503

@app.post("/api/v1/perk-board/tour-complete")
def perk_tour_complete():
    from perk_board import complete_tour
    from database import connection
    data = request.get_json(silent=True) or {}
    replay = bool(data.get("replay"))
    if data.get("code"):
        from parents import _link_by_code, ParentError
        try:
            with connection() as conn:
                link = _link_by_code(conn, data.get("code"))
                return jsonify(complete_tour(
                    conn, "parent", link["id"], replay=replay)), 200
        except ParentError as e: return _parent_error(e)
    student = _current_student(require_csrf=True)
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    with connection() as conn:
        return jsonify(complete_tour(
            conn, "student", student["student_id"], replay=replay)), 200

@app.post("/api/v1/perk-board/tap")
def perk_tap():
    from perk_board import record_tap, PerkError
    from database import connection
    data = request.get_json(silent=True) or {}
    try:
        if data.get("code"):
            from parents import _link_by_code, ParentError
            try:
                with connection() as conn:
                    link = _link_by_code(conn, data.get("code"))
                    return jsonify(record_tap(
                        conn, "parent", link["id"],
                        data.get("perk_id"))), 200
            except ParentError as e: return _parent_error(e)
        student = _current_student(require_csrf=True)
        if not student:
            return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
        with connection() as conn:
            return jsonify(record_tap(
                conn, "student", student["student_id"],
                data.get("perk_id"))), 200
    except PerkError as e:
        return jsonify({"error": e.code, "message": str(e)}), e.status

@app.post("/api/v1/admin/perk-reminders/queue")
def admin_perk_reminders_queue():
    # Daily teaching rotation for everyone; sender worker delivers queue.
    session, error = _broadcast_admin(require_csrf=True)
    if error: return error
    from perk_board import queue_daily_reminder
    from database import connection
    queued = people = 0
    with connection() as conn:
        try:
            students = conn.execute(
                "SELECT id,email,tech_level FROM students "
                "WHERE is_synthetic_qa=false").fetchall()
        except Exception:
            conn.rollback()
            students = conn.execute(
                "SELECT id,email,'beginner' tech_level FROM students"
            ).fetchall()
        for st in students or []:
            people += 1
            queued += queue_daily_reminder(
                conn, "student", st["id"], st.get("email"),
                st.get("tech_level") or "beginner")["queued"]
        try:
            parents = conn.execute(
                "SELECT id,parent_email,tech_level FROM parent_links "
                "WHERE status IN('invited','active')").fetchall()
        except Exception:
            conn.rollback(); parents = []
        for pa in parents or []:
            people += 1
            queued += queue_daily_reminder(
                conn, "parent", pa["id"], pa.get("parent_email"),
                pa.get("tech_level") or "beginner")["queued"]
    return jsonify({"people": people, "queued": queued,
                    "note": "Queued for notification and email. "
                            "Sender worker delivers. Never repeats "
                            "a script for a person."}), 200

@app.post("/api/v1/admin/live-avatar/action")
def admin_live_avatar_action():
    session, error = _broadcast_admin(require_csrf=True)
    if error: return error
    from live_avatar import admin_flag, LiveAvatarError
    data = request.get_json(silent=True) or {}
    try:
        return jsonify(admin_flag(data.get("student_id"),
                                  data.get("action"),
                                  reason=data.get("reason"))), 200
    except LiveAvatarError as e: return _alive_error(e)

@app.get("/api/v1/admin/control-room-summary")
def admin_control_room_summary():
    # Averaged overview of every activity for Emmanuel: homepage owner
    # section + REFINERY control room first screen. Admin session only.
    session, error = _broadcast_admin()
    if error: return error
    from control_room import control_room_summary
    return jsonify(control_room_summary()), 200

@app.get("/api/v1/admin/refinery-moderation")
def admin_refinery_moderation_dashboard():
    # Flagged posts, muted/banned students, unanswered Ask Emmanuel
    # queue and the weekly digest, for one-tap REFINERY admin actions.
    session, error = _broadcast_admin()
    if error: return error
    from refinery_skills import moderation_dashboard
    return jsonify(moderation_dashboard()), 200

@app.post("/api/v1/admin/refinery-ask/<post_id>/answer")
def admin_refinery_ask_answer(post_id):
    import uuid
    session, error = _broadcast_admin(require_csrf=True)
    if error: return error
    try: post_id = str(uuid.UUID(post_id))
    except Exception: return jsonify({"error": "post_not_found"}), 404
    from refinery_skills import RefineryError, emmanuel_answer
    data = request.get_json(silent=True) or {}
    try:
        return jsonify(emmanuel_answer(
            post_id, data.get("body"), pin=bool(data.get("pin")))), 201
    except RefineryError as exc:
        return jsonify({"error": exc.code, "message": str(exc)}), exc.status
    except Exception:
        app.logger.exception("Refinery Ask Emmanuel answer failed")
        return jsonify({"error": "moderation_unavailable"}), 503

@app.post("/api/v1/admin/refinery-ask/<post_id>/approve-draft")
def admin_refinery_approve_draft(post_id):
    import uuid
    session, error = _broadcast_admin(require_csrf=True)
    if error: return error
    try: post_id = str(uuid.UUID(post_id))
    except Exception: return jsonify({"error": "post_not_found"}), 404
    from refinery_skills import RefineryError, approve_draft
    data = request.get_json(silent=True) or {}
    try:
        return jsonify(approve_draft(
            post_id, edited_body=data.get("body"),
            pin=bool(data.get("pin")))), 201
    except RefineryError as exc:
        return jsonify({"error": exc.code, "message": str(exc)}), exc.status
    except Exception:
        app.logger.exception("Refinery draft approval failed")
        return jsonify({"error": "moderation_unavailable"}), 503

@app.post("/api/v1/refinery/showcase")
def refinery_showcase_submit():
    from refinery_skills import (RefineryError, entitlements_for,
                                 showcase_submit)
    student = _current_student(require_csrf=True)
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    data = request.get_json(silent=True) or {}
    try:
        return jsonify(showcase_submit(
            student["student_id"], data.get("skill"),
            data.get("title"), data.get("body"),
            entitlements=entitlements_for(student["student_id"]))), 201
    except RefineryError as exc:
        return jsonify({"error": exc.code, "message": str(exc)}), exc.status
    except Exception:
        app.logger.exception("Refinery showcase failed")
        return jsonify({"error": "community_unavailable"}), 503

@app.post("/api/v1/admin/refinery-showcase/<showcase_id>/moderate")
def admin_refinery_showcase_moderate(showcase_id):
    import uuid
    session, error = _broadcast_admin(require_csrf=True)
    if error: return error
    try: showcase_id = str(uuid.UUID(showcase_id))
    except Exception:
        return jsonify({"error": "showcase_not_found"}), 404
    from refinery_skills import RefineryError, showcase_moderate
    data = request.get_json(silent=True) or {}
    try:
        return jsonify(showcase_moderate(
            showcase_id, data.get("action"))), 200
    except RefineryError as exc:
        return jsonify({"error": exc.code, "message": str(exc)}), exc.status
    except Exception:
        app.logger.exception("Refinery showcase moderation failed")
        return jsonify({"error": "moderation_unavailable"}), 503

# --- Free Fun Zone tasting: limited daily taste, then clear upsell ---
def _fun_full_pass(student_id):
    try:
        from advanced import has_service
        return bool(has_service(student_id, "all_access"))
    except Exception:
        return False

@app.get("/api/v1/fun/tasting")
def fun_tasting_status():
    from refinery_skills import tasting_status, tasting_usage_today
    student = _current_student()
    if not student:
        return jsonify({"error": "sign_in_first",
                        "message": "Sign in first to taste Fun Zone free."}), 401
    sid = student["student_id"]
    return jsonify(tasting_status(tasting_usage_today(sid),
                                  _fun_full_pass(sid))), 200

@app.post("/api/v1/fun/tasting/claim")
def fun_tasting_claim():
    from refinery_skills import RefineryError, tasting_record
    student = _current_student(require_csrf=True)
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    data = request.get_json(silent=True) or {}
    sid = student["student_id"]
    try:
        return jsonify(tasting_record(sid, data.get("kind"),
                                      _fun_full_pass(sid))), 200
    except RefineryError as exc:
        return jsonify({"error": exc.code, "message": str(exc),
                        "upsell_price_kobo": 199900}), exc.status
    except Exception:
        app.logger.exception("Fun tasting failed")
        return jsonify({"error": "tasting_unavailable"}), 503

# --- Latest School Updates: daily exam/school news, tips, deadlines ---
@app.get("/api/v1/school-updates")
def school_updates_list():
    try:
        from school_updates import list_published, SchoolUpdateError
        return jsonify(list_published(
            request.args.get("category") or None,
            request.args.get("search") or None,
            request.args.get("limit", 30))), 200
    except SchoolUpdateError as e:
        return jsonify({"error": e.code}), e.status
    except Exception:
        app.logger.exception("School updates list failed")
        return jsonify({"error": "school_updates_unavailable"}), 503

@app.get("/api/v1/admin/school-updates")
def admin_school_updates_list():
    session, error = _broadcast_admin()
    if error: return error
    try:
        from school_updates import admin_list
        return jsonify(admin_list(request.args.get("limit", 50))), 200
    except Exception:
        app.logger.exception("Admin school updates failed")
        return jsonify({"error": "school_updates_unavailable"}), 503

@app.post("/api/v1/admin/school-updates")
def admin_school_updates_create():
    session, error = _broadcast_admin(require_csrf=True)
    if error: return error
    data = request.get_json(silent=True) or {}
    try:
        from school_updates import create_update, SchoolUpdateError
        return jsonify(create_update(
            session["admin_id"], data, notify=bool(data.get("notify")))), 201
    except SchoolUpdateError as e:
        return jsonify({"error": e.code}), e.status
    except Exception:
        app.logger.exception("Admin school update create failed")
        return jsonify({"error": "school_updates_unavailable"}), 503

@app.put("/api/v1/admin/school-updates/<update_id>")
def admin_school_updates_update(update_id):
    import uuid
    session, error = _broadcast_admin(require_csrf=True)
    if error: return error
    try: update_id = str(uuid.UUID(update_id))
    except Exception: return jsonify({"error": "update_not_found"}), 404
    data = request.get_json(silent=True) or {}
    try:
        from school_updates import update_update, SchoolUpdateError
        return jsonify(update_update(
            update_id, data, admin_id=session["admin_id"],
            notify=bool(data.get("notify")))), 200
    except SchoolUpdateError as e:
        return jsonify({"error": e.code}), e.status
    except Exception:
        app.logger.exception("Admin school update update failed")
        return jsonify({"error": "school_updates_unavailable"}), 503

@app.delete("/api/v1/admin/school-updates/<update_id>")
def admin_school_updates_delete(update_id):
    import uuid
    session, error = _broadcast_admin(require_csrf=True)
    if error: return error
    try: update_id = str(uuid.UUID(update_id))
    except Exception: return jsonify({"error": "update_not_found"}), 404
    try:
        from school_updates import delete_update, SchoolUpdateError
        return jsonify(delete_update(update_id)), 200
    except SchoolUpdateError as e:
        return jsonify({"error": e.code}), e.status
    except Exception:
        app.logger.exception("Admin school update delete failed")
        return jsonify({"error": "school_updates_unavailable"}), 503

@app.get("/admin/updates")
def admin_updates_page():
    if not _current_admin(): return redirect("/admin/login")
    response = send_from_directory(_ADMIN_DIR, "updates.html")
    response.headers["Cache-Control"] = "no-store"; return response

@app.get("/updates")
@app.get("/updates.html")
def school_updates_page():
    return send_from_directory(_FRONTEND_DIR, "updates.html")

# --- Teacher verification queue (draft topics; approve != publish) ---
def _verification_admin(require_csrf=False):
    session=_current_admin(require_csrf=require_csrf)
    if not session: return None,(jsonify({"error":"unauthenticated_or_csrf_failed"}),401)
    from admin_policy import require
    try: require(session.get("principal"),"curriculum.publish")
    except PermissionError: return None,(jsonify({"error":"forbidden"}),403)
    return session,None

@app.get("/api/v1/admin/verification/queue")
def admin_verification_queue():
    session,error=_verification_admin()
    if error: return error
    try:
        from teacher_verification import queue,VerificationError
        return jsonify(queue(request.args.get("class_level") or None,
                             request.args.get("subject") or None)),200
    except VerificationError as e: return jsonify({"error":e.code,"message":e.message}),e.status
    except Exception:
        app.logger.exception("Verification queue failed")
        return jsonify({"error":"verification_unavailable"}),503

@app.post("/api/v1/admin/verification/topics/<topic_id>/<action>")
def admin_verification_action(topic_id,action):
    import uuid
    session,error=_verification_admin(require_csrf=True)
    if error: return error
    if action not in {"approve","reject","publish"}:
        return jsonify({"error":"invalid_action"}),400
    try: topic_id=str(uuid.UUID(topic_id))
    except Exception: return jsonify({"error":"topic_not_found"}),404
    data=request.get_json(silent=True) or {}
    try:
        from teacher_verification import decide,publish,VerificationError
        if action=="publish": return jsonify(publish(session["admin_id"],topic_id)),200
        return jsonify(decide(session["admin_id"],topic_id,
            "approved" if action=="approve" else "rejected",data.get("note"))),200
    except VerificationError as e: return jsonify({"error":e.code,"message":e.message}),e.status
    except Exception:
        app.logger.exception("Verification action failed")
        return jsonify({"error":"verification_unavailable"}),503

@app.post("/api/v1/admin/verification/batch-approve")
def admin_verification_batch():
    session,error=_verification_admin(require_csrf=True)
    if error: return error
    data=request.get_json(silent=True) or {}
    try:
        from teacher_verification import batch_approve,VerificationError
        return jsonify(batch_approve(session["admin_id"],data.get("subject_slug"),
            data.get("class_level"),data.get("note") or "Batch approved after teacher review.")),200
    except VerificationError as e: return jsonify({"error":e.code,"message":e.message}),e.status
    except Exception:
        app.logger.exception("Verification batch failed")
        return jsonify({"error":"verification_unavailable"}),503

@app.get("/admin/verification")
def admin_verification_page():
    if not _current_admin(): return redirect("/admin/login")
    response=send_from_directory(_ADMIN_DIR,"verification.html")
    response.headers["Cache-Control"]="no-store"; return response


@app.get("/api/v1/student/podcasts")
def student_podcast_library():
    """Return approved podcast episodes only for the signed-in student's active entitlements."""
    student = _current_student()
    if not student:
        return jsonify({"error": "unauthenticated"}), 401
    try:
        from podcast_production import list_student_podcasts
        return jsonify(list_student_podcasts(student["student_id"])), 200
    except Exception:
        app.logger.exception("Student podcast library failed")
        return jsonify({"error": "podcast_library_unavailable"}), 503


@app.get("/api/v1/student/assessment-history")
def student_assessment_history():
    from database import connection
    student = _current_student()
    if not student:
        return jsonify({"error": "unauthenticated"}), 401
    try:
        with connection() as conn:
            rows = conn.execute(
                """SELECT a.id,a.title,s.name AS subject,a.class_level,
                          x.status,x.question_count,x.score,x.maximum_score,x.percentage,
                          x.passed,x.integrity_review_required,x.started_at,x.submitted_at
                   FROM assessment_attempts x
                   JOIN assessments a ON a.id=x.assessment_id
                   JOIN subjects s ON s.id=a.subject_id
                   WHERE x.student_id=%s AND x.status <> 'briefing'
                   ORDER BY x.created_at DESC LIMIT 100""",
                (student["student_id"],),
            ).fetchall()
        return jsonify({"items": [
            {"attempt_id": str(row["id"]), "title": row["title"], "subject": row["subject"],
             "class_level": row["class_level"], "status": row["status"],
             "question_count": row["question_count"],
             "score": str(row["score"]) if row["score"] is not None else None,
             "maximum_score": str(row["maximum_score"]) if row["maximum_score"] is not None else None,
             "percentage": str(row["percentage"]) if row["percentage"] is not None else None,
             "passed": row["passed"], "integrity_review_required": row["integrity_review_required"],
             "started_at": row["started_at"].isoformat() if row["started_at"] else None,
             "submitted_at": row["submitted_at"].isoformat() if row["submitted_at"] else None}
            for row in rows
        ]}), 200
    except Exception:
        app.logger.exception("Student assessment history failed")
        return jsonify({"error": "assessment_history_unavailable"}), 503




# --- JAMB TEST / WAEC TEST centre + module after-tests -------------------
def _test_student():
    """Signed-in student when a database is configured; guest in demo mode."""
    if os.environ.get("DATABASE_URL"):
        student = _current_student(require_csrf=True)
        return student["student_id"] if student else None
    return "demo-student"


@app.get("/api/v1/test-centre")
def test_centre_catalogue():
    from test_centre import catalogue
    return jsonify(catalogue()), 200


@app.get("/api/v1/exam-resources")
def exam_resources_catalogue():
    from exam_resources import catalogue, session, topics_for
    exam = request.args.get("exam")
    if not exam:
        return jsonify(catalogue()), 200
    student_id = _test_student()
    if not student_id:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    subject = request.args.get("subject_slug") or "biology"
    if request.args.get("topics"):
        return jsonify({"topics": topics_for(subject)}), 200
    from test_centre import EXAMS as _EXAMS
    meta = _EXAMS.get(exam.upper())
    if meta and os.environ.get("DATABASE_URL"):
        from advanced import has_service
        if not has_service(student_id, meta["service_code"]):
            return jsonify({"error": "bundle_required",
                            "message": meta["label"] + " study resources need this exam's weekly pass (\u20a64,999/week for this exam). Inside: 1. A focused 30-minute study session - core teaching, worked solutions and timed drills. 2. Basic, Advanced and Pro tiers - start where you are and build up step by step. 3. Exam traps and memory hooks - so the tricky questions examiners set will not catch you out. TEST DRILLER is simulated preparation with original practice questions in exam style - not past questions of any examination body.",
                            "price_kobo": meta["price_kobo"],
                            "service_code": meta["service_code"]}), 402
    try:
        return jsonify(session(exam, subject,
                               request.args.get("tier", "basic"),
                               request.args.get("topic"))), 200
    except ValueError as exc:
        return jsonify({"error": "exam_resources_error", "message": str(exc)}), 400


@app.get("/api/v1/modules")
def course_modules():
    from test_centre import modules
    data = modules()
    # Signed-in users get clickable topic links (lesson API still guards
    # draft/entitlement access). Anonymous catalogue stays plain titles.
    if _current_student() and os.environ.get("DATABASE_URL"):
        try:
            import time as _time
            _cache = globals().setdefault("_MODULES_INDEX_CACHE", {})
            if _cache.get("index") and _time.monotonic() - _cache.get("at", 0) < 900:
                index = _cache["index"]
            else:
                from database import connection
                with connection() as conn:
                    rows = conn.execute(
                        """SELECT t.id,t.title,t.class_level,s.slug AS subject_slug
                           FROM topics t JOIN subjects s ON s.id=t.subject_id
                           WHERE t.status<>'archived'""").fetchall()
                index = {(r["subject_slug"], r["class_level"], r["title"]): str(r["id"])
                         for r in rows}
                _cache.update(index=index, at=_time.monotonic())
            for group in data.get("groups", []):
                group["topic_links"] = [
                    {"title": title,
                     "topic_id": index.get((group.get("subject_slug"),
                                            group.get("class_level"), title)),
                     "url": ("/lesson.html?topic=" + index[(group.get("subject_slug"),
                             group.get("class_level"), title)])
                            if index.get((group.get("subject_slug"),
                                          group.get("class_level"), title)) else None}
                    for title in group.get("topics", [])]
        except Exception:
            app.logger.exception("Modules topic link enrichment failed")
    return jsonify(data), 200


@app.post("/api/v1/test-centre/attempts")
def start_test_centre_attempt():
    from test_centre import start_attempt, TestCentreError
    student_id = _test_student()
    if not student_id:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    data = request.get_json(silent=True) or {}
    if data.get("kind") == "exam" and os.environ.get("DATABASE_URL"):
        from test_centre import EXAMS as _EXAMS
        from advanced import has_service
        _exam = _EXAMS.get(str(data.get("exam")).upper())
        if _exam and not has_service(student_id, _exam["service_code"]):
            return jsonify({"error": "bundle_required",
                            "message": _exam["label"] + " TEST needs its own weekly pass (\u20a64,999/week for this exam). Inside: 1. Timed practice under exam rules - train your speed before the real day. 2. Original practice questions in exam style - not past questions of any examination body. 3. Instant score and review - know your weak topics and fix them one at a time, instead of cramming blindly.",
                            "price_kobo": _exam["price_kobo"],
                            "service_code": _exam["service_code"]}), 402
    try:
        return jsonify(start_attempt(
            student_id, data.get("kind"), exam=data.get("exam"),
            subject_slug=data.get("subject_slug"),
            class_level=data.get("class_level"),
            year_style=data.get("year_style"), topic=data.get("topic"),
            question_count=data.get("question_count", 20),
            agreed=data.get("agreed"))), 201
    except TestCentreError as exc:
        return jsonify({"error": "test_centre_error", "message": str(exc)}), exc.status
    except Exception:
        app.logger.exception("Test centre start failed")
        return jsonify({"error": "test_centre_unavailable"}), 503


@app.put("/api/v1/test-centre/attempts/<attempt_id>/answers/<question_id>")
def save_test_centre_answer(attempt_id, question_id):
    from test_centre import save_answer, TestCentreError
    student_id = _test_student()
    if not student_id:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    data = request.get_json(silent=True) or {}
    try:
        return jsonify(save_answer(student_id, attempt_id, question_id,
                                   data.get("answer"))), 200
    except TestCentreError as exc:
        return jsonify({"error": "test_centre_error", "message": str(exc)}), exc.status


@app.post("/api/v1/test-centre/attempts/<attempt_id>/violation")
def test_centre_violation(attempt_id):
    from test_centre import record_violation, TestCentreError
    student_id = _test_student()
    if not student_id:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    data = request.get_json(silent=True) or {}
    try:
        return jsonify(record_violation(student_id, attempt_id,
                                        data.get("event", "left_screen"))), 200
    except TestCentreError as exc:
        return jsonify({"error": "test_centre_error", "message": str(exc)}), exc.status


@app.post("/api/v1/test-centre/attempts/<attempt_id>/submit")
def submit_test_centre_attempt(attempt_id):
    from test_centre import submit, TestCentreError
    student_id = _test_student()
    if not student_id:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    try:
        return jsonify(submit(student_id, attempt_id)), 200
    except TestCentreError as exc:
        return jsonify({"error": "test_centre_error", "message": str(exc)}), exc.status


@app.get("/api/v1/test-centre/history")
def test_centre_history():
    from test_centre import history
    student_id = _test_student()
    if not student_id:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    try:
        return jsonify(history(student_id)), 200
    except Exception:
        app.logger.exception("Test centre history failed")
        return jsonify({"error": "test_centre_unavailable"}), 503


# Same-origin student and administrator web pages.
# Static assets are copied into the container by backend/Dockerfile.
_BACKEND_DIR = os.path.dirname(__file__)
_PROJECT_DIR = _BACKEND_DIR if os.path.isdir(os.path.join(_BACKEND_DIR, "frontend")) else os.path.dirname(_BACKEND_DIR)
_FRONTEND_DIR = os.path.join(_PROJECT_DIR, "frontend")
_ADMIN_DIR = os.path.join(_PROJECT_DIR, "admin")

@app.get("/")
def student_home():
    return send_from_directory(_FRONTEND_DIR, "index.html")

@app.get("/account")
def student_account_page():
    return send_from_directory(_FRONTEND_DIR, "account.html")

@app.get("/assessment")
def student_assessment_page():
    return send_from_directory(_FRONTEND_DIR, "assessment.html")

@app.get("/lesson")
def student_lesson_page():
    return send_from_directory(_FRONTEND_DIR, "lesson.html")

@app.get("/test-centre")
def test_centre_page():
    return send_from_directory(_FRONTEND_DIR, "test-centre.html")


@app.get("/modules")
def modules_page():
    return send_from_directory(_FRONTEND_DIR, "modules.html")


@app.get("/guardian")
def guardian_consent_page():
    return send_from_directory(_FRONTEND_DIR, "guardian.html")


@app.get("/fun")
def fun_page():
    return send_from_directory(_FRONTEND_DIR, "fun.html")


@app.get("/index.html")
def student_home_alias():
    return send_from_directory(_FRONTEND_DIR, "index.html")

@app.get("/account.html")
def student_account_alias():
    return send_from_directory(_FRONTEND_DIR, "account.html")

@app.get("/assessment.html")
def student_assessment_alias():
    return send_from_directory(_FRONTEND_DIR, "assessment.html")

@app.get("/lesson.html")
def student_lesson_alias():
    return send_from_directory(_FRONTEND_DIR, "lesson.html")

@app.get("/test-centre.html")
def test_centre_alias():
    return send_from_directory(_FRONTEND_DIR, "test-centre.html")


@app.get("/modules.html")
def modules_alias():
    return send_from_directory(_FRONTEND_DIR, "modules.html")


@app.get("/guardian.html")
def guardian_consent_alias():
    return send_from_directory(_FRONTEND_DIR, "guardian.html")

@app.get("/fun.html")
def fun_alias():
    return send_from_directory(_FRONTEND_DIR, "fun.html")

@app.get("/perk-board.js")
def perk_board_script():
    return send_from_directory(_FRONTEND_DIR, "perk-board.js",
                               mimetype="text/javascript")

@app.get("/learnwise-ui.css")
def student_stylesheet():
    return send_from_directory(_FRONTEND_DIR, "learnwise-ui.css", mimetype="text/css")

@app.get("/assets/<path:filename>")
def student_assets(filename):
    return send_from_directory(_FRONTEND_DIR, filename)

# PWA/SEO/share/data-light public routes (scaling_public.py).
from scaling_public import register_scaling_routes
register_scaling_routes(app, _FRONTEND_DIR)

@app.get("/admin/login")
def admin_login_page():
    if _current_admin():
        return redirect("/admin")
    response = send_from_directory(_ADMIN_DIR, "login.html")
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/admin")
def admin_workspace_page():
    if not _current_admin():
        return redirect("/admin/login")
    response = send_from_directory(_ADMIN_DIR, "index.html")
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/admin/operations")
def admin_operations_page():
    if not _current_admin():
        return redirect("/admin/login")
    response = send_from_directory(_ADMIN_DIR, "operations.html")
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    response.headers["Cache-Control"] = "no-store"
    return response

@app.get("/admin/data-rights")
def admin_data_rights_page():
    if not _current_admin():
        return redirect("/admin/login")
    response = send_from_directory(_ADMIN_DIR, "data-rights.html")
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/admin/moderation")
def admin_moderation_page():
    if not _current_admin():
        return redirect("/admin/login")
    response = send_from_directory(_ADMIN_DIR, "moderation.html")
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/admin/exports")
def admin_exports_page():
    if not _current_admin():
        return redirect("/admin/login")
    response = send_from_directory(_ADMIN_DIR, "exports.html")
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/admin/assessments")
def admin_assessments_page():
    if not _current_admin():
        return redirect("/admin/login")
    response = send_from_directory(_ADMIN_DIR, "assessments.html")
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/admin/reviews")
def admin_reviews_page():
    if not _current_admin():
        return redirect("/admin/login")
    response = send_from_directory(_ADMIN_DIR, "reviews.html")
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    response.headers["Cache-Control"] = "no-store"
    return response



# --- Gamification: XP/streaks/badges/leaderboard/daily/battles/referrals --
def _game_student():
    """(student_id, display_name, class_level); signed-in + CSRF when a
    database is configured, guest demo student otherwise (test-centre
    pattern)."""
    if os.environ.get("DATABASE_URL"):
        student = _current_student(require_csrf=True)
        if not student:
            return None
        return (student["student_id"], student.get("display_name"),
                student.get("class_level"))
    return ("demo-student", "Demo Student", "SS1")


def _game(call, status=200):
    from gamification import GamificationError
    who = _game_student()
    if not who:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    try:
        return jsonify(call(*who)), status
    except GamificationError as exc:
        return jsonify({"error": "gamification_error",
                        "message": str(exc)}), exc.status
    except Exception:
        app.logger.exception("Gamification request failed")
        return jsonify({"error": "gamification_unavailable"}), 503


@app.get("/api/v1/gamification/summary")
def gamification_summary():
    from gamification import summary
    return _game(lambda sid, name, cls: summary(sid, name, cls))


@app.post("/api/v1/gamification/activity")
def gamification_activity():
    from gamification import record_daily_activity
    return _game(lambda sid, name, cls: record_daily_activity(sid))


@app.post("/api/v1/gamification/leaderboard-visibility")
def gamification_visibility():
    from gamification import set_leaderboard_opt_in
    data = request.get_json(silent=True) or {}
    return _game(lambda sid, name, cls: set_leaderboard_opt_in(
        sid, data.get("opt_in") is True))


@app.get("/api/v1/gamification/leaderboard")
def gamification_leaderboard():
    from gamification import leaderboard
    scope = request.args.get("scope", "overall")
    return _game(lambda sid, name, cls: leaderboard(sid, scope, 50, name, cls))


@app.get("/api/v1/gamification/daily-challenge")
def gamification_daily():
    from gamification import get_daily_challenge
    return _game(lambda sid, name, cls: get_daily_challenge(sid, name, cls))


@app.post("/api/v1/gamification/daily-challenge/submit")
def gamification_daily_submit():
    from gamification import submit_daily_challenge
    data = request.get_json(silent=True) or {}
    return _game(lambda sid, name, cls: submit_daily_challenge(
        sid, data.get("answers")))


@app.post("/api/v1/gamification/battles")
def gamification_battle_create():
    from gamification import create_battle
    data = request.get_json(silent=True) or {}
    return _game(lambda sid, name, cls: create_battle(
        sid, data.get("exam"), data.get("subject_slug"), name, cls), 201)


@app.post("/api/v1/gamification/battles/join")
def gamification_battle_join():
    from gamification import join_battle
    data = request.get_json(silent=True) or {}
    return _game(lambda sid, name, cls: join_battle(
        sid, data.get("code"), name, cls))


@app.get("/api/v1/gamification/battles")
def gamification_battle_list():
    from gamification import list_battles
    return _game(lambda sid, name, cls: list_battles(sid))


@app.get("/api/v1/gamification/battles/<battle_id>")
def gamification_battle_get(battle_id):
    from gamification import get_battle
    return _game(lambda sid, name, cls: get_battle(sid, battle_id))


@app.post("/api/v1/gamification/battles/<battle_id>/submit")
def gamification_battle_submit(battle_id):
    from gamification import submit_battle
    data = request.get_json(silent=True) or {}
    return _game(lambda sid, name, cls: submit_battle(
        sid, battle_id, data.get("answers")))


@app.post("/api/v1/gamification/referral/claim")
def gamification_referral_claim():
    from gamification import claim_referral
    data = request.get_json(silent=True) or {}
    return _game(lambda sid, name, cls: claim_referral(
        sid, data.get("code"), name, cls))

# --- Advanced: study partners, exam plan, weekly bundle, global board ---
def _advanced(call, status=200, paid=False):
    from advanced import AdvancedError, has_service
    who = _game_student()
    if not who:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    sid, name, cls = who
    try:
        if paid and not has_service(sid, paid if isinstance(paid, str) else "all_access"):
            return jsonify({"error": "bundle_required",
                            "message": "This is a weekly service - \u20a61,999/week for one service, or All-Access at \u20a63,999/week for both. What you get: 1. Study Partners - find a study partner in your class, set weekly goals and encourage each other, so you never read alone and give up. 2. Exam Plan - a countdown to your JAMB/WAEC date with daily practice picked for you, so revision happens a little each day, not by cramming the night before. All-Access covers Study Partners + Exam Plan together.",
                            "price_kobo": 199900}), 402
        return jsonify(call(sid, name, cls)), status
    except AdvancedError as exc:
        return jsonify({"error": "advanced_error", "message": str(exc)}), exc.status
    except Exception:
        app.logger.exception("Advanced request failed")
        return jsonify({"error": "advanced_unavailable"}), 503


@app.get("/api/v1/advanced/bundle/status")
def advanced_bundle_status():
    from advanced import bundle_status
    return _advanced(lambda sid, n, c: bundle_status(sid))


@app.post("/api/v1/advanced/bundle/checkout")
def advanced_bundle_checkout():
    if not _feature_enabled("PAYMENTS_ENABLED"):
        return jsonify({"error": "payments_disabled"}), 503
    from payment_orders import create_bundle_checkout, PaymentOrderError
    who = _game_student()
    if not who:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    try:
        data = request.get_json(silent=True) or {}
        return jsonify(create_bundle_checkout(who[0], data.get("service_code") or "all_access", data.get("country") or "NG")), 201
    except PaymentOrderError as exc:
        return jsonify({"error": exc.code, "message": str(exc)}), exc.status
    except Exception:
        app.logger.exception("Bundle checkout failed")
        return jsonify({"error": "checkout_unavailable"}), 503


@app.post("/api/v1/advanced/bundle/redeem")
def advanced_bundle_redeem():
    from advanced import redeem_free_week
    data = request.get_json(silent=True) or {}
    return _advanced(lambda sid, n, c: redeem_free_week(sid, service_code=data.get("service_code") or "all_access"))


@app.put("/api/v1/advanced/subjects")
def advanced_subjects():
    from advanced import set_subjects
    data = request.get_json(silent=True) or {}
    return _advanced(lambda sid, n, c: set_subjects(sid, data.get("subjects")), paid="study_partners")


@app.get("/api/v1/advanced/partners")
def advanced_partners():
    from advanced import discover, list_partners, list_requests, get_subjects, partner_leaderboard
    def call(sid, n, c):
        return {"discover": discover(sid, n, c).get("items", []),
                "partners": list_partners(sid).get("items", []),
                "requests": list_requests(sid),
                "my_subjects": get_subjects(sid).get("subjects", []),
                "partner_leaderboard": partner_leaderboard(sid)}
    return _advanced(call, paid="study_partners")


@app.post("/api/v1/advanced/partners/request")
def advanced_partner_request():
    from advanced import request_partner
    data = request.get_json(silent=True) or {}
    return _advanced(lambda sid, n, c: request_partner(sid, data.get("student_id")), 201, paid="study_partners")


@app.post("/api/v1/advanced/partners/<partner_id>/accept")
def advanced_partner_accept(partner_id):
    from advanced import accept_partner
    return _advanced(lambda sid, n, c: accept_partner(sid, partner_id), paid="study_partners")


@app.post("/api/v1/advanced/partners/<partner_id>/decline")
def advanced_partner_decline(partner_id):
    from advanced import decline_partner
    return _advanced(lambda sid, n, c: decline_partner(sid, partner_id), paid="study_partners")


@app.post("/api/v1/advanced/partners/<partner_id>/encourage")
def advanced_partner_encourage(partner_id):
    from advanced import send_encouragement
    data = request.get_json(silent=True) or {}
    return _advanced(lambda sid, n, c: send_encouragement(
        sid, partner_id, data.get("message_id")), 201, paid="study_partners")


@app.put("/api/v1/advanced/exam-plan")
def advanced_exam_plan_put():
    from advanced import set_exam_dates
    data = request.get_json(silent=True) or {}
    return _advanced(lambda sid, n, c: set_exam_dates(
        sid, data.get("jamb_date"), data.get("waec_date"), data.get("subjects")), paid="exam_plan")


@app.get("/api/v1/advanced/exam-plan")
def advanced_exam_plan_get():
    from advanced import get_plan
    return _advanced(lambda sid, n, c: get_plan(sid), paid="exam_plan")


@app.get("/api/v1/advanced/leaderboard")
def advanced_leaderboard():
    from advanced import global_leaderboard
    return _advanced(lambda sid, n, c: global_leaderboard(sid))


# --- Growth engagement: admin preview + sending (Brevo sender verified) ---
def _growth_admin(require_csrf=False):
    session = _current_admin(require_csrf=require_csrf)
    if not session:
        return None, (jsonify({"error": "unauthenticated_or_csrf_failed"
                                if require_csrf else "unauthenticated"}), 401)
    from admin_policy import require
    try:
        require(session.get("principal"), "settings.manage")
    except PermissionError:
        return None, (jsonify({"error": "forbidden"}), 403)
    return session, None


@app.get("/api/v1/admin/growth/catalog")
def growth_catalog():
    _session, error = _growth_admin()
    if error:
        return error
    from growth import catalog, load_exam_dates
    return jsonify(catalog(load_exam_dates(os.environ)))


@app.post("/api/v1/admin/growth/preview")
def growth_preview():
    _session, error = _growth_admin(require_csrf=True)
    if error:
        return error
    if (request.content_length or 0) > 20000:
        return jsonify({"error": "payload_too_large"}), 413
    data = request.get_json(silent=True) or {}
    kind = data.get("kind")
    import growth
    try:
        if kind == "email":
            result = growth.render_email(
                data.get("template_id"), data.get("context"),
                data.get("owned"))
        elif kind == "schedule":
            result = growth.plan_schedule(
                data.get("state") or {},
                data.get("now") or _growth_now(),
                data.get("horizon_days") or 14)
        elif kind == "referral":
            result = growth.generate_referral_copy(
                data.get("first_name"), data.get("referral_code"),
                data.get("base_url"), data.get("owned"))
        elif kind == "exam_campaign":
            exam_dates = growth.load_exam_dates(os.environ)
            exam = str(data.get("exam") or "").upper()
            result = growth.render_exam_campaign(
                exam, data.get("exam_date") or exam_dates.get(exam),
                data.get("today"), data.get("context"),
                data.get("owned"))
            result["campaign_plan"] = growth.campaign_plan(
                exam, data.get("exam_date") or exam_dates.get(exam),
                data.get("today"), data.get("owned"))
        elif kind == "ambassador":
            result = growth.generate_ambassador_copy(
                data.get("first_name"), data.get("referral_code"),
                data.get("referrals_joined") or 0,
                data.get("base_url"), data.get("owned"))
        elif kind == "parent_invite":
            result = growth.parent_invite_copy(
                data.get("student_name"), data.get("invite_url"))
        elif kind == "parent_report":
            result = growth.build_parent_report(
                data.get("student_name"), data.get("progress"),
                data.get("consent"), data.get("owned"))
        elif kind == "offline":
            result = growth.low_data_copy(
                data.get("first_name"), data.get("level") or "low",
                data.get("owned"))
        elif kind == "prizes":
            result = growth.prize_copy(
                data.get("first_name"), data.get("streak_days") or 0,
                data.get("leaderboard_rank"),
                data.get("already_awarded"), data.get("owned"))
        elif kind == "subject_bundle":
            result = growth.subject_bundle_copy(
                data.get("first_name"), data.get("bundle_id"),
                data.get("topic_count") or 0, data.get("owned"),
                data.get("style") or "normal_audio")
        elif kind == "daily_tip":
            result = growth.build_daily_tip_batch(
                data.get("date") or _growth_today(),
                data.get("channels") or ("whatsapp", "telegram"),
                data.get("subject"))
        else:
            return jsonify({"error": "unknown_preview_kind"}), 400
    except growth.GrowthError as exc:
        return jsonify({"error": exc.code}), exc.status
    result["preview_only"] = True
    result["sending_enabled"] = True
    return jsonify(result)


@app.post("/api/v1/admin/growth/send-test")
def growth_send_test():
    """Send ONE growth test email, fixed recipient: the owner only."""
    _session, error = _growth_admin(require_csrf=True)
    if error:
        return error
    return _growth_send_owner_test()


def _growth_send_owner_test():
    import growth
    from identity_email import send_growth_email
    rendered = growth.render_email(
        "welcome_1", {"first_name": "Emmanuel"}, owned=[],
        unsubscribe_url="https://learnwise-staging-api.onrender.com/account.html")
    message_id = send_growth_email(
        "emmanuelbjephter@gmail.com", rendered["subject"], rendered["body"])
    return jsonify({
        "sent": True, "recipient": "emmanuelbjephter@gmail.com",
        "sender": "Think Tank Academy <thinktankacademynigeria@gmail.com>",
        "template_id": "welcome_1", "message_id": message_id,
        "sending_enabled": True}), 202


def _growth_now():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()


def _growth_today():
    from datetime import datetime
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo("Africa/Lagos")).date().isoformat()


if __name__ == "__main__":
    # Local development only. Use a production WSGI server in deployment.
    app.run(host="127.0.0.1", port=8000, debug=False)

# --- Combo offers: class first, hand/smart/surprise, swaps, freebies ---
@app.get("/combos")
@app.get("/combos.html")
def combos_page():
    return send_from_directory(_FRONTEND_DIR, "combos.html")

@app.get("/api/v1/combos")
def combos_catalog():
    from combo_offers import catalog
    return jsonify(catalog()), 200

@app.post("/api/v1/combos/pick")
def combos_pick():
    student = _current_student(require_csrf=True)
    if not student:
        return jsonify({"error": "sign_in_first"}), 401
    from combo_offers import ComboError, pack_terms, smart_pick, surprise_pick
    from database import list_published_topics
    data = request.get_json(silent=True) or {}
    try:
        terms = pack_terms(data.get("pack_key"))
        subjects = data.get("subjects") or []
        pool = []
        for slug in subjects:
            pool += [str(t["id"]) for t in list_published_topics(
                data.get("class_level"), slug)]
        mode = data.get("pick_mode")
        if mode == "surprise":
            picked = surprise_pick(pool, terms["topics"])
        elif mode == "smart":
            from discovery import weak_topic_coach
            weak = weak_topic_coach(student["student_id"],
                                    data.get("class_level"))
            weak_ids = [str(x.get("id")) for x in
                        (weak.get("topics") or weak.get("weak_topics")
                         or []) if isinstance(x, dict)]
            picked = smart_pick(weak_ids, pool, terms["topics"])
        else:
            picked = pool[:terms["topics"]]
        return jsonify({"topic_ids": picked, "pick_mode": mode}), 200
    except ComboError as e:
        return jsonify({"error": e.code, "message": str(e)}), e.status

@app.post("/api/v1/combos/checkout")
def combos_checkout():
    if not _feature_enabled("PAYMENTS_ENABLED"):
        return jsonify({"error": "payments_temporarily_disabled"}), 503
    from payment_orders import PaymentOrderError, create_combo_checkout
    student = _current_student(require_csrf=True)
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    data = request.get_json(silent=True) or {}
    try:
        return jsonify(create_combo_checkout(
            student["student_id"], data.get("pack_key"),
            data.get("class_level"), data.get("subjects"),
            data.get("topic_ids"), data.get("pick_mode") or "hand")), 201
    except PaymentOrderError as exc:
        return jsonify({"error": exc.code, "message": str(exc)}), exc.status

@app.post("/api/v1/combos/swap")
def combos_swap():
    student = _current_student(require_csrf=True)
    if not student:
        return jsonify({"error": "unauthenticated_or_csrf_failed"}), 401
    from combo_offers import ComboError, swap_topics
    from database import connection
    import json as _json
    data = request.get_json(silent=True) or {}
    try:
        with connection() as conn:
            row = conn.execute(
                """SELECT id,topic_ids,swaps_left FROM combo_purchases
                   WHERE id=%s AND student_id=%s FOR UPDATE""",
                (data.get("purchase_id"),
                 student["student_id"])).fetchone()
            if not row:
                return jsonify({"error": "not_found"}), 404
            swaps = data.get("swaps") or []
            if len(swaps) > row["swaps_left"]:
                raise ComboError("no_swaps_left",
                                 "Your swaps don finish.")
            new = swap_topics(list(row["topic_ids"]), swaps)
            from psycopg.types.json import Jsonb
            conn.execute(
                """UPDATE combo_purchases SET topic_ids=%s,
                   swaps_left=swaps_left-%s WHERE id=%s""",
                (Jsonb(new), len(swaps), row["id"]))
            for s in swaps:
                conn.execute(
                    """UPDATE entitlements SET topic_id=%s
                       WHERE student_id=%s AND topic_id=%s
                         AND grant_reason='combo'""",
                    (s["in"], student["student_id"], s["out"]))
        return jsonify({"topic_ids": new,
                        "message": "Done. New topics don open."}), 200
    except ComboError as e:
        return jsonify({"error": e.code, "message": str(e)}), e.status

@app.get("/api/v1/admin/combos")
def admin_combos():
    session, error = _broadcast_admin()
    if error:
        return error
    from combo_offers import catalog
    from database import connection
    try:
        with connection() as conn:
            rows = conn.execute(
                """SELECT pack_key,count(*) AS sold FROM combo_purchases
                   GROUP BY pack_key ORDER BY sold DESC""").fetchall()
        return jsonify({"catalog": catalog(),
                        "sold": [dict(r) for r in rows or []]}), 200
    except Exception:
        return jsonify({"catalog": catalog(), "sold": []}), 200
