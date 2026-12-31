"""Server-priced Paystack checkout initialisation; never accepts a client-supplied amount."""
import inspect
import json
import logging
import os
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from urllib.parse import urlsplit
from uuid import uuid4

from database import (
    BUNDLE_ALL_ACCESS_SERVICE_CODE,
    BUNDLE_SERVICE_CODES,
    WEEKLY_BUNDLE_ALL_ACCESS_AMOUNT_KOBO,
    WEEKLY_BUNDLE_AMOUNT_KOBO,
    WEEKLY_EXAM_AMOUNT_KOBO,
    WEEKLY_BUNDLE_DURATION_DAYS,
    WEEKLY_BUNDLE_PRODUCT_CODE,
    connection,
    table_columns,
)

__all__ = [
    "PaymentOrderError",
    "WEEKLY_BUNDLE_ALL_ACCESS_AMOUNT_KOBO",
    "WEEKLY_BUNDLE_AMOUNT_KOBO",
    "WEEKLY_BUNDLE_DURATION_DAYS",
    "WEEKLY_BUNDLE_PRODUCT_CODE",
    "create_bundle_checkout",
    "create_topic_checkout",
    "AUDIO_PRODUCTS",
]


from audio_lessons import AUDIO_PRODUCTS, AudioLessonError, normalise_audio_style


class PaymentOrderError(ValueError):
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code, self.status = code, status


def _provider_failure_detail(exc):
    """Short, secret-free description of why the provider call failed (for server logs only)."""
    detail = type(exc).__name__
    if isinstance(exc, HTTPError):
        detail += " http=%s" % exc.code
        try:
            ctype = exc.headers.get("Content-Type", "")[:60]
            server = exc.headers.get("Server", "")[:40]
            detail += " server=%r content_type=%r" % (server, ctype)
            raw = exc.read().decode("utf-8", "replace")
            detail += " body=%r" % " ".join(raw.split())[:300]
        except Exception:
            pass
    elif isinstance(exc, URLError):
        detail += " reason=%s" % type(getattr(exc, "reason", None)).__name__
    return detail


def _initialise_with_paystack(email, reference, amount_kobo, callback_url, secret,
                              opener=urlopen, currency="NGN", metadata=None):
    """amount_kobo is the amount in minor units of `currency` (kobo for NGN)."""
    payload = {
        "email": email,
        "amount": amount_kobo,
        "currency": currency,
        "reference": reference,
        "callback_url": callback_url,
        "metadata": {"platform": "learnwise", "order_reference": reference,
                     **(metadata or {})},
    }
    request = Request(
        "https://api.paystack.co/transaction/initialize",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": "Bearer " + secret, "Content-Type": "application/json",
                 "Accept": "application/json", "User-Agent": "ThinkTank-Learnwise/1.0"},
        method="POST",
    )
    try:
        with opener(request, timeout=12) as response:
            result = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        logging.getLogger(__name__).error("Paystack initialise failed: %s", _provider_failure_detail(exc))
        raise PaymentOrderError("provider_unavailable", "Checkout is temporarily unavailable - please try again in a moment. You have not been charged.", 503) from exc
    data = result.get("data") if isinstance(result, dict) else None
    if result.get("status") is not True or not isinstance(data, dict):
        raise PaymentOrderError("provider_rejected", "Checkout could not start just now - please try again. You have not been charged.", 503)
    if data.get("reference") != reference or not isinstance(data.get("authorization_url"), str):
        raise PaymentOrderError("provider_response_invalid", "Checkout provider response was invalid.", 503)
    checkout_url = urlsplit(data["authorization_url"])
    if checkout_url.scheme != "https" or checkout_url.hostname != "checkout.paystack.com":
        raise PaymentOrderError("provider_response_invalid", "Checkout provider response was invalid.", 503)
    return {"authorization_url": data["authorization_url"], "access_code": data.get("access_code")}


