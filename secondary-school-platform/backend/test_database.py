import os
import unittest
from unittest.mock import patch

import database


class DatabaseConfigTests(unittest.TestCase):
    def test_database_url_is_not_hardcoded(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(database.database_url())

    def test_database_url_comes_from_environment(self):
        with patch.dict(os.environ, {"DATABASE_URL": "postgresql://example"}, clear=True):
            self.assertEqual(database.database_url(), "postgresql://example")


class FakeCursor:
    def __init__(self, row, rows=None):
        self._row = row
        self._rows = rows or []
    def fetchone(self):
        return self._row
    def fetchall(self):
        return self._rows


# Post-029 schema: service_code on both tables, country on payments.
NEW_COLUMNS = {
    "payment_transactions": {
        "id", "student_id", "topic_id", "product_code", "provider",
        "provider_reference", "amount_kobo", "currency", "status",
        "service_code", "country", "provider_payload"},
    "bundle_entitlements": {
        "id", "student_id", "source", "source_ref", "service_code",
        "starts_at", "expires_at"},
}
# Pre-029 schema: no service_code/country anywhere.
LEGACY_COLUMNS = {
    "payment_transactions": {
        "id", "student_id", "topic_id", "product_code", "provider",
        "provider_reference", "amount_kobo", "currency", "status",
        "provider_payload"},
    "bundle_entitlements": {
        "student_id", "source", "source_ref", "starts_at", "expires_at"},
}


class FakeConnection:
    """Returns `payment` for the order lookup and records every statement."""
    def __init__(self, calls, payment, columns=None):
        self.calls = calls
        self.payment = payment
        self.columns = NEW_COLUMNS if columns is None else columns
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return False
    def execute(self, sql, params=None):
        normalised = " ".join(sql.split())
        self.calls.append((normalised, params))
        if "information_schema.columns" in normalised:
            rows = [{"table_name": table, "column_name": column}
                    for table in (params or ())
                    for column in sorted(self.columns.get(table, ()))]
            return FakeCursor(None, rows)
        if "FROM payment_transactions" in normalised:
            return FakeCursor(self.payment)
        return FakeCursor({"id": "student-1"})


def bundle_payment(**overrides):
    payment = {"id": "11111111-1111-1111-1111-111111111111",
               "student_id": "student-1", "topic_id": None,
               "product_code": "weekly_bundle", "provider_reference": "lw_bundle1",
               "amount_kobo": 400000, "currency": "NGN", "status": "initialized",
               "service_code": "all_access", "country": "NG",
               "provider_payload": None, "title": None}
    payment.update(overrides)
    return payment


def verified(amount=400000, reference="lw_bundle1", currency="NGN"):
    return {"reference": reference, "status": "success", "currency": currency,
            "amount_kobo": amount, "paid_at": "2026-12-22T00:00:00Z"}


class BundleFulfilmentTests(unittest.TestCase):
    def fulfil(self, payment, txn=None, columns=None):
        calls = []
        with patch.object(database, "connection",
                          lambda: FakeConnection(calls, payment,
                                                 columns=columns)):
            result = database.fulfil_verified_payment(
                payment["provider_reference"], txn or verified())
        return result, calls

    def test_bundle_fulfilment_inserts_stacking_entitlement(self):
        result, calls = self.fulfil(bundle_payment())
        self.assertEqual(result["status"], "successful")
        self.assertEqual(result["product_code"], "weekly_bundle")
        self.assertEqual(result["service_code"], "all_access")
        lookup = next(s for s, _ in calls if "FROM payment_transactions" in s)
        self.assertIn("LEFT JOIN topics", lookup)
        self.assertIn("p.service_code AS service_code", lookup)
        bundle_inserts = [(s, p) for s, p in calls
                          if s.startswith("INSERT INTO bundle_entitlements")]
        self.assertEqual(len(bundle_inserts), 1)
        sql, params = bundle_inserts[0]
        self.assertIn("(id, student_id, source, source_ref, service_code, "
                      "starts_at, expires_at)", sql)
        self.assertIn("gen_random_uuid()", sql)
        self.assertIn("'paystack'", sql)
        # Stacking: start at latest unexpired expiry, else now; +7 days.
        self.assertIn("MAX(expires_at)", sql)
        self.assertIn("expires_at > now()", sql)
        self.assertIn("COALESCE(service_code, 'all_access') IN (%s, 'all_access')", sql)
        self.assertIn("GREATEST( now(),", sql)
        self.assertIn("interval '7 days'", sql)
        # Idempotent on replay via the unique source_ref.
        self.assertIn("ON CONFLICT DO NOTHING", sql)
        self.assertEqual(params, ("student-1",
                                  "11111111-1111-1111-1111-111111111111",
                                  "all_access", "student-1", "all_access"))
        # No per-topic entitlement for a bundle.
        self.assertFalse(any(s.startswith("INSERT INTO entitlements")
                             for s, _ in calls))
        # Owner alert still queued, labelled as the bundle.
        outbox = [(s, p) for s, p in calls
                  if s.startswith("INSERT INTO payment_notification_outbox")]
        self.assertEqual(len(outbox), 1)
        self.assertEqual(outbox[0][1][2].obj["product"], "Think Tank All-Access weekly pass (7 days): Study Partners + Exam Plan")

    def test_bundle_replay_is_idempotent(self):
        # Second fulfilment of an already-successful payment re-runs the same
        # conflict-safe insert (unique source_ref = payment id) and does not
        # re-mark the payment successful.
        _, calls = self.fulfil(bundle_payment(status="successful"))
        bundle_inserts = [s for s, _ in calls
                          if s.startswith("INSERT INTO bundle_entitlements")]
        self.assertEqual(len(bundle_inserts), 1)
        self.assertIn("ON CONFLICT DO NOTHING", bundle_inserts[0])
        self.assertFalse(any(s.startswith("UPDATE payment_transactions")
                             for s, _ in calls))

    def test_per_service_fulfilment_grants_that_service(self):
        payment = bundle_payment(service_code="jamb_test", amount_kobo=200000)
        result, calls = self.fulfil(payment, verified(amount=200000))
        self.assertEqual(result["service_code"], "jamb_test")
        sql, params = next((s, p) for s, p in calls
                           if s.startswith("INSERT INTO bundle_entitlements"))
        self.assertIn("service_code", sql)
        self.assertEqual(params[2], "jamb_test")
        self.assertEqual(params[4], "jamb_test")  # stacking filter
        outbox = [(s, p) for s, p in calls
                  if s.startswith("INSERT INTO payment_notification_outbox")]
        self.assertEqual(outbox[0][1][2].obj["product"],
                         "Think Tank weekly pass - jamb_test (7 days)")

    def test_non_ngn_bundle_fulfils_at_stored_minor_units(self):
        payment = bundle_payment(service_code="exam_plan", country="GH",
                                 currency="GHS", amount_kobo=2000)
        result, calls = self.fulfil(
            payment, verified(amount=2000, currency="GHS"))
        self.assertEqual(result["currency"], "GHS")
        self.assertEqual(result["service_code"], "exam_plan")
        outbox = [(s, p) for s, p in calls
                  if s.startswith("INSERT INTO payment_notification_outbox")]
        self.assertEqual(outbox[0][1][2].obj["currency"], "GHS")
        self.assertEqual(outbox[0][1][2].obj["amount_major"], 20.0)

    def test_legacy_bundle_without_service_code_still_fulfils(self):
        # Pre-service rows: NGN 200000, no stored service -> all_access grant.
        payment = bundle_payment(service_code=None, country=None,
                                 amount_kobo=200000)
        result, calls = self.fulfil(payment, verified(amount=200000),
                                    columns=LEGACY_COLUMNS)
        self.assertIsNone(result["service_code"])
        lookup = next(s for s, _ in calls if "FROM payment_transactions" in s)
        self.assertIn("NULL AS service_code", lookup)
        sql, params = next((s, p) for s, p in calls
                           if s.startswith("INSERT INTO bundle_entitlements"))
        self.assertIn("(student_id, source, source_ref, starts_at, expires_at)", sql)
        self.assertNotIn("service_code", sql)
        self.assertEqual(params, ("student-1",
                                  "11111111-1111-1111-1111-111111111111",
                                  "student-1"))

    def test_service_recovered_from_provider_payload_pre_columns(self):
        payment = bundle_payment(
            service_code=None, country=None, amount_kobo=200000,
            provider_payload={"service_code": "waec_test", "country": "NG"})
        result, calls = self.fulfil(payment, verified(amount=200000),
                                    columns=LEGACY_COLUMNS)
        self.assertEqual(result["service_code"], "waec_test")

    def test_bundle_with_wrong_amount_or_topic_is_refused(self):
        with self.assertRaises(ValueError):
            self.fulfil(bundle_payment(amount_kobo=100000),
                        verified(amount=100000))
        # all_access at the per-service price, and vice versa.
        with self.assertRaises(ValueError):
            self.fulfil(bundle_payment(amount_kobo=200000),
                        verified(amount=200000))
        with self.assertRaises(ValueError):
            self.fulfil(bundle_payment(service_code="jamb_test",
                                       amount_kobo=400000),
                        verified(amount=400000))
        with self.assertRaises(ValueError):
            self.fulfil(bundle_payment(service_code="nope",
                                       amount_kobo=200000),
                        verified(amount=200000))
        with self.assertRaises(ValueError):
            self.fulfil(bundle_payment(topic_id="topic-1"))

    def test_topic_fulfilment_path_unchanged(self):
        payment = bundle_payment(topic_id="topic-1", product_code=None,
                                 amount_kobo=125000, title="Fractions",
                                 provider_reference="lw_topic1")
        result, calls = self.fulfil(payment, verified(125000, "lw_topic1"))
        self.assertEqual(result["status"], "successful")
        self.assertTrue(any(s.startswith("INSERT INTO entitlements")
                            for s, _ in calls))
        self.assertFalse(any("bundle_entitlements" in s for s, _ in calls))

    def test_get_pending_order_works_for_bundle(self):
        row = {"provider_reference": "lw_bundle1", "amount_kobo": 200000,
               "currency": "NGN", "status": "initialized",
               "product_code": "weekly_bundle", "topic_id": None,
               "service_code": "jamb_test", "country": "NG",
               "provider_payload": None}
        calls = []
        with patch.object(database, "connection",
                          lambda: FakeConnection(calls, row)):
            order = database.get_pending_paystack_order("lw_bundle1")
        self.assertEqual(order, {"reference": "lw_bundle1", "amount_kobo": 200000,
                                 "amount_minor": 200000, "currency": "NGN",
                                 "product_code": "weekly_bundle", "topic_id": None,
                                 "service_code": "jamb_test", "country": "NG"})
        lookup = next(s for s, _ in calls if "FROM payment_transactions" in s)
        self.assertNotIn("JOIN topics", lookup)


if __name__ == "__main__":
    unittest.main()
