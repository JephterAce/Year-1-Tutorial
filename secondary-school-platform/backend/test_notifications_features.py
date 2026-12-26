"""Notification Centre, search, Continue Learning, weak-topic coach,
bookmark toggle and the shared day/night + toolbar frontend."""
import os
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import discovery
import notifications
import student_saved_lessons as saved
from notifications import NotificationError

ROOT = Path(__file__).resolve().parents[1]


class Cursor:
    def __init__(self, row=None, rows=None):
        self.row = row
        self.rows = rows or []

    def fetchone(self):
        return self.row

    def fetchall(self):
        return self.rows


class Connection:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, sql, params=()):
        self.calls.append((sql, params))
        return self.responses.pop(0) if self.responses else Cursor()


def at(hour=9):
    return datetime(2026, 12, 22, hour, tzinfo=timezone.utc)


class BroadcastValidationTests(unittest.TestCase):
    def test_valid_broadcast_is_trimmed(self):
        self.assertEqual(
            notifications.validate_broadcast("  Hello  ", "  Body text ", "/modules.html"),
            ("Hello", "Body text", "/modules.html"))

    def test_external_and_protocol_relative_links_rejected(self):
        for link in ("https://evil.example", "//evil.example", "/\\evil", "javascript:alert(1)"):
            with self.subTest(link=link), self.assertRaises(NotificationError):
                notifications.validate_broadcast("Hello", "Body text", link)

    def test_short_title_and_body_rejected(self):
        with self.assertRaises(NotificationError):
            notifications.validate_broadcast("Hi", "Body text")
        with self.assertRaises(NotificationError):
            notifications.validate_broadcast("Hello", "x")


class NotificationServiceTests(unittest.TestCase):
    def test_broadcast_respects_opt_out_and_excludes_synthetic(self):
        fake = Connection([
            Cursor({"total": 10, "opted_in": 7}),
            Cursor({"id": "b-1", "created_at": at()}),
            Cursor(rows=[{"id": str(i)} for i in range(7)]),
            Cursor(),  # audit
        ])
        with patch.object(notifications, "connection", return_value=fake):
            result = notifications.broadcast_to_students(
                "admin-1", "New lessons", "Physics is live", "/modules.html")
        self.assertEqual(result["delivered_count"], 7)
        self.assertEqual(result["skipped_opted_out_count"], 3)
        delivery_sql = fake.calls[2][0]
        self.assertIn("COALESCE(p.notifications_enabled, true)", delivery_sql)
        self.assertIn("is_synthetic_qa=false", delivery_sql)
        self.assertIn("account_status='active'", delivery_sql)
        self.assertIn("audit_events", fake.calls[3][0])

    def test_preference_defaults_on_and_can_turn_off(self):
        fake = Connection([Cursor(None)])
        with patch.object(notifications, "connection", return_value=fake):
            self.assertTrue(notifications.get_preference("s-1")["notifications_enabled"])
        fake = Connection([Cursor()])
        with patch.object(notifications, "connection", return_value=fake):
            result = notifications.set_preference("s-1", False)
        self.assertFalse(result["notifications_enabled"])
        self.assertIn("ON CONFLICT (student_id) DO UPDATE", fake.calls[0][0])
        with self.assertRaises(NotificationError):
            notifications.set_preference("s-1", "off")

    def test_list_reports_unread_and_preference(self):
        fake = Connection([
            Cursor(rows=[{"id": "n-1", "kind": "broadcast", "title": "Hi",
                          "body": "Body", "link_url": None, "read_at": None,
                          "created_at": at()}]),
            Cursor({"n": 1}),
            Cursor({"notifications_enabled": False}),
        ])
        with patch.object(notifications, "connection", return_value=fake):
            result = notifications.list_notifications("s-1")
        self.assertEqual(result["unread_count"], 1)
        self.assertFalse(result["notifications_enabled"])
        self.assertFalse(result["items"][0]["read"])

    def test_mark_read_is_scoped_to_owner(self):
        fake = Connection([Cursor(None)])
        with patch.object(notifications, "connection", return_value=fake):
            with self.assertRaises(NotificationError) as caught:
                notifications.mark_read("s-1", "n-9")
        self.assertEqual(caught.exception.status, 404)
        self.assertIn("student_id=%s", fake.calls[0][0])


