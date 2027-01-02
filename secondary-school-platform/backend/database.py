"""Small PostgreSQL repository layer.

DATABASE_URL is supplied by the deployment environment and must never be committed.
The connection string should use TLS and a least-privilege application database role.
"""
import os
import time
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row

# Server-side weekly-bundle terms. The amount is never client-supplied;
# payment_orders re-exports these constants for checkout initialisation.
# NGN pricing: one service is ₦1,999/week, all-access is ₦3,999/week.
# Other currencies are priced in minor units by advanced.price_for() at
# checkout time and stored on the payment row; fulfilment below only
# checks the verified amount/currency against that stored row.
WEEKLY_BUNDLE_PRODUCT_CODE = "weekly_bundle"
WEEKLY_BUNDLE_AMOUNT_KOBO = 199900  # ₦1,999, per service
WEEKLY_BUNDLE_ALL_ACCESS_AMOUNT_KOBO = 399900  # ₦3,999, all access
WEEKLY_EXAM_AMOUNT_KOBO = 499900  # ₦4,999, per exam practice
WEEKLY_BUNDLE_DURATION_DAYS = 7
BUNDLE_ALL_ACCESS_SERVICE_CODE = "all_access"
# Mirrors advanced.SERVICES / the 029 bundle_entitlements CHECK constraint.
BUNDLE_SERVICE_CODES = ("study_partners", "exam_plan", "jamb_test",
                        "waec_test", BUNDLE_ALL_ACCESS_SERVICE_CODE)
# Per-topic audio products (see audio_lessons.AUDIO_PRODUCTS): the student
# chooses Normal (NGN 999/topic) or Podcast (NGN 1,999/topic) before
# payment; fulfilment grants exactly that style.
AUDIO_PRODUCT_PRICES_KOBO = {"topic_audio_normal": 99900,
                             "topic_audio_podcast": 199900}
# Pre-2026-12-28 prices, accepted only when fulfilling orders that were
# already initialised at the old price; new checkouts charge the new price.
LEGACY_WEEKLY_BUNDLE_AMOUNT_KOBO = 200000
LEGACY_WEEKLY_BUNDLE_ALL_ACCESS_AMOUNT_KOBO = 400000
LEGACY_AUDIO_PRODUCT_PRICES_KOBO = {"topic_audio_normal": 100000,
                                    "topic_audio_podcast": 200000}
AUDIO_PRODUCT_STYLES = {"topic_audio_normal": "normal",
                        "topic_audio_podcast": "podcast"}


def database_url():
    return os.environ.get("DATABASE_URL")


@contextmanager
def connection():
    url = database_url()
    if not url:
        raise RuntimeError("DATABASE_URL is not configured")
    with psycopg.connect(url, row_factory=dict_row, connect_timeout=5) as conn:
        yield conn


def table_columns(conn, *tables):
    """{table: {column, ...}} from information_schema (public schema).

    Lets payment code stay tolerant while migration 029 adds the
    service_code/country columns: callers only reference optional columns
    that actually exist, using a fixed whitelist of column names (never
    names taken from the query result). An unreadable/empty result means
    "no optional columns known", i.e. the pre-029 base schema.
    """
    found = {table: set() for table in tables}
    if not tables:
        return found
    placeholders = ",".join(["%s"] * len(tables))
    try:
        cursor = conn.execute(
            "SELECT table_name, column_name FROM information_schema.columns "
            "WHERE table_schema='public' AND table_name IN (%s)" % placeholders,
            tuple(tables),
        )
        rows = cursor.fetchall() if hasattr(cursor, "fetchall") else []
    except Exception:
        return found
    for row in rows or []:
        try:
            table, column = row["table_name"], row["column_name"]
        except Exception:
            continue
        if table in found and column:
            found[table].add(str(column))
    return found


def _normalise_service_code(value):
    """Stored service_code -> clean code or None (legacy/unknown rows)."""
    if value is None:
        return None
    code = str(value).strip().lower().replace("-", "_").replace(" ", "_")
    if code == "bundle":
        code = BUNDLE_ALL_ACCESS_SERVICE_CODE
    return code or None


def _payment_service_and_country(payment):
    """(service_code, country) for a payment row.

    Falls back to the checkout terms payment_orders encodes in
    provider_payload when the service_code/country columns do not exist
    yet, so a per-service purchase is not silently upgraded.
    """
    service_code = _normalise_service_code(payment.get("service_code"))
    country = payment.get("country")
    country = str(country).strip().upper() if country else None
    payload = payment.get("provider_payload")
    if isinstance(payload, dict):
        if service_code is None:
            service_code = _normalise_service_code(payload.get("service_code"))
        if not country and payload.get("country"):
            country = str(payload["country"]).strip().upper() or None
    return service_code, country


