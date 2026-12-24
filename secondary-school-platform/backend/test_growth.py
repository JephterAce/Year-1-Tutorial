"""Growth engagement: templates, schedule caps, unsubscribe, referral
copy, exam campaigns, daily tips, ambassadors, parent reports, low-data
mode, prizes and subject bundles. Sending enabled via verified Brevo sender."""
import re
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import growth

EMOJI = re.compile(
    "[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F]")
PIDGIN_MARKERS = ("no wahala", "small small", "your padi", "no be",
                  "dey", "wey", "abeg", "na so")
ALL_OWNED = ["normal_audio", "podcast_audio", "exam_pass",
             "all_access", "fun_service"]
CONTEXT = {"first_name": "Ada", "streak_days": 7, "exam": "JAMB",
           "days_left": 30, "product_key": "podcast_audio"}


def assert_clean_copy(test, text):
    test.assertIsNone(EMOJI.search(text), text[:120])
    lowered = text.lower()
    hits = sum(lowered.count(marker) for marker in PIDGIN_MARKERS)
    # Mostly clear English: at most a small flavour in the hook.
    test.assertLessEqual(hits, 3, text[:200])


class TemplateTests(unittest.TestCase):
    def test_exact_prices(self):
        self.assertEqual(growth.PRICES, {
            "normal_audio": "\u20a61,000",
            "podcast_audio": "\u20a62,000",
            "exam_pass": "\u20a65,000/week",
            "all_access": "\u20a64,000/week",
            "fun_service": "\u20a62,000/service",
        })

    def test_welcome_sequence_is_three_with_delays(self):
        self.assertEqual(growth.WELCOME_SEQUENCE,
                         ["welcome_1", "welcome_2", "welcome_3"])
        delays = [growth.TEMPLATES[t]["delay_days"]
                  for t in growth.WELCOME_SEQUENCE]
        self.assertEqual(delays, [0, 2, 5])

    def test_every_template_renders_clean_with_unsubscribe(self):
        for template_id in growth.TEMPLATES:
            rendered = growth.render_email(template_id, CONTEXT)
            assert_clean_copy(self, rendered["subject"])
            assert_clean_copy(self, rendered["body"])
            self.assertIn("Unsubscribe:", rendered["body"])
            self.assertIn("Realest Gee", rendered["body"])
            self.assertTrue(rendered["sending_enabled"])
            self.assertTrue(rendered["preview_only"])

    def test_never_sell_owned(self):
        for template_id in growth.TEMPLATES:
            rendered = growth.render_email(template_id, CONTEXT,
                                           owned=ALL_OWNED)
            self.assertNotIn("\u20a6", rendered["body"], template_id)
            self.assertEqual(rendered["offers_shown"], [])

    def test_podcast_owner_not_sold_normal_and_vice_versa(self):
        rendered = growth.render_email("welcome_1", CONTEXT,
                                       owned=["podcast_audio"])
        self.assertNotIn("\u20a61,000", rendered["body"])
        self.assertNotIn("\u20a62,000", rendered["body"])
        rendered = growth.render_email("welcome_1", CONTEXT,
                                       owned=["normal_audio"])
        self.assertNotIn("\u20a61,000", rendered["body"])
        self.assertIn("\u20a62,000", rendered["body"])

    def test_all_access_owner_not_sold_fun_service(self):
        rendered = growth.render_email("weekly_motivation", CONTEXT,
                                       owned=["all_access"])
        self.assertNotIn("\u20a6", rendered["body"])

    def test_unknown_template_and_header_injection_cleaned(self):
        with self.assertRaises(growth.GrowthError):
            growth.render_email("nope")
        rendered = growth.render_email(
            "welcome_1", {"first_name": "Ada\r\nBcc: x@example.test"})
        self.assertNotIn("\nBcc:", rendered["subject"])
        self.assertNotIn("\r", rendered["subject"])

    def test_weekly_rotation_covers_four_templates(self):
        seen = {growth.weekly_template_for(date(2026, 1, 5)
                                           + timedelta(weeks=i))
                for i in range(4)}
        self.assertEqual(seen, set(growth.WEEKLY_SEQUENCE))

    def test_feature_spotlights_rotate_and_render(self):
        seen = {growth.feature_template_for(date(2026, 1, 5)
                                            + timedelta(weeks=2 * i))
                for i in range(len(growth.FEATURE_SEQUENCE))}
        self.assertEqual(seen, set(growth.FEATURE_SEQUENCE))
        for template_id in growth.FEATURE_SEQUENCE:
            self.assertEqual(
                growth.TEMPLATES[template_id]["sequence"],
                "feature_spotlight")