def _checkout_config():
    """Return (secret, base_url), failing closed when misconfigured.

    Staging refuses a live secret unless owner explicitly sets
    ALLOW_LIVE_PAYMENTS=true (default off). Test secrets always allowed.
    """
    secret = os.environ.get("PAYSTACK_SECRET_KEY", "").strip()
    base_url = os.environ.get("PUBLIC_APP_URL", "").strip().rstrip("/")
    if not secret or not base_url.startswith("https://"):
        raise PaymentOrderError("checkout_not_configured", "Secure checkout is not configured.", 503)
    live_allowed = os.environ.get("ALLOW_LIVE_PAYMENTS", "").strip().lower() == "true"
    if os.environ.get("APP_ENV", "").strip().lower() == "staging" and not secret.startswith("sk_test_") and not live_allowed:
        raise PaymentOrderError(
            "staging_test_key_required",
            "Staging checkout requires a Paystack test key.", 503)
    return secret, base_url


def _require_eligible_student(conn, student_id):
    student = conn.execute(
        """SELECT email FROM students
           WHERE id=%s AND account_status='active' AND email_verified_at IS NOT NULL AND is_synthetic_qa=false
           FOR SHARE""", (student_id,)
    ).fetchone()
    if not student:
        raise PaymentOrderError("account_not_ready", "Verify your account first, so your purchase is saved safely to you - then come back and unlock your lesson.", 403)
    return student


def _mark_order_failed(reference):
    with connection() as conn:
        conn.execute(
            """UPDATE payment_transactions SET status='failed'
               WHERE provider_reference=%s AND status='initialized'""", (reference,)
        )


def create_topic_checkout(student_id, topic_id, audio_style=None, opener=urlopen):
    """Initialise a per-topic audio checkout for the style chosen BEFORE payment.

    Normal audio is NGN 999/topic (99900 kobo, incl. after-exam revision
    listening); Podcast audio is NGN 1,999/topic (199900 kobo, two hosts
    basic -> advanced -> pro, Q&A/FAQ, direct AI teaching). The amount is
    always the fixed server price for the chosen style - never the client's
    amount and no longer the topic row's price_kobo. No audio_style means
    Normal (older clients). Staging still requires a Paystack sk_test_ key
    via _checkout_config(); nothing here can take a live payment on staging.
    Fulfilment (database.fulfil_verified_payment) grants the topic
    entitlement for exactly this style after webhook verification.
    """
    secret, base_url = _checkout_config()
    try:
        style = normalise_audio_style(audio_style)
    except AudioLessonError as exc:
        raise PaymentOrderError(exc.code, str(exc), exc.status) from exc
    product = AUDIO_PRODUCTS[style]
    amount = product["price_kobo"]
    if not re.fullmatch(r"[0-9a-fA-F-]{36}", str(topic_id)):
        raise PaymentOrderError("invalid_topic", "Choose a valid lesson topic to unlock.", 400)
    reference = "lw_" + uuid4().hex
    with connection() as conn:
        student = _require_eligible_student(conn, student_id)
        topic = conn.execute(
            """SELECT t.id,t.title,t.price_kobo,t.currency,c.source_kind,v.version_code
               FROM topics t
               LEFT JOIN curriculum_source_records c ON c.id=t.curriculum_source_record_id
               LEFT JOIN curriculum_versions v ON v.id=t.curriculum_version_id
               WHERE t.id=%s AND t.status='published'
                 AND t.curriculum_status='published' FOR SHARE OF t""", (topic_id,)
        ).fetchone()
        if not topic:
            raise PaymentOrderError("topic_unavailable", "This lesson is not available for purchase yet - please choose another topic for now.", 404)
        if topic["source_kind"] == "ai_drafted_unofficial" or topic["version_code"] == "ai_drafted_unofficial_draft":
            raise PaymentOrderError(
                "ai_drafted_unofficial_not_for_sale",
                "AI-drafted, unofficial, not NERDC-authorised content is draft-only and not for sale.", 403)
        if topic["currency"] != "NGN":
            raise PaymentOrderError("invalid_price", "This lesson has invalid payment settings.", 503)
        columns = table_columns(conn, "payment_transactions", "entitlements")
        # Already owned = this style, or a legacy (NULL style) entitlement.
        style_clause = (" AND (audio_style IS NULL OR audio_style=%s)"
                        if "audio_style" in columns["entitlements"] else "")
        existing = conn.execute(
            f"""SELECT 1 FROM entitlements WHERE student_id=%s AND topic_id=%s
               AND revoked_at IS NULL{style_clause} LIMIT 1""",
            (student_id, topic_id, style) if style_clause else (student_id, topic_id)
        ).fetchone()
        if existing:
            raise PaymentOrderError(
                "already_owned",
                f"Good news - you already have {product['title'].lower()} access to this lesson. No need to pay again; press play and learn.", 409)
        insert_columns = ["student_id", "topic_id", "provider",
                          "provider_reference", "amount_kobo", "currency", "status"]
        values = ["%s", "%s", "'paystack'", "%s", "%s", "'NGN'", "'initialized'"]
        params = [student_id, topic_id, reference, amount]
        if "product_code" in columns["payment_transactions"]:
            insert_columns.append("product_code")
            values.append("%s"); params.append(product["product_code"])
        if "audio_style" in columns["payment_transactions"]:
            insert_columns.append("audio_style")
            values.append("%s"); params.append(style)
        if "provider_payload" in columns["payment_transactions"]:
            terms = {"product_code": product["product_code"], "audio_style": style,
                     "currency": "NGN", "amount_minor": amount}
            try:
                from psycopg.types.json import Jsonb
                terms = Jsonb(terms)
            except Exception:
                terms = json.dumps(terms)
            insert_columns.append("provider_payload")
            values.append("%s"); params.append(terms)
        conn.execute(
            "INSERT INTO payment_transactions (%s) VALUES (%s)"
            % (", ".join(insert_columns), ", ".join(values)),
            tuple(params),
        )
        email = student["email"]
    try:
        checkout = _initialise_with_paystack(
            email, reference, amount, base_url + "/payment-return", secret,
            opener=opener,
            metadata={"product_code": product["product_code"],
                      "audio_style": style, "topic_id": str(topic_id)})
    except Exception:
        _mark_order_failed(reference)
        raise
    return {"reference": reference, "amount_kobo": amount, "currency": "NGN",
            "topic_title": topic["title"], "audio_style": style,
            "product_code": product["product_code"],
            "product_title": f"{product['title']} - {topic['title']}",
            **checkout}