def _validate_bundle_terms(payment):
    """Check a weekly-bundle row's terms; return its service_code.

    NGN amounts are fixed server-side (per-service ₦1,999, all-access
    ₦3,999). Rows with no stored service_code are legacy/pre-column
    orders and may carry either amount. Non-NGN rows were priced in
    minor units by advanced.price_for() at checkout, so here any
    positive amount is accepted provided the verified transaction
    matches the stored row (checked by the caller).
    """
    if payment["topic_id"] is not None:
        raise ValueError("Weekly-bundle order has invalid payment terms")
    service_code, _country = _payment_service_and_country(payment)
    if service_code is not None and service_code not in BUNDLE_SERVICE_CODES:
        raise ValueError("Weekly-bundle order has invalid payment terms")
    if payment["currency"] == "NGN":
        if service_code == BUNDLE_ALL_ACCESS_SERVICE_CODE:
            expected = {WEEKLY_BUNDLE_ALL_ACCESS_AMOUNT_KOBO,
                        LEGACY_WEEKLY_BUNDLE_ALL_ACCESS_AMOUNT_KOBO}
        elif service_code and service_code.endswith("_test"):
            # 200000: legacy exam orders initialised at the old
            # per-service amount before the 2026-12-28 fix.
            expected = {499900, 500000, 200000}
        elif service_code:
            expected = {WEEKLY_BUNDLE_AMOUNT_KOBO,
                        LEGACY_WEEKLY_BUNDLE_AMOUNT_KOBO}
        else:
            expected = {WEEKLY_BUNDLE_AMOUNT_KOBO,
                        WEEKLY_BUNDLE_ALL_ACCESS_AMOUNT_KOBO,
                        LEGACY_WEEKLY_BUNDLE_AMOUNT_KOBO,
                        LEGACY_WEEKLY_BUNDLE_ALL_ACCESS_AMOUNT_KOBO}
        payload = payment.get("provider_payload")
        gift_ok = (isinstance(payload, dict)
                   and payload.get("parent_pay") is True
                   and payload.get("kind") == "gift_month"
                   and payload.get("weeks") == 4
                   and service_code == BUNDLE_ALL_ACCESS_SERVICE_CODE
                   and payment["amount_kobo"]
                   == WEEKLY_BUNDLE_ALL_ACCESS_AMOUNT_KOBO * 4)
        if payment["amount_kobo"] not in expected and not gift_ok:
            raise ValueError("Weekly-bundle order has invalid payment terms")
    elif not isinstance(payment["amount_kobo"], int) \
            or isinstance(payment["amount_kobo"], bool) \
            or payment["amount_kobo"] <= 0:
        raise ValueError("Weekly-bundle order has invalid payment terms")
    return service_code


def _payment_select_expressions(columns):
    """SELECT expressions for optional payment columns (whitelisted)."""
    service = "p.service_code" if "service_code" in columns else "NULL"
    if "country" in columns:
        country = "p.country"
    elif "country_code" in columns:
        country = "p.country_code"
    else:
        country = "NULL"
    payload = "p.provider_payload" if "provider_payload" in columns else "NULL"
    return service, country, payload


def database_ready():
    try:
        with connection() as conn:
            conn.execute("SELECT 1")
        return True
    except Exception:
        return False


_CATALOGUE_CACHE = {}
_CATALOGUE_TTL = 900  # 15 min: catalogue changes rarely; cuts Neon transfer

def list_published_topics(class_level=None, subject_slug=None, term_number=None, search=None):
    _key = (class_level, subject_slug, term_number, (search or "").lower())
    _hit = _CATALOGUE_CACHE.get(_key)
    if _hit and time.monotonic() - _hit[0] < _CATALOGUE_TTL:
        return [dict(r) for r in _hit[1]]
    rows = _list_published_topics_uncached(class_level, subject_slug, term_number, search)
    if len(_CATALOGUE_CACHE) > 200:
        _CATALOGUE_CACHE.clear()
    _CATALOGUE_CACHE[_key] = (time.monotonic(), [dict(r) for r in rows])
    return rows

