"""Spam-protection tests: level groups only, admins exempt, strikes/mutes.

Run: python -m unittest discover -s tests -v
Telegram mocked, sqlite temp DB (same fixture pattern as test_multi_level).
"""
import json, os, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_fixture = Path.home() / "workspace/psb-bot/chat-ids.json"
if _fixture.exists():
    _ids = json.loads(_fixture.read_text())
    CHATS = {lvl: (_ids[f"year{lvl}"]["group"], _ids[f"year{lvl}"]["channel"]) for lvl in (1, 2, 3, 4)}
else:
    CHATS = {lvl: (-1000 - lvl * 10 - 1, -1000 - lvl * 10 - 2) for lvl in (1, 2, 3, 4)}

_tmp = tempfile.mkdtemp()
os.environ.update({
    "BOT_TOKEN": "test-token", "PAYSTACK_SECRET_KEY": "sk_test_secret",
    "GROUP_ID": str(CHATS[1][0]), "CHANNEL_ID": str(CHATS[1][1]),
    "PUBLIC_URL": "", "TG_WEBHOOK_SECRET": "tg-secret", "ADMIN_IDS": "999",
    "DB_PATH": os.path.join(_tmp, "subs.db"), "SUMMARY_HOUR": "99",
    "SPAM_PROTECTION": "on",
})
for lvl in (2, 3, 4):
    os.environ[f"GROUP_ID_Y{lvl}"] = str(CHATS[lvl][0])
    os.environ[f"CHANNEL_ID_Y{lvl}"] = str(CHATS[lvl][1])


class FakeResp:
    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload


with mock.patch("requests.post", return_value=FakeResp({"ok": True, "result": {"username": "testbot"}})):
    import app  # noqa: E402


