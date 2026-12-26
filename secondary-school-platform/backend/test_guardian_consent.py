"""Gate 2 guardian-consent unit tests (synthetic data only, no live DB)."""
import hashlib
import os
import unittest
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch

import identity_email
import identity_service
from identity_policy import (
    age_band_for, hash_password, needs_manual_age_review,
    parse_birth_year_month,
)
from identity_service import IdentityError

ROOT = Path(__file__).resolve().parent
TODAY = date(2026, 12, 22)


def birth_years_ago(years):
    today = date.today()
    return f"{today.year - years:04d}-{today.month:02d}"


class FakeCursor:
    def __init__(self, row=None, rows=None):
        self._row, self._rows = row, rows or []

    def fetchone(self):
        return self._row

    def fetchall(self):
        return self._rows


class FakeConn:
    """Records execute() calls; handler(sql, params) -> FakeCursor."""

    def __init__(self, handler):
        self.handler, self.calls = handler, []

    def execute(self, sql, params=None):
        self.calls.append((sql, params))
        return self.handler(sql, params)

    def sql_containing(self, needle):
        return [(sql, p) for sql, p in self.calls if needle in sql]


@contextmanager
def fake_connection(conn):
    yield conn


def patched_db(test, handler):
    conn = FakeConn(handler)
    patcher = patch.object(
        identity_service, "connection", lambda: fake_connection(conn))
    patcher.start()
    test.addCleanup(patcher.stop)
    rate = patch.object(identity_service, "_rate_limit")
    rate.start()
    test.addCleanup(rate.stop)
    return conn


def register_handler(total=3):
    def handler(sql, params):
        if "count(*) AS total" in sql:
            return FakeCursor({"total": total})
        if "INSERT INTO students" in sql:
            return FakeCursor({
                "id": "student-1", "email": params[0], "username": params[1],
                "display_name": params[2], "class_level": params[3],
            })
        return FakeCursor()
    return handler


class AgePolicyTests(unittest.TestCase):
    def test_parse_birth_year_month(self):
        self.assertEqual(parse_birth_year_month("2011-05"), (2011, 5))
        for bad in ("2011-5", "2011-13", "2011/05", "abcd-ef", "", None, 201105):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse_birth_year_month(bad)

    def test_age_band_boundaries_are_conservative_in_birthday_month(self):
        # 13th birthday month: still under_13 until the following month.
        self.assertEqual(age_band_for("2013-12", today=TODAY), "under_13")
        self.assertEqual(age_band_for("2013-11", today=TODAY), "13_17")
        # 18th birthday month: still a minor until the following month.
        self.assertEqual(age_band_for("2008-12", today=TODAY), "13_17")
        self.assertEqual(age_band_for("2008-11", today=TODAY), "18_plus")
        self.assertEqual(age_band_for("2011-06", today=TODAY), "13_17")

    def test_future_birth_month_rejected(self):
        with self.assertRaises(ValueError):
            age_band_for("2027-01", today=TODAY)

    def test_over_25_flags_manual_review_not_block(self):
        self.assertTrue(needs_manual_age_review("2000-01", today=TODAY))
        self.assertFalse(needs_manual_age_review("2008-01", today=TODAY))
        self.assertEqual(age_band_for("2000-01", today=TODAY), "18_plus")


