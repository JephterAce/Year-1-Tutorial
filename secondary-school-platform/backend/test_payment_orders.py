import json
import os
import unittest
from unittest.mock import patch

import payment_orders
from payment_orders import (
    WEEKLY_BUNDLE_ALL_ACCESS_AMOUNT_KOBO,
    WEEKLY_BUNDLE_AMOUNT_KOBO,
    WEEKLY_BUNDLE_PRODUCT_CODE,
    _initialise_with_paystack,
    create_bundle_checkout,
    PaymentOrderError,
)


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return False
    def read(self):
        return json.dumps(self.payload).encode()


class PaymentOrderTests(unittest.TestCase):
    def test_initialisation_uses_server_amount_and_reference(self):
        seen = {}
        def opener(request, timeout):
            seen["url"] = request.full_url
            seen["body"] = json.loads(request.data.decode())
            seen["authorization"] = request.headers.get("Authorization")
            seen["timeout"] = timeout
            return FakeResponse({"status": True, "data": {
                "reference": "lw_order1", "authorization_url": "https://checkout.paystack.com/x",
                "access_code": "abc"
            }})
        result = _initialise_with_paystack(
            "student@example.com", "lw_order1", 125000, "https://learnwise.example/payment-return",
            "test-secret", opener=opener
        )
        self.assertEqual(seen["url"], "https://api.paystack.co/transaction/initialize")
        self.assertEqual(seen["body"]["amount"], 125000)
        self.assertEqual(seen["body"]["reference"], "lw_order1")
        self.assertEqual(seen["body"]["currency"], "NGN")
        self.assertEqual(seen["authorization"], "Bearer test-secret")
        self.assertEqual(result["authorization_url"], "https://checkout.paystack.com/x")

    def test_reference_mismatch_fails_closed(self):
        def opener(request, timeout):
            return FakeResponse({"status": True, "data": {
                "reference": "different", "authorization_url": "https://checkout.paystack.com/x"
            }})
        with self.assertRaises(PaymentOrderError):
            _initialise_with_paystack("student@example.com", "lw_expected", 100000,
                                      "https://learnwise.example/payment-return", "secret", opener=opener)

    def test_untrusted_checkout_host_fails_closed(self):
        def opener(request, timeout):
            return FakeResponse({"status": True, "data": {
                "reference": "lw_expected", "authorization_url": "https://attacker.example/checkout"
            }})
        with self.assertRaises(PaymentOrderError):
            _initialise_with_paystack("student@example.com", "lw_expected", 100000,
                                      "https://learnwise.example/payment-return", "secret", opener=opener)

    def test_provider_failure_fails_closed(self):
        def opener(request, timeout):
            return FakeResponse({"status": False, "message": "declined"})
        with self.assertRaises(PaymentOrderError):
            _initialise_with_paystack("student@example.com", "lw_expected", 100000,
                                      "https://learnwise.example/payment-return", "secret", opener=opener)


class FakeCursor:
    def __init__(self, row, rows=None):
        self._row = row
        self._rows = rows or []
    def fetchone(self):
        return self._row
    def fetchall(self):
        return self._rows


# Post-029 schema: service_code/country columns exist.
NEW_COLUMNS = {"payment_transactions": {
    "id", "student_id", "topic_id", "product_code", "provider",
    "provider_reference", "amount_kobo", "currency", "status",
    "service_code", "country", "provider_payload"}}
# Pre-029 schema: no service_code/country columns yet.
LEGACY_COLUMNS = {"payment_transactions": {
    "id", "student_id", "topic_id", "product_code", "provider",
    "provider_reference", "amount_kobo", "currency", "status",
    "provider_payload"}}