class UnsubscribeTests(unittest.TestCase):
    SECRET = "test-secret-at-least-16-chars"

    def test_token_roundtrip_tamper_and_expiry(self):
        token = growth.make_unsubscribe_token("student-1", self.SECRET)
        payload = growth.verify_unsubscribe_token(token, self.SECRET)
        self.assertEqual(payload, {"student_id": "student-1",
                                   "scope": "all"})
        with self.assertRaises(growth.GrowthError):
            growth.verify_unsubscribe_token(token + "x", self.SECRET)
        with self.assertRaises(growth.GrowthError):
            growth.verify_unsubscribe_token(token, "wrong-secret-16-chars!")
        expired = growth.make_unsubscribe_token(
            "student-1", self.SECRET,
            expires_at="2020-01-01T00:00:00+00:00")
        with self.assertRaises(growth.GrowthError):
            growth.verify_unsubscribe_token(expired, self.SECRET)
        with self.assertRaises(growth.GrowthError):
            growth.make_unsubscribe_token("student-1", "short")

    def test_apply_unsubscribe_scopes_and_resubscribe(self):
        prefs = growth.apply_unsubscribe(None, "weekly_value")
        self.assertTrue(growth.is_suppressed(prefs, "weekly_value"))
        self.assertFalse(growth.is_suppressed(prefs, "engagement"))
        prefs = growth.apply_unsubscribe(prefs, "all")
        for category in growth.CATEGORIES:
            self.assertTrue(growth.is_suppressed(prefs, category))
        prefs = growth.apply_resubscribe(prefs, "all")
        self.assertFalse(growth.is_suppressed(prefs, "engagement"))
        with self.assertRaises(growth.GrowthError):
            growth.apply_unsubscribe(None, "everything")

    def test_one_click_headers(self):
        headers = growth.list_unsubscribe_headers(
            "https://example.test/unsubscribe?token=abc")
        self.assertEqual(headers["List-Unsubscribe-Post"],
                         "List-Unsubscribe=One-Click")
        self.assertTrue(growth.is_one_click_unsubscribe(
            {"List-Unsubscribe": "One-Click"}))
        with self.assertRaises(growth.GrowthError):
            growth.list_unsubscribe_headers("http://example.test/x")