class RegisterGuardianTests(unittest.TestCase):
    def register(self, **overrides):
        kwargs = dict(
            email="learner@example.com", username="learner_1",
            display_name="Learner One", class_level="SS1",
            password="a sufficiently long password",
        )
        kwargs.update(overrides)
        return identity_service.register_student(**kwargs)

    def test_minor_registers_pending_guardian_with_hashed_token(self):
        conn = patched_db(self, register_handler())
        result = self.register(
            birth_year_month=birth_years_ago(15), guardian_name="Parent One",
            guardian_relationship="mother",
            guardian_email="Parent@Example.com")
        self.assertEqual(result["account_status"], "pending_guardian")
        self.assertEqual(result["age_band"], "13_17")
        self.assertEqual(result["guardian_email"], "parent@example.com")
        student_insert = conn.sql_containing("INSERT INTO students")[0][1]
        self.assertIn("pending_guardian", student_insert)
        self.assertIn("pending", student_insert)
        token_sql = " ".join(sql for sql, _ in conn.calls)
        self.assertIn("'guardian_consent'", token_sql)
        self.assertIn("interval '7 days'", token_sql)
        # Only the digest is stored, never the raw guardian token.
        digest = hashlib.sha256(result["guardian_token"].encode()).hexdigest()
        all_params = [p for _, params in conn.calls if params for p in
                      (params if isinstance(params, (list, tuple)) else [params])]
        self.assertIn(digest, all_params)
        self.assertNotIn(result["guardian_token"], all_params)

    def test_adult_registers_not_required_and_guardian_fields_not_stored(self):
        conn = patched_db(self, register_handler())
        result = self.register(
            birth_year_month=birth_years_ago(20), guardian_name="Ignored",
            guardian_relationship="mother", guardian_email="parent@example.com")
        self.assertEqual(result["account_status"], "pending")
        self.assertIsNone(result["guardian_token"])
        params = conn.sql_containing("INSERT INTO students")[0][1]
        self.assertIn("not_required", params)
        self.assertNotIn("parent@example.com", params)
        self.assertNotIn("Ignored", params)

    def test_under_13_rejected_before_database(self):
        with patch.object(identity_service, "connection",
                          side_effect=AssertionError("db touched")):
            with self.assertRaises(ValueError):
                self.register(birth_year_month=birth_years_ago(10))

    def test_guardian_email_must_differ_from_student_email(self):
        with patch.object(identity_service, "connection",
                          side_effect=AssertionError("db touched")):
            with self.assertRaises(ValueError):
                self.register(
                    birth_year_month=birth_years_ago(15),
                    guardian_name="Parent One", guardian_relationship="father",
                    guardian_email="LEARNER@example.com")

    def test_minor_without_guardian_details_rejected(self):
        with self.assertRaises(ValueError):
            self.register(birth_year_month=birth_years_ago(15))

    def test_pilot_cap_199_rejects_generically(self):
        conn = patched_db(self, register_handler(total=199))
        with self.assertRaises(IdentityError) as caught:
            self.register(birth_year_month=birth_years_ago(20))
        self.assertNotIn("199", str(caught.exception))
        self.assertEqual(conn.sql_containing("INSERT INTO students"), [])
        cap_sql = conn.sql_containing("count(*) AS total")[0][0]
        self.assertIn("is_synthetic_qa=false", cap_sql)

    def test_pilot_cap_198_still_registers(self):
        patched_db(self, register_handler(total=198))
        result = self.register(birth_year_month=birth_years_ago(20))
        self.assertEqual(result["account_status"], "pending")


class VerifyAndLoginDefenceTests(unittest.TestCase):
    def test_verify_email_does_not_activate_pending_guardian_minor(self):
        def handler(sql, params):
            if "FROM identity_tokens" in sql:
                return FakeCursor({"id": "t1", "student_id": "s1",
                                   "purpose": "verify_email",
                                   "is_synthetic_qa": False,
                                   "synthetic_qa_expires_at": None})
            return FakeCursor()
        conn = patched_db(self, handler)
        self.assertTrue(identity_service.verify_student_email("x" * 44))
        update = conn.sql_containing("UPDATE students SET email_verified_at")[0][0]
        self.assertIn("guardian_consent_status='pending'", update)
        self.assertIn("THEN 'pending_guardian'", update)
        self.assertIn("account_status IN ('pending','pending_guardian')", update)

    def test_login_blocked_for_active_row_with_pending_guardian(self):
        password_hash = hash_password("a sufficiently long password")

        def handler(sql, params):
            if "FROM students" in sql:
                return FakeCursor({
                    "id": "s1", "password_hash": password_hash,
                    "account_status": "active",
                    "guardian_consent_status": "pending"})
            return FakeCursor()
        patched_db(self, handler)
        with self.assertRaises(IdentityError):
            identity_service.login_student(
                "learner@example.com", "a sufficiently long password")

    def test_authenticate_session_excludes_ungranted_guardian_states(self):
        conn = patched_db(self, lambda sql, params: FakeCursor())
        self.assertIsNone(identity_service.authenticate_session("s" * 44))
        sql = conn.calls[0][0]
        self.assertIn(
            "guardian_consent_status NOT IN ('pending','denied','withdrawn')", sql)