def _normalise_service_code(service_code):
    code = str(service_code or "").strip().lower() \
        .replace("-", "_").replace(" ", "_")
    if not code or code == "bundle":
        code = BUNDLE_ALL_ACCESS_SERVICE_CODE
    if code not in BUNDLE_SERVICE_CODES:
        raise PaymentOrderError(
            "invalid_service",
            "Choose a valid service: " + ", ".join(BUNDLE_SERVICE_CODES) + ".",
            400)
    return code


def _normalise_country(country):
    """2-letter code upper-cased; a country name is passed through for
    advanced.price_for() to resolve (it returns the resolved code)."""
    value = str(country or "").strip()
    if not value:
        return "NG"
    if re.fullmatch(r"[A-Za-z]{2}", value):
        return value.upper()
    if re.fullmatch(r"[A-Za-z][A-Za-z .'-]{1,60}", value):
        return value
    raise PaymentOrderError("invalid_country", "Choose a valid country, so we show you the right price.", 400)


def _advanced_price_for():
    """advanced.price_for if that module/function is available, else None.

    Imported lazily: advanced pulls in gamification/test_centre, and
    checkout must keep working (NGN pricing) if it is unavailable.
    """
    try:
        import advanced
    except Exception:
        return None
    price_for = getattr(advanced, "price_for", None)
    return price_for if callable(price_for) else None


def _call_price_for(price_for, service_code, country):
    """Call price_for with its own parameter names/order.

    Current advanced.price_for(country, service=..., service_code=...)
    takes country first; inspecting the signature keeps this correct if
    the order/names change instead of silently pricing the wrong thing.
    """
    try:
        params = inspect.signature(price_for).parameters
    except (TypeError, ValueError):
        params = {}
    names = [name for name, param in params.items()
             if param.kind in (param.POSITIONAL_ONLY,
                               param.POSITIONAL_OR_KEYWORD,
                               param.KEYWORD_ONLY)]
    values = {"service_code": service_code, "service": service_code,
              "country": country, "country_code": country}
    kwargs = {name: values[name] for name in names if name in values}
    if kwargs:
        return price_for(**kwargs)
    if any(param.kind == param.VAR_KEYWORD for param in params.values()):
        return price_for(country=country, service_code=service_code)
    return price_for(country, service_code)