class ScheduleTests(unittest.TestCase):
    NOW = "2026-12-24T17:00:00+01:00"  # Thursday, Lagos

    def base_state(self, **overrides):
        state = {"joined_at": "2026-12-01T09:00:00+01:00",
                 "last_active_at": "2026-12-24T08:00:00+01:00",
                 "streak_days": 0, "studied_today": True,
                 "owned": [], "sent_history": []}
        state.update(overrides)
        return state

    def assert_caps(self, plan, sent_history=()):
        times = [datetime.fromisoformat(item["send_at"])
                 for item in plan["planned"]]
        taken = sorted(times + [
            datetime.fromisoformat(item["sent_at"])
            for item in sent_history])
        for earlier, later in zip(taken, taken[1:]):
            self.assertGreaterEqual(later - earlier,
                                    timedelta(hours=48))
        for moment in times:
            window = [t for t in taken
                      if moment - timedelta(days=7) < t <= moment]
            self.assertLessEqual(len(window), 3)
        for moment in times:
            self.assertFalse(
                moment.time() >= datetime.strptime(
                    "21:00", "%H:%M").time()
                or moment.time() < datetime.strptime(
                    "07:00", "%H:%M").time())

    def test_welcome_plan_for_new_student(self):
        plan = growth.plan_schedule(
            self.base_state(joined_at="2026-12-24T09:00:00+01:00"),
            self.NOW, horizon_days=14)
        ids = [item["template_id"] for item in plan["planned"]]
        self.assertEqual(ids, growth.WELCOME_SEQUENCE)
        self.assert_caps(plan)
        self.assertTrue(plan["sending_enabled"])

    def test_weekly_and_feature_spotlight_both_planned(self):
        plan = growth.plan_schedule(self.base_state(), self.NOW,
                                    horizon_days=14)
        reasons = {item["reason"] for item in plan["planned"]}
        self.assertIn("weekly value email", reasons)
        self.assertIn("feature spotlight email", reasons)
        self.assert_caps(plan)

    def test_cap_and_gap_with_heavy_history_and_triggers(self):
        sent = [{"template_id": "weekly_study_tip",
                 "sent_at": "2026-12-23T17:00:00+01:00"},
                {"template_id": "weekly_memory",
                 "sent_at": "2026-12-21T17:00:00+01:00"},
                {"template_id": "welcome_3",
                 "sent_at": "2026-12-19T17:00:00+01:00"}]
        state = self.base_state(
            sent_history=sent, streak_days=5, studied_today=False,
            abandoned={"product_key": "podcast_audio",
                       "started_at": "2026-12-22T09:00:00+01:00",
                       "completed": False},
            exam={"name": "JAMB", "date": "2027-01-23"})
        plan = growth.plan_schedule(state, self.NOW, horizon_days=21)
        self.assert_caps(plan, sent)

    def test_unsubscribed_student_gets_nothing(self):
        state = self.base_state(
            preferences=growth.apply_unsubscribe(None, "all"),
            joined_at="2026-12-24T09:00:00+01:00")
        plan = growth.plan_schedule(state, self.NOW)
        self.assertEqual(plan["planned"], [])
        self.assertTrue(plan["dropped"])

    def test_triggers_fire_and_respect_ownership(self):
        state = self.base_state(
            streak_days=7, studied_today=True,
            abandoned={"product_key": "exam_pass",
                       "started_at": "2026-12-22T09:00:00+01:00",
                       "completed": False})
        ids = [t["template_id"]
               for t in growth.evaluate_triggers(state, self.NOW)]
        self.assertIn("abandoned_checkout", ids)
        self.assertIn("streak_milestone", ids)
        state["owned"] = ["exam_pass"]
        ids = [t["template_id"]
               for t in growth.evaluate_triggers(state, self.NOW)]
        self.assertNotIn("abandoned_checkout", ids)
        state["abandoned"]["completed"] = True
        state["owned"] = []
        ids = [t["template_id"]
               for t in growth.evaluate_triggers(state, self.NOW)]
        self.assertNotIn("abandoned_checkout", ids)

    def test_streak_at_risk_and_winback(self):
        state = self.base_state(streak_days=4, studied_today=False)
        ids = [t["template_id"]
               for t in growth.evaluate_triggers(state, self.NOW)]
        self.assertIn("streak_at_risk", ids)
        state = self.base_state(
            last_active_at="2026-11-20T09:00:00+01:00")
        ids = [t["template_id"]
               for t in growth.evaluate_triggers(state, self.NOW)]
        self.assertIn("winback_30", ids)
        state = self.base_state(
            last_active_at="2026-12-05T09:00:00+01:00")
        ids = [t["template_id"]
               for t in growth.evaluate_triggers(state, self.NOW)]
        self.assertIn("winback_14", ids)

    def test_countdown_trigger_only_on_milestone(self):
        state = self.base_state(
            exam={"name": "WAEC", "date": "2027-01-23"})  # 30 days
        ids = [t["template_id"]
               for t in growth.evaluate_triggers(state, self.NOW)]
        self.assertIn("exam_countdown", ids)
        state = self.base_state(
            exam={"name": "WAEC", "date": "2027-01-24"})  # 31 days
        ids = [t["template_id"]
               for t in growth.evaluate_triggers(state, self.NOW)]
        self.assertNotIn("exam_countdown", ids)