class GuardianDecisionTests(unittest.TestCase):
    def decision_handler(self, verified=True, found=True):
        def handler(sql, params):
            if "FROM identity_tokens" in sql:
                if not found:
                    return FakeCursor()
                return FakeCursor({
                    "id": "t1", "student_id": "s1",
                    "email_verified_at": datetime.now(timezone.utc) if verified else None,
                    "guardian_email": "parent@example.com",
                    "display_name": "Learner One", "class_level": "SS1"})
            return FakeCursor()
        return handler

    def test_grant_activates_verified_minor_and_issues_withdraw_token(self):
        conn = patched_db(self, self.decision_handler(verified=True))
        result = identity_service.guardian_consent_decision("g" * 44, True)
        self.assertTrue(result["granted"])
        self.assertEqual(result["account_status"], "active")
        self.assertTrue(result["withdraw_token"])
        token_sql = " ".join(sql for sql, _ in conn.calls)
        self.assertIn("'guardian_withdraw'", token_sql)
        consent = conn.sql_containing("student_consent_records")[0]
        self.assertIn(True, consent[1])

    def test_grant_before_email_verification_waits_pending(self):
        patched_db(self, self.decision_handler(verified=False))
        result = identity_service.guardian_consent_decision("g" * 44, True)
        self.assertEqual(result["account_status"], "pending")

    def test_deny_locks_account_and_revokes_sessions(self):
        conn = patched_db(self, self.decision_handler())
        result = identity_service.guardian_consent_decision("g" * 44, False)
        self.assertEqual(result["account_status"], "suspended")
        self.assertIsNone(result["withdraw_token"])
        sql = " ".join(s for s, _ in conn.calls)
        self.assertIn("guardian_consent_status='denied'", sql)
        self.assertIn("UPDATE student_sessions SET revoked_at=now()", sql)

    def test_invalid_or_consumed_token_rejected(self):
        patched_db(self, self.decision_handler(found=False))
        with self.assertRaises(IdentityError):
            identity_service.guardian_consent_decision("g" * 44, True)
        with self.assertRaises(IdentityError):
            identity_service.guardian_consent_decision("short", True)

    def test_withdraw_locks_account_and_records_evidence(self):
        def handler(sql, params):
            if "FROM identity_tokens" in sql:
                return FakeCursor({
                    "id": "t1", "student_id": "s1",
                    "guardian_email": "parent@example.com",
                    "guardian_notice_version": "draft-1",
                    "display_name": "Learner One", "class_level": "SS1"})
            return FakeCursor()
        conn = patched_db(self, handler)
        result = identity_service.withdraw_guardian_consent("w" * 44)
        self.assertTrue(result["withdrawn"])
        self.assertEqual(result["account_status"], "suspended")
        sql = " ".join(s for s, _ in conn.calls)
        self.assertIn("guardian_consent_status='withdrawn'", sql)
        self.assertIn("withdrawn_at", sql)
        self.assertIn("UPDATE student_sessions SET revoked_at=now()", sql)

    def test_resend_issues_fresh_token_and_unknown_is_none(self):
        def handler(sql, params):
            if "FROM students" in sql:
                return FakeCursor({
                    "id": "s1", "guardian_email": "parent@example.com",
                    "display_name": "Learner One", "class_level": "SS1"})
            return FakeCursor()
        conn = patched_db(self, handler)
        result = identity_service.resend_guardian_invite("learner@example.com")
        self.assertEqual(result["guardian_email"], "parent@example.com")
        self.assertTrue(result["guardian_token"])
        sql = " ".join(s for s, _ in conn.calls)
        self.assertIn("purpose='guardian_consent'", sql)

        patched_db(self, lambda sql, params: FakeCursor())
        self.assertIsNone(
            identity_service.resend_guardian_invite("nobody@example.com"))

    def test_expire_anonymises_stale_pending_guardian_accounts(self):
        def handler(sql, params):
            if "SELECT id FROM students" in sql:
                return FakeCursor(rows=[{"id": "s1"}, {"id": "s2"}])
            return FakeCursor()
        conn = patched_db(self, handler)
        self.assertEqual(identity_service.expire_pending_guardian(), 2)
        sql = " ".join(s for s, _ in conn.calls)
        self.assertIn("account_status='pending_guardian'", sql)
        self.assertIn("interval '14 days'", sql)
        self.assertIn("guardian_email=NULL", sql)
        self.assertIn("birth_year_month=NULL", sql)

        patched_db(self, lambda sql, params: FakeCursor(rows=[]))
        self.assertEqual(identity_service.expire_pending_guardian(), 0)


