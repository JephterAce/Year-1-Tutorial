import pathlib
import unittest
from datetime import datetime, timedelta, timezone

from freebies import (ANNOUNCE_CHANNELS, FreebieError, announcement_texts,
                      clean_key, explicit_freebies, reminder_due,
                      reminder_text, trigger_keys, validate_quantity)

ROOT = pathlib.Path(__file__).resolve().parent.parent
NOW = datetime(2026, 12, 31, tzinfo=timezone.utc)


class T(unittest.TestCase):
    def test_keys_and_quantity(self):
        self.assertEqual(clean_key(" Combo Pack A! "), "combo_pack_a")
        self.assertEqual(validate_quantity(3), 3)
        for bad in (0, 21, True, "2"):
            with self.assertRaises(FreebieError):
                validate_quantity(bad)

    def test_trigger_keys_from_payment(self):
        payment = {"product_code": "weekly_bundle",
                   "service_code": "all_access",
                   "provider_payload": {"combo_pack_key": "hero_pack"}}
        self.assertEqual(trigger_keys(payment),
                         ["weekly_bundle", "all_access", "hero_pack"])
        self.assertEqual(trigger_keys({}), [])

    def test_explicit_order_freebies_defensive(self):
        payment = {"provider_payload": {"freebie_keys": [
            "extra_topic", {"key": "mock_session", "quantity": 2},
            {"key": "bad", "quantity": 99}, ""]}}
        self.assertEqual(
            [(x["freebie_key"], x["quantity"])
             for x in explicit_freebies(payment)],
            [("extra_topic", 1), ("mock_session", 2)])
        self.assertEqual(explicit_freebies({}), [])

    def test_announced_more_than_once_never_expire(self):
        texts = announcement_texts("Extra topic", 2)
        self.assertEqual(set(texts), set(ANNOUNCE_CHANNELS))
        self.assertGreaterEqual(len(texts), 4)
        for title, body in texts.values():
            self.assertIn("never expire", body)
        self.assertIn("2 x Extra topic", texts["immediate"][1])

    def test_reminders_frequent_unused_stop_used(self):
        granted = NOW - timedelta(days=5)
        self.assertTrue(reminder_due(granted, None, "unused", NOW))
        self.assertTrue(reminder_due(
            granted, NOW - timedelta(days=2), "unused", NOW))
        self.assertFalse(reminder_due(
            granted, NOW - timedelta(hours=12), "unused", NOW))
        self.assertFalse(reminder_due(NOW, None, "unused", NOW))
        # Used: reminders stop, forever.
        self.assertFalse(reminder_due(granted, None, "used", NOW))
        title, body = reminder_text("Extra topic", 1)
        self.assertIn("never expire", body)

    def test_migration_never_expires_no_combo_price(self):
        sql = (ROOT / "backend/migrations/051_freebies.sql").read_text()
        self.assertNotIn("expires_at", sql.split("student_freebies(")[1]
                         .split(");")[0])
        self.assertIn("active BOOLEAN NOT NULL DEFAULT false", sql)
        for table in ("freebie_definitions", "freebie_grant_rules",
                      "student_freebies", "freebie_announcements"):
            self.assertIn(table, sql)
        # No prices / checkout in the engine.
        engine = (ROOT / "backend/freebies.py").read_text()
        for banned in ("amount_kobo", "₦", "paystack.co"):
            self.assertNotIn(banned, engine)

    def test_wiring(self):
        app = (ROOT / "backend/app.py").read_text()
        db = (ROOT / "backend/database.py").read_text()
        perk = (ROOT / "backend/perk_board.py").read_text()
        cr = (ROOT / "backend/control_room.py").read_text()
        index = (ROOT / "frontend/index.html").read_text()
        admin = (ROOT / "admin/refinery.html").read_text()
        self.assertIn("/api/v1/my-freebies", app)
        self.assertIn("/api/v1/admin/freebies/action", app)
        self.assertIn("grant_for_verified_payment", db)
        self.assertIn('"id": "my_freebies"', perk)
        self.assertIn("My Freebies + Refinery", perk)
        self.assertIn('"freebies": sec(freebies', cr)
        self.assertIn("my-freebies.html", index)
        self.assertIn("freebiesAdmin", admin)
        self.assertTrue((ROOT / "frontend/my-freebies.html").exists())
        from help_bot import answer
        self.assertIn("never expire", answer("where are my freebies")
                      ["reply"])


if __name__ == "__main__":
    unittest.main()
