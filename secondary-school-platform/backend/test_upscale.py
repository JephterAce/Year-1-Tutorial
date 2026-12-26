import unittest
from datetime import datetime, timedelta, timezone

import growth
import upscale


class UpscaleProfileTests(unittest.TestCase):
    def test_validators(self):
        values = upscale.validate_upscale_profile({
            "state": "lagos", "weak_subjects": "Mathematics, Physics, mathematics",
            "target_exam": "waec", "target_exam_year": 2027,
            "referral_source": "WhatsApp"})
        self.assertEqual(values["state"], "Lagos")
        self.assertEqual(values["weak_subjects"], ["Mathematics", "Physics"])
        self.assertEqual(values["target_exam"], "WAEC")
        self.assertEqual(values["referral_source"], "whatsapp")

    def test_invalid_rejected(self):
        for data in ({"state": "Atlantis"}, {"target_exam": "XYZ"},
                     {"target_exam_year": 1999},
                     {"referral_source": "mars"},
                     {"weak_subjects": [str(i) for i in range(9)]}):
            with self.assertRaises(upscale.UpscaleError):
                upscale.validate_upscale_profile(data)

    def test_ranked_summary(self):
        students = [
            {"class_level": "SS3", "state": "Lagos", "school_name": "A",
             "target_exam": "WAEC", "referral_source": "friend",
             "weak_subjects": ["Mathematics", "Physics"]},
            {"class_level": "SS3", "state": "Lagos", "school_name": "B",
             "target_exam": "JAMB", "referral_source": "friend",
             "weak_subjects": ["Mathematics"]},
        ]
        events = [{"event_type": "audio_played"},
                  {"event_type": "quiz_completed", "score_percent": 80}]
        result = upscale.summarize(students, events, topic_opens=5,
                                   tests=2, active_days=3, expiring_soon=1)
        self.assertEqual(result["top_weak_subjects"][0],
                         {"rank": 1, "label": "Mathematics", "count": 2})
        self.assertEqual(result["behaviour"]["audio_played"], 1)
        self.assertFalse(result["sending_enabled"])


class GrowthTriggerTests(unittest.TestCase):
    def test_expiry_weak_parent_triggers_sending_on(self):
        now = datetime(2026, 12, 24, tzinfo=timezone.utc)
        due = growth.evaluate_triggers({
            "entitlement_expires_at": now + timedelta(days=2),
            "weak_subjects": ["Mathematics"], "owned": [],
            "parent_consent": {"student_invited": True,
                               "parent_consented": True},
            "parent_report_due": True,
        }, now)
        ids = [d["template_id"] for d in due]
        self.assertIn("expiry_soon", ids)
        self.assertIn("weak_subject_upsell", ids)
        self.assertIn("parent_report_ready", ids)
        self.assertTrue(growth.SENDING_ENABLED)  # owner-enabled 2026-12-24 (Brevo verified)
        rendered = growth.render_email(
            "weak_subject_upsell", {"weak_subject": "Mathematics"})
        self.assertIn("Mathematics", rendered["body"])
        self.assertTrue(rendered["sending_enabled"])

    def test_expired_winback(self):
        now = datetime(2026, 12, 24, tzinfo=timezone.utc)
        due = growth.evaluate_triggers(
            {"entitlement_expires_at": now - timedelta(days=3)}, now)
        self.assertIn("expired_winback", [d["template_id"] for d in due])


if __name__ == "__main__":
    unittest.main()