class GuardianRouteTests(unittest.TestCase):
    def setUp(self):
        from app import app
        self.client = app.test_client()

    def test_guardian_routes_dark_by_default(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GUARDIAN_CONSENT_ENABLED", None)
            for path in ("/api/v1/auth/guardian-consent",
                         "/api/v1/auth/guardian-consent/resend",
                         "/api/v1/auth/guardian-consent/withdraw"):
                response = self.client.post(path, json={"token": "t" * 44})
                self.assertEqual(response.status_code, 404, path)

    def test_decision_route_requires_declaration_for_grant(self):
        with patch.dict(os.environ, {"GUARDIAN_CONSENT_ENABLED": "true"}):
            response = self.client.post(
                "/api/v1/auth/guardian-consent",
                json={"token": "t" * 44, "granted": True})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()["error"], "declaration_required")

    @patch("identity_email.send_guardian_decision_notice")
    @patch("identity_service.guardian_consent_decision")
    def test_decision_route_grants_without_echoing_token(self, decide, notice):
        decide.return_value = {
            "granted": True, "account_status": "active",
            "guardian_email": "parent@example.com",
            "display_name": "Learner One", "withdraw_token": "secret-withdraw"}
        with patch.dict(os.environ, {"GUARDIAN_CONSENT_ENABLED": "true"}):
            response = self.client.post(
                "/api/v1/auth/guardian-consent",
                json={"token": "t" * 44, "granted": True,
                      "declaration_accepted": True})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("secret-withdraw", response.get_data(as_text=True))
        notice.assert_called_once()

    @patch("identity_service.resend_guardian_invite", return_value=None)
    def test_resend_route_is_generic(self, _resend):
        with patch.dict(os.environ, {"GUARDIAN_CONSENT_ENABLED": "true"}):
            response = self.client.post(
                "/api/v1/auth/guardian-consent/resend",
                json={"email": "unknown@example.com"})
        self.assertEqual(response.status_code, 202)

    def test_registration_gate_unchanged_when_guardian_enabled(self):
        with patch.dict(os.environ, {
                "GUARDIAN_CONSENT_ENABLED": "true",
                "STUDENT_REGISTRATION_ENABLED": "false"}):
            response = self.client.post("/api/v1/auth/register", json={
                "accept_terms": True, "accept_privacy": True})
        self.assertEqual(response.status_code, 503)

    def test_registration_requires_birth_month_when_guardian_enabled(self):
        with patch.dict(os.environ, {
                "GUARDIAN_CONSENT_ENABLED": "true",
                "STUDENT_REGISTRATION_ENABLED": "true"}):
            response = self.client.post("/api/v1/auth/register", json={
                "email": "learner@example.com", "username": "learner_1",
                "display_name": "Learner One", "class_level": "SS1",
                "password": "a sufficiently long password",
                "accept_terms": True, "accept_privacy": True})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()["error"],
                         "birth_year_month_required")

    @patch("identity_email.send_identity_link")
    @patch("identity_service.register_student")
    def test_minor_registration_allowed_no_guardian_gate_by_default(
            self, register, send_verify):
        # Owner decision 2026-12-22: no 18+ limit / guardian gate by default.
        register.return_value = {
            "student": {"email": "learner@example.com"},
            "verification_token": "secret-verify", "guardian_token": None}
        with patch.dict(os.environ, {"STUDENT_REGISTRATION_ENABLED": "true"}):
            os.environ.pop("GUARDIAN_CONSENT_ENABLED", None)
            response = self.client.post("/api/v1/auth/register", json={
                "email": "learner@example.com", "username": "learner_1",
                "display_name": "Learner One", "class_level": "SS1",
                "full_name": "Learner One", "gender": "female", "age_years": 15, "school_name": "Test Secondary School", 
                "password": "a sufficiently long password",
                "birth_year_month": birth_years_ago(15),
                "guardian_name": "Parent One",
                "guardian_relationship": "mother",
                "guardian_email": "parent@example.com",
                "accept_terms": True, "accept_privacy": True})
        self.assertEqual(response.status_code, 202)
        self.assertIsNone(register.call_args.kwargs["birth_year_month"])
        self.assertIsNone(register.call_args.kwargs["guardian_email"])

    @patch("identity_email.send_guardian_invite")
    @patch("identity_email.send_identity_link")
    @patch("identity_service.register_student")
    def test_registration_sends_guardian_invite_for_minor(
            self, register, send_verify, send_guardian):
        register.return_value = {
            "student": {"email": "learner@example.com",
                        "display_name": "Learner One", "class_level": "SS1"},
            "verification_token": "secret-verify",
            "guardian_token": "secret-guardian",
            "guardian_email": "parent@example.com",
        }
        with patch.dict(os.environ, {
                "GUARDIAN_CONSENT_ENABLED": "true",
                "STUDENT_REGISTRATION_ENABLED": "true"}):
            response = self.client.post("/api/v1/auth/register", json={
                "email": "learner@example.com", "username": "learner_1",
                "display_name": "Learner One", "class_level": "SS1",
                "full_name": "Learner One", "gender": "female", "age_years": 15, "school_name": "Test Secondary School", 
                "password": "a sufficiently long password",
                "birth_year_month": birth_years_ago(15),
                "guardian_name": "Parent One",
                "guardian_relationship": "mother",
                "guardian_email": "parent@example.com",
                "accept_terms": True, "accept_privacy": True})
        self.assertEqual(response.status_code, 202)
        body = response.get_data(as_text=True)
        self.assertNotIn("secret-guardian", body)
        self.assertNotIn("secret-verify", body)
        send_guardian.assert_called_once_with(
            "parent@example.com", "secret-guardian", "Learner One", "SS1", code=None)


