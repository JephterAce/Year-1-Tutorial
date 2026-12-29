import unittest
from datetime import datetime, timedelta

import refinery_moderator as m
import refinery_skills as r


class CommunityAccessTest(unittest.TestCase):
    def test_advanced_and_pro_only(self):
        self.assertFalse(r.has_community_access([]))
        self.assertFalse(r.has_community_access(
            [{"skill": "graphic-design", "plan": "basic"}]))
        self.assertTrue(r.has_community_access(
            [{"skill": "graphic-design", "plan": "advanced"}]))
        self.assertTrue(r.has_community_access(
            [{"skill": "data-analysis", "plan": "pro"}]))
        with self.assertRaises(r.RefineryError) as ctx:
            r.require_community_access(
                [{"skill": "graphic-design", "plan": "basic"}])
        self.assertEqual(ctx.exception.status, 402)

    def test_catalog_community_locked_for_basic(self):
        catalog = r.catalog(
            [{"skill": "graphic-design", "plan": "basic"}], [], [])
        self.assertFalse(catalog["community"]["access"])
        self.assertIn("Advanced", catalog["community"]["locked_message"])
        self.assertEqual(catalog["community"]["session"]["day"],
                         "Wednesday")

    def test_curated_tier_split(self):
        links = [
            {"skill": "graphic-design", "level": "advanced",
             "title": "Few", "provider": "X", "url": "https://x"},
            {"skill": "graphic-design", "level": "pro",
             "title": "All", "provider": "X", "url": "https://y"},
        ]
        basic = r.visible_curated_links(
            [{"skill": "graphic-design", "plan": "basic"}],
            links, "graphic-design")
        advanced = r.visible_curated_links(
            [{"skill": "graphic-design", "plan": "advanced"}],
            links, "graphic-design")
        pro = r.visible_curated_links(
            [{"skill": "graphic-design", "plan": "pro"}],
            links, "graphic-design")
        self.assertEqual(basic, [])
        self.assertEqual([c["title"] for c in advanced], ["Few"])
        self.assertEqual([c["title"] for c in pro], ["Few", "All"])


class ModeratorTest(unittest.TestCase):
    def test_blocks_unsafe_categories(self):
        cases = {
            "call me 08012345678": "phone_number",
            "my password is secret": "password_sharing",
            "whatsapp me privately": "dm_moving",
            "see https://example.com now": "external_link",
            "free money crypto doubling": "spam",
            "you idiot": "abuse",
            "transfer to my bank account number": "payment_details",
        }
        for body, reason in cases.items():
            verdict = m.moderate_text(body)
            self.assertEqual(verdict["action"], "block", body)
            self.assertIn(reason, verdict["reasons"], body)
        self.assertEqual(m.moderate_text(
            "Please explain colour theory")["action"], "allow")

    def test_ladder_warn_mute_report(self):
        self.assertEqual(m.ladder_step(1)["action"], "warn")
        self.assertEqual(m.ladder_step(2)["mute_hours"], 24)
        self.assertEqual(m.ladder_step(3)["action"], "report")
        self.assertEqual(m.ladder_step(9)["action"], "report")

    def test_auto_answers_and_escalation(self):
        for q in ("how much is Pro?", "how do I start?",
                  "when is Emmanuel live?", "certificate please"):
            self.assertIsNotNone(m.auto_answer(q), q)
        self.assertIsNone(m.auto_answer(
            "Explain kerning pairs in my poster layout"))

    def test_wednesday_session(self):
        # Tuesday 2026-12-29 22:00 WAT -> Wed 2026-12-30 19:00
        now = datetime(2026, 12, 29, 22, 0, tzinfo=m.WAT)
        session = m.next_ask_session(now)
        self.assertTrue(session["starts_at"].startswith(
            "2026-12-30T19:00"))
        self.assertFalse(session["is_live"])
        live = m.next_ask_session(
            datetime(2026, 12, 30, 19, 30, tzinfo=m.WAT))
        self.assertTrue(live["is_live"])
        after = m.next_ask_session(
            datetime(2026, 12, 30, 20, 30, tzinfo=m.WAT))
        self.assertTrue(after["starts_at"].startswith(
            "2027-01-06T19:00"))

    def test_triage_and_urgent_alert_only(self):
        urgent = m.triage_priority("I feel unsafe, I am being bullied")
        self.assertEqual(urgent["label"], "urgent")
        self.assertTrue(urgent["alert_emmanuel"])
        normal = m.triage_priority("Explain colour theory please")
        self.assertFalse(normal["alert_emmanuel"])
        paid = m.triage_priority("I paid but cannot open lessons")
        self.assertEqual(paid["label"], "high")

    def test_duplicate_merging_and_draft(self):
        dup = m.duplicate_of(
            "how much is pro price",
            [{"id": "1", "body": "how much is the pro price"}])
        self.assertEqual(dup["id"], "1")
        self.assertIsNone(m.duplicate_of(
            "explain data cleaning",
            [{"id": "1", "body": "how much is the pro price"}]))
        self.assertIn("draft", m.draft_answer("anything at all"))

    def test_sentiment_deescalation(self):
        heated = m.sentiment("I am frustrated, this never works")
        self.assertEqual(heated["tone"], "heated")
        self.assertTrue(heated["deescalation"])
        self.assertFalse(heated["escalate_alert"])
        urgent = m.sentiment("I feel unsafe")
        self.assertTrue(urgent["escalate_alert"])

    def test_rate_limits_and_fraud(self):
        self.assertFalse(m.rate_limit_check(10, 0, 0)["allowed"])
        self.assertFalse(m.rate_limit_check(0, 5, 0)["allowed"])
        self.assertFalse(m.rate_limit_check(0, 0, 3)["allowed"])
        self.assertTrue(m.rate_limit_check(1, 1, 0)["allowed"])
        self.assertTrue(m.fraud_patterns(
            "exam answers for sale")["block"])
        self.assertTrue(m.fraud_patterns(
            "double your money, guaranteed profit")["block"])

    def test_nudges_streak_showcase_leaderboard(self):
        self.assertIn("Welcome", m.onboarding_nudge("advanced"))
        self.assertEqual(m.onboarding_nudge("basic"), "")
        self.assertIn("missed you", m.reengagement_nudge(4))
        self.assertIn("streak", m.streak_prompt(7))
        self.assertEqual(m.showcase_transition("submitted", "feature"),
                         "featured")
        with self.assertRaises(ValueError):
            m.showcase_transition("featured", "feature")
        board = m.helper_leaderboard([
            {"author": "Ada", "helpful_answers": 10, "featured": 1},
            {"author": "Bola", "helpful_answers": 1, "featured": 0}])
        self.assertEqual(board[0]["author"], "Ada")
        self.assertTrue(board[0]["badge"])

    def test_weekly_digest_metrics(self):
        digest = m.weekly_digest(
            posts=[{"kind": "community"}, {"kind": "ask_emmanuel",
                                           "is_pinned": True}],
            events=[{"reasons": ["spam"]}],
            unanswered=[{"body": "q"}], muted=[{"author": "x"}])
        self.assertEqual(digest["posts_total"], 2)
        self.assertEqual(digest["blocks_by_reason"]["spam"], 1)
        self.assertEqual(digest["unanswered_count"], 1)


if __name__ == "__main__":
    unittest.main()