def _list_published_topics_uncached(class_level=None, subject_slug=None, term_number=None, search=None):
    clauses = [
        "t.status = 'published'",
        "t.curriculum_status = 'published'",
        "cv.version_code = 'nerdc_ssec_2025'",
        "csr.verification_status = 'approved'",
    ]
    params = []
    if class_level in ("JSS1","JSS2","JSS3","SS1", "SS2", "SS3"):
        clauses.append("t.class_level = %s")
        params.append(class_level)
    if subject_slug:
        clauses.append("s.slug = %s")
        params.append(subject_slug)
    if term_number in (1, 2, 3):
        clauses.append("tr.term_number = %s")
        params.append(term_number)
    if search:
        clauses.append("(t.title ILIKE %s OR COALESCE(t.summary, '') ILIKE %s)")
        params.extend([f"%{search}%", f"%{search}%"])
    query = """
        SELECT t.id, t.class_level, s.slug AS subject_slug, s.name AS subject, s.offering_group,
               tr.term_number, tr.label AS term, t.slug, t.title, t.summary,
               t.learning_objectives, t.price_kobo, t.currency, t.estimated_minutes,
               cv.version_code AS curriculum_version, csr.source_title AS curriculum_source,
               csr.source_url AS curriculum_source_url, csr.source_section AS curriculum_source_section,
               t.term_mapping_status
        FROM topics t
        JOIN subjects s ON s.id = t.subject_id
        LEFT JOIN terms tr ON tr.id = t.term_id
        JOIN curriculum_versions cv ON cv.id = t.curriculum_version_id
        JOIN curriculum_source_records csr ON csr.id = t.curriculum_source_record_id
        WHERE """ + " AND ".join(clauses) + """
        ORDER BY t.class_level, s.sort_order, tr.term_number, t.sort_order, t.title
        LIMIT 200
    """
    with connection() as conn:
        return conn.execute(query, params).fetchall()