class GuardianEmailTests(unittest.TestCase):
    def setUp(self):
        env = {"PUBLIC_APP_URL": "https://example.test"}
        self.patcher = patch.dict(os.environ, env)
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()

    def test_invite_link_and_contact(self):
        with patch.object(identity_email, "_send", return_value="id") as send:
            identity_email.send_guardian_invite(
                "parent@example.com", "tok123", "Learner One", "SS1")
        args = send.call_args.args
        self.assertIn("guardian.html?action=consent&token=tok123", args[2])
        self.assertIn("emmanuelbjephter@gmail.com", args[2])
        self.assertIn("will not be activated", args[2])

    def test_grant_notice_contains_withdraw_link_deny_does_not(self):
        with patch.object(identity_email, "_send", return_value="id") as send:
            identity_email.send_guardian_decision_notice(
                "parent@example.com", True, withdraw_token="wtok",
                display_name="Learner One")
            self.assertIn("action=withdraw&token=wtok", send.call_args.args[2])
            identity_email.send_guardian_decision_notice(
                "parent@example.com", False, display_name="Learner One")
            self.assertIn("locked", send.call_args.args[2])


class MinorProfileTests(unittest.TestCase):
    def test_minor_bio_and_photo_hidden_and_bio_update_rejected(self):
        import student_profiles
        row = {"id": "s1", "email": "learner@example.com",
               "display_name": "Learner One", "username": "learner_1",
               "class_level": "SS1", "bio": "hello", "profile_visibility": "private",
               "profile_photo_key": "photo/key", "created_at": None,
               "guardian_consent_status": "granted"}
        conn = FakeConn(lambda sql, params: FakeCursor(row))
        with patch.object(student_profiles, "connection",
                          lambda: fake_connection(conn)):
            profile = student_profiles.get_profile("s1")
            self.assertIsNone(profile["bio"])
            self.assertIsNone(profile["profile_photo_key"])
            self.assertNotIn("guardian_consent_status", profile)
            with self.assertRaises(student_profiles.ProfileError) as caught:
                student_profiles.update_profile("s1", {"bio": "new bio"})
            self.assertEqual(caught.exception.status, 403)


class GuardianMigrationTests(unittest.TestCase):
    def test_migration_023_shape(self):
        sql = (ROOT / "migrations" / "023_guardian_consent.sql").read_text()
        for needle in (
                "birth_year_month", "age_band", "guardian_name",
                "guardian_relationship", "guardian_email",
                "guardian_consent_at", "guardian_consent_method",
                "guardian_notice_version", "pending_guardian",
                "'withdrawn'", "'guardian_consent'", "'guardian_withdraw'",
                "students_pending_guardian_expiry_idx",
                "students_guardian_email_lookup_idx"):
            self.assertIn(needle, sql)
        self.assertNotIn("date_of_birth", sql)