class ReferralTests(unittest.TestCase):
    def test_referral_copy_all_channels(self):
        copy = growth.generate_referral_copy(
            "Ada", "ada123", "https://example.test")
        self.assertEqual(copy["share_url"],
                         "https://example.test/account.html?ref=ADA123")
        self.assertLessEqual(len(copy["push"]["title"]), 60)
        self.assertLessEqual(len(copy["push"]["body"]), 180)
        self.assertIn("free-week credit", copy["push"]["body"])
        self.assertIn("\u20a62,000/service", copy["push"]["body"])
        self.assertIn("\u20a64,000/week", copy["push"]["body"])
        for text in (copy["push"]["body"], copy["email"]["body"],
                     copy["whatsapp_text"], copy["telegram_text"]):
            assert_clean_copy(self, text)
        self.assertIn("Unsubscribe:", copy["email"]["body"])
        self.assertTrue(copy["sending_enabled"])

    def test_referral_owned_all_access_not_sold(self):
        copy = growth.generate_referral_copy(
            "Ada", "ADA123", owned=["all_access"])
        self.assertNotIn("\u20a6", copy["push"]["body"])
        self.assertNotIn("\u20a6", copy["email"]["body"])

    def test_referral_validation_and_events(self):
        with self.assertRaises(growth.GrowthError):
            growth.generate_referral_copy("Ada", "bad code!")
        with self.assertRaises(growth.GrowthError):
            growth.generate_referral_copy("Ada", "ADA123",
                                          "http://example.test")
        for event in ("friend_joined", "credit_earned", "milestone_5"):
            copy = growth.referral_event_copy(event, "Ada")
            assert_clean_copy(self, copy["push"]["body"])
            self.assertTrue(copy["sending_enabled"])


class ExamCampaignTests(unittest.TestCase):
    def test_no_invented_dates(self):
        dates = growth.load_exam_dates({})
        self.assertEqual(dates, {"JAMB": None, "WAEC": None,
                                 "BECE": None})
        for exam in ("JAMB", "WAEC", "BECE"):
            result = growth.render_exam_campaign(exam, None)
            self.assertEqual(result["status"]["phase"],
                             "not_configured")
            self.assertIsNone(result["email"])
        configured = growth.load_exam_dates(
            {"THINKTANK_JAMB_DATE": "2027-04-10"})
        self.assertEqual(configured["JAMB"], "2027-04-10")
        self.assertIsNone(configured["WAEC"])

    def test_countdown_phases(self):
        today = date(2027, 1, 1)
        cases = {120: "far", 90: "build", 45: "focus", 20: "sprint",
                 10: "final", 5: "last_week", 1: "eve", 0: "today",
                 -1: "past"}
        for days, phase in cases.items():
            status = growth.countdown_status(
                "BECE", today + timedelta(days=days), today)
            self.assertEqual(status["phase"], phase, days)
            self.assertEqual(status["days_left"], days)

    def test_campaign_render_and_owned_suppression(self):
        result = growth.render_exam_campaign(
            "JAMB", "2027-01-31", today="2027-01-01",
            context={"first_name": "Ada"})
        self.assertIn("\u20a65,000/week", result["email"]["body"])
        self.assertIn("not past questions", result["email"]["body"])
        assert_clean_copy(self, result["email"]["body"])
        owned = growth.render_exam_campaign(
            "JAMB", "2027-01-31", today="2027-01-01",
            owned=["exam_pass", "all_access"])
        self.assertNotIn("\u20a6", owned["email"]["body"])

    def test_campaign_plan_milestones(self):
        plan = growth.campaign_plan("WAEC", "2027-04-01",
                                    today="2027-01-01")
        days = [m["days_before"] for m in plan["milestones"]]
        self.assertEqual(days, [90, 60, 30, 14, 7, 3, 1])
        past = growth.campaign_plan("WAEC", "2026-01-01",
                                    today="2027-01-01")
        self.assertEqual(past["milestones"], [])


class DailyTipTests(unittest.TestCase):
    def test_deterministic_and_no_repeat_in_cycle(self):
        start = date(2026, 12, 24)
        self.assertEqual(growth.tip_for_date(start),
                         growth.tip_for_date(start))
        tips = growth.tips_for_range(start, days=len(growth.DAILY_TIPS))
        self.assertEqual(len({t["tip"]["id"] for t in tips}),
                         len(growth.DAILY_TIPS))
        for item in tips:
            assert_clean_copy(self, item["tip"]["body"])

    def test_channel_formatting_and_batch_is_draft(self):
        batch = growth.build_daily_tip_batch("2026-12-24")
        self.assertEqual({d["channel"] for d in batch["drafts"]},
                         {"whatsapp", "telegram"})
        for draft in batch["drafts"]:
            self.assertEqual(draft["status"], "draft_not_sent")
            self.assertTrue(draft["sending_enabled"])
            self.assertIn("Realest Gee", draft["text"])
            assert_clean_copy(self, draft["text"])
        with self.assertRaises(growth.GrowthError):
            growth.format_daily_tip(batch["tip"], "sms")