class FakeConnection:
    """Records executed SQL; returns a student row for the eligibility query
    and information_schema rows for the column-tolerance probe."""
    def __init__(self, calls, student={"email": "student@example.com"},
                 columns=None):
        self.calls = calls
        self.student = student
        self.columns = NEW_COLUMNS if columns is None else columns
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return False
    def execute(self, sql, params=None):
        self.calls.append((" ".join(sql.split()), params))
        if "information_schema.columns" in sql:
            rows = [{"table_name": table, "column_name": column}
                    for table in (params or ())
                    for column in sorted(self.columns.get(table, ()))]
            return FakeCursor(None, rows)
        if "FROM students" in sql:
            return FakeCursor(self.student)
        return FakeCursor(None)


def bundle_env(**overrides):
    env = {"APP_ENV": "staging", "PAYSTACK_SECRET_KEY": "sk_test_dummy",
           "PUBLIC_APP_URL": "https://learnwise.example"}
    env.update(overrides)
    return env


def paystack_opener(seen, status=True):
    def opener(request, timeout):
        body = json.loads(request.data.decode())
        seen.update(body=body, url=request.full_url,
                    authorization=request.headers.get("Authorization"))
        if not status:
            return FakeResponse({"status": False, "message": "declined"})
        return FakeResponse({"status": True, "data": {
            "reference": body["reference"],
            "authorization_url": "https://checkout.paystack.com/x",
            "access_code": "abc"}})
    return opener


_REAL_ADVANCED_PRICE_FOR = payment_orders._advanced_price_for