def _parse_price(result, service_code, country):
    """price_for result -> (amount_minor, currency, service_code, country).

    Accepts the current dict shape ({minor_units/amount_minor, currency,
    service_code, country, amount=major units}) plus tuple/object/int
    shapes. Minor units are always preferred over `amount`, which
    advanced.price_for reports in major units.
    """
    if result is None:
        return None
    amount = currency = None
    if isinstance(result, dict):
        for key in ("amount_minor", "minor_units", "amount_kobo",
                    "price_minor", "price_kobo"):
            if result.get(key) is not None:
                amount = result[key]
                break
        if amount is None and result.get("amount_major") is not None:
            amount = round(float(result["amount_major"]) * 100)
        currency = result.get("currency") or result.get("currency_code")
        service_code = _normalise_service_code(
            result.get("service_code") or result.get("service")
            or service_code)
        if result.get("country"):
            country = _normalise_country(result["country"])
    elif isinstance(result, (list, tuple)) and len(result) == 2:
        first, second = result
        if isinstance(first, str) and not isinstance(second, str):
            currency, amount = first, second
        else:
            amount, currency = first, second
    elif isinstance(result, int) and not isinstance(result, bool):
        amount = result
    else:
        for attr in ("amount_minor", "minor_units", "amount_kobo"):
            if getattr(result, attr, None) is not None:
                amount = getattr(result, attr)
                break
        currency = getattr(result, "currency", None)
    if isinstance(amount, float) and amount.is_integer():
        amount = int(amount)
    currency = str(currency or "").strip().upper()
    if isinstance(amount, bool) or not isinstance(amount, int) \
            or amount <= 0 or not re.fullmatch(r"[A-Z]{3}", currency):
        raise PaymentOrderError(
            "invalid_price", "This bundle has invalid payment settings.", 503)
    return amount, currency, service_code, country


def _bundle_price(service_code, country):
    """(amount_minor, currency, service_code, country) for a weekly bundle.

    advanced.price_for() prices other currencies in minor units when it
    is available. NGN is always the fixed server price (per-service
    199900 kobo, exam practice 499900 kobo,
    all_access 399900 kobo), including the no-price_for
    fallback and price_for's unknown-country NGN fallback.
    """
    ngn_amount = (WEEKLY_BUNDLE_ALL_ACCESS_AMOUNT_KOBO
                  if service_code == BUNDLE_ALL_ACCESS_SERVICE_CODE
                  else WEEKLY_EXAM_AMOUNT_KOBO
                  if service_code.endswith("_test")
                  else WEEKLY_BUNDLE_AMOUNT_KOBO)
    price_for = _advanced_price_for()
    if price_for is None:
        return ngn_amount, "NGN", service_code, \
            country if len(country) == 2 else "NG"
    try:
        parsed = _parse_price(
            _call_price_for(price_for, service_code, country),
            service_code, country)
    except PaymentOrderError:
        raise
    except Exception as exc:
        # advanced.AdvancedError carries an HTTP-ish status; an unknown
        # service/country is the caller's fault, anything else is ours.
        if getattr(exc, "status", None) in (400, 404) \
                or isinstance(exc, (ValueError, KeyError)):
            raise PaymentOrderError(
                "invalid_service", "Choose a valid service and country.",
                400) from exc
        logging.getLogger(__name__).error(
            "advanced.price_for failed: %s", type(exc).__name__)
        raise PaymentOrderError(
            "price_unavailable", "Checkout is temporarily unavailable.",
            503) from exc
    if parsed is None:
        if country in ("NG", "Nigeria", "nigeria"):
            return ngn_amount, "NGN", service_code, "NG"
        raise PaymentOrderError(
            "unsupported_country",
            "This weekly pass is not available in your country yet - we are working on it.", 400)
    amount, currency, service_code, country = parsed
    if currency == "NGN":
        amount = ngn_amount
    return amount, currency, service_code, country