def fulfil_verified_payment(reference, verified_transaction):
    """Atomically record a Paystack-verified payment, entitlement and email outbox item.

    Call only with the result of verify_paystack_transaction(), after the webhook
    signature and charge.success event have been authenticated. This function
    deliberately does not send email; a separate worker must claim/retry outbox rows.
    """
    import hashlib
    import json
    from psycopg.types.json import Jsonb

    if not isinstance(verified_transaction, dict):
        raise ValueError("A verified transaction is required")
    verified_currency = verified_transaction.get("currency")
    if (
        verified_transaction.get("reference") != reference
        or verified_transaction.get("status") != "success"
        or not isinstance(verified_currency, str)
        or len(verified_currency.strip()) != 3
        or not verified_currency.strip().isalpha()
        or isinstance(verified_transaction.get("amount_kobo"), bool)
        or not isinstance(verified_transaction.get("amount_kobo"), int)
        or verified_transaction["amount_kobo"] <= 0
    ):
        raise ValueError("Verified transaction does not match the expected payment")
    verified_currency = verified_currency.strip().upper()

    dedupe_key = "paystack:owner-alert:" + hashlib.sha256(reference.encode("utf-8")).hexdigest()
    event_id = "paystack:charge.success:" + hashlib.sha256(reference.encode("utf-8")).hexdigest()
    minimal_event = {
        "reference": reference,
        "amount": verified_transaction["amount_kobo"],
        "currency": verified_currency,
        "status": "success",
    }

    service_code = None
    with connection() as conn:
        columns = table_columns(conn, "payment_transactions",
                                "bundle_entitlements", "entitlements")
        audio_style_expr = ("p.audio_style"
                            if "audio_style" in columns["payment_transactions"]
                            else "NULL")
        service_expr, country_expr, payload_expr = _payment_select_expressions(
            columns["payment_transactions"])
        # LEFT JOIN: weekly-bundle orders have topic_id NULL and no topic row.
        # Optional service_code/country are selected only when 029 has
        # added them; otherwise NULL and provider_payload is the fallback.
        payment = conn.execute(
            """
            SELECT p.id, p.student_id, p.topic_id, p.product_code,
                   p.provider_reference, p.amount_kobo, p.currency, p.status,
                   %s AS service_code, %s AS country,
                   %s AS provider_payload, %s AS audio_style, t.title
            FROM payment_transactions p
            LEFT JOIN topics t ON t.id = p.topic_id
            WHERE p.provider = 'paystack' AND p.provider_reference = %%s
            FOR UPDATE OF p
            """ % (service_expr, country_expr, payload_expr, audio_style_expr),
            (reference,),
        ).fetchone()
        if not payment:
            raise ValueError("No pending Learnwise order matches this payment reference")
        payment = dict(payment)
        payment["currency"] = str(payment.get("currency") or "").strip().upper()
        if (
            payment["amount_kobo"] != verified_transaction["amount_kobo"]
            or payment["currency"] != verified_currency
            or payment["provider_reference"] != verified_transaction["reference"]
        ):
            raise ValueError("Verified transaction does not match the Learnwise order")
        if payment["status"] not in ("initialized", "pending", "successful"):
            raise ValueError("Learnwise order is not eligible for fulfilment")
        is_combo = payment.get("product_code") == "combo_offer"
        is_bundle = payment.get("product_code") == WEEKLY_BUNDLE_PRODUCT_CODE
        is_refinery = payment.get("product_code") == "refinery_skills"
        is_parent_refinery = payment.get("product_code") == "parent_refinery"
        refinery_terms = None
        audio_style = None
        if is_refinery or is_parent_refinery:
            payload = payment.get("provider_payload")
            if not isinstance(payload, dict):
                raise ValueError("Refinery order has invalid payment terms")
            from refinery_skills import RefineryError, plan_terms
            try:
                refinery_terms = plan_terms(payload.get("plan"),
                                            payload.get("skill"))
            except RefineryError as exc:
                raise ValueError("Refinery order has invalid payment terms") from exc
            if (payment["topic_id"] is not None
                    or payment["currency"] != "NGN"
                    or payment["amount_kobo"] != refinery_terms["amount_kobo"]):
                raise ValueError("Refinery order has invalid payment terms")
        elif is_combo:
            from combo_offers import pack_terms
            _cp = payment.get("provider_payload") or {}
            _ct = pack_terms(_cp.get("combo_pack_key"))
            if payment["topic_id"] is not None or payment["currency"] != "NGN" \
                    or payment["amount_kobo"] != _ct["amount_kobo"]:
                raise ValueError("Combo order has invalid payment terms")
        elif is_bundle:
            service_code = _validate_bundle_terms(payment)
        elif payment["topic_id"] is None:
            raise ValueError("Learnwise order has no product to fulfil")
        else:
            payload = payment.get("provider_payload")
            audio_style = payment.get("audio_style") or \
                AUDIO_PRODUCT_STYLES.get(payment.get("product_code")) or \
                (payload.get("audio_style") if isinstance(payload, dict) else None)
            if audio_style is not None:
                expected_product = "topic_audio_" + str(audio_style)
                if audio_style not in ("normal", "podcast") or \
                        payment.get("product_code") not in (None, expected_product) or \
                        payment["currency"] != "NGN" or \
                        payment["amount_kobo"] not in (
                            AUDIO_PRODUCT_PRICES_KOBO[expected_product],
                            LEGACY_AUDIO_PRODUCT_PRICES_KOBO[expected_product]):
                    raise ValueError("Audio order has invalid payment terms")

        conn.execute(
            """
            INSERT INTO payment_webhook_events(provider,event_id,event_type,payload,processed_at)
            VALUES ('paystack',%s,'charge.success',%s,now())
            ON CONFLICT (event_id) DO NOTHING
            """,
            (event_id, Jsonb(minimal_event)),
        )
        if payment["status"] != "successful":
            conn.execute(
                """
                UPDATE payment_transactions
                SET status='successful', verified_at=now(), provider_payload=COALESCE(provider_payload,'{}'::jsonb) || %s
                WHERE id=%s
                """,
                (Jsonb(minimal_event), payment["id"]),
            )
        if is_parent_refinery:
            product_label = "Think Tank Refinery for Parents - %s" % refinery_terms["label"]
            if refinery_terms["skill"]:
                product_label += " (%s)" % refinery_terms["skill"]
        elif is_refinery:
            conn.execute(
                "SELECT id FROM students WHERE id=%s FOR UPDATE",
                (payment["student_id"],)).fetchone()
            conn.execute(
                """INSERT INTO refinery_entitlements
                   (student_id, skill, plan, source, source_ref,
                    starts_at, expires_at)
                   VALUES (%s,%s,%s,'paystack',%s,now(),NULL)
                   ON CONFLICT DO NOTHING""",
                (payment["student_id"], refinery_terms["skill"],
                 refinery_terms["plan"], str(payment["id"])))
            try:
                conn.execute("SAVEPOINT refinery_capacity")
                from refinery_capacity import ensure_enrollment_conn
                _stu = conn.execute("SELECT email FROM students WHERE id=%s",
                                    (payment["student_id"],)).fetchone()
                ensure_enrollment_conn(
                    conn, payment["student_id"], refinery_terms["skill"],
                    refinery_terms["plan"], str(payment["id"]),
                    to_email=(_stu or {}).get("email"))
                conn.execute("RELEASE SAVEPOINT refinery_capacity")
            except Exception:
                conn.execute("ROLLBACK TO SAVEPOINT refinery_capacity")
            product_label = "Think Tank Refinery - %s" % refinery_terms["label"]
            if refinery_terms["skill"]:
                product_label += " (%s)" % refinery_terms["skill"]
        elif is_combo:
            from combo_offers import fulfil_combo, pack_terms
            _res = fulfil_combo(conn, payment)
            product_label = "Think Tank combo - %s" % pack_terms(
                _res["pack_key"])["name"]
        elif is_bundle:
            # Serialise stacking per student so two different bundle payments
            # fulfilled concurrently cannot both start from the same expiry.
            # (Replay of this same payment is already serialised by the
            # FOR UPDATE lock on the payment row above.)
            conn.execute(
                "SELECT id FROM students WHERE id=%s FOR UPDATE",
                (payment["student_id"],),
            ).fetchone()
            # Stacking: start at the latest unexpired expiry for this
            # service (or all-access, which already covers it; legacy rows
            # with service_code NULL count as all-access), otherwise now.
            # source_ref is the payment id, unique in bundle_entitlements, so
            # a webhook replay inserts nothing and does not extend access.
            # Bare ON CONFLICT DO NOTHING matches a unique constraint on
            # either (source_ref) or (source, source_ref).
            # service_code/id columns are only referenced when they exist
            # (029 adds service_code; id has no default there, so supply
            # gen_random_uuid() when the column is present).
            grant_service = service_code or BUNDLE_ALL_ACCESS_SERVICE_CODE
            entitlement_columns = columns["bundle_entitlements"]
            insert_columns, select_values, params = [], [], []
            if "id" in entitlement_columns:
                insert_columns.append("id")
                select_values.append("gen_random_uuid()")
            insert_columns += ["student_id", "source", "source_ref"]
            select_values += ["%s", "'paystack'", "%s"]
            params += [payment["student_id"], str(payment["id"])]
            if "service_code" in entitlement_columns:
                insert_columns.append("service_code")
                select_values.append("%s")
                params.append(grant_service)
            insert_columns += ["starts_at", "expires_at"]
            select_values += ["bundle_window.starts_at",
                              "bundle_window.starts_at + interval '7 days'"]
            stacking_filter, stacking_params = "", []
            if "service_code" in entitlement_columns:
                stacking_filter = (
                    "AND COALESCE(service_code, 'all_access') "
                    "IN (%s, 'all_access')")
                stacking_params = [grant_service]
            conn.execute(
                """
                INSERT INTO bundle_entitlements (%s)
                SELECT %s
                FROM (
                    SELECT GREATEST(
                               now(),
                               COALESCE(
                                   (SELECT MAX(expires_at)
                                      FROM bundle_entitlements
                                     WHERE student_id = %%s
                                       AND expires_at > now()
                                       %s),
                                   now())
                           ) AS starts_at
                ) AS bundle_window
                ON CONFLICT DO NOTHING
                """ % (", ".join(insert_columns), ", ".join(select_values),
                       stacking_filter),
                tuple(params + [payment["student_id"]] + stacking_params),
            )
            product_label = "Think Tank All-Access weekly pass (7 days): Study Partners + Exam Plan" \
                if grant_service == BUNDLE_ALL_ACCESS_SERVICE_CODE \
                else "Think Tank weekly pass - %s (7 days)" % grant_service
        else:
            if "audio_style" in columns["entitlements"]:
                conn.execute(
                    """
                    INSERT INTO entitlements
                      (student_id,topic_id,payment_id,grant_reason,audio_style)
                    VALUES (%s,%s,%s,'purchase',%s)
                    ON CONFLICT (student_id,topic_id,payment_id) DO NOTHING
                    """,
                    (payment["student_id"], payment["topic_id"],
                     payment["id"], audio_style),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO entitlements(student_id,topic_id,payment_id,grant_reason)
                    VALUES (%s,%s,%s,'purchase')
                    ON CONFLICT (student_id,topic_id,payment_id) DO NOTHING
                    """,
                    (payment["student_id"], payment["topic_id"], payment["id"]),
                )
            product_label = payment["title"]
            if audio_style:
                product_label = "%s audio - %s" % (
                    "Podcast" if audio_style == "podcast" else "Normal",
                    payment["title"])
        parent_receipt = None
        from parents import record_parent_fulfilment
        parent_receipt = record_parent_fulfilment(conn, payment, product_label)
        try:
            from side_hustle import credit_first_payment
            with conn.transaction():  # savepoint: missing 046 cannot poison fulfilment
                credit_first_payment(conn, payment["id"], payment["student_id"],
                                     payment["amount_kobo"])
        except Exception:
            pass  # referral credit must never break verified fulfilment
        try:
            from freebies import grant_for_verified_payment
            with conn.transaction():  # savepoint: missing 051 cannot poison fulfilment
                grant_for_verified_payment(
                    conn, dict(payment, service_code=service_code or
                               payment.get("service_code")))
        except Exception:
            pass  # freebie grant must never break verified fulfilment;
            # replay of the webhook retries it idempotently
        email_payload = {
            "reference": reference,
            "amount_major": verified_transaction["amount_kobo"] / 100,
            "currency": verified_currency,
            "paid_at": verified_transaction.get("paid_at") or "Paystack-confirmed; timestamp unavailable",
            "product": product_label,
        }
        conn.execute(
            """
            INSERT INTO payment_notification_outbox
                (payment_id,event_type,dedupe_key,payload,status)
            VALUES (%s,'owner_payment_alert',%s,%s,'queued')
            ON CONFLICT (dedupe_key) DO NOTHING
            """,
            (payment["id"], dedupe_key, Jsonb(email_payload)),
        )
    return {"status": "successful", "reference": reference, "notification": "queued",
            "product_code": payment.get("product_code"),
            "audio_style": audio_style if not (is_bundle or is_refinery) else None,
            "service_code": service_code, "currency": verified_currency,
            "parent_receipt": parent_receipt}


def get_pending_paystack_order(reference):
    """Return the expected amount for a server-created Learnwise payment reference.

    Works for topic orders and weekly-bundle orders (topic_id NULL); no join
    to topics is involved.
    """
    with connection() as conn:
        columns = table_columns(conn, "payment_transactions")
        service_expr, country_expr, payload_expr = _payment_select_expressions(
            columns["payment_transactions"])
        # _payment_select_expressions uses the p. alias; alias the table.
        row = conn.execute(
            """
            SELECT p.provider_reference, p.amount_kobo, p.currency, p.status,
                   p.product_code, p.topic_id,
                   %s AS service_code, %s AS country,
                   %s AS provider_payload
            FROM payment_transactions p
            WHERE p.provider='paystack' AND p.provider_reference=%%s
            """ % (service_expr, country_expr, payload_expr),
            (reference,),
        ).fetchone()
    if not row or row["status"] not in ("initialized", "pending", "successful"):
        raise ValueError("No eligible Learnwise order matches this payment reference")
    row = dict(row)
    row["currency"] = str(row.get("currency") or "").strip().upper()
    if len(row["currency"]) != 3 or not row["currency"].isalpha() \
            or isinstance(row["amount_kobo"], bool) \
            or not isinstance(row["amount_kobo"], int) \
            or row["amount_kobo"] <= 0:
        raise ValueError("Learnwise order has invalid payment terms")
    service_code, country = _payment_service_and_country(row)
    if row.get("product_code") == WEEKLY_BUNDLE_PRODUCT_CODE:
        service_code = _validate_bundle_terms(row)
    elif row.get("product_code") in ("refinery_skills", "parent_refinery"):
        payload = row.get("provider_payload")
        from refinery_skills import RefineryError, plan_terms
        try:
            terms = plan_terms((payload or {}).get("plan"),
                               (payload or {}).get("skill"))
        except RefineryError as exc:
            raise ValueError("Refinery order has invalid payment terms") from exc
        if row["currency"] != "NGN" or row["amount_kobo"] != terms["amount_kobo"]:
            raise ValueError("Refinery order has invalid payment terms")
    return {"reference": row["provider_reference"], "amount_kobo": row["amount_kobo"],
            "amount_minor": row["amount_kobo"], "currency": row["currency"],
            "product_code": row.get("product_code"), "topic_id": row["topic_id"],
            "service_code": service_code, "country": country}
