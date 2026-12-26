import unittest
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

SID = "00000000-0000-0000-0000-000000000001"
TID = "00000000-0000-0000-0000-000000000002"
REASON = "Reported for repeated abuse of other learners."
SESSION = {"admin_id": "00000000-0000-0000-0000-0000000000aa", "principal": object()}


class FakeResult:
    def __init__(self, row=None, rows=None):
        self._row, self._rows = row, rows or []

    def fetchone(self):
        return self._row

    def fetchall(self):
        return self._rows


class FakeConn:
    def __init__(self, results):
        self.results, self.calls = list(results), []

    def execute(self, sql, params=()):
        self.calls.append((" ".join(sql.split()), params))
        return self.results.pop(0) if self.results else FakeResult()


def fake_connection(conn):
    @contextmanager
    def _cm():
        yield conn
    return _cm


class AdminModerationTests(unittest.TestCase):
    def setUp(self):
        from app import app
        self.client = app.test_client()

    def _post(self, path, session=SESSION, json=None):
        with patch("admin_moderation._admin", return_value=(session, None)):
            return self.client.post(path, json={"reason": REASON} if json is None else json)

    def test_every_route_requires_an_admin_session(self):
        denied = (None, ({"error": "unauthenticated"}, 401))
        routes = [
            ("get", "/api/v1/admin/moderation/students"),
            ("get", "/api/v1/admin/moderation/topics"),
            ("post", f"/api/v1/admin/moderation/students/{SID}/suspend"),
            ("post", f"/api/v1/admin/moderation/students/{SID}/reactivate"),
            ("post", f"/api/v1/admin/moderation/topics/{TID}/withdraw"),
            ("post", f"/api/v1/admin/moderation/topics/{TID}/restore"),
        ]
        with patch("admin_moderation._admin", return_value=denied):
            for method, path in routes:
                self.assertEqual(getattr(self.client, method)(path, json={}).status_code, 401, path)

    def test_capabilities_and_csrf_are_requested_per_action(self):
        denied = (None, ({"error": "forbidden"}, 403))
        expected = {
            "/api/v1/admin/moderation/students/%s/suspend" % SID: ("student.support", True),
            "/api/v1/admin/moderation/students/%s/reactivate" % SID: ("student.support", True),
            "/api/v1/admin/moderation/topics/%s/withdraw" % TID: ("curriculum.publish", True),
            "/api/v1/admin/moderation/topics/%s/restore" % TID: ("curriculum.publish", True),
        }
        for path, (capability, csrf) in expected.items():
            with patch("admin_moderation._admin", return_value=denied) as guard:
                self.assertEqual(self.client.post(path, json={}).status_code, 403)
            guard.assert_called_once_with(capability, csrf=csrf)

    def test_reason_and_ids_are_validated_before_any_database_work(self):
        with patch("admin_moderation.connection") as db:
            for body in ({}, {"reason": "short"}, {"reason": "x" * 501}, {"reason": 12345}):
                r = self._post(f"/api/v1/admin/moderation/students/{SID}/suspend", json=body)
                self.assertEqual(r.status_code, 400)
                self.assertEqual(r.get_json()["error"], "reason_required")
            r = self._post("/api/v1/admin/moderation/students/not-a-uuid/suspend")
            self.assertEqual(r.get_json()["error"], "invalid_student_id")
            r = self._post("/api/v1/admin/moderation/topics/not-a-uuid/withdraw")
            self.assertEqual(r.get_json()["error"], "invalid_topic_id")
            db.assert_not_called()

    def test_suspend_updates_revokes_sessions_and_audits_with_reason(self):
        conn = FakeConn([FakeResult(row={"id": SID}), FakeResult(), FakeResult()])
        with patch("admin_moderation.connection", fake_connection(conn)):
            r = self._post(f"/api/v1/admin/moderation/students/{SID}/suspend")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["account_status"], "suspended")
        sqls = [c[0] for c in conn.calls]
        self.assertIn("account_status='active'", sqls[0])
        self.assertIn("is_synthetic_qa=false", sqls[0])
        self.assertIn("UPDATE student_sessions SET revoked_at=now()", sqls[1])
        self.assertIn("admin.student.suspended", sqls[2])
        self.assertEqual(conn.calls[2][1][0], SESSION["admin_id"])

    def test_suspend_conflict_writes_no_audit_or_session_change(self):
        conn = FakeConn([FakeResult(row=None)])
        with patch("admin_moderation.connection", fake_connection(conn)):
            r = self._post(f"/api/v1/admin/moderation/students/{SID}/suspend")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.get_json()["error"], "student_not_suspendable")
        self.assertEqual(len(conn.calls), 1)

    def test_reactivate_requires_suspended_and_verified_email(self):
        conn = FakeConn([FakeResult(row={"id": SID}), FakeResult()])
        with patch("admin_moderation.connection", fake_connection(conn)):
            r = self._post(f"/api/v1/admin/moderation/students/{SID}/reactivate")
        self.assertEqual(r.status_code, 200)
        self.assertIn("account_status='suspended'", conn.calls[0][0])
        self.assertIn("email_verified_at IS NOT NULL", conn.calls[0][0])
        self.assertIn("admin.student.reactivated", conn.calls[1][0])

    def test_withdraw_only_published_topics_and_audits(self):
        conn = FakeConn([FakeResult(row={"id": TID}), FakeResult()])
        with patch("admin_moderation.connection", fake_connection(conn)):
            r = self._post(f"/api/v1/admin/moderation/topics/{TID}/withdraw")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["status"], "archived")
        self.assertIn("status='published'", conn.calls[0][0])
        # Regression: migration 010 trigger requires both statuses published
        # or both not; withdraw must clear curriculum_status too.
        self.assertIn("SET status='archived',curriculum_status='approved'", conn.calls[0][0])
        self.assertIn("curriculum_status='published'", conn.calls[0][0])
        self.assertIn("admin.topic.withdrawn", conn.calls[1][0])

    def test_restore_is_limited_to_topics_last_withdrawn_here(self):
        conn = FakeConn([FakeResult(row={"id": TID}), FakeResult()])
        with patch("admin_moderation.connection", fake_connection(conn)):
            r = self._post(f"/api/v1/admin/moderation/topics/{TID}/restore")
        self.assertEqual(r.status_code, 200)
        sql = conn.calls[0][0]
        self.assertIn("status='archived'", sql)
        self.assertIn("SET status='published',curriculum_status='published'", sql)
        self.assertIn("ORDER BY a.id DESC LIMIT 1", sql)
        self.assertIn("='admin.topic.withdrawn'", sql)
        self.assertEqual(conn.calls[0][1], (TID, TID))
        conn = FakeConn([FakeResult(row=None)])
        with patch("admin_moderation.connection", fake_connection(conn)):
            r = self._post(f"/api/v1/admin/moderation/topics/{TID}/restore")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.get_json()["error"], "topic_not_restorable")

    def test_student_list_hides_synthetic_accounts_and_private_fields(self):
        row = {"id": SID, "display_name": "Test Learner", "class_level": "SS1",
               "account_status": "active", "updated_at": datetime(2026, 12, 1, tzinfo=timezone.utc)}
        conn = FakeConn([FakeResult(rows=[row]), FakeResult()])
        with patch("admin_moderation._admin", return_value=(SESSION, None)), \
                patch("admin_moderation.connection", fake_connection(conn)):
            r = self.client.get("/api/v1/admin/moderation/students")
        self.assertEqual(r.status_code, 200)
        item = r.get_json()["items"][0]
        self.assertNotIn("email", item)
        self.assertIn("is_synthetic_qa=false", conn.calls[0][0])
        self.assertNotIn("email", conn.calls[0][0])

    def test_database_failure_returns_503_without_details(self):
        @contextmanager
        def boom():
            raise RuntimeError("secret connection detail")
            yield
        with patch("admin_moderation.connection", boom):
            r = self._post(f"/api/v1/admin/moderation/students/{SID}/suspend")
        self.assertEqual(r.status_code, 503)
        self.assertNotIn("secret", r.get_data(as_text=True))

    def test_module_never_deletes_data(self):
        source = (Path(__file__).resolve().parent / "admin_moderation.py").read_text(encoding="utf-8")
        self.assertNotIn("DELETE FROM", source.upper().replace("DELETE  ", "DELETE "))

    def test_page_requires_admin_session_and_is_not_cached(self):
        with patch("app._current_admin", return_value=None):
            r = self.client.get("/admin/moderation")
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r.headers["Location"].endswith("/admin/login"))
        with patch("app._current_admin", return_value=SESSION):
            r = self.client.get("/admin/moderation")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers["Cache-Control"], "no-store")
        self.assertIn("noindex", r.headers["X-Robots-Tag"])


if __name__ == "__main__":
    unittest.main()
