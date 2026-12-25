"""Guided admin simplification tests: wizard, plain English, guided menus."""
import os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "adm.db"))
for k, v in {"BOT_TOKEN": "test", "PAYSTACK_SECRET_KEY": "sk_test", "TG_WEBHOOK_SECRET": "s",
             "ADMIN_IDS": "999", "GROUP_ID": "-1001", "CHANNEL_ID": "-1002",
             "GROUP_ID_FUNZONE": "-100999"}.items():
    os.environ.setdefault(k, v)
class FakeResp:
    def __init__(self, p): self._p = p
    def json(self): return self._p
with mock.patch("requests.post", return_value=FakeResp({"ok": True, "result": {"username": "testbot"}})):
    import app

ADMIN = 999

def msg(uid, text, **extra):
    m = {"chat": {"type": "private"}, "from": {"id": uid, "first_name": "E"}, "text": text}
    m.update(extra); return m

class AdminWizardTest(unittest.TestCase):
    def setUp(self):
        for t in ("subs", "users", "emails", "payments", "suggestions", "meta"):
            app.db(f"DELETE FROM {t}")
        app._admin_state.clear()
        self.sent = []
        self._send, self._tg = app.send, app.tg
        app.send = lambda chat, text, markup=None, html_mode=True: self.sent.append((chat, text, markup)) or True
        app.tg = lambda method, **kw: {"ok": True, "result": {"invite_link": "https://t.me/+x"}}
        app.record_user({"id": 42, "first_name": "Ada", "username": "ada_psb"})
        app.save_email(42, "ada@example.com")
    def tearDown(self):
        app.send, app.tg = self._send, self._tg
        app._admin_state.clear()
    def last(self): return self.sent[-1][1]
    def markup(self): return str(self.sent[-1][2])

    def test_grant_alone_starts_wizard_username_resolve(self):
        app.on_message(msg(ADMIN, "/grant"))
        self.assertIn("Who do you want to give free access to?", self.last())
        self.assertNotIn("Use: /grant", self.last())
        app.on_message(msg(ADMIN, "@ada_psb"))
        self.assertIn("Which level?", self.last())
        self.assertIn("adm:level:4", self.markup())
        app.on_callback({"id": "1", "from": {"id": ADMIN, "first_name": "E"}, "data": "adm:level:4"})
        self.assertIn("For how long?", self.last())
        app.on_callback({"id": "2", "from": {"id": ADMIN, "first_name": "E"}, "data": "adm:days:30"})
        self.assertIn("Please confirm", self.last())
        self.assertIn("Ada", self.last()); self.assertIn("Year 4", self.last())
        app.on_callback({"id": "3", "from": {"id": ADMIN, "first_name": "E"}, "data": "adm:confirm"})
        self.assertIsNotNone(app.get_sub(42, 4))
        done = [t for c, t, _ in self.sent if c == ADMIN][-1]
        self.assertIn("Done", done); self.assertIn("Year 4 until", done)

    def test_plain_english_grant_and_screenshot_phrases(self):
        app.on_message(msg(ADMIN, "I want to give free access to somebody as an admin"))
        self.assertIn("Who do you want", self.last())
        app.on_message(msg(ADMIN, "/cancel"))
        self.assertIn("Cancelled", self.last())
        app.on_message(msg(ADMIN, "give @ada_psb year 4 for 30 days"))
        self.assertIn("Please confirm", self.last())
        app.on_message(msg(ADMIN, "yes"))
        self.assertIsNotNone(app.get_sub(42, 4))

    def test_flexible_grant_forms(self):
        app.admin_command(ADMIN, "/grant", ["@ada_psb", "year", "4", "30"], "@ada_psb year 4 30")
        self.assertIn("Please confirm", self.last())
        app.handle_admin_callback(ADMIN, "adm:cancel")
        app.admin_command(ADMIN, "/grant", ["42", "year4"], "42 year4")
        self.assertIn("For how long?", self.last())
        app.handle_admin_callback(ADMIN, "adm:cancel")
        p = app.parse_access_request("give free access to 123456 year 4")
        self.assertEqual((p["target"], p["levels"]), (123456, [4]))

    def test_not_found_keeps_wizard_open_then_email(self):
        app.on_message(msg(ADMIN, "/grant"))
        app.on_message(msg(ADMIN, "@nobody_here"))
        self.assertIn("tapped", self.last()); self.assertIn("Start", self.last())
        self.assertIn(ADMIN, app._admin_state)
        app.on_message(msg(ADMIN, "ada@example.com"))
        self.assertIn("Which level?", self.last())

    def test_forwarded_message_and_hidden_forward(self):
        app.on_message(msg(ADMIN, "/grant"))
        app.on_message(msg(ADMIN, "hello", forward_sender_name="Hidden Person"))
        self.assertIn("hides the person's identity", self.last())
        app.on_message(msg(ADMIN, "hi", forward_from={"id": 42, "first_name": "Ada", "username": "ada_psb"}))
        self.assertIn("Which level?", self.last())

    def test_all_years_and_custom_days_and_cancel(self):
        app.on_message(msg(ADMIN, "grant someone"))
        app.on_message(msg(ADMIN, "42"))
        app.handle_admin_callback(ADMIN, "adm:level:all")
        app.handle_admin_callback(ADMIN, "adm:days:custom")
        app.on_message(msg(ADMIN, "45"))
        self.assertIn("All Years", self.last()); self.assertIn("45 days", self.last())
        app.handle_admin_callback(ADMIN, "adm:confirm")
        for lvl in (1, 2, 3, 4):
            self.assertIsNotNone(app.get_sub(42, lvl))
        app.on_message(msg(ADMIN, "/revoke"))
        app.on_message(msg(ADMIN, "@ada_psb"))
        app.handle_admin_callback(ADMIN, "adm:level:all")
        self.assertIn("Please confirm", self.last())
        app.handle_admin_callback(ADMIN, "adm:cancel")
        self.assertEqual(app.get_sub(42, 1)["removed"], 0)

    def test_admin_panel_and_plain_intents_never_dead_end(self):
        app.on_message(msg(ADMIN, "/refinery"))
        self.assertIn("REFINERY", self.last())
        app.on_message(msg(ADMIN, "open refinery"))
        self.assertIn("REFINERY", self.last())
        app.on_message(msg(ADMIN, "/admin"))
        for label in ("Give free access", "Remove access", "Find a person", "Stats",
                      "Members", "Expiring", "Message active members", "Suggestions",
                      "Students", "Export", "Backup"):
            self.assertIn(label, self.markup())
        app.on_message(msg(ADMIN, "how much money have we made?"))
        self.assertIn("Stats", self.last())
        app.on_message(msg(ADMIN, "find @ada_psb"))
        self.assertIn("Ada", self.last())
        app.on_message(msg(ADMIN, "something totally unclear xyz"))
        self.assertIn("Give free access to @username", self.last())
        self.assertNotIn("did not catch", self.last().lower())

    def test_guided_menu_commands_alone(self):
        for cmd, expect in (("/find", "Who do you want to find?"),
                            ("/broadcast", "Type the message"),
                            ("/announce", "everyone who started"),
                            ("/members", "which level?"),
                            ("/expiring", "within how many days?"),
                            ("/suggestions", "which period?")):
            app._admin_state.clear(); self.sent.clear()
            app.on_message(msg(ADMIN, cmd))
            self.assertIn(expect, self.last(), cmd)
            self.assertNotIn("Use:", self.last(), cmd)
        app.on_message(msg(ADMIN, "/members"))
        self.assertIn("a:members:5", self.markup())  # Fun Zone button
        app.on_message(msg(ADMIN, "/expiring"))
        self.assertIn("a:expiring:14", self.markup())
        app.on_message(msg(ADMIN, "/suggestions"))
        self.assertIn("a:suggestions:csv", self.markup())

    def test_broadcast_asks_message_then_confirms_count(self):
        app.grant(42, 30, level=1)
        app.on_message(msg(ADMIN, "/broadcast"))
        app.on_message(msg(ADMIN, "Hello family, revision starts Monday"))
        self.assertIn("Send this to <b>1 people</b>?", self.last())
        with mock.patch.object(app.threading, "Thread") as th:
            app.handle_admin_callback(ADMIN, "adm:confirm")
            self.assertTrue(th.called)

    def test_student_fallback_intents_and_buttons(self):
        app.on_message(msg(7, "how much is year 2?"))
        self.assertIn("Choose your level", self.last())
        app.on_message(msg(7, "my subscription expired"))
        self.assertIn("not started", self.last())
        app.on_message(msg(7, "asdf qwer"))
        self.assertNotIn("did not catch", self.last().lower())
        for cb in ("stu:pay", "stu:status", "stu:links", "stu:fun", "stu:help"):
            self.assertIn(cb, self.markup())

    def test_command_descriptions_plain(self):
        src = Path(app.__file__).read_text()
        self.assertIn("Give free access (tap, I will guide you)", src)
        self.assertIn("Remove access (tap, I will guide you)", src)
        self.assertIn("Find a person (tap, I will guide you)", src)
        self.assertNotIn("/grant ID 30 [level]", src)

if __name__ == "__main__":
    unittest.main()