def _insert_bundle_order(conn, student_id, reference, amount, currency,
                         service_code, country):
    """Insert the weekly_bundle order row, tolerant of 029's progress.

    product_code/currency are base columns. service_code/country (or
    country_code) are stored when those columns exist; the terms are
    also encoded in provider_payload when present so fulfilment can
    recover the service even before the columns land. Column names come
    from this fixed whitelist, never from the schema query result.
    """
    columns = table_columns(conn, "payment_transactions")[
        "payment_transactions"]
    insert_columns = ["student_id", "topic_id", "product_code", "provider",
                      "provider_reference", "amount_kobo", "currency",
                      "status"]
    values = ["%s", "NULL", "%s", "'paystack'", "%s", "%s", "%s",
              "'initialized'"]
    params = [student_id, WEEKLY_BUNDLE_PRODUCT_CODE, reference, amount,
              currency]
    if "service_code" in columns:
        insert_columns.append("service_code")
        values.append("%s")
        params.append(service_code)
    for country_column in ("country", "country_code"):
        if country_column in columns:
            insert_columns.append(country_column)
            values.append("%s")
            params.append(country)
    if "provider_payload" in columns:
        terms = {"product_code": WEEKLY_BUNDLE_PRODUCT_CODE,
                 "service_code": service_code, "country": country,
                 "currency": currency, "amount_minor": amount}
        try:
            from psycopg.types.json import Jsonb
            terms = Jsonb(terms)
        except Exception:
            terms = json.dumps(terms)
        insert_columns.append("provider_payload")
        values.append("%s")
        params.append(terms)
    conn.execute(
        "INSERT INTO payment_transactions (%s) VALUES (%s)"
        % (", ".join(insert_columns), ", ".join(values)),
        tuple(params),
    )


def create_bundle_checkout(student_id, service_code="all_access",
                           country="NG", opener=urlopen):
    """Initialise a weekly-bundle checkout for an eligible student.

    service_code is one service (study_partners, exam_plan, jamb_test,
    waec_test) or 'all_access' (the default); no client-supplied amount
    is accepted. NGN pricing is fixed server-side: per-service 199900
    kobo (₦1,999), exam practice 499900 kobo (₦4,999),
    all_access 399900 kobo (₦3,999). Other currencies
    come from advanced.price_for() in minor units when available, else
    NGN pricing is used. The order row carries
    product_code='weekly_bundle', topic_id NULL, and the
    service_code/country/currency (columns when they exist, plus
    provider_payload). Access is only granted later by
    database.fulfil_verified_payment() after Paystack verification,
    which grants bundle_entitlements for the stored service_code;
    buying again stacks a further 7 days there. The staging sk_test_
    guard in _checkout_config() runs before any pricing, DB or
    provider work.
    """
    secret, base_url = _checkout_config()
    service_code = _normalise_service_code(service_code)
    country = _normalise_country(country)
    amount, currency, service_code, country = _bundle_price(
        service_code, country)
    reference = "lw_" + uuid4().hex
    with connection() as conn:
        student = _require_eligible_student(conn, student_id)
        _insert_bundle_order(conn, student_id, reference, amount, currency,
                             service_code, country)
        email = student["email"]
    try:
        checkout = _initialise_with_paystack(
            email, reference, amount, base_url + "/payment-return", secret,
            opener=opener, currency=currency,
            metadata={"product_code": WEEKLY_BUNDLE_PRODUCT_CODE,
                      "service_code": service_code, "country": country})
    except Exception:
        _mark_order_failed(reference)
        raise
    product_title = "Think Tank All-Access weekly pass (7 days): Study Partners + Exam Plan" \
        if service_code == BUNDLE_ALL_ACCESS_SERVICE_CODE \
        else "Think Tank weekly pass - %s (7 days)" % service_code
    return {"reference": reference, "amount_kobo": amount,
            "amount_minor": amount, "currency": currency,
            "product_code": WEEKLY_BUNDLE_PRODUCT_CODE,
            "service_code": service_code, "country": country,
            "topic_id": None, "product_title": product_title,
            **checkout}


