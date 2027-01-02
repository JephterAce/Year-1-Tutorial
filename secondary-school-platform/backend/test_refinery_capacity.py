import unittest
from datetime import datetime, timedelta, timezone

from refinery_capacity import (BUNDLES, bundle_for, checklist_items,
                               money_split, price_inside_cap, reminder_plan,
                               validate_proof, validate_receipt)


class BundleTests(unittest.TestCase):
    def test_every_level_multi_app_and_links_labelled(self):
        for skill in BUNDLES:
            for plan in ("basic", "advanced", "pro"):
                b = bundle_for(skill, plan)
                self.assertGreaterEqual(len(b["apps"]), 5, skill)
                self.assertGreaterEqual(len(b["links"]), 2, skill)
                self.assertEqual(b["free_links_total_kobo"], 0)
                for link in b["links"]:
                    self.assertIn(link["award"],
                                  ("certificate", "badge", "learning"))
                    self.assertTrue(link["url"].startswith("https://"))
                    self.assertNotIn("alison.com", link["url"])
                    self.assertNotIn("coursera.org", link["url"])

    def test_advanced_has_more_links_than_basic(self):
        for skill in BUNDLES:
            self.assertGreater(len(bundle_for(skill, "advanced")["links"]),
                               len(bundle_for(skill, "basic")["links"]), skill)

    def test_pro_one_paid_course_inside_cap_gain_positive(self):
        for skill in BUNDLES:
            b = bundle_for(skill, "pro")
            self.assertIsNotNone(b["paid_course"])
            self.assertGreater(b["money"]["gain_kobo"], 1000000, skill)
            self.assertTrue(price_inside_cap(
                skill, b["paid_course"]["cap_usd_cents"]))
            self.assertFalse(price_inside_cap(
                skill, b["paid_course"]["cap_usd_cents"] + 1))

    def test_money_split_matches_approved_prices(self):
        self.assertEqual(money_split("basic", "data-analysis")["amount_kobo"], 999900)
        self.assertEqual(money_split("advanced", "data-analysis")["gain_kobo"], 2452402)
        self.assertEqual(money_split("pro", "graphic-design")["gain_kobo"], 1166402)

    def test_checklist_unique_and_pro_receipt_step(self):
        items = checklist_items("virtual-assistance", "pro")
        self.assertEqual(len(items), len({i["key"] for i in items}))
        self.assertIn("udemy-account", [i["key"] for i in items])


class ProcessTests(unittest.TestCase):
    def test_reminders_stop_when_active(self):
        start = datetime(2027, 1, 2, tzinfo=timezone.utc)
        plan = reminder_plan(start, last_active=start + timedelta(days=4))
        status = {r["kind"]: r["status"] for r in plan}
        self.assertEqual(status["day1"], "queued")
        self.assertEqual(status["day3"], "queued")
        self.assertEqual(status["day7"], "skipped_active")

    def test_receipt_auto_approve_and_exceptions(self):
        paid = datetime(2027, 1, 2, tzinfo=timezone.utc)
        ok = validate_receipt(
            "ai-automation", student_name="Adaeze Okafor",
            student_email="a@example.com", receipt_name="Adaeze Okafor",
            receipt_email="a@example.com",
            course_url=BUNDLES["ai-automation"]["pro_paid"]["url"],
            amount_kobo=1798500, purchased_at=paid + timedelta(days=1),
            paid_at=paid, receipt_text="receipt-1")
        self.assertEqual(ok["status"], "auto_approved")
        bad = validate_receipt(
            "ai-automation", student_name="Adaeze Okafor",
            student_email="a@example.com", receipt_name="Other Person",
            receipt_email="a@example.com",
            course_url=BUNDLES["ai-automation"]["pro_paid"]["url"],
            amount_kobo=9999900, purchased_at=paid + timedelta(days=1),
            paid_at=paid, receipt_text="receipt-1",
            seen_hashes=[ok["receipt_hash"]])
        self.assertEqual(bad["status"], "needs_review")
        self.assertIn("inside_cap", bad["failed"])
        self.assertIn("not_duplicate", bad["failed"])

    def test_proof_validation(self):
        self.assertEqual(validate_proof(
            "data-analysis", student_name="Adaeze Okafor",
            proof_name="Adaeze Okafor", url="https://example.com/cert"
        )["status"], "auto_verified")
        self.assertEqual(validate_proof(
            "data-analysis", student_name="Adaeze Okafor",
            proof_name="Someone Else", url="http://example.com/cert"
        )["status"], "needs_review")


if __name__ == "__main__":
    unittest.main()