class DiscoveryTests(unittest.TestCase):
    def test_search_escapes_like_wildcards_and_gates_publication(self):
        fake = Connection([Cursor(rows=[]), Cursor(rows=[])])
        with patch.object(discovery, "connection", return_value=fake):
            discovery.search_catalogue("50%_off")
        self.assertEqual(fake.calls[0][1][0], "%50\\%\\_off%")
        self.assertIn("curriculum_status='published'", fake.calls[0][0])
        self.assertIn("verification_status='approved'", fake.calls[0][0])

    def test_short_search_returns_empty_without_query(self):
        with patch.object(discovery, "connection") as conn:
            result = discovery.search_catalogue("a")
        conn.assert_not_called()
        self.assertEqual(result["topics"], [])

    def test_continue_learning_prefers_unfinished_lesson(self):
        fake = Connection([
            Cursor({"id": "t-1", "title": "Cells", "class_level": "SS1",
                    "subject": "Biology", "completed_at": None,
                    "last_accessed_at": at(), "updated_at": at()}),
            Cursor({"title": "Bio test", "subject": "Biology",
                    "status": "submitted", "percentage": 80,
                    "started_at": at(8), "submitted_at": at(8),
                    "created_at": at(8)}),
            Cursor(rows=[]),  # no test_centre_attempts table
        ])
        with patch.object(discovery, "connection", return_value=fake):
            result = discovery.continue_learning("s-1")
        self.assertEqual(result["resume"]["type"], "lesson")
        self.assertEqual(result["resume"]["url"], "/lesson.html?topic=t-1")
        self.assertEqual(result["last_test"]["percentage"], 80.0)

    def test_rank_weak_subjects_threshold_and_focus(self):
        rows = [{"slug": "biology", "subject": "Biology", "attempts": 2, "average": 40.0},
                {"slug": "physics", "subject": "Physics", "attempts": 1, "average": 90.0}]
        weak = discovery.rank_weak_subjects(rows)
        self.assertEqual([r["slug"] for r in weak], ["biology"])
        focus = discovery.rank_weak_subjects(
            [{"slug": "physics", "subject": "Physics", "attempts": 1, "average": 70.0}])
        self.assertEqual(focus[0]["level"], "focus")
        self.assertEqual(discovery.rank_weak_subjects(
            [{"slug": "physics", "subject": "Physics", "attempts": 1, "average": 95.0}]), [])

    def test_coach_recommends_topics_for_weak_subject_and_practice(self):
        fake = Connection([
            Cursor(rows=[{"id": "t-1", "title": "Cells", "class_level": "SS1",
                          "subject": "Biology", "subject_slug": "biology",
                          "attempts": 4, "correct": 1}]),
            Cursor(rows=[{"slug": "biology", "subject": "Biology",
                          "attempts": 2, "average": 45}]),
            Cursor(rows=[]),  # no test_centre_attempts table
            Cursor(rows=[{"id": "t-2", "title": "Cell division",
                           "class_level": "SS1", "completed": False}]),
        ])
        with patch.object(discovery, "connection", return_value=fake):
            result = discovery.weak_topic_coach("s-1", "SS1")
        self.assertTrue(result["has_history"])
        self.assertEqual(result["weak_topics"][0]["accuracy"], 25.0)
        self.assertEqual(result["weak_subjects"][0]["slug"], "biology")
        self.assertEqual(result["recommended_topics"][0]["title"], "Cell division")

    def test_coach_without_history_invents_nothing(self):
        fake = Connection([Cursor(rows=[]), Cursor(rows=[]), Cursor(rows=[])])
        with patch.object(discovery, "connection", return_value=fake):
            result = discovery.weak_topic_coach("s-1", "SS1")
        self.assertFalse(result["has_history"])
        self.assertEqual(result["weak_topics"], [])
        self.assertEqual(result["recommended_topics"], [])


class BookmarkToggleTests(unittest.TestCase):
    def test_toggle_removes_existing_bookmark(self):
        fake = Connection([Cursor({"topic_id": "t-1"})])
        with patch.object(saved, "connection", return_value=fake):
            self.assertEqual(saved.toggle_lesson("s-1", "t-1"),
                             {"saved": False, "removed": True})

    def test_toggle_adds_published_topic_only(self):
        fake = Connection([Cursor(None), Cursor({"id": "t-1"}), Cursor()])
        with patch.object(saved, "connection", return_value=fake):
            self.assertTrue(saved.toggle_lesson("s-1", "t-1")["saved"])
        fake = Connection([Cursor(None), Cursor(None)])
        with patch.object(saved, "connection", return_value=fake):
            with self.assertRaises(saved.SavedLessonError):
                saved.toggle_lesson("s-1", "t-9")


class RouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app import app
        cls.client = app.test_client()

    def test_student_routes_require_session(self):
        with patch("app._current_student", return_value=None):
            for method, path in [
                    ("get", "/api/v1/student/notifications"),
                    ("put", "/api/v1/student/notifications/preferences"),
                    ("post", "/api/v1/student/notifications/read-all"),
                    ("get", "/api/v1/student/continue-learning"),
                    ("get", "/api/v1/student/weak-topics")]:
                with self.subTest(path=path):
                    response = getattr(self.client, method)(path, json={})
                    self.assertEqual(response.status_code, 401)

    def test_notification_preference_route(self):
        student = {"student_id": "s-1", "class_level": "SS1"}
        with patch("app._current_student", return_value=student), \
                patch("notifications.set_preference",
                      return_value={"notifications_enabled": False}) as setter:
            response = self.client.put(
                "/api/v1/student/notifications/preferences",
                json={"notifications_enabled": False})
        self.assertEqual(response.status_code, 200)
        setter.assert_called_once_with("s-1", False)

    def test_admin_broadcast_requires_authorised_admin(self):
        with patch("app._current_admin", return_value=None):
            response = self.client.post(
                "/api/v1/admin/notifications/broadcast",
                json={"title": "Hello", "body": "Body text"})
        self.assertEqual(response.status_code, 401)
        from admin_policy import AdminPrincipal
        editor = {"admin_id": "a-1",
                  "principal": AdminPrincipal("a-1", "editor", True)}
        with patch("app._current_admin", return_value=editor):
            response = self.client.post(
                "/api/v1/admin/notifications/broadcast",
                json={"title": "Hello", "body": "Body text"})
        self.assertEqual(response.status_code, 403)
        owner = {"admin_id": "a-1",
                 "principal": AdminPrincipal("a-1", "owner", True)}
        with patch("app._current_admin", return_value=owner), \
                patch("notifications.broadcast_to_students",
                      return_value={"id": "b-1", "delivered_count": 3,
                                    "skipped_opted_out_count": 1}) as send:
            response = self.client.post(
                "/api/v1/admin/notifications/broadcast",
                json={"title": "Hello", "body": "Body text", "link_url": "/modules.html"})
        self.assertEqual(response.status_code, 201)
        send.assert_called_once_with("a-1", "Hello", "Body text", "/modules.html")

    def test_demo_search_without_database(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("DATABASE_URL", None)
            response = self.client.get("/api/v1/search?q=quadratic")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["topics"])
        self.assertEqual(self.client.get("/api/v1/search?q=a").get_json()["topics"], [])


class FrontendAndMigrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app import app
        cls.client = app.test_client()

    def test_shared_features_injected_into_pages_and_assets_served(self):
        for path in ("/", "/account.html", "/lesson.html", "/modules.html"):
            with self.subTest(path=path):
                body = self.client.get(path).get_data(as_text=True)
                self.assertIn("/assets/think-tank-features.css", body)
                self.assertIn("/assets/think-tank-features.js", body)
                self.assertIn("tt-theme", body)  # pre-paint theme init
                self.assertIn("prefers-color-scheme", body)
        for asset in ("think-tank-features.js", "think-tank-features.css"):
            self.assertEqual(self.client.get("/assets/" + asset).status_code, 200)

    def test_frontend_wiring(self):
        js = (ROOT / "frontend" / "think-tank-features.js").read_text()
        for needle in ("localStorage.setItem(THEME_KEY", "prefers-color-scheme",
                       "/api/v1/student/notifications", "ttBellBadge",
                       "/api/v1/search?q=", "/api/v1/student/saved-lessons",
                       "/toggle", "/api/v1/student/continue-learning",
                       "/api/v1/student/weak-topics",
                       "/api/v1/admin/notifications/broadcast",
                       "notifications_enabled"):
            self.assertIn(needle, js)
        css = (ROOT / "frontend" / "think-tank-features.css").read_text()
        self.assertIn('html[data-theme="dark"]', css)
        self.assertIn('html[data-theme="light"]', css)
        self.assertIn(".tt-badge", css)

    def test_migration_033_shape(self):
        sql = (ROOT / "backend" / "migrations" / "033_notifications.sql").read_text()
        for needle in ("student_notification_preferences",
                       "notification_broadcasts", "student_notifications",
                       "notifications_enabled BOOLEAN NOT NULL DEFAULT true",
                       "UNIQUE (student_id, broadcast_id)", "read_at",
                       "skipped_opted_out_count"):
            self.assertIn(needle, sql)


if __name__ == "__main__":
    unittest.main()