class FeatureTests(unittest.TestCase):
    def test_ambassador_tiers_and_copy(self):
        status = growth.ambassador_status(6, opted_in=True)
        self.assertEqual(status["current_tier"]["tier"], "rising")
        self.assertEqual(status["next_tier"]["tier"], "star")
        self.assertEqual(status["referrals_to_next_tier"], 9)
        self.assertTrue(status["rewards_are_non_cash"])
        self.assertFalse(status["enabled"])
        copy = growth.generate_ambassador_copy("Ada", "ADA123", 6)
        assert_clean_copy(self, copy["email"]["body"])
        self.assertIn("non-cash", copy["email"]["body"])

    def test_parent_report_consent_gate(self):
        with self.assertRaises(growth.GrowthError):
            growth.new_parent_consent("s1", "p@example.test", False)
        consent = growth.new_parent_consent("s1", "p@example.test",
                                            True)
        progress = {"topics_completed": 12, "streak_days": 5,
                    "practice_average_percent": 72,
                    "subjects": ["Biology"]}
        with self.assertRaises(growth.GrowthError):
            growth.build_parent_report("Ada", progress, consent)
        consent = growth.parent_accept_invite(consent)
        report = growth.build_parent_report("Ada", progress, consent)
        self.assertEqual(report["to"], "p@example.test")
        self.assertIn("invited you", report["body"])
        self.assertIn("Unsubscribe:", report["body"])
        assert_clean_copy(self, report["body"])
        owned = growth.build_parent_report(
            "Ada", progress, consent, owned=ALL_OWNED)
        self.assertNotIn("\u20a6", owned["body"])
        for blocked in (growth.parent_unsubscribe(consent),
                        growth.student_revoke_parent(consent)):
            with self.assertRaises(growth.GrowthError):
                growth.build_parent_report("Ada", progress, blocked)

    def test_parent_invite_copy(self):
        copy = growth.parent_invite_copy(
            "Ada", "https://example.test/parent/accept?token=x")
        self.assertIn("ignore", copy["body"])
        self.assertIn("unsubscribe", copy["body"])
        with self.assertRaises(growth.GrowthError):
            growth.parent_invite_copy("Ada", "http://example.test/x")
        with self.assertRaises(growth.GrowthError):
            growth.new_parent_consent("s1", "not-an-email", True)

    def test_low_data_plan_and_copy(self):
        plan = growth.low_data_plan("very_low")
        self.assertIn("data_light_on", plan["settings"])
        self.assertIn("not downloads", plan["note"])
        copy = growth.low_data_copy("Ada", "very_low")
        assert_clean_copy(self, copy["email"]["body"])
        self.assertIn("\u20a62,000", copy["email"]["body"])
        owned = growth.low_data_copy("Ada", "low",
                                     owned=["podcast_audio"])
        self.assertNotIn("\u20a6", owned["email"]["body"])
        with self.assertRaises(growth.GrowthError):
            growth.low_data_plan("unlimited")

    def test_prizes_non_cash_and_deduped(self):
        result = growth.prize_eligibility(30, leaderboard_rank=2)
        self.assertFalse(result["cash_prizes"])
        self.assertEqual(result["status"], "preview_not_awarded")
        self.assertEqual(result["total_free_week_credits"], 2)
        again = growth.prize_eligibility(
            30, 2, already_awarded=[item["prize"]
                                    for item in result["earned"]])
        self.assertEqual(again["earned"], [])
        copy = growth.prize_copy("Ada", 30, 2)
        assert_clean_copy(self, copy["email"]["body"])
        self.assertIn("no cash", copy["email"]["body"])

    def test_subject_bundle_quote_no_invented_discount(self):
        quote = growth.subject_bundle_quote("science", 10)
        self.assertEqual(quote["unit_price"], "\u20a61,000")
        self.assertEqual(quote["total"], "\u20a610,000")
        self.assertFalse(quote["discount_applied"])
        podcast = growth.subject_bundle_quote(
            "science", 10, style="podcast_audio")
        self.assertEqual(podcast["total"], "\u20a620,000")
        owned = growth.subject_bundle_copy(
            "Ada", "science", 10, owned=["podcast_audio"],
            style="podcast_audio")
        self.assertNotIn("\u20a6", owned["email"]["body"])
        with self.assertRaises(growth.GrowthError):
            growth.subject_bundle_quote("everything", 10)

    def test_catalog_and_no_sending_code(self):
        catalog = growth.catalog()
        self.assertTrue(catalog["sending_enabled"])
        self.assertEqual(catalog["max_emails_per_week"], 3)
        self.assertEqual(catalog["exams"]["JAMB"]["configured_date"],
                         None)
        self.assertIn("ambassador_tiers", catalog)
        self.assertIn("subject_bundles", catalog)
        source = Path(growth.__file__).read_text(encoding="utf-8")
        for forbidden in ("smtplib", "sendmail", "requests.",
                          "urllib.request", "http.client"):
            self.assertNotIn(forbidden, source)


