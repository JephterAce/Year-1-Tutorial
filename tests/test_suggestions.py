import os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "sug.db"))
for k, v in {"BOT_TOKEN": "test", "PAYSTACK_SECRET_KEY": "sk_test", "TG_WEBHOOK_SECRET": "s",
             "ADMIN_IDS": "999", "GROUP_ID": "-1001", "CHANNEL_ID": "-1002",
             "GROUP_ID_FUNZONE": "-100999"}.items():
    os.environ.setdefault(k, v)
class FakeResp:
    def __init__(self, p): self._p = p
    def json(self): return self._p
with mock.patch("requests.post", return_value=FakeResp({"ok": True, "result": {"username": "testbot"}})):
    import app

class SuggestionTest(unittest.TestCase):
    def setUp(self):
        for t in ("suggestions", "subs", "users", "meta"):
            app.db(f"DELETE FROM {t}")
        self.sent = []
        self._send = app.send
        app.send = lambda chat, text, markup=None, html_mode=True: self.sent.append((chat, text, markup)) or True
    def tearDown(self):
        app.send = self._send
        app._suggest_state.clear()

    def test_save_and_similar(self):
        app.grant(1, 30, level=2)
        self.assertTrue(app.save_suggestion(1, "Topic", "BIO101 cell division stages"))
        self.assertTrue(app.save_suggestion(2, "Topic", "Please add BIO 101 mitosis"))
        r = app.db("SELECT * FROM suggestions WHERE tg_id=1", (), "one")
        self.assertEqual((r["level"], r["category"], r["status"]), (2, "Topic", "new"))
        self.assertIn("1 other student", self.sent[-1][1])

    def test_dedup_rate_and_validation(self):
        self.assertTrue(app.save_suggestion(1, "Course", "Genetics course"))
        self.assertFalse(app.save_suggestion(1, "Course", "genetics course!"))  # dup norm
        self.assertFalse(app.save_suggestion(1, "Other", "see www.example.com"))
        self.assertFalse(app.save_suggestion(1, "Other", "x"))
        for i in range(4):
            self.assertTrue(app.save_suggestion(1, "Topic", f"unique topic number {i} ecology"))
        self.assertFalse(app.save_suggestion(1, "Topic", "one topic too many today"))

    def test_flow_category_callback(self):
        app.do_suggest(5)
        self.assertIn("sug:Course", str(self.sent[-1][2]))
        app.on_callback({"id": "1", "from": {"id": 5, "first_name": "A"}, "data": "sug:Practical"})
        self.assertEqual(app._suggest_state[5], "Practical")
        app.on_message({"chat": {"type": "private"}, "from": {"id": 5, "first_name": "A"},
                        "text": "Herbarium pressing practical"})
        self.assertEqual(app.db("SELECT category FROM suggestions WHERE tg_id=5", (), "one")["category"],
                         "Practical")

    def test_direct_command_and_button(self):
        app.on_message({"chat": {"type": "private"}, "from": {"id": 6, "first_name": "B"},
                        "text": "/suggest CHM201 titration calculations"})
        self.assertEqual(app.db("SELECT COUNT(*) c FROM suggestions", (), "one")["c"], 1)
        app.on_message({"chat": {"type": "private"}, "from": {"id": 6, "first_name": "B"},
                        "text": app.SUGGEST_BTN})
        self.assertIn("choose the type", self.sent[-1][1])

    def test_report_ranked_and_admin(self):
        for uid, txt in [(1, "BIO101 cell division"), (2, "BIO101 mitosis please"),
                         (3, "herbarium practical"), (1, "ecology field methods")]:
            app.save_suggestion(uid, "Topic", txt)
        rep = app.suggestions_report("all")
        self.assertIn("Total: <b>4</b>", rep)
        self.assertLess(rep.index("BIO101"), rep.index("herbarium"))
        self.assertIn("2 student(s)", rep)
        app.do_suggestions(999, "done")
        self.assertEqual(app.db("SELECT COUNT(*) c FROM suggestions WHERE status='new'", (), "one")["c"], 0)
        self.assertIn(b"BIO101", app.suggestions_csv())

    def test_notice_cadence_and_copy(self):
        for gid in ("-2001", "-2002"):
            pass
        app.PACKAGES[1]["group_id"] = "-2001"; app.PACKAGES[5]["group_id"] = "-2005"
        self.assertTrue(app.suggestion_notice_job())
        chats = {c for c, _, _ in self.sent}
        self.assertIn("-2001", chats); self.assertNotIn("-2005", chats)  # Fun Zone bot-only, no group
        self.assertFalse(app.suggestion_notice_job())  # within 3 days
        for txt in app.SUGGEST_NOTICES:
            self.assertIn("/suggest", txt)
            self.assertTrue(all(ord(c) < 0x2500 for c in txt))  # no emojis

    def test_perks_includes_suggestion(self):
        self.assertIn("Suggestion Box", app.perks_text())

if __name__ == "__main__":
    unittest.main()

class SuggestionNotifyTest(SuggestionTest):
    def test_admin_copy_and_channel_and_digest(self):
        app.ADMIN_IDS.add(999)
        app.SUGGESTIONS_CHANNEL_ID = "-3000"
        try:
            app.save_suggestion(7, "Topic", "BIO101 osmosis")
            chats = [c for c, _, _ in self.sent]
            self.assertIn(999, chats)       # instant admin copy
            self.assertIn("-3000", chats)   # channel mirror
            self.sent.clear()
            self.assertTrue(app.suggestions_daily_digest())
            self.assertIn(999, [c for c, _, _ in self.sent])
            app.do_suggestions(999, "done")
            self.assertFalse(app.suggestions_daily_digest())  # nothing new
        finally:
            app.SUGGESTIONS_CHANNEL_ID = ""
    def test_no_channel_noop(self):
        app.SUGGESTIONS_CHANNEL_ID = ""
        self.assertTrue(app.save_suggestion(8, "Other", "more past questions"))
