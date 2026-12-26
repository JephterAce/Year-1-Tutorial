import os
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock


class GamificationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.pop("DATABASE_URL", None)
        from app import app
        cls.client = app.test_client()

    def setUp(self):
        os.environ.pop("DATABASE_URL", None)
        import gamification
        import test_centre
        gamification.reset_memory()
        test_centre._memory.clear()
        self.g = gamification

    def _attempt(self, student, score, total, exam="JAMB",
                 subject="biology", days_ago=0):
        import test_centre
        import uuid
        from datetime import datetime, timezone
        aid = str(uuid.uuid4())
        when = datetime.now(timezone.utc) - timedelta(days=days_ago)
        test_centre._memory[aid] = {
            "id": aid, "student_id": student, "kind": "exam", "exam": exam,
            "subject_slug": subject, "class_level": None, "year_style": None,
            "question_ids": [], "answers": {}, "violations": 0,
            "status": "submitted", "score": score, "total": total,
            "started_at": when, "deadline_at": when, "submitted_at": when}
        return aid

    def test_levels(self):
        self.assertEqual(self.g.level_for_xp(0)["level"], 1)
        self.assertEqual(self.g.level_for_xp(99)["level"], 1)
        self.assertEqual(self.g.level_for_xp(100)["level"], 2)
        self.assertEqual(self.g.level_for_xp(400)["level"], 3)
        self.assertEqual(self.g.initials("Adaeze Bello"), "A. B.")
        self.assertEqual(self.g.initials(""), "S.")

    def test_xp_from_attempts_idempotent_and_badges(self):
        self._attempt("s1", 10, 10)          # 100+20+30 perfect = 150
        self._attempt("s1", 5, 10)           # 50+20 = 70
        s = self.g.summary("s1", "Adaeze Bello", "SS2")
        self.assertEqual(s["xp"], 220)
        self.assertEqual(s["level"], 2)
        again = self.g.summary("s1", "Adaeze Bello", "SS2")
        self.assertEqual(again["xp"], 220)   # no double award on re-sync
        earned = {b["id"] for b in s["badges"] if b["earned"]}
        self.assertIn("first_test", earned)
        self.assertIn("perfect_score", earned)
        self.assertNotIn("tests_10", earned)

    def test_streak_and_daily_activity_xp_once(self):
        for days_ago in (2, 1):
            self.g.award_xp("s1", "daily_activity",
                            (self.g.today() - timedelta(days=days_ago)).isoformat(),
                            5, on=self.g.today() - timedelta(days=days_ago))
        r = self.g.record_daily_activity("s1")
        self.assertEqual(r["xp_awarded"], 5)
        self.assertEqual(r["streak"]["current_streak"], 3)
        self.assertTrue(r["streak"]["active_today"])
        r2 = self.g.record_daily_activity("s1")
        self.assertEqual(r2["xp_awarded"], 0)
        self.assertTrue(r2["already_recorded"])

    def test_leaderboard_privacy_and_class_scope(self):
        self._attempt("s1", 10, 10)
        self._attempt("s2", 5, 10)
        self.g.ensure_profile("s1", "Adaeze Bello", "SS2")
        self.g.ensure_profile("s2", "Chidi Okafor", "SS2")
        self.g.ensure_profile("s3", "Fatima Sani", "SS1")
        board = self.g.leaderboard("s2", "overall")
        self.assertEqual(board["entries"][0]["initials"], "A. B.")
        self.assertIsNone(board["entries"][0]["display_name"])  # default private
        self.assertEqual(board["your_rank"], 2)
        self.g.set_leaderboard_opt_in("s1", True)
        board = self.g.leaderboard("s2", "overall")
        self.assertEqual(board["entries"][0]["display_name"], "Adaeze Bello")
        self.assertNotIn("email", str(board))
        cls_board = self.g.leaderboard("s1", "class")
        self.assertEqual(cls_board["class_level"], "SS2")
        self.assertTrue(all(e["class_level"] == "SS2"
                            for e in cls_board["entries"]))

    def test_daily_challenge_seeded_marked_once(self):
        ids_today = self.g.daily_question_ids()
        self.assertEqual(len(ids_today), 10)
        self.assertEqual(ids_today, self.g.daily_question_ids())  # stable
        self.assertNotEqual(ids_today, self.g.daily_question_ids(
            self.g.today() + timedelta(days=1)))                  # rotates
        got = self.g.get_daily_challenge("s1", "Adaeze Bello", "SS2")
        self.assertEqual(len(got["questions"]), 10)
        self.assertNotIn("answer_index", str(got["questions"]))
        import test_centre
        by_id = {q["id"]: q for q in test_centre.exam_questions()}
        answers = {qid: by_id[qid]["answer_index"] for qid in ids_today}
        result = self.g.submit_daily_challenge("s1", answers)
        self.assertEqual(result["score"], 10)
        self.assertEqual(result["xp_awarded"], 150)
        again = self.g.submit_daily_challenge("s1", answers)
        self.assertTrue(again["already_submitted"])
        self.assertEqual(again["xp_awarded"], 0)
        self.assertEqual(self.g.total_xp("s1"), 150)

    def test_battle_flow_winner_and_xp(self):
        battle = self.g.create_battle("s1", exam="JAMB",
                                      subject_slug="biology",
                                      display_name="Adaeze Bello",
                                      class_level="SS2")
        self.assertEqual(battle["status"], "waiting")
        self.assertEqual(len(battle["questions"]), 10)
        self.assertNotIn("answer_index", str(battle["questions"]))
        with self.assertRaises(self.g.GamificationError):
            self.g.submit_battle("s1", battle["battle_id"], {})
        joined = self.g.join_battle("s2", battle["code"].lower(),
                                    "Chidi Okafor", "SS2")
        self.assertEqual(joined["status"], "active")
        self.assertEqual([q["id"] for q in joined["questions"]],
                         [q["id"] for q in battle["questions"]])
        with self.assertRaises(self.g.GamificationError):
            self.g.join_battle("s3", battle["code"])
        import test_centre
        by_id = {q["id"]: q for q in test_centre.exam_questions()}
        right = {q["id"]: by_id[q["id"]]["answer_index"]
                 for q in battle["questions"]}
        wrong = {q["id"]: (by_id[q["id"]]["answer_index"] + 1) % 4
                 for q in battle["questions"]}
        first = self.g.submit_battle("s1", battle["battle_id"], right)
        self.assertEqual(first["status"], "active")
        self.assertIsNone(first["opponent_score"])  # hidden until both play
        with self.assertRaises(self.g.GamificationError):
            self.g.submit_battle("s1", battle["battle_id"], right)
        final = self.g.submit_battle("s2", battle["battle_id"], wrong)
        self.assertEqual(final["status"], "finished")
        self.assertEqual(final["winner"], "opponent")
        self.assertEqual(final["your_score"], 0)
        self.assertEqual(final["opponent_score"], 10)
        self.assertEqual(final["xp_awarded"], 20)       # loser participation
        self.assertEqual(self.g.total_xp("s1"), 100)    # winner
        self.assertEqual(self.g.total_xp("s2"), 20)

    def test_battle_draw(self):
        battle = self.g.create_battle("s1")
        self.g.join_battle("s2", battle["code"])
        self.g.submit_battle("s1", battle["battle_id"], {})
        final = self.g.submit_battle("s2", battle["battle_id"], {})
        self.assertEqual(final["winner"], "draw")
        self.assertEqual(self.g.total_xp("s1"), 40)
        self.assertEqual(self.g.total_xp("s2"), 40)

    def test_countdowns_and_predicted(self):
        with mock.patch.dict(os.environ, {"JAMB_EXAM_DATE": "2027-04-20"}):
            cds = {c["exam"]: c for c in self.g.countdowns(date(2026, 12, 22))}
        self.assertEqual(cds["JAMB"]["source"], "configured")
        self.assertEqual(cds["JAMB"]["days_remaining"],
                         (date(2027, 4, 20) - date(2026, 12, 22)).days)
        self.assertEqual(cds["WAEC"]["source"], "estimated_default")
        self.assertIn("Estimated", cds["WAEC"]["label"])
        empty = self.g.predicted_scores("nobody")
        self.assertIsNone(empty["JAMB"]["predicted"])
        self._attempt("s1", 8, 10, exam="JAMB")
        self._attempt("s1", 6, 10, exam="JAMB")
        self._attempt("s1", 15, 20, exam="WAEC")
        pred = self.g.predicted_scores("s1")
        self.assertTrue(260 <= pred["JAMB"]["predicted"] <= 300)
        self.assertEqual(pred["JAMB"]["predicted_out_of"], 400)
        self.assertEqual(pred["WAEC"]["predicted"], "A1")

    def test_referral_claim_once_both_credited(self):
        referrer = self.g.ensure_profile("s1", "Adaeze Bello", "SS2")
        code = referrer["referral_code"]
        self.assertTrue(code.startswith("TT-"))
        with self.assertRaises(self.g.GamificationError):
            self.g.claim_referral("s1", code)          # own code
        with self.assertRaises(self.g.GamificationError):
            self.g.claim_referral("s2", "TT-NOPE99")   # unknown
        result = self.g.claim_referral("s2", code.lower(), "Chidi Okafor", "SS2")
        self.assertEqual(result["free_week_credits"], 1)
        self.assertEqual(
            self.g.ensure_profile("s1")["free_week_credits"], 1)
        with self.assertRaises(self.g.GamificationError):
            self.g.claim_referral("s2", code)          # second claim

    def test_routes_demo_mode(self):
        r = self.client.get("/api/v1/gamification/summary")
        self.assertEqual(r.status_code, 200, r.data)
        data = r.get_json()
        for key in ("xp", "level", "streak", "badges", "countdowns",
                    "predicted_scores", "referral_code", "free_week_credits"):
            self.assertIn(key, data)
        r = self.client.get("/api/v1/gamification/daily-challenge")
        self.assertEqual(len(r.get_json()["questions"]), 10)
        r = self.client.post("/api/v1/gamification/daily-challenge/submit",
                             json={"answers": {}})
        self.assertEqual(r.get_json()["score"], 0)
        self.assertEqual(r.get_json()["xp_awarded"], 20)
        r = self.client.post("/api/v1/gamification/battles",
                             json={"exam": "WAEC", "subject_slug": "physics"})
        self.assertEqual(r.status_code, 201, r.data)
        self.assertTrue(r.get_json()["code"])
        r = self.client.get("/api/v1/gamification/leaderboard?scope=class")
        self.assertEqual(r.status_code, 200)
        r = self.client.post("/api/v1/gamification/referral/claim",
                             json={"code": "TT-NOPE99"})
        self.assertEqual(r.status_code, 404)

    def test_migration_027_shape(self):
        sql = (Path(__file__).parent / "migrations"
               / "027_gamification.sql").read_text()
        for table in ("gamification_profiles", "xp_events", "daily_activity",
                      "daily_challenge_attempts", "battles",
                      "exam_countdown_config"):
            self.assertIn("CREATE TABLE IF NOT EXISTS " + table, sql)
        self.assertIn("leaderboard_opt_in BOOLEAN NOT NULL DEFAULT false", sql)
        self.assertIn("UNIQUE (student_id, source, source_ref)", sql)
        self.assertIn("learnwise_app", sql)


if __name__ == "__main__":
    unittest.main()