def create_refinery_checkout(student_id, plan, skill=None, opener=urlopen):
    """Refinery skills checkout; server-priced, never client amount.

    Basic NGN 9,999, Advanced NGN 24,999, Pro NGN 49,999 one-time
    per skill (Pro best value, bonus curated links). Terms are stored in
    provider_payload; database.fulfil_verified_payment grants the
    refinery_entitlements row only after Paystack verification.
    """
    from refinery_skills import PRODUCT_CODE, RefineryError, plan_terms
    secret, base_url = _checkout_config()
    try:
        terms = plan_terms(plan, skill)
    except RefineryError as exc:
        raise PaymentOrderError(exc.code, str(exc), exc.status) from exc
    amount = terms["amount_kobo"]
    reference = "lw_" + uuid4().hex
    with connection() as conn:
        student = _require_eligible_student(conn, student_id)
        columns = table_columns(conn, "payment_transactions")[
            "payment_transactions"]
        insert_columns = ["student_id", "topic_id", "product_code",
                          "provider", "provider_reference", "amount_kobo",
                          "currency", "status"]
        values = ["%s", "NULL", "%s", "'paystack'", "%s", "%s", "'NGN'",
                  "'initialized'"]
        params = [student_id, PRODUCT_CODE, reference, amount]
        if "provider_payload" in columns:
            payload = {"product_code": PRODUCT_CODE, "plan": terms["plan"],
                       "skill": terms["skill"], "currency": "NGN",
                       "amount_minor": amount}
            try:
                from psycopg.types.json import Jsonb
                payload = Jsonb(payload)
            except Exception:
                payload = json.dumps(payload)
            insert_columns.append("provider_payload")
            values.append("%s"); params.append(payload)
        conn.execute(
            "INSERT INTO payment_transactions (%s) VALUES (%s)"
            % (", ".join(insert_columns), ", ".join(values)), tuple(params))
        email = student["email"]
    try:
        checkout = _initialise_with_paystack(
            email, reference, amount, base_url + "/payment-return", secret,
            opener=opener,
            metadata={"product_code": PRODUCT_CODE, "plan": terms["plan"],
                      "skill": terms["skill"] or "all"})
    except Exception:
        _mark_order_failed(reference)
        raise
    title = "Think Tank Refinery - %s" % terms["label"]
    if terms["skill"]:
        title += " (%s)" % terms["skill"]
    return {"reference": reference, "amount_kobo": amount,
            "amount_minor": amount, "currency": "NGN",
            "product_code": PRODUCT_CODE, "plan": terms["plan"],
            "skill": terms["skill"], "product_title": title, **checkout}


