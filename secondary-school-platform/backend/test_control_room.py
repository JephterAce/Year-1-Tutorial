import pathlib
import unittest

from control_room import build_actions, control_room_summary, headline

ROOT = pathlib.Path(__file__).resolve().parent.parent


class FakeCursor:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._rows[0] if self._rows else None


class FakeConn:
    """Returns canned rows by keyword; raises for missing tables."""

    def __init__(self, fail=()):
        self.fail = fail
        self.rollbacks = 0

    def rollback(self):
        self.rollbacks += 1

    def execute(self, sql, params=()):
        for bad in self.fail:
            if bad in sql:
                raise RuntimeError("relation does not exist")
        if "refinery_ask_queue" in sql and "urgent" in sql:
            return FakeCursor([{"urgent": 1, "unanswered": 3, "flagged": 2,
                                "muted_or_banned": 1, "showcase_waiting": 4}])
        if "FROM students" in sql and "registered" in sql:
            return FakeCursor([{"registered": 50, "new_7d": 5, "new_30d": 20,
                                "with_parent_email": 10}])
        if "GROUP BY 1 ORDER BY 1" in sql:
            return FakeCursor([{"class_level": "SS1", "count": 50}])
        if "bundle_entitlements" in sql and "active_services" in sql:
            return FakeCursor([{"active_services": 12, "expiring_7d": 2}])
        if "refinery_entitlements" in sql and "GROUP BY" in sql:
            return FakeCursor([{"skill": "graphic-design", "plan": "pro",
                                "count": 7}])
        if "lessons_done" in sql:
            return FakeCursor([{"students": 9, "lessons_done": 40,
                                "learning_students": 8, "lessons_7d": 11,
                                "curated_links": 3}])
        if "refinery_certificates" in sql:
            return FakeCursor([{"issued": 6, "advanced": 2, "pro": 4,
                                "pending_email": 1, "emailed": 5,
                                "email_failed": 0}])
        if "refinery_community_posts" in sql:
            return FakeCursor([{"posts": 30, "questions": 9, "bot_replies": 8,
                                "your_replies": 2, "posts_7d": 12}])
        if "refinery_showcase GROUP" in sql:
            return FakeCursor([{"status": "submitted", "count": 4}])
        if "fun_tasting_usage" in sql and "converted" in sql:
            return FakeCursor([{"converted": 3}])
        if "fun_tasting_usage" in sql:
            return FakeCursor([{"tasters": 20, "quiz_questions": 60,
                                "battles": 15, "tasters_7d": 6}])
        if "student_suggestions" in sql:
            return FakeCursor([{"total": 8, "new": 3, "new_7d": 2}])
        if "guardian_consent_status" in sql:
            return FakeCursor([{"parent_emails": 10, "consent_granted": 4}])
        if "referral_attributions" in sql:
            return FakeCursor([{"friends_joined": 9, "earnings": 4,
                                "held_kobo": 500000, "available_kobo": 300000,
                                "payouts_pending": 2, "payouts_pending_kobo": 400000,
                                "payouts_approved": 1, "paid_kobo": 200000,
                                "flagged": 1, "frozen_wallets": 0}])
        if "information_schema" in sql:
            return FakeCursor([{"tables": 60}])
        return FakeCursor([{}])


class ControlRoomTests(unittest.TestCase):
    def summary(self, fail=()):
        import control_room
        orig = None
        # finance_summary opens its own DB; stub it for unit tests.
        import finance
        orig = finance.finance_summary
        finance.finance_summary = lambda days=30: {
            "total_naira": 100000 if days == 30 else 25000,
            "paid_count": 10 if days == 30 else 3,
            "by_product": [], "by_day": []}
        try:
            return control_room_summary(FakeConn(fail))
        finally:
            finance.finance_summary = orig

    def test_summary_covers_every_activity(self):
        s = self.summary()
        self.assertEqual(s["needs_you"]["urgent"], 1)
        self.assertEqual(s["students"]["registered"], 50)
        self.assertEqual(s["students"]["pilot_places_left"], 149)
        self.assertEqual(s["money"]["revenue_30d_naira"], 100000)
        grid = {(x["skill"], x["level"]): x["students"]
                for x in s["refinery"]["by_skill_level"]}
        self.assertEqual(len(grid), 15)
        self.assertEqual(grid[("graphic-design", "pro")], 7)
        self.assertEqual(s["certificates"]["issued"], 6)
        self.assertEqual(s["community"]["posts_7d"], 12)
        self.assertEqual(s["fun_tasting"]["conversion_percent"], 15)
        self.assertEqual(s["suggestions"]["new"], 3)
        self.assertIn("50 of 199", s["headline"])

    def test_actions_prioritised_urgent_first(self):
        acts = self.summary()["expected_of_you_today"]
        self.assertEqual(acts[0]["label"], "Urgent safeguarding questions")
        self.assertEqual([a["priority"] for a in acts],
                         sorted(a["priority"] for a in acts))

    def test_missing_tables_report_unavailable_not_error(self):
        s = self.summary(fail=("refinery_ask_queue", "refinery_showcase"))
        self.assertFalse(s["needs_you"]["available"])
        self.assertEqual(s["needs_you"]["urgent"], 0)
        # Other sections still work after rollback.
        self.assertTrue(s["students"]["available"])

    def test_nothing_needed_action(self):
        s = {"needs_you": {"urgent": 0, "unanswered": 0, "flagged": 0,
                           "muted_or_banned": 0, "showcase_waiting": 0,
                           "certificates_pending_email": 0,
                           "suggestions_new": 0, "expiring_7d": 0}}
        acts = build_actions(s)
        self.assertEqual(len(acts), 1)
        self.assertIn("Nothing needs you", acts[0]["label"])

    def test_pages_show_summary_owner_only(self):
        admin = (ROOT / "admin/refinery.html").read_text()
        home = (ROOT / "frontend/index.html").read_text()
        app = (ROOT / "backend/app.py").read_text()
        self.assertIn("What is expected of you today", admin)
        self.assertIn("/api/v1/admin/control-room-summary", admin)
        self.assertIn('id="ownerSummary" hidden', home)
        self.assertIn("/api/v1/admin/control-room-summary", home)
        self.assertIn('"/api/v1/admin/control-room-summary"', app)
        # Summary first, one-tap moderator actions remain below.
        self.assertLess(admin.index("summaryGrid"),
                        admin.index("Refinery Moderator"))


if __name__ == "__main__":
    unittest.main()
