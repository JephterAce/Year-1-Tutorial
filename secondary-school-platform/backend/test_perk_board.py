import pathlib, unittest
from datetime import date, timedelta
from perk_board import (PERKS, PARENT_WELCOME_TOUR, board,
                        daily_reminder, perks_for, tour_payload,
                        PerkError, record_tap)
from help_bot import answer
ROOT = pathlib.Path(__file__).resolve().parent.parent
REQUIRED = {"my_ai_twin", "my_space", "fun_zone", "side_hustle",
            "refinery", "parent_section", "notifications",
            "write_admin", "test_driller", "search_bank", "updates",
            "suggestions", "tech_level"}

class T(unittest.TestCase):
    def test_every_perk_on_board_both_views(self):
        self.assertTrue(REQUIRED <= {p["id"] for p in PERKS})
        student = {p["id"] for p in board("student")["perks"]}
        parent = {p["id"] for p in board("parent")["perks"]}
        self.assertTrue(REQUIRED - {"write_admin"} <= student)
        self.assertTrue(REQUIRED - {"my_space", "side_hustle",
                                    "search_bank"} <= parent)
        for p in board("student")["perks"] + board("parent")["perks"]:
            self.assertTrue(p["plain"] and p["href"])
            self.assertEqual(p["video"]["status"], "being_prepared")
            self.assertIn("being prepared", p["video"]["note"])
            self.assertTrue(p["video"]["script"])
            self.assertTrue(p["teach_steps"])

    def test_parent_welcome_tour_first_entry(self):
        tour = tour_payload("parent", "beginner")
        text = " ".join(s["title"] + " " + s["say"] for s in tour["steps"])
        for needle in ("Welcome, parent", "FREE live AI Twin",
                       "best photo", "deeper weekly report is free",
                       "check your email", "Parent Pay", "₦1,999",
                       "₦3,999", "Chat only your own child",
                       "red number", "Write Admin", "Refinery",
                       "Beginner, Intermediate or Expert",
                       "Step 1 of"):
            self.assertIn(needle, text)
        self.assertEqual(len(PARENT_WELCOME_TOUR), 8)
        for aud in ("student", "parent"):
            t = tour_payload(aud, "beginner")
            self.assertLessEqual(len(t["steps"]), 8)
            self.assertTrue(t["compulsory"])
            self.assertFalse(t["can_skip"])
            self.assertEqual(t["about_minutes"], 2)
            self.assertIn("Next, Next, Next", t["instruction"])
        js = (ROOT / "frontend/perk-board.js").read_text()
        self.assertNotIn("Skip for now", js)
        self.assertIn("Next, Next, Next", js)
        b = board("parent", "beginner")
        self.assertTrue(b["tour_state"]["show_first_entry"])
        self.assertEqual(b["teach_me_label"], "Teach me")

    def test_tech_levels_plain_always(self):
        for level in ("beginner", "intermediate", "expert"):
            b = board("parent", level)
            self.assertTrue(b["guidance"]["plain_terms"])
        beginner = board("student", "beginner")["perks"][0]
        expert = board("student", "expert")["perks"][0]
        self.assertGreater(len(beginner["teach_steps"]),
                           len(expert["teach_steps"]))
        with self.assertRaises(Exception):
            board("student", "pro")

    def test_daily_reminder_never_repeats(self):
        used, seen = [], []
        day = date(2027, 1, 1)
        for i in range(40):
            pick = daily_reminder("parent", "beginner",
                                  day + timedelta(days=i), used)
            if pick.get("finished"):
                break
            self.assertNotIn(pick["script_id"], seen)
            seen.append(pick["script_id"]); used.append(pick["script_id"])
        total = sum(len(p["reminders"]) for p in perks_for("parent"))
        self.assertEqual(len(seen), total)
        self.assertTrue(daily_reminder("parent", "beginner", day,
                                       used)["finished"])
        scripts = [r for p in PERKS for r in p["reminders"]]
        self.assertEqual(len(scripts), len(set(scripts)))

    def test_no_ambiguous_or_still_wording(self):
        text = str(PERKS) + str(PARENT_WELCOME_TOUR)
        self.assertNotIn("twin is still", text.lower())
        self.assertIn("not moving yet", text)
        self.assertIn("Out of sight is out of mind",
                      board("student")["note"])

    def test_help_bot_teaches_board(self):
        for q in ("teach me everything", "search bank",
                  "school updates", "tech level beginner",
                  "notification bell red number"):
            self.assertTrue(answer(q)["reply"])
        self.assertIn("Teach me", answer("show me everything")["reply"])
        self.assertIn("welcome tour",
                      answer("show me everything")["reply"])

    def test_frontend_first_interface_and_migration(self):
        index = (ROOT / "frontend/index.html").read_text()
        parents = (ROOT / "frontend/parents.html").read_text()
        self.assertIn('id="perkBoard"', index)
        self.assertLess(index.index('id="perkBoard"'),
                        index.index("Side Hustle:</b> earn"))
        self.assertIn('perkBoardStudent("perkBoard")', index)
        self.assertIn('id="perkBoard"', parents)
        self.assertLess(parents.index('id="perkBoard"'),
                        parents.index('id="notifications"'))
        self.assertIn("perkBoardParent('perkBoard',code)", parents)
        mig = (ROOT / "backend/migrations/050_perk_teaching.sql"
               ).read_text()
        for table in ("perk_tour_progress", "perk_taps",
                      "perk_reminder_history", "perk_reminder_queue"):
            self.assertIn(table, mig)
        app = (ROOT / "backend/app.py").read_text()
        for route in ("/api/v1/perk-board", "/api/v1/parents/perk-board",
                      "/api/v1/perk-board/tour-complete",
                      "/api/v1/perk-board/tap",
                      "/api/v1/admin/perk-reminders/queue"):
            self.assertIn(route, app)
        cr = (ROOT / "backend/control_room.py").read_text()
        self.assertIn("perk_teaching", cr)

    def test_unknown_perk_rejected(self):
        with self.assertRaises(PerkError):
            record_tap(None, "student", "s1", "nope")

if __name__ == "__main__":
    unittest.main()
