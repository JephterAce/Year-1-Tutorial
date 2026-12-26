import unittest

from refinery import MENU, PACKAGES, parse_command


class RefineryParseTests(unittest.TestCase):
    def test_grant_plain_english(self):
        p = parse_command("give free access to ada@example.com for 30 days")
        self.assertEqual(p["action"], "grant")
        self.assertEqual(p["email"], "ada@example.com")
        self.assertEqual(p["days"], 30)

    def test_grant_package_and_class(self):
        p = parse_command("grant SS2 podcast to bola@example.com")
        self.assertEqual(p["action"], "grant")
        self.assertEqual(p["package"], "class_podcast")
        self.assertEqual(p["class_level"], "SS2")

    def test_semester_days(self):
        self.assertEqual(parse_command("give access for a semester")["days"], 120)

    def test_revoke_expiring_stats_members(self):
        self.assertEqual(parse_command("remove access from ada")["action"], "revoke")
        self.assertEqual(parse_command("who expires soon")["action"], "expiring")
        self.assertEqual(parse_command("how much money have we made")["action"], "stats")
        self.assertEqual(parse_command("how many students")["action"], "members")

    def test_broadcast_suggestions_export_find(self):
        self.assertEqual(parse_command("message students")["action"], "broadcast")
        self.assertEqual(parse_command("show suggestions")["action"], "suggestions")
        self.assertEqual(parse_command("export database")["action"], "export")
        self.assertEqual(parse_command("find ada@example.com")["action"], "find")

    def test_unknown_is_menu_never_dead_end(self):
        self.assertEqual(parse_command("hello there")["action"], "menu")
        self.assertEqual(parse_command("")["action"], "menu")
        self.assertEqual(parse_command("refinery")["action"], "menu")

    def test_menu_covers_all_admin_options(self):
        actions = {m["action"] for m in MENU}
        self.assertEqual(actions, {"grant", "revoke", "find", "stats",
                                   "members", "expiring", "broadcast",
                                   "suggestions", "export"})
        self.assertIn("all_access", PACKAGES)


if __name__ == "__main__":
    unittest.main()