class GuardianCodeTests(unittest.TestCase):
    def test_code_shape_and_normalisation(self):
        from identity_policy import (create_guardian_code, hash_guardian_code,
                                     normalise_guardian_code)
        code = create_guardian_code()
        self.assertEqual(len(code), 8)
        self.assertEqual(normalise_guardian_code(code.lower()), code)
        self.assertEqual(normalise_guardian_code(code[:4] + "-" + code[4:]), code)
        for bad in ("SHORT", "OOOOOOOO", "", None, 12345678):
            self.assertIsNone(normalise_guardian_code(bad))
        # Hash is bound to the guardian mailbox.
        self.assertNotEqual(hash_guardian_code("a@example.com", code),
                            hash_guardian_code("b@example.com", code))

    def test_register_minor_stores_code_hash_not_raw_code(self):
        conn = patched_db(self, register_handler())
        result = RegisterGuardianTests().register(
            birth_year_month=birth_years_ago(15), guardian_name="Parent One",
            guardian_relationship="Mother", guardian_email="parent@example.com")
        self.assertEqual(len(result["guardian_code"]), 8)
        inserts = conn.sql_containing("code_hash")
        self.assertTrue(inserts)
        self.assertNotIn(result["guardian_code"], str(inserts[0][1]))

    def test_code_decision_grants_and_consumes_token(self):
        def handler(sql, params):
            if "t.code_hash" in sql:
                return FakeCursor({"token_hash": "h" * 64})
            if "FROM identity_tokens" in sql:
                return FakeCursor({
                    "id": "t1", "student_id": "s1",
                    "email_verified_at": datetime.now(timezone.utc),
                    "guardian_email": "parent@example.com",
                    "display_name": "Learner One", "class_level": "SS1"})
            return FakeCursor()
        conn = patched_db(self, handler)
        result = identity_service.guardian_consent_decision_by_code(
            "Parent@Example.com", "abcd2345", True)
        self.assertTrue(result["granted"])
        self.assertEqual(result["account_status"], "active")
        sql = " ".join(s for s, _ in conn.calls)
        self.assertIn("consumed_at=now()", sql)
        consent = conn.sql_containing("student_consent_records")[0]
        self.assertIn("email_code_declaration", str(consent[1]))

    def test_code_decision_generic_error_and_rate_limited(self):
        patched_db(self, lambda sql, params: FakeCursor())
        with self.assertRaises(IdentityError) as caught:
            identity_service.guardian_consent_decision_by_code(
                "parent@example.com", "abcd2345", True)
        self.assertIn("do not match", str(caught.exception))
        with self.assertRaises(IdentityError):
            identity_service.guardian_consent_decision_by_code(
                "not-an-email", "bad", True)

    def test_resend_issues_fresh_code(self):
        def handler(sql, params):
            if "FROM students" in sql:
                return FakeCursor({
                    "id": "s1", "guardian_email": "parent@example.com",
                    "display_name": "Learner One", "class_level": "SS1"})
            return FakeCursor()
        patched_db(self, handler)
        result = identity_service.resend_guardian_invite("learner@example.com")
        self.assertEqual(len(result["guardian_code"]), 8)

    def test_invite_email_contains_code_and_short_plain_url(self):
        with patch.dict(os.environ, {"PUBLIC_APP_URL": "https://example.test"}), \
                patch.object(identity_email, "_send", return_value="id") as send:
            identity_email.send_guardian_invite(
                "parent@example.com", "tok123", "Learner One", "SS1",
                code="ABCD2345")
        body = send.call_args.args[2]
        self.assertIn("\nhttps://example.test/guardian.html\n", body)
        self.assertIn("\nABCD2345\n", body)
        self.assertIn("guardian.html?action=consent&token=", body)

    def test_code_route_dark_and_declaration_required(self):
        from app import app
        client = app.test_client()
        with patch.dict(os.environ, {"GUARDIAN_CONSENT_ENABLED": ""}):
            self.assertEqual(client.post(
                "/api/v1/auth/guardian-consent/code", json={}).status_code, 404)
        with patch.dict(os.environ, {"GUARDIAN_CONSENT_ENABLED": "true"}):
            resp = client.post("/api/v1/auth/guardian-consent/code", json={
                "guardian_email": "parent@example.com", "code": "ABCD2345",
                "granted": True})
            self.assertEqual(resp.status_code, 400)
            self.assertEqual(resp.get_json()["error"], "declaration_required")

    def test_guardian_page_code_form_and_declaration_sent(self):
        html = (ROOT.parent / "frontend" / "guardian.html").read_text()
        for needle in ("guardianEmail", "guardianCode", "codeFields",
                       "/api/v1/auth/guardian-consent/code",
                       "declaration_accepted"):
            self.assertIn(needle, html)

    def test_migration_025_shape(self):
        sql = (ROOT / "migrations" / "025_guardian_approval_code.sql").read_text()
        self.assertIn("code_hash", sql)
        self.assertIn("IF NOT EXISTS", sql)


if __name__ == "__main__":
    unittest.main()
