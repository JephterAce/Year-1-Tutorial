import os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "groupfz.db"))
os.environ.setdefault("GROUP_ID_FUNZONE", "-100999")
for k, v in {"BOT_TOKEN": "test", "PAYSTACK_SECRET_KEY": "sk_test",
             "TG_WEBHOOK_SECRET": "s", "ADMIN_IDS": "999",
             "GROUP_ID": "-1001", "CHANNEL_ID": "-1002",
             "GROUP_ID_Y2": "-1003", "GROUP_ID_Y3": "-1004",
             "GROUP_ID_Y4": "-1005"}.items():
    os.environ.setdefault(k, v)
class FakeResp:
    def __init__(self, p): self._p = p
    def json(self): return self._p
with mock.patch("requests.post", return_value=FakeResp({"ok": True, "result": {"username": "Ustpaymentbot"}})):
    import app

def group_msg(text, chat_id=-100999, uid=42):
    return {"chat": {"id": chat_id, "type": "supergroup"},
            "from": {"id": uid, "first_name": "Ada"},
            "text": text, "message_id": 1, "date": 2000000000}

def private_msg(text, uid=42):
    return {"chat": {"id": uid, "type": "private"},
            "from": {"id": uid, "first_name": "Ada"},
            "text": text, "message_id": 2, "date": 2000000000}

class GroupFunZoneTest(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self._send = app.send
        app.send = lambda chat, text, markup=None, html_mode=True: \
            self.sent.append((chat, text, markup)) or True
        self._photo = app.send_avatar_photo
        app.send_avatar_photo = lambda chat, name, caption, markup=None: \
            self.sent.append((chat, caption, markup)) or True
        app.BOT_USERNAME = "Ustpaymentbot"
        app._flood.clear(); app._last_warn.clear()
        app._QBANK = [{"course": "BIO101", "topic": "T",
                       "question": "Powerhouse?", "answer": "Mitochondrion ATP"}]
    def tearDown(self):
        app.send = self._send
        app.send_avatar_photo = self._photo
        app._sessions.clear()

    def test_group_commands_deep_link(self):
        cases = {"/funzone": "funzone", "/funzone@Ustpaymentbot": "funzone",
                 "/start": "start", "/quiz@Ustpaymentbot": "quiz",
                 "/perks": "perks", "/help": "help"}
        for text, param in cases.items():
            self.sent.clear(); app._flood.clear()
            app.on_message(group_msg(text))
            self.assertEqual(len(self.sent), 1, text)
            chat, body, markup = self.sent[0]
            self.assertEqual(chat, -100999)
            btn = markup["inline_keyboard"][0][0]
            self.assertEqual(btn["url"],
                             f"https://t.me/Ustpaymentbot?start={param}", text)
        self.assertIn("inside the bot chat", self.sent[0][1])

    def test_group_funzone_explains(self):
        app.on_message(group_msg("/funzone", chat_id=-1001))  # level group too
        self.assertIn("discussion and announcements", self.sent[-1][1])
        self.assertIn("CHOOSE MY AVATAR", self.sent[-1][1])

    def test_unknown_group_and_other_bot_silent(self):
        app.on_message(group_msg("/funzone", chat_id=-777777))
        app.on_message(group_msg("/funzone@OtherBot"))
        app.on_message(group_msg("hello everyone"))
        self.assertEqual(self.sent, [])

    def test_spam_still_checked_first(self):
        with mock.patch.object(app, "spam_check", return_value=True) as sc, \
             mock.patch.object(app, "handle_group_command") as hg:
            app.on_message(group_msg("/funzone"))
            sc.assert_called_once(); hg.assert_not_called()

    def test_private_start_params_open_directly(self):
        app.on_message(private_msg("/start funzone"))
        self.assertIn("CHOOSE MY AVATAR", self.sent[-1][1])
        self.sent.clear()
        app.on_message(private_msg("/start perks"))
        self.assertIn("PSB FUN ZONE", self.sent[-1][1])
        self.sent.clear()
        app.on_message(private_msg("/start help"))
        self.assertIn("Let me clear the road", self.sent[-1][1])
        self.sent.clear()
        app.on_message(private_msg("/start quiz"))
        self.assertIn("Daily Plant Quiz begins", self.sent[0][1])

if __name__ == "__main__":
    unittest.main()