class BundleCheckoutTests(unittest.TestCase):
    def setUp(self):
        # Default: advanced.price_for unavailable -> fixed NGN pricing.
        # Individual tests patch _advanced_price_for to a fake price_for.
        patcher = patch.object(payment_orders, "_advanced_price_for",
                               lambda: None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def checkout(self, calls, seen, columns=None, **kwargs):
        with patch.dict(os.environ, bundle_env(), clear=True), \
                patch.object(payment_orders, "connection",
                             lambda: FakeConnection(calls, columns=columns)):
            return create_bundle_checkout(
                "student-1", opener=paystack_opener(seen), **kwargs)

    def test_bundle_checkout_is_server_priced_weekly_bundle_with_null_topic(self):
        # Default service_code='all_access', country='NG': NGN 400000 kobo.
        self.assertEqual(WEEKLY_BUNDLE_AMOUNT_KOBO, 200000)
        self.assertEqual(WEEKLY_BUNDLE_ALL_ACCESS_AMOUNT_KOBO, 400000)
        self.assertEqual(WEEKLY_BUNDLE_PRODUCT_CODE, "weekly_bundle")
        calls, seen = [], {}
        result = self.checkout(calls, seen)
        self.assertEqual(seen["body"]["amount"], 400000)
        self.assertEqual(seen["body"]["currency"], "NGN")
        self.assertEqual(seen["body"]["email"], "student@example.com")
        self.assertEqual(seen["body"]["reference"], result["reference"])
        self.assertEqual(seen["body"]["metadata"]["service_code"], "all_access")
        self.assertEqual(seen["body"]["metadata"]["country"], "NG")
        self.assertEqual(result["amount_kobo"], 400000)
        self.assertEqual(result["amount_minor"], 400000)
        self.assertEqual(result["currency"], "NGN")
        self.assertEqual(result["service_code"], "all_access")
        self.assertEqual(result["country"], "NG")
        self.assertEqual(result["product_code"], "weekly_bundle")
        self.assertIsNone(result["topic_id"])
        self.assertEqual(result["authorization_url"], "https://checkout.paystack.com/x")
        inserts = [(sql, p) for sql, p in calls if sql.startswith("INSERT INTO payment_transactions")]
        self.assertEqual(len(inserts), 1)
        sql, params = inserts[0]
        self.assertIn("topic_id, product_code", sql)
        self.assertIn("service_code", sql)
        self.assertIn("country", sql)
        self.assertEqual(params[:7], ("student-1", "weekly_bundle",
                                      result["reference"], 400000, "NGN",
                                      "all_access", "NG"))
        # Terms also encoded in provider_payload for pre-column fulfilment.
        self.assertEqual(params[7].obj["service_code"], "all_access")

    def test_per_service_checkout_is_ngn_200000(self):
        calls, seen = [], {}
        result = self.checkout(calls, seen, service_code="jamb_test")
        self.assertEqual(seen["body"]["amount"], 200000)
        self.assertEqual(result["amount_kobo"], 200000)
        self.assertEqual(result["service_code"], "jamb_test")
        inserts = [(sql, p) for sql, p in calls if sql.startswith("INSERT INTO payment_transactions")]
        self.assertEqual(inserts[0][1][3:7], (200000, "NGN", "jamb_test", "NG"))

    def test_other_currency_minor_units_come_from_price_for(self):
        # Mirrors advanced.price_for(country, service=..., service_code=...)
        # returning amount in major units and minor_units in minor units.
        seen_price = {}
        def fake_price_for(country, service="all_access", service_code=None):
            seen_price.update(country=country,
                              service_code=service_code or service)
            minor = 4000 if (service_code or service) == "all_access" else 2000
            return {"country": country, "service_code": service_code or service,
                    "currency": "GHS", "amount": minor // 100,
                    "minor_units": minor, "amount_minor": minor}
        calls, seen = [], {}
        with patch.object(payment_orders, "_advanced_price_for",
                          lambda: fake_price_for):
            result = self.checkout(calls, seen, service_code="exam_plan",
                                   country="GH")
        self.assertEqual(seen_price, {"country": "GH",
                                      "service_code": "exam_plan"})
        self.assertEqual(seen["body"]["amount"], 2000)  # pesewas, not 20
        self.assertEqual(seen["body"]["currency"], "GHS")
        self.assertEqual(result["amount_minor"], 2000)
        self.assertEqual(result["currency"], "GHS")
        self.assertEqual(result["country"], "GH")
        inserts = [(sql, p) for sql, p in calls if sql.startswith("INSERT INTO payment_transactions")]
        self.assertEqual(inserts[0][1][3:7], (2000, "GHS", "exam_plan", "GH"))

    def test_price_for_discovered_via_advanced_module(self):
        import sys
        import types
        fake_advanced = types.SimpleNamespace(
            price_for=lambda country, service="all_access", service_code=None: {
                "country": country, "service_code": service_code or service,
                "currency": "GHS", "amount": 40, "minor_units": 4000})
        calls, seen = [], {}
        # Undo the setUp stub so the real discovery path runs.
        with patch.object(payment_orders, "_advanced_price_for",
                          _REAL_ADVANCED_PRICE_FOR), \
                patch.dict(sys.modules, {"advanced": fake_advanced}):
            result = self.checkout(calls, seen, country="GH")
        self.assertEqual(result["amount_minor"], 4000)
        self.assertEqual(result["currency"], "GHS")

    def test_insert_tolerant_when_service_columns_missing(self):
        calls, seen = [], {}
        result = self.checkout(calls, seen, service_code="waec_test",
                               columns=LEGACY_COLUMNS)
        self.assertEqual(result["amount_kobo"], 200000)
        inserts = [(sql, p) for sql, p in calls if sql.startswith("INSERT INTO payment_transactions")]
        sql, params = inserts[0]
        self.assertNotIn("service_code", sql)
        self.assertNotIn("country", sql)
        self.assertIn("product_code", sql)
        self.assertEqual(params[:5], ("student-1", "weekly_bundle",
                                      result["reference"], 200000, "NGN"))
        # Service survives in provider_payload for fulfilment.
        self.assertEqual(params[5].obj["service_code"], "waec_test")
        self.assertEqual(params[5].obj["country"], "NG")

    def test_invalid_service_rejected_before_db_or_provider(self):
        calls, seen = [], {}
        with patch.dict(os.environ, bundle_env(), clear=True), \
                patch.object(payment_orders, "connection",
                             lambda: FakeConnection(calls)):
            with self.assertRaises(PaymentOrderError) as ctx:
                create_bundle_checkout("student-1", service_code="nope",
                                       opener=paystack_opener(seen))
        self.assertEqual(ctx.exception.code, "invalid_service")
        self.assertEqual(calls, [])
        self.assertEqual(seen, {})

    def test_staging_refuses_non_test_secret_before_db_or_provider(self):
        for secret in ("sk_live_dummy", "dummy", "pk_test_dummy"):
            calls, seen = [], {}
            with patch.dict(os.environ, bundle_env(PAYSTACK_SECRET_KEY=secret), clear=True), \
                    patch.object(payment_orders, "connection",
                                 lambda: FakeConnection(calls)):
                with self.assertRaises(PaymentOrderError) as ctx:
                    create_bundle_checkout("student-1", opener=paystack_opener(seen))
            self.assertEqual(ctx.exception.code, "staging_test_key_required")
            self.assertEqual(ctx.exception.status, 503)
            self.assertEqual(calls, [])
            self.assertEqual(seen, {})

    def test_staging_live_secret_allowed_only_with_explicit_flag(self):
        # Default off covered above; explicit true passes config guard (DB then reached).
        calls, seen = [], {}
        with patch.dict(os.environ, bundle_env(PAYSTACK_SECRET_KEY="sk_live_dummy", ALLOW_LIVE_PAYMENTS="true"), clear=True), \
                patch.object(payment_orders, "connection", lambda: FakeConnection(calls)):
            try:
                create_bundle_checkout("student-1", opener=paystack_opener(seen))
            except PaymentOrderError as exc:
                self.assertNotEqual(exc.code, "staging_test_key_required")

    def test_staging_guard_is_case_insensitive_and_scoped_to_staging(self):
        calls, seen = [], {}
        with patch.dict(os.environ, bundle_env(APP_ENV=" Staging ",
                                               PAYSTACK_SECRET_KEY="sk_live_dummy"),
                        clear=True), \
                patch.object(payment_orders, "connection", lambda: FakeConnection(calls)):
            with self.assertRaises(PaymentOrderError):
                create_bundle_checkout("student-1", opener=paystack_opener(seen))
        # Outside staging a (mocked) live-format secret is not refused by this guard.
        calls, seen = [], {}
        with patch.dict(os.environ, bundle_env(APP_ENV="production",
                                               PAYSTACK_SECRET_KEY="sk_live_dummy"),
                        clear=True), \
                patch.object(payment_orders, "connection", lambda: FakeConnection(calls)):
            result = create_bundle_checkout("student-1", opener=paystack_opener(seen))
        self.assertEqual(result["amount_kobo"], 400000)  # all_access default

    def test_bundle_checkout_requires_eligible_student(self):
        calls, seen = [], {}
        with patch.dict(os.environ, bundle_env(), clear=True), \
                patch.object(payment_orders, "connection",
                             lambda: FakeConnection(calls, student=None)):
            with self.assertRaises(PaymentOrderError) as ctx:
                create_bundle_checkout("student-1", opener=paystack_opener(seen))
        self.assertEqual(ctx.exception.code, "account_not_ready")
        self.assertEqual(seen, {})

    def test_bundle_provider_failure_marks_order_failed(self):
        calls, seen = [], {}
        with patch.dict(os.environ, bundle_env(), clear=True), \
                patch.object(payment_orders, "connection",
                             lambda: FakeConnection(calls)):
            with self.assertRaises(PaymentOrderError):
                create_bundle_checkout("student-1",
                                       opener=paystack_opener(seen, status=False))
        updates = [(sql, p) for sql, p in calls if sql.startswith("UPDATE payment_transactions")]
        self.assertEqual(len(updates), 1)
        self.assertIn("status='failed'", updates[0][0])


if __name__ == "__main__":
    unittest.main()