def create_parent_checkout(code, option_id=None, plan=None, skill=None,
                           opener=urlopen):
    """Parent Pay: parent pays, access lands directly on the child.

    Server-priced only. Bundle options reuse weekly_bundle fulfilment
    (child is student_id, payer email is the parent's), so verified
    payment grants the child deterministically. Gift month amount is
    4 weekly amounts; fulfilment stacks weeks 2-4. Parent Refinery
    uses product_code parent_refinery and grants the parent, never
    the child. parent_payments row is written in the same transaction
    as the order, before Paystack initialisation.
    """
    from parents import ParentError, _link_by_code, option_terms
    secret, base_url = _checkout_config()
    reference = "lw_" + uuid4().hex
    with connection() as conn:
        try:
            link = _link_by_code(conn, code)
        except ParentError as exc:
            raise PaymentOrderError(exc.code, str(exc), exc.status)
        student_id = link["student_id"]
        payer_email = link["parent_email"]
        if option_id == "parent_refinery" or plan:
            from refinery_skills import RefineryError, plan_terms
            try:
                terms = plan_terms(plan, skill)
            except RefineryError as exc:
                raise PaymentOrderError(exc.code, str(exc), exc.status)
            kind, product_code = "parent_refinery", "parent_refinery"
            amount, service_code, weeks = terms["amount_kobo"], None, 1
            payload = {"product_code": product_code, "plan": terms["plan"],
                       "skill": terms["skill"], "currency": "NGN",
                       "amount_minor": amount, "parent_pay": True}
            title = "Think Tank Refinery for Parents - %s" % terms["label"]
        else:
            try:
                opt = option_terms(option_id)
            except ParentError as exc:
                raise PaymentOrderError(exc.code, str(exc), exc.status)
            kind, product_code = opt["id"], WEEKLY_BUNDLE_PRODUCT_CODE
            amount = opt["amount_kobo"]
            service_code = opt["service_code"]
            weeks = int(opt.get("weeks") or 1)
            terms = {"plan": None, "skill": None}
            payload = {"product_code": product_code,
                       "service_code": service_code, "country": "NG",
                       "currency": "NGN", "amount_minor": amount,
                       "parent_pay": True, "kind": kind, "weeks": weeks}
            title = opt["label"] + " (paid by parent, access for child)"
        columns = table_columns(conn, "payment_transactions")[
            "payment_transactions"]
        insert_columns = ["student_id", "topic_id", "product_code",
                          "provider", "provider_reference", "amount_kobo",
                          "currency", "status"]
        values = ["%s", "NULL", "%s", "'paystack'", "%s", "%s", "'NGN'",
                  "'initialized'"]
        params = [student_id, product_code, reference, amount]
        if "service_code" in columns and service_code:
            insert_columns.append("service_code"); values.append("%s")
            params.append(service_code)
        if "provider_payload" in columns:
            try:
                from psycopg.types.json import Jsonb
                stored = Jsonb(payload)
            except Exception:
                stored = json.dumps(payload)
            insert_columns.append("provider_payload"); values.append("%s")
            params.append(stored)
        row = conn.execute(
            "INSERT INTO payment_transactions (%s) VALUES (%s) "
            "RETURNING id" % (", ".join(insert_columns),
                              ", ".join(values)), tuple(params)).fetchone()
        conn.execute(
            """INSERT INTO parent_payments(payment_id,provider_reference,
                 link_id,student_id,payer_email,kind,service_code,plan,
                 skill,weeks,amount_kobo)
               VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (row["id"], reference, link["id"], student_id, payer_email,
             kind, service_code, terms.get("plan"), terms.get("skill"),
             weeks, amount))
    try:
        checkout = _initialise_with_paystack(
            payer_email, reference, amount,
            base_url + "/parents.html", secret, opener=opener,
            metadata={"product_code": product_code, "parent_pay": "true",
                      "kind": kind})
    except Exception:
        _mark_order_failed(reference)
        with connection() as conn:
            conn.execute("UPDATE parent_payments SET status='failed' "
                         "WHERE provider_reference=%s "
                         "AND status='initialized'", (reference,))
        raise
    return {"reference": reference, "amount_kobo": amount,
            "amount_minor": amount, "currency": "NGN",
            "product_code": product_code, "kind": kind,
            "service_code": service_code, "weeks": weeks,
            "product_title": title,
            "message": "You are paying for your child. Access goes "
                       "straight to your child after payment. Receipt "
                       "comes to you and to your child. Please check "
                       "your email after paying.",
            **checkout}


def create_combo_checkout(student_id, pack_key, class_level, subjects,
                          topic_ids, pick_mode="hand", opener=urlopen):
    """Combo checkout; server-priced exact approved packs, never client
    amount. Selection stored in provider_payload incl. freebie_keys so
    verified fulfilment grants topics/services + My Freebies."""
    from combo_offers import ComboError, PRODUCT_CODE, validate_selection
    secret, base_url = _checkout_config()
    try:
        sel = validate_selection(pack_key, class_level, subjects,
                                 topic_ids, pick_mode)
    except ComboError as exc:
        raise PaymentOrderError(exc.code, str(exc), exc.status) from exc
    amount, reference = sel["amount_kobo"], "lw_" + uuid4().hex
    with connection() as conn:
        student = _require_eligible_student(conn, student_id)
        payload = {"product_code": PRODUCT_CODE,
                   "combo_pack_key": sel["pack_key"],
                   "class_level": sel["class_level"],
                   "subjects": sel["subjects"],
                   "topic_ids": sel["topic_ids"],
                   "pick_mode": sel["pick_mode"],
                   "freebie_keys": sel["freebie_keys"],
                   "currency": "NGN", "amount_minor": amount}
        try:
            from psycopg.types.json import Jsonb
            payload = Jsonb(payload)
        except Exception:
            payload = json.dumps(payload)
        conn.execute(
            """INSERT INTO payment_transactions
               (student_id,topic_id,product_code,provider,
                provider_reference,amount_kobo,currency,status,
                provider_payload)
               VALUES(%s,NULL,%s,'paystack',%s,%s,'NGN',
                      'initialized',%s)""",
            (student_id, PRODUCT_CODE, reference, amount, payload))
        email = student["email"]
    try:
        checkout = _initialise_with_paystack(
            email, reference, amount, base_url + "/payment-return",
            secret, opener=opener, currency="NGN",
            metadata={"product_code": PRODUCT_CODE,
                      "combo_pack_key": sel["pack_key"]})
    except Exception:
        _mark_order_failed(reference)
        raise
    return {"reference": reference, "amount_kobo": amount,
            "currency": "NGN", "product_code": PRODUCT_CODE,
            "pack_key": sel["pack_key"], **checkout}
