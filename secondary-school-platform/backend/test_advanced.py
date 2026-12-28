import json
import os
import unittest
import uuid
from unittest import mock
from datetime import datetime, timedelta, timezone
from pathlib import Path


class AdvancedTests(unittest.TestCase):
    def setUp(self):
        os.environ.pop("DATABASE_URL", None)
        os.environ.pop("THINKTANK_PRICING_JSON", None)
        import advanced
        import gamification
        import test_centre
        advanced.reset_memory()
        gamification.reset_memory()
        test_centre._memory.clear()
        self.a = advanced
        self.g = gamification

    # --- helpers ---------------------------------------------------------
    def _student(self, sid, name, class_level="SS2", subjects=None):
        self.g.ensure_profile(sid, name, class_level)
        if subjects:
            self.a.set_subjects(sid, subjects)

    def _attempt(self, student, score, total=10, subject="biology",
                 days_ago=0, exam="JAMB"):
        import test_centre
        aid = str(uuid.uuid4())
        when = datetime.now(timezone.utc) - timedelta(days=days_ago)
        test_centre._memory[aid] = {
            "id": aid, "student_id": student, "kind": "exam", "exam": exam,
            "subject_slug": subject, "class_level": None, "year_style": None,
            "question_ids": [], "answers": {}, "violations": 0,
            "status": "submitted", "score": score, "total": total,
            "started_at": when, "deadline_at": when, "submitted_at": when}
        return aid

    def _partners(self):
        self._student("s1", "Adaeze Bello", subjects=["biology", "chemistry"])
        self._student("s2", "Chidi Okafor", subjects=["biology", "physics"])
        self.a.request_partner("s1", "s2")
        self.a.accept_partner("s2", "s1")

    # --- subjects + discovery ---------------------------------------------
    def test_set_subjects_validation_and_order(self):
        self._student("s1", "Adaeze Bello")
        result = self.a.set_subjects("s1", ["chemistry", "biology", "biology"])
        self.assertEqual(result["subjects"], ["biology", "chemistry"])
        self.assertEqual(self.a.get_subjects("s1")["subjects"],
                         ["biology", "chemistry"])
        with self.assertRaises(self.a.AdvancedError):
            self.a.set_subjects("s1", ["not-a-subject"])
        with self.assertRaises(self.a.AdvancedError):
            self.a.set_subjects("s1", [])
        with self.assertRaises(self.a.AdvancedError):
            self.a.set_subjects("s1", "biology")

    def test_discover_same_class_shared_subjects_privacy(self):
        self._student("s1", "Adaeze Bello", "SS2", ["biology", "chemistry"])
        self._student("s2", "Chidi Okafor", "SS2", ["biology", "physics"])
        self._student("s3", "Fatima Sani", "SS1", ["biology"])      # class
        self._student("s4", "Tunde Ade", "SS2", ["physics"])        # no share
        self._student("s5", "Ngozi Eze", "SS2", ["chemistry", "biology"])
        found = self.a.discover("s1")
        ids = [i["student_id"] for i in found["items"]]
        self.assertEqual(ids, ["s5", "s2"])  # most shared subjects first
        self.assertEqual(found["items"][0]["shared_subjects"],
                         ["biology", "chemistry"])
        # Privacy: initials only by default, name only after opt-in.
        self.assertIsNone(found["items"][1]["display_name"])
        self.assertEqual(found["items"][1]["initials"], "C. O.")
        self.g.set_leaderboard_opt_in("s2", True)
        found = self.a.discover("s1")
        by_id = {i["student_id"]: i for i in found["items"]}
        self.assertEqual(by_id["s2"]["display_name"], "Chidi Okafor")

    def test_discover_without_subjects_prompts(self):
        self._student("s1", "Adaeze Bello")
        found = self.a.discover("s1")
        self.assertEqual(found["items"], [])
        self.assertIn("Choose your subjects", found["message"])

    # --- partner lifecycle ---------------------------------------------------
    def test_request_accept_list_remove_rerequest(self):
        self._student("s1", "Adaeze Bello", subjects=["biology"])
        self._student("s2", "Chidi Okafor", subjects=["biology"])
        with self.assertRaises(self.a.AdvancedError):
            self.a.request_partner("s1", "s1")
        with self.assertRaises(self.a.AdvancedError):
            self.a.request_partner("s1", "nobody")
        sent = self.a.request_partner("s1", "s2")
        self.assertEqual(sent["status"], "pending")
        with self.assertRaises(self.a.AdvancedError):  # duplicate
            self.a.request_partner("s1", "s2")
        with self.assertRaises(self.a.AdvancedError):  # crossed request
            self.a.request_partner("s2", "s1")
        incoming = self.a.list_requests("s2")["incoming"]
        self.assertEqual([i["student_id"] for i in incoming], ["s1"])
        self.assertEqual(self.a.list_requests("s1")["outgoing"][0]
                         ["student_id"], "s2")
        # Pending partners disappear from neither list_partners nor discover
        # status, and only the addressee can accept.
        with self.assertRaises(self.a.AdvancedError):
            self.a.accept_partner("s1", "s2")
        accepted = self.a.accept_partner("s2", sent["request_id"])
        self.assertEqual(accepted["status"], "accepted")
        self.assertEqual([p["student_id"] for p in
                          self.a.list_partners("s1")["items"]], ["s2"])
        self.assertEqual(self.a.discover("s1")["items"], [])  # now partners
        with self.assertRaises(self.a.AdvancedError):
            self.a.request_partner("s1", "s2")
        self.assertEqual(self.a.remove_partner("s2", "s1")["status"],
                         "removed")
        self.assertEqual(self.a.list_partners("s1")["items"], [])
        # Re-request after removal reopens the pair.
        self.a.request_partner("s2", "s1")
        self.a.decline_partner("s1", "s2")
        self.assertEqual(self.a.list_requests("s2")["outgoing"], [])
        self.a.request_partner("s1", "s2")  # and again after a decline
        self.a.accept_partner("s2", "s1")
        self.assertEqual(len(self.a.list_partners("s1")["items"]), 1)

    def test_partner_shared_streak_and_goal(self):
        self._partners()
        today = self.g.today()
        for days_ago in (2, 1, 0):  # s1: 3-day streak
            self.g.award_xp("s1", "daily_activity",
                            (today - timedelta(days=days_ago)).isoformat(), 5,
                            on=today - timedelta(days=days_ago))
        for days_ago in (1, 0):     # s2: 2-day streak
            self.g.award_xp("s2", "daily_activity",
                            (today - timedelta(days=days_ago)).isoformat(), 5,
                            on=today - timedelta(days=days_ago))
        self._attempt("s1", 8)
        self._attempt("s1", 9)
        self._attempt("s2", 7)
        partner = self.a.list_partners("s1")["items"][0]
        self.assertEqual(partner["shared_subjects"], ["biology"])
        self.assertEqual(partner["your_streak"], 3)
        self.assertEqual(partner["partner_streak"], 2)
        self.assertEqual(partner["shared_streak"], 2)
        goal = partner["shared_goal"]
        self.assertEqual(goal["weekly_tests_target"], 3)
        self.assertEqual(goal["your_tests_this_week"], 2)
        self.assertEqual(goal["partner_tests_this_week"], 1)
        self.assertFalse(goal["both_met_goal"])
        self.a.set_shared_goal("s2", "s1", 1)
        partner = self.a.list_partners("s1")["items"][0]
        self.assertEqual(partner["shared_goal"]["weekly_tests_target"], 1)
        self.assertTrue(partner["shared_goal"]["both_met_goal"])
        with self.assertRaises(self.a.AdvancedError):
            self.a.set_shared_goal("s1", "s2", 0)
        with self.assertRaises(self.a.AdvancedError):
            self.a.set_shared_goal("s1", "stranger", 3)

    def test_preset_encouragement_only(self):
        self._partners()
        self._student("s3", "Fatima Sani", subjects=["biology"])
        sent = self.a.send_encouragement("s1", "s2", "keep_going")
        self.assertTrue(sent["sent"])
        self.assertIn("Keep going", sent["message"]["text"])
        inbox = self.a.list_messages("s2")["items"]
        self.assertEqual(len(inbox), 1)
        self.assertEqual(inbox[0]["direction"], "received")
        self.assertEqual(inbox[0]["partner_id"], "s1")
        self.assertEqual(self.a.list_messages("s1", "s2")["items"][0]
                         ["direction"], "sent")
        # Free text / unknown ids are rejected; non-partners cannot send.
        with self.assertRaises(self.a.AdvancedError):
            self.a.send_encouragement("s1", "s2", "meet me after school")
        with self.assertRaises(self.a.AdvancedError):
            self.a.send_encouragement("s1", "s3", "keep_going")
        ids = {m["id"] for m in self.a.ENCOURAGEMENT_MESSAGES}
        self.assertIn("keep_going", ids)
        self.assertEqual(len(self.a.list_messages("s3")["items"]), 0)

    def test_partner_leaderboard_xp_and_pass_percent(self):
        self._partners()
        self._attempt("s1", 10)   # pass, 150 XP after sync
        self._attempt("s1", 4)    # fail (<50%)
        self._attempt("s2", 6)    # pass
        board = self.a.partner_leaderboard("s2")
        self.assertEqual([e["student_id"] for e in board["entries"]],
                         ["s1", "s2"])
        self.assertEqual(board["your_rank"], 2)
        self.assertEqual(board["entries"][0]["pass_percent"], 50.0)
        self.assertEqual(board["entries"][0]["failure_rate"], 50.0)
        self.assertEqual(board["entries"][1]["pass_percent"], 100.0)
        self.assertTrue(board["entries"][1]["is_you"])
        self.assertIsNone(board["entries"][0]["display_name"])

    # --- exam plan -------------------------------------------------------------
    def test_exam_plan_countdown_practice_tasks_reminders(self):
        self._student("s1", "Adaeze Bello", "SS3",
                      ["biology", "chemistry", "english-language",
                       "general-mathematics"])
        today = self.g.today()
        jamb = today + timedelta(days=20)
        waec = today + timedelta(days=60)
        plan = self.a.set_exam_dates("s1", jamb.isoformat(),
                                     waec.isoformat())
        self.assertTrue(plan["configured"])
        countdowns = {c["exam"]: c for c in plan["countdowns"]}
        self.assertEqual(countdowns["JAMB"]["days_remaining"], 20)
        self.assertEqual(countdowns["WAEC"]["days_remaining"], 60)
        self.assertEqual(plan["nearest_exam"]["exam"], "JAMB")
        # 8-30 days out -> 30-question daily set, from chosen subjects,
        # deterministic for the same student/day.
        practice = plan["daily_practice"]
        self.assertEqual(practice["count"], 30)
        self.assertEqual(len(practice["question_ids"]), 30)
        self.assertEqual(len(set(practice["question_ids"])), 30)
        self.assertTrue(all(q["subject_slug"] in plan["subjects"]
                            for q in practice["questions"]))
        self.assertTrue(all("answer_index" not in q
                            for q in practice["questions"]))
        again = self.a.get_plan("s1")
        self.assertEqual(again["daily_practice"]["question_ids"],
                         practice["question_ids"])
        self.assertEqual(again["topics_of_day"], plan["topics_of_day"])
        # Tutelage tasks: topics from modules + practice (+ mock <=30 days).
        types = [t["type"] for t in plan["tutelage_tasks"]]
        self.assertIn("study_topic", types)
        self.assertIn("daily_practice", types)
        self.assertIn("mock_test", types)
        topic_task = next(t for t in plan["tutelage_tasks"]
                          if t["type"] == "study_topic")
        self.assertIn(topic_task["subject_slug"], plan["subjects"])
        self.assertEqual(topic_task["class_level"], "SS3")
        reminder_ids = {r["id"] for r in plan["reminders"]}
        self.assertTrue({"countdown_jamb", "countdown_waec",
                         "daily_practice", "topic_of_day"} <= reminder_ids)

    def test_daily_practice_scales_as_exam_nears(self):
        self.assertEqual(self.a.daily_practice_count(200), 10)
        self.assertEqual(self.a.daily_practice_count(75), 15)
        self.assertEqual(self.a.daily_practice_count(45), 20)
        self.assertEqual(self.a.daily_practice_count(20), 30)
        self.assertEqual(self.a.daily_practice_count(3), 40)
        self._student("s1", "Adaeze Bello", "SS3", ["biology"])
        today = self.g.today()
        far = self.a.set_exam_dates(
            "s1", jamb_date=(today + timedelta(days=200)).isoformat())
        self.assertEqual(far["daily_practice"]["count"], 10)
        near = self.a.set_exam_dates(
            "s1", jamb_date=(today + timedelta(days=3)).isoformat())
        self.assertEqual(near["daily_practice"]["count"], 30)  # pool-capped
        self.assertIn("final_week",
                      {r["id"] for r in near["reminders"]})

    def test_exam_plan_defaults_and_validation(self):
        self._student("s1", "Adaeze Bello", "SS2", ["biology"])
        plan = self.a.get_plan("s1")
        self.assertFalse(plan["configured"])
        self.assertEqual({c["exam"] for c in plan["countdowns"]},
                         {"JAMB", "WAEC"})
        self.assertIn("set_exam_dates", {r["id"] for r in plan["reminders"]})
        self.assertGreater(plan["daily_practice"]["count"], 0)
        with self.assertRaises(self.a.AdvancedError):
            self.a.set_exam_dates("s1")
        with self.assertRaises(self.a.AdvancedError):
            self.a.set_exam_dates("s1", jamb_date="next April")
        with self.assertRaises(self.a.AdvancedError):
            self.a.set_exam_dates("s1", jamb_date="2027-04-15",
                                  subjects=["not-a-subject"])
        # Subjects can be overridden for the exam plan.
        plan = self.a.set_exam_dates("s1", waec_date="2027-05-04",
                                     subjects=["physics", "biology"])
        self.assertEqual(plan["subjects"], ["biology", "physics"])

    # --- bundle ------------------------------------------------------------------
    def test_bundle_grant_stacking_and_idempotency(self):
        self._student("s1", "Adaeze Bello")
        self.assertFalse(self.a.has_bundle("s1"))
        status = self.a.bundle_status("s1")
        self.assertFalse(status["active"])
        # all_access bundle: NGN 3,999/week (owner-confirmed).
        self.assertEqual(status["price_kobo"], 399900)
        self.assertEqual(status["price_naira"], 3999)
        self.assertEqual(self.a.BUNDLE_PRICE_KOBO, 399900)
        self.assertEqual(status["bundle_days"], 7)
        now = datetime(2027, 1, 1, tzinfo=timezone.utc)
        first = self.a.grant_bundle("s1", "paystack", "ref-1", now=now)
        self.assertTrue(first["granted"])
        self.assertTrue(first["active"])
        self.assertEqual(first["days_remaining"], 7)
        self.assertTrue(self.a.has_bundle(
            "s1", now=now + timedelta(days=6)))
        self.assertFalse(self.a.has_bundle(
            "s1", now=now + timedelta(days=8)))
        # Replay of the same payment never double-grants.
        replay = self.a.grant_bundle("s1", "paystack", "ref-1", now=now)
        self.assertFalse(replay["granted"])
        self.assertTrue(replay["already_granted"])
        self.assertEqual(len(replay["entitlements"]), 1)
        # A second purchase stacks after the first week ends.
        second = self.a.grant_bundle("s1", "paystack", "ref-2", now=now)
        self.assertTrue(second["granted"])
        self.assertEqual(second["days_remaining"], 14)
        self.assertTrue(self.a.has_bundle(
            "s1", now=now + timedelta(days=13)))
        with self.assertRaises(self.a.AdvancedError):
            self.a.grant_bundle("s1", "", "ref-3")
        with self.assertRaises(self.a.AdvancedError):
            self.a.grant_bundle("s1", "paystack", "")

    def test_redeem_free_week_decrements_credit(self):
        self._student("s1", "Adaeze Bello")
        with self.assertRaises(self.a.AdvancedError):
            self.a.redeem_free_week("s1")  # no credits yet
        self.g._mem["profiles"]["s1"]["free_week_credits"] = 2
        now = datetime(2027, 1, 1, tzinfo=timezone.utc)
        redeemed = self.a.redeem_free_week("s1", now=now)
        self.assertTrue(redeemed["redeemed"])
        self.assertTrue(redeemed["active"])
        self.assertEqual(redeemed["free_week_credits"], 1)
        self.assertEqual(redeemed["days_remaining"], 7)
        again = self.a.redeem_free_week("s1", now=now)
        self.assertEqual(again["free_week_credits"], 0)
        self.assertEqual(again["days_remaining"], 14)  # stacked
        with self.assertRaises(self.a.AdvancedError):
            self.a.redeem_free_week("s1", now=now)
        self.assertEqual(self.a.bundle_status("s1", now=now)
                         ["free_week_credits"], 0)

    # --- per-service unlocks ---------------------------------------------------------
    def test_services_catalogue_prices(self):
        self.assertEqual(
            set(self.a.SERVICES),
            {"study_partners", "exam_plan", "jamb_test", "waec_test", "bece_test",
             "neco_test", "nabteb_test", "gce_test", "postutme_test",
             "ijmb_test", "jupeb_test", "igcse_test", "sat_test",
             "ielts_test", "toefl_test", "all_access"})
        for code in ("study_partners", "exam_plan"):
            self.assertEqual(self.a.SERVICES[code]["price_kobo"], 199900)
        for code in self.a.SERVICES:
            if code.endswith("_test"):
                self.assertEqual(self.a.SERVICES[code]["price_kobo"], 499900, code)
            self.assertEqual(self.a.SERVICES[code]["days"], 7)
        self.assertEqual(self.a.SERVICES["all_access"]["price_kobo"],
                         399900)

    def test_single_service_grant_status_and_parallel_stacking(self):
        self._student("s1", "Adaeze Bello")
        now = datetime(2027, 1, 1, tzinfo=timezone.utc)
        granted = self.a.grant_bundle(
            "s1", "paystack", "ref-1", now=now, service_code="jamb_test")
        self.assertTrue(granted["granted"])
        self.assertEqual(granted["service_code"], "jamb_test")
        # One service is not the bundle.
        self.assertFalse(granted["active"])
        self.assertFalse(self.a.has_bundle("s1", now=now))
        self.assertTrue(self.a.has_service("s1", "jamb_test", now=now))
        self.assertFalse(self.a.has_service("s1", "waec_test", now=now))
        self.assertFalse(self.a.has_service("s1", "all_access", now=now))
        self.assertTrue(self.a.has_service(
            "s1", "jamb_test", now=now + timedelta(days=6)))
        self.assertFalse(self.a.has_service(
            "s1", "jamb_test", now=now + timedelta(days=8)))
        services = granted["services"]
        self.assertEqual(set(services), set(self.a.SERVICES))
        self.assertTrue(services["jamb_test"]["active"])
        self.assertEqual(services["jamb_test"]["price_kobo"], 499900)
        self.assertEqual(services["jamb_test"]["expires_at"],
                         (now + timedelta(days=7)).isoformat())
        self.assertFalse(services["waec_test"]["active"])
        self.assertIsNone(services["waec_test"]["expires_at"])
        self.assertFalse(services["all_access"]["active"])
        self.assertEqual(services["all_access"]["price_kobo"], 399900)
        self.assertEqual(granted["entitlements"][0]["service_code"],
                         "jamb_test")
        # Replay same ref+service is idempotent; same ref, another
        # service is a separate grant running in parallel (not queued).
        replay = self.a.grant_bundle(
            "s1", "paystack", "ref-1", now=now, service_code="jamb_test")
        self.assertFalse(replay["granted"])
        self.assertEqual(len(replay["entitlements"]), 1)
        parallel = self.a.grant_bundle(
            "s1", "paystack", "ref-1", now=now, service_code="waec_test")
        self.assertTrue(parallel["granted"])
        self.assertEqual(parallel["granted_starts_at"], now.isoformat())
        self.assertEqual(parallel["services"]["waec_test"]["expires_at"],
                         (now + timedelta(days=7)).isoformat())
        # Re-buying the same service stacks after its current expiry.
        stacked = self.a.grant_bundle(
            "s1", "paystack", "ref-2", now=now, service_code="jamb_test")
        self.assertEqual(stacked["granted_starts_at"],
                         (now + timedelta(days=7)).isoformat())
        self.assertEqual(stacked["services"]["jamb_test"]["expires_at"],
                         (now + timedelta(days=14)).isoformat())
        self.assertTrue(self.a.has_service(
            "s1", "jamb_test", now=now + timedelta(days=13)))
        with self.assertRaises(self.a.AdvancedError):
            self.a.grant_bundle("s1", "paystack", "ref-3", now=now,
                                service_code="tutoring")
        with self.assertRaises(self.a.AdvancedError):
            self.a.has_service("s1", "tutoring", now=now)

    def test_all_access_covers_every_service_and_upgrade_is_immediate(self):
        self._student("s1", "Adaeze Bello")
        now = datetime(2027, 1, 1, tzinfo=timezone.utc)
        self.a.grant_bundle("s1", "paystack", "ref-1", now=now,
                            service_code="jamb_test")
        # Upgrading to all_access starts now, not after jamb_test ends.
        upgraded = self.a.grant_bundle("s1", "paystack", "ref-2", now=now)
        self.assertEqual(upgraded["service_code"], "all_access")
        self.assertEqual(upgraded["granted_starts_at"], now.isoformat())
        self.assertTrue(upgraded["active"])
        self.assertTrue(self.a.has_bundle("s1", now=now))
        for code in self.a.SERVICES:
            # All-Access covers national services; international separate.
            expected = not code.endswith("_test") or code == "jamb_test"
            self.assertEqual(self.a.has_service("s1", code, now=now), expected, code)
            self.assertEqual(upgraded["services"][code]["active"], expected, code)
        # A service bought while all_access covers it queues after the
        # bundle expiry instead of overlapping it.
        queued = self.a.grant_bundle(
            "s1", "paystack", "ref-3", now=now, service_code="exam_plan")
        self.assertEqual(queued["granted_starts_at"],
                         (now + timedelta(days=7)).isoformat())
        self.assertTrue(self.a.has_service(
            "s1", "exam_plan", now=now + timedelta(days=13)))
        self.assertFalse(self.a.has_service(
            "s1", "waec_test", now=now + timedelta(days=8)))

    def test_redeem_free_week_for_one_service(self):
        self._student("s1", "Adaeze Bello")
        self.g._mem["profiles"]["s1"]["free_week_credits"] = 2
        now = datetime(2027, 1, 1, tzinfo=timezone.utc)
        # Unknown service must not consume the credit.
        with self.assertRaises(self.a.AdvancedError):
            self.a.redeem_free_week("s1", now=now, service_code="nope")
        self.assertEqual(self.a.bundle_status("s1", now=now)
                         ["free_week_credits"], 2)
        redeemed = self.a.redeem_free_week(
            "s1", now=now, service_code="study_partners")
        self.assertTrue(redeemed["redeemed"])
        self.assertEqual(redeemed["service_code"], "study_partners")
        self.assertEqual(redeemed["free_week_credits"], 1)
        self.assertFalse(redeemed["active"])  # not all_access
        self.assertTrue(self.a.has_service(
            "s1", "study_partners", now=now))
        self.assertFalse(self.a.has_bundle("s1", now=now))
        # Default redemption is all_access.
        bundle = self.a.redeem_free_week("s1", now=now)
        self.assertEqual(bundle["service_code"], "all_access")
        self.assertTrue(bundle["active"])
        self.assertEqual(bundle["free_week_credits"], 0)

    # --- country pricing ---------------------------------------------------------------
    def test_pricing_table_and_price_for(self):
        expected = {  # country: (currency, per-service, all-access)
            "NG": ("NGN", 1999, 3999), "GH": ("GHS", 20, 40),
            "SL": ("SLE", 4, 8), "LR": ("LRD", 240, 480),
            "GM": ("GMD", 100, 200)}
        self.assertEqual(set(self.a.PRICING), set(expected))
        for country, (currency, amount, bundle) in expected.items():
            self.assertEqual(self.a.PRICING[country]["currency"], currency)
            self.assertEqual(self.a.PRICING[country]["amount"], amount)
            self.assertEqual(self.a.PRICING[country]["minor_units"],
                             amount * 100)
            one = self.a.price_for(country, "jamb_test")
            exam = 4999 if country == "NG" else amount * 2.5
            self.assertEqual(
                (one["currency"], one["amount"], one["minor_units"]),
                (currency, exam, int(exam * 100)))
            self.assertFalse(one["floor_applied"])
            all_access = self.a.price_for(country, "all_access")
            self.assertEqual(
                (all_access["amount"], all_access["minor_units"]),
                (bundle, bundle * 100))
        # Case-insensitive country; unknown country falls back to NG.
        self.assertEqual(self.a.price_for("gh", "exam_plan")["amount"], 20)
        unknown = self.a.price_for("XX", "exam_plan")
        self.assertEqual((unknown["country"], unknown["currency"],
                          unknown["amount"]), ("NG", "NGN", 1999))
        with self.assertRaises(self.a.AdvancedError):
            self.a.price_for("NG", "tutoring")

    def test_pricing_env_override_and_floor(self):
        # Raising a price works; lowering below the NGN 1,999-equivalent
        # floor (the PRICING amount) is clamped back up to it.
        override = {"GH": {"currency": "GHS", "amount": 25},
                    "NG": 1500, "SL": {"amount": 1}}
        with mock.patch.dict(os.environ, {
                "THINKTANK_PRICING_JSON": json.dumps(override)}):
            gh = self.a.price_for("GH", "jamb_test")
            self.assertEqual((gh["amount"], gh["minor_units"]), (62.5, 6250))
            self.assertEqual(
                self.a.price_for("GH", "all_access")["amount"], 50)
            ng = self.a.price_for("NG", "jamb_test")
            self.assertEqual(ng["amount"], 4999)
            self.assertTrue(ng["floor_applied"])
            sl = self.a.price_for("SL", "all_access")
            self.assertEqual(sl["amount"], 8)  # floor 4, doubled
            self.assertTrue(sl["floor_applied"])
            # Untouched countries keep table pricing.
            self.assertEqual(self.a.price_for("GM", "jamb_test")["amount"],
                             250)
        # A new country needs an NGN rate so the floor can be enforced:
        # 100 units at NGN 10/unit is below NGN 1,999, so it clamps.
        with mock.patch.dict(os.environ, {"THINKTANK_PRICING_JSON":
                json.dumps({"KE": {"currency": "KES", "amount": 100,
                                   "ngn_per_unit": 10}})}):
            ke = self.a.price_for("KE", "jamb_test")
            self.assertEqual((ke["currency"], ke["amount"]), ("KES", 499.75))
            self.assertTrue(ke["floor_applied"])
        # Invalid overrides fail loudly instead of undercharging.
        for bad in ("not json", json.dumps({"KE": {"currency": "KES",
                                                   "amount": 100}}),
                    json.dumps({"GH": {"currency": "USD", "amount": 5}}),
                    json.dumps({"GH": {"amount": -1}})):
            with mock.patch.dict(os.environ,
                                 {"THINKTANK_PRICING_JSON": bad}):
                with self.assertRaises(self.a.AdvancedError):
                    self.a.price_for("GH", "jamb_test")

    # --- global leaderboard ---------------------------------------------------------
    def test_global_leaderboard(self):
        self._student("s1", "Adaeze Bello", subjects=["biology"])
        self._student("s2", "Chidi Okafor", subjects=["biology"])
        self._student("s3", "Fatima Sani", subjects=["chemistry"])
        today = self.g.today()
        # s1: 3 biology passes (subject champion), recent XP.
        for score in (9, 8, 10):
            self._attempt("s1", score, subject="biology")
        # s2: 2 biology passes only - below the champion minimum.
        for score in (10, 10):
            self._attempt("s2", score, subject="biology")
        # s3: chemistry, 1 pass + 2 fails, plus old XP (not weekly).
        self._attempt("s3", 6, subject="chemistry", days_ago=30)
        self._attempt("s3", 2, subject="chemistry", days_ago=30)
        self._attempt("s3", 3, subject="chemistry", days_ago=30)
        self.g.award_xp("s3", "daily_activity",
                        (today - timedelta(days=30)).isoformat(), 500,
                        on=today - timedelta(days=30))
        self.g.record_daily_activity("s1")  # streak + weekly XP
        board = self.a.global_leaderboard("s2")
        entries = board["entries"]
        self.assertEqual(entries[0]["student_id"], "s3")  # most XP overall
        self.assertEqual(board["your_rank"],
                         next(e["rank"] for e in entries if e["is_you"]))
        by_id = {e["student_id"]: e for e in entries}
        self.assertEqual(by_id["s1"]["pass_percent"], 100.0)
        self.assertEqual(by_id["s1"]["failure_rate"], 0.0)
        self.assertEqual(by_id["s1"]["streak"], 1)
        self.assertAlmostEqual(by_id["s3"]["pass_percent"], 33.3)
        self.assertAlmostEqual(by_id["s3"]["failure_rate"], 66.7)
        self.assertIsNone(by_id["s1"]["display_name"])  # privacy default
        # Weekly champions: only XP from the last 7 days.
        weekly = {c["student_id"]: c for c in board["weekly_champions"]}
        self.assertIn("s1", weekly)
        self.assertNotIn("s3", weekly)
        self.assertGreater(weekly["s1"]["xp_last_7_days"], 0)
        # Subject kings/queens: best pass % with >=3 attempts.
        champions = {c["subject_slug"]: c
                     for c in board["subject_kings_queens"]}
        self.assertEqual(champions["biology"]["champion"]["student_id"],
                         "s1")
        self.assertEqual(champions["biology"]["champion"]["attempts"], 3)
        self.assertEqual(champions["chemistry"]["champion"]["student_id"],
                         "s3")
        self.assertIsNone(champions["physics"]["champion"])

    def test_global_leaderboard_empty_student(self):
        self._student("s1", "Adaeze Bello")
        board = self.a.global_leaderboard("s1")
        self.assertEqual(board["your_rank"], 1)
        self.assertIsNone(board["you"]["pass_percent"])
        self.assertEqual(board["weekly_champions"], [])

    # --- migration ------------------------------------------------------------------
    def test_migration_029_shape(self):
        sql = (Path(__file__).parent / "migrations"
               / "029_advanced_bundle.sql").read_text(encoding="utf-8")
        for table in ("student_subjects", "study_partner_requests",
                      "partner_messages", "student_exam_plans",
                      "bundle_entitlements"):
            self.assertIn("CREATE TABLE IF NOT EXISTS " + table, sql)
        self.assertIn(
            "UNIQUE (student_id, source, source_ref, service_code)", sql)
        self.assertIn("service_code TEXT NOT NULL DEFAULT 'all_access'",
                      sql)
        sql += open("migrations/037_exam_sections.sql").read()
        for code in self.a.SERVICES:
            self.assertIn("'{}'".format(code), sql)
        self.assertIn("product_code", sql)
        self.assertIn("ALTER COLUMN topic_id DROP NOT NULL", sql)
        self.assertIn("to_regclass('public.payment_transactions')", sql)
        self.assertIn("learnwise_app", sql)
        for message_id in self.a._ENCOURAGEMENT:
            self.assertIn("'{}'".format(message_id), sql)
        for slug in self.a.SUBJECT_SLUGS[:6]:
            self.assertIn("'{}'".format(slug), sql)


if __name__ == "__main__":
    unittest.main()