class RouteTests(unittest.TestCase):
    def setUp(self):
        from app import app
        self.client = app.test_client()
        from admin_policy import AdminPrincipal
        self.owner = {
            "admin_id": "00000000-0000-0000-0000-000000000001",
            "email": "admin@example.test", "role": "owner",
            "principal": AdminPrincipal(
                "00000000-0000-0000-0000-000000000001", "owner", True),
        }
        self.reviewer = dict(self.owner, role="reviewer",
                             principal=AdminPrincipal(
                                 self.owner["admin_id"], "reviewer",
                                 True))

    def test_catalog_requires_admin_and_permission(self):
        with patch("app._current_admin", return_value=None):
            self.assertEqual(
                self.client.get(
                    "/api/v1/admin/growth/catalog").status_code, 401)
        with patch("app._current_admin", return_value=self.reviewer):
            self.assertEqual(
                self.client.get(
                    "/api/v1/admin/growth/catalog").status_code, 403)
        with patch("app._current_admin", return_value=self.owner):
            response = self.client.get("/api/v1/admin/growth/catalog")
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertTrue(payload["sending_enabled"])
        self.assertEqual(payload["prices"]["exam_pass"],
                         "\u20a65,000/week")

    def test_preview_kinds_and_errors(self):
        cases = [
            ({"kind": "email", "template_id": "welcome_1",
              "context": {"first_name": "Ada"}}, 200),
            ({"kind": "schedule", "now": "2026-12-24T17:00:00+01:00",
              "state": {"joined_at": "2026-12-24T09:00:00+01:00"}},
             200),
            ({"kind": "referral", "first_name": "Ada",
              "referral_code": "ADA123"}, 200),
            ({"kind": "exam_campaign", "exam": "JAMB"}, 200),
            ({"kind": "daily_tip", "date": "2026-12-24"}, 200),
            ({"kind": "ambassador", "first_name": "Ada",
              "referral_code": "ADA123", "referrals_joined": 6}, 200),
            ({"kind": "parent_invite", "student_name": "Ada",
              "invite_url": "https://example.test/accept"}, 200),
            ({"kind": "parent_report", "student_name": "Ada",
              "progress": {}, "consent": {}}, 403),
            ({"kind": "offline", "first_name": "Ada",
              "level": "very_low"}, 200),
            ({"kind": "prizes", "first_name": "Ada",
              "streak_days": 30}, 200),
            ({"kind": "subject_bundle", "first_name": "Ada",
              "bundle_id": "science", "topic_count": 10}, 200),
            ({"kind": "send_everything"}, 400),
            ({"kind": "email", "template_id": "nope"}, 404),
        ]
        with patch("app._current_admin", return_value=self.owner):
            for payload, expected in cases:
                response = self.client.post(
                    "/api/v1/admin/growth/preview", json=payload)
                self.assertEqual(response.status_code, expected,
                                 payload)
                if expected == 200:
                    self.assertTrue(
                        response.get_json()["sending_enabled"])
        with patch("app._current_admin", return_value=None):
            response = self.client.post(
                "/api/v1/admin/growth/preview",
                json={"kind": "daily_tip"})
            self.assertEqual(response.status_code, 401)


if __name__ == "__main__":
    unittest.main()