class SpamTest(unittest.TestCase):
    def setUp(self):
        app.db("DELETE FROM strikes")
        app._flood.clear()
        app._last_warn.clear()
        self.sent, self.tg_calls, self.alerts = [], [], []
        self._patches = [
            mock.patch.object(app, "send", side_effect=lambda cid, text, markup=None, **k:
                              self.sent.append((cid, text)) or True),
            mock.patch.object(app, "alert_admins", side_effect=lambda text: self.alerts.append(text)),
            mock.patch.object(app, "tg", side_effect=lambda m, **p:
                              self.tg_calls.append((m, p)) or {"ok": True, "result": {}}),
        ]
        for p in self._patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self._patches])
        self.now = int(time.time())
        self.mid = 0

    def msg(self, text, uid=42, level=1, chat_type="supergroup", chat_id=None,
            entities=None, ts=None, is_bot=False):
        self.mid += 1
        m = {"message_id": self.mid, "date": ts if ts is not None else self.now,
             "chat": {"id": chat_id if chat_id is not None else CHATS[level][0], "type": chat_type},
             "from": {"id": uid, "first_name": "Ada", "is_bot": is_bot}, "text": text}
        if entities:
            m["entities"] = entities
        return m

    def deleted(self):
        return [p["message_id"] for m, p in self.tg_calls if m == "deleteMessage"]

    def mutes(self):
        return [p for m, p in self.tg_calls if m == "restrictChatMember"]

    def strikes(self, uid=42, level=1):
        row = app.db("SELECT strikes, mutes FROM strikes WHERE tg_id=? AND chat_id=?",
                     (uid, CHATS[level][0]), "one")
        return (row["strikes"], row["mutes"]) if row else (0, 0)

    # --- links ---
    def test_link_variants_deleted_all_four_groups(self):
        for level in (1, 2, 3, 4):
            self.assertTrue(app.spam_check(self.msg("join https://example.com/x", level=level)))
        for text in ("see www.example.com", "t.me/joinchat123", "bit.ly/abc",
                     "visit mysite.xyz now", "telegram.me/foo"):
            self.assertTrue(app.spam_check(self.msg(text, uid=100 + len(text))), text)
        self.assertEqual(len(self.deleted()), 9)
        self.assertIn("no links", self.sent[0][1])
        self.assertIn("Ada", self.sent[0][1])

    def test_text_link_entity_deleted_even_with_innocent_text(self):
        m = self.msg("click here", entities=[{"type": "text_link", "url": "https://x.example"}])
        self.assertTrue(app.spam_check(m))
        m2 = self.msg("hello", uid=43, entities=[{"type": "url", "offset": 0, "length": 5}])
        self.assertTrue(app.spam_check(m2))

    def test_normal_study_chat_and_email_kept(self):
        for text in ("Please explain photosynthesis, e.g. the light reactions",
                     "My email is ada.student@gmail.com, send notes",
                     "Class at 9, assessment is on Friday, pass the notes",
                     "We were discussing seedless plants in class"):
            self.assertFalse(app.spam_check(self.msg(text, ts=self.now + self.mid * 30)), text)
        self.assertEqual(self.deleted(), [])

    # --- vulgar / insult ---
    def test_vulgar_and_pidgin_deleted(self):
        for i, text in enumerate(("you are stupid", "mumu boy", "fuck this",
                                  "ode!", "you be werey", "thunder fire you",
                                  "fuuuck", "sh1t happens")):
            self.assertTrue(app.spam_check(self.msg(text, uid=200 + i)), text)

    def test_no_false_positive_substrings(self):
        for text in ("classification of plants", "passage analysis",
                     "the assassin bug is an insect", "hello class"):
            self.assertFalse(app.spam_check(self.msg(text, ts=self.now + self.mid * 30)), text)

    # --- scope: groups only, admins/bots exempt ---
    def test_admin_exempt(self):
        self.assertFalse(app.spam_check(self.msg("https://example.com", uid=999)))
        self.assertEqual(self.deleted(), [])

    def test_channel_private_and_other_groups_untouched(self):
        self.assertFalse(app.spam_check(self.msg(
            "https://example.com", chat_type="channel", chat_id=CHATS[1][1])))
        self.assertFalse(app.spam_check(self.msg(
            "https://example.com", chat_type="private", chat_id=42)))
        self.assertFalse(app.spam_check(self.msg(
            "https://example.com", chat_id=-555555)))
        self.assertFalse(app.spam_check(self.msg("https://example.com", is_bot=True)))
        self.assertEqual(self.deleted(), [])

    def test_toggle_off(self):
        with mock.patch.object(app, "SPAM_PROTECTION", False):
            self.assertFalse(app.spam_check(self.msg("https://example.com")))

    # --- flood / repeat ---
    def test_flood_fourth_message_in_10s_deleted(self):
        for i in range(3):
            self.assertFalse(app.spam_check(self.msg(f"question {i}", ts=self.now + i)))
        self.assertTrue(app.spam_check(self.msg("question 3", ts=self.now + 3)))
        self.assertIn("flooding", self.sent[-1][1])

    def test_slow_messages_not_flood(self):
        for i in range(8):
            self.assertFalse(app.spam_check(self.msg(f"point {i}", ts=self.now + i * 5)))

    def test_same_text_third_time_in_60s_deleted(self):
        self.assertFalse(app.spam_check(self.msg("answer me", ts=self.now)))
        self.assertFalse(app.spam_check(self.msg("Answer  me", ts=self.now + 20)))
        self.assertTrue(app.spam_check(self.msg("answer me", ts=self.now + 40)))
        self.assertIn("repeating", self.sent[-1][1])

    # --- strikes / mutes / warning throttle ---
    def test_three_strikes_mute_1h_and_reset_then_repeat_24h(self):
        for i in range(3):
            app.spam_check(self.msg("https://example.com", ts=self.now + i * 30))
        self.assertEqual(len(self.mutes()), 1)
        mute = self.mutes()[0]
        self.assertEqual(mute["chat_id"], CHATS[1][0])
        self.assertEqual(mute["user_id"], 42)
        self.assertFalse(mute["permissions"]["can_send_messages"])
        self.assertAlmostEqual(mute["until_date"] - (self.now + 60), 3600, delta=2)
        self.assertEqual(self.strikes(), (0, 1))  # reset after mute
        self.assertTrue(any("muted for 1h" in t for _, t in self.sent))
        self.assertTrue(self.alerts)
        # Second offence cycle: 3 more strikes -> 24h mute.
        for i in range(3):
            app.spam_check(self.msg("https://example.com", ts=self.now + 4000 + i * 30))
        self.assertEqual(len(self.mutes()), 2)
        self.assertAlmostEqual(self.mutes()[1]["until_date"] - (self.now + 4060), 24 * 3600, delta=2)
        self.assertEqual(self.strikes(), (0, 2))

    def test_strikes_are_per_group(self):
        app.spam_check(self.msg("https://example.com", level=1))
        app.spam_check(self.msg("https://example.com", level=2))
        self.assertEqual(self.strikes(level=1), (1, 0))
        self.assertEqual(self.strikes(level=2), (1, 0))

    def test_warnings_throttled_but_deletes_not(self):
        app.spam_check(self.msg("https://a.example.com", ts=self.now))
        app.spam_check(self.msg("https://b.example.com", ts=self.now + 2))
        self.assertEqual(len(self.deleted()), 2)
        self.assertEqual(len(self.sent), 1)  # second warning throttled

    def test_on_message_routes_group_to_spam_check(self):
        app.on_message(self.msg("join www.spam.example.com"))
        self.assertEqual(len(self.deleted()), 1)


if __name__ == "__main__":
    unittest.main()
