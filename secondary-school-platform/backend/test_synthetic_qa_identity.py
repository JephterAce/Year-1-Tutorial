import os
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from app import app
from admin_policy import AdminPrincipal


class SyntheticQAIdentityRouteTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.staging_flags = {
            "APP_ENV": "staging",
            "STAGING_QA_IDENTITY_ENABLED": "true",
            "STUDENT_REGISTRATION_ENABLED": "false",
        }

    def owner_session(self):
        return {
            "admin_id": "owner-id",
            "email": "owner@example.test",
            "role": "owner",
            "principal": AdminPrincipal("owner-id", "owner", True),
        }

    def test_provisioning_is_not_found_outside_explicit_staging_opt_in(self):
        with patch.dict(os.environ, {"APP_ENV": "production", "STAGING_QA_IDENTITY_ENABLED": "true"}):
            response = self.client.post("/api/v1/admin/qa-identities")
        self.assertEqual(response.status_code, 404)

    def test_provisioning_requires_owner_session_and_csrf(self):
        with patch.dict(os.environ, self.staging_flags), patch("app._current_admin", return_value=None):
            response = self.client.post("/api/v1/admin/qa-identities")
        self.assertEqual(response.status_code, 401)

    def test_provisioning_rejects_request_body_to_prevent_recipient_override(self):
        with patch.dict(os.environ, self.staging_flags), patch("app._current_admin", return_value=self.owner_session()):
            response = self.client.post("/api/v1/admin/qa-identities", json={"email": "other@example.test"})
        self.assertEqual(response.status_code, 400)

    def test_provisioning_sends_only_to_configured_mailbox_and_never_returns_credentials(self):
        student = {
            "id": "synthetic-id",
            "email": "qa@example.test",
            "synthetic_qa_expires_at": datetime(2026, 11, 9, tzinfo=timezone.utc),
        }
        provisioned = {
            "student": student,
            "verification_token": "raw-verification-token-never-return",
            "temporary_password": "temporary-password-never-return",
        }
        with patch.dict(os.environ, self.staging_flags), \
             patch("app._current_admin", return_value=self.owner_session()), \
             patch("identity_service.provision_synthetic_qa_student", return_value=provisioned), \
             patch("identity_email.send_synthetic_qa_invite") as send, \
             patch("admin_auth.record_admin_audit"):
            response = self.client.post("/api/v1/admin/qa-identities", json={})
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.get_json()["synthetic_qa"])
        self.assertNotIn("raw-verification-token-never-return", response.get_data(as_text=True))
        self.assertNotIn("temporary-password-never-return", response.get_data(as_text=True))
        send.assert_called_once_with(
            "qa@example.test", "raw-verification-token-never-return",
            "temporary-password-never-return",
        )

    def test_failed_invitation_revokes_pending_synthetic_identity(self):
        student = {
            "id": "synthetic-id",
            "email": "qa@example.test",
            "synthetic_qa_expires_at": datetime(2026, 11, 9, tzinfo=timezone.utc),
        }
        provisioned = {
            "student": student,
            "verification_token": "one-time-token",
            "temporary_password": "temporary-password",
        }
        with patch.dict(os.environ, self.staging_flags), \
             patch("app._current_admin", return_value=self.owner_session()), \
             patch("identity_service.provision_synthetic_qa_student", return_value=provisioned), \
             patch("identity_service.revoke_synthetic_qa_student") as revoke, \
             patch("identity_email.send_synthetic_qa_invite", side_effect=RuntimeError("SMTP unavailable")), \
             patch("admin_auth.record_admin_audit"):
            response = self.client.post("/api/v1/admin/qa-identities")
        self.assertEqual(response.status_code, 503)
        revoke.assert_called_once_with("synthetic-id")
        self.assertNotIn("one-time-token", response.get_data(as_text=True))
        self.assertNotIn("temporary-password", response.get_data(as_text=True))

    def test_synthetic_session_can_confirm_identity_but_cannot_start_assessments(self):
        synthetic_session = {
            "student_id": "synthetic-id",
            "email": "qa@example.test",
            "username": "qa_test",
            "display_name": "Synthetic QA Student",
            "class_level": "SS1",
            "is_synthetic_qa": True,
            "synthetic_qa_expires_at": datetime(2026, 11, 9, tzinfo=timezone.utc),
            "csrf_token_hash": "unused",
            "session_row_id": "session-row",
        }
        with patch("identity_service.authenticate_session", return_value=synthetic_session), \
             patch("identity_service.validate_csrf", return_value=True):
            self.client.set_cookie("learnwise_session", "s" * 44)
            identity = self.client.get("/api/v1/auth/me")
            assessment = self.client.post("/api/v1/assessments/assessment-id/attempts", json={})
        self.assertEqual(identity.status_code, 200)
        self.assertTrue(identity.get_json()["student"]["is_synthetic_qa"])
        self.assertEqual(assessment.status_code, 401)

    def test_public_registration_remains_disabled_in_staging(self):
        with patch.dict(os.environ, self.staging_flags):
            response = self.client.post("/api/v1/auth/register", json={})
        self.assertEqual(response.status_code, 503)

    def test_current_qa_identity_is_not_found_outside_staging_gate(self):
        with patch.dict(os.environ, {"APP_ENV": "production", "STAGING_QA_IDENTITY_ENABLED": "true"}):
            response = self.client.get("/api/v1/admin/qa-identities/current")
        self.assertEqual(response.status_code, 404)

    def test_current_qa_identity_requires_admin_session(self):
        with patch.dict(os.environ, self.staging_flags), patch("app._current_admin", return_value=None):
            response = self.client.get("/api/v1/admin/qa-identities/current")
        self.assertEqual(response.status_code, 401)

    def test_current_qa_identity_returns_pending_identity_for_revoke(self):
        current = {
            "id": "synthetic-id",
            "account_status": "pending",
            "synthetic_qa_expires_at": datetime(2026, 11, 9, tzinfo=timezone.utc),
        }
        with patch.dict(os.environ, self.staging_flags), \
             patch("app._current_admin", return_value=self.owner_session()), \
             patch("identity_service.current_synthetic_qa_student", return_value=current):
            response = self.client.get("/api/v1/admin/qa-identities/current")
        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertTrue(body["synthetic_qa"])
        self.assertEqual(body["student_id"], "synthetic-id")
        self.assertEqual(body["account_status"], "pending")
        self.assertNotIn("email", body)

    def test_current_qa_identity_reports_none_when_absent(self):
        with patch.dict(os.environ, self.staging_flags), \
             patch("app._current_admin", return_value=self.owner_session()), \
             patch("identity_service.current_synthetic_qa_student", return_value=None):
            response = self.client.get("/api/v1/admin/qa-identities/current")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.get_json()["synthetic_qa"])
        self.assertIsNone(response.get_json()["student_id"])


    def test_verify_bypass_is_not_found_outside_staging_gate(self):
        with patch.dict(os.environ, {"APP_ENV": "production", "STAGING_QA_IDENTITY_ENABLED": "true"}):
            response = self.client.post(
                "/api/v1/admin/qa-identities/368bc950-ac90-400f-9aaa-51179f26d017/verify")
        self.assertEqual(response.status_code, 404)

    def test_verify_bypass_requires_admin_session_and_csrf(self):
        with patch.dict(os.environ, self.staging_flags), patch("app._current_admin", return_value=None):
            response = self.client.post(
                "/api/v1/admin/qa-identities/368bc950-ac90-400f-9aaa-51179f26d017/verify")
        self.assertEqual(response.status_code, 401)

    def test_verify_bypass_activates_pending_synthetic_identity(self):
        with patch.dict(os.environ, self.staging_flags), \
             patch("app._current_admin", return_value=self.owner_session()), \
             patch("identity_service.verify_synthetic_qa_student") as verify, \
             patch("admin_auth.record_admin_audit") as audit:
            response = self.client.post(
                "/api/v1/admin/qa-identities/368bc950-ac90-400f-9aaa-51179f26d017/verify")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["verified"])
        self.assertEqual(response.get_json()["account_status"], "active")
        verify.assert_called_once_with("368bc950-ac90-400f-9aaa-51179f26d017")
        audit.assert_called_once()

    def test_verify_bypass_refuses_non_synthetic_or_non_pending_identity(self):
        from identity_service import IdentityError
        with patch.dict(os.environ, self.staging_flags), \
             patch("app._current_admin", return_value=self.owner_session()), \
             patch("identity_service.verify_synthetic_qa_student",
                   side_effect=IdentityError("Pending synthetic QA identity was not found.")), \
             patch("admin_auth.record_admin_audit") as audit:
            response = self.client.post(
                "/api/v1/admin/qa-identities/368bc950-ac90-400f-9aaa-51179f26d017/verify")
        self.assertEqual(response.status_code, 404)
        audit.assert_not_called()

if __name__ == "__main__":
    unittest.main()
