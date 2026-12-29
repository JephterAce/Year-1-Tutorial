import os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "fzhub.db"))
os.environ.setdefault("GROUP_ID_FUNZONE", "-100999")
for k, v in {"BOT_TOKEN":"test","PAYSTACK_SECRET_KEY":"sk_test","TG_WEBHOOK_SECRET":"s",
             "ADMIN_IDS":"999","GROUP_ID":"-1001","CHANNEL_ID":"-1002"}.items():
    os.environ.setdefault(k, v)
class FakeResp:
    def __init__(self, p): self._p = p
    def json(self): return self._p
with mock.patch("requests.post", return_value=FakeResp({"ok": True, "result": {"username": "testbot"}})):
    import app

def buttons(markup):
    return [b for row in (markup or {}).get("inline_keyboard", []) for b in row]

class FunZoneHubTest(unittest.TestCase):
    def setUp(self):
        for t in ("subs","users","emails","scores","birthdays","partners","ai_usage","suggestions","avatars","meta","taste_usage"):
            try: app.db(f"DELETE FROM {t}")
            except Exception: pass
        self.sent = []
        self._send = app.send
        app.send = lambda chat, text, markup=None, html_mode=True: self.sent.append((chat, text, markup)) or True
        self._photo = app.send_avatar_photo
        app.send_avatar_photo = lambda chat, name, caption, markup=None: self.sent.append((chat, caption, markup)) or True
        app.BOT_USERNAME = "testbot"
        app._QBANK = [{"course":"BIO101","topic":"T","question":"Powerhouse?","answer":"Mitochondrion ATP"}]
    def tearDown(self):
        app.send = self._send
        app.send_avatar_photo = self._photo
        app._sessions.clear(); app._battles.clear(); app._awaiting.clear()

    def test_card1_tells_them_where_to_tap(self):
        app.do_funzone_hub(42)
        text, markup = self.sent[-1][1], self.sent[-1][2]
        self.assertIn("Step 1: Tap CHOOSE MY AVATAR below", text)
        self.assertIn("Step 2: Tap BEGIN YOUR JOURNEY", text)
        self.assertIn("not on the Fun Zone Pass yet", text)
        self.assertIn("Phone Number: Nobody", text)
        self.assertLessEqual(len(text), 1024)  # fits photo caption card
        rows = markup["inline_keyboard"]
        self.assertEqual([r[0]["text"] for r in rows[:2]], ["CHOOSE MY AVATAR", "BEGIN YOUR JOURNEY"])
        self.assertTrue(all(len(r) == 1 for r in rows[:2]))  # big, not crowded
        data = {b["callback_data"] for b in buttons(markup)}
        self.assertEqual(data, {"fz:begin", "fz:avatar", "fz:perks"})

    def test_cards_walk_all_options(self):
        app.do_funzone_begin(42)
        text, markup = self.sent[-1][1], self.sent[-1][2]
        self.assertIn("Step 2 of 3", text); self.assertIn("tap ONE", text)
        free = {b["callback_data"] for b in buttons(markup)}
        for a in ("quiz","leaderboard","partner","refer","birthday","templates","checklist",
                  "topicmap","suggest","pass","hub"):
            self.assertIn(f"fz:{a}", free, a)
        app.do_funzone_pass(42)
        text, markup = self.sent[-1][1], self.sent[-1][2]
        self.assertIn("Fun Zone Pass", text); self.assertIn("Join Fun Zone", text)
        paid = {b["callback_data"] for b in buttons(markup)}
        for a in ("cbt","battle","tutor","mock","viva","certificate","studyplan","offline",
                  "cv","links","status","begin","hub"):
            self.assertIn(f"fz:{a}", paid, a)
        self.assertIn("funzone:pay", paid)

    def test_card_transitions_edit_in_place(self):
        calls = []
        def fake_tg(method, **kw):
            calls.append((method, kw)); return {"ok": True}
        with mock.patch.object(app, "tg", fake_tg):
            app.handle_funzone_callback(42, "begin", message_id=777)
            app.handle_funzone_callback(42, "pass", message_id=777)
            app.handle_funzone_callback(42, "hub", message_id=777)
        self.assertEqual([c[0] for c in calls], ["editMessageText"] * 3)
        self.assertTrue(all(c[1]["message_id"] == 777 for c in calls))
        self.assertIn("CHOOSE MY AVATAR", calls[2][1]["text"])
        # photo card: editMessageText fails, caption edit succeeds, no new message
        self.sent.clear(); calls.clear()
        def photo_tg(method, **kw):
            calls.append(method); return {"ok": method == "editMessageCaption"}
        with mock.patch.object(app, "tg", photo_tg):
            app.handle_funzone_callback(42, "begin", message_id=888)
        self.assertEqual(calls, ["editMessageText", "editMessageCaption"])
        self.assertEqual(self.sent, [])

    def test_member_and_admin_status(self):
        app.grant(42, 30, level=5)
        app.do_funzone_hub(42)
        self.assertIn("active until", self.sent[-1][1])
        app.do_funzone_hub(999)  # admin preview, no sub row needed
        self.assertIn("Admin preview", self.sent[-1][1])
        self.assertIsNone(app.get_sub(999, 5))

    def test_free_quiz_starts_for_nonmember(self):
        app.handle_funzone_callback(42, "quiz")
        self.assertIn(42, app._sessions)
        self.assertEqual(app._sessions[42]["kind"], "quiz")

    def test_nonmember_paid_gate_upsell_with_free_option(self):
        # cbt/mock/viva/battle/tutor now give a limited free taste first (see test_free_tasting)
        for action in ("certificate","studyplan","offline","cv"):
            self.sent.clear(); app._sessions.clear()
            app.handle_funzone_callback(42, action)
            self.assertNotIn(42, app._sessions, action)
            data = {b["callback_data"] for b in buttons(self.sent[-1][2])}
            self.assertIn("funzone:pay", data, action)
            self.assertIn("fz:quiz", data, action)  # free way forward, never blank
            self.assertIn("fz:hub", data, action)

    def test_member_and_admin_paid_access(self):
        app.grant(42, 30, level=5)
        app.handle_funzone_callback(42, "cbt")
        self.assertIn(42, app._sessions)
        app._sessions.clear()
        app.handle_funzone_callback(999, "mock")  # admin preview
        self.assertIn(999, app._sessions)
        app.handle_funzone_callback(999, "battle")
        data = {b["callback_data"] for b in buttons(self.sent[-1][2])}
        self.assertTrue({"fz:battle2","fz:battle3","fz:battle4","fz:battle5","fz:battlejoin"} <= data)

    def test_every_callback_routes_something(self):
        app.grant(42, 30, level=5); app.grant(42, 30, level=1)
        with mock.patch.object(app, "send_document", return_value=True) as doc:
            for action in ("hub","begin","pass","perks","leaderboard","partner","refer","birthday","templates",
                           "checklist","topicmap","suggest","tutor","certificate","studyplan",
                           "offline","cv","links","status","battle","battlejoin","unknown"):
                self.sent.clear(); app._awaiting.clear()
                app.handle_funzone_callback(42, action)
                self.assertTrue(self.sent or doc.called, action)
                if action == "battlejoin":
                    self.assertEqual(app._awaiting.get(42), "battle_code")

    def test_battle_create_and_join_via_hub(self):
        app.grant(42, 30, level=5)
        app.handle_funzone_callback(42, "battle3")
        self.assertEqual(len(app._battles), 1)
        code = next(iter(app._battles))
        self.assertEqual(app._battles[code]["size"], 3)

    def test_perks_has_hub_buttons_and_plain_text_routes(self):
        app.do_perks(42)
        self.assertIn("    1. Daily Plant Quiz", self.sent[-1][1])
        self.assertTrue(buttons(self.sent[-1][2]))
        self.sent.clear()
        self.assertTrue(app.handle_student_text(42, "fun zone"))
        self.assertIn("Step 1: Tap CHOOSE MY AVATAR below", self.sent[-1][1])
        self.sent.clear()
        self.assertTrue(app.handle_admin_plain(999, "open fun zone"))
        self.assertIn("Step 1: Tap CHOOSE MY AVATAR below", self.sent[-1][1])

    def test_callback_dispatch_fz_and_stu_fun(self):
        with mock.patch.object(app, "tg", return_value={"ok": True}):
            app.on_callback({"id":"1","from":{"id":42,"first_name":"Ada"},"data":"stu:fun"})
            self.assertIn("Step 1: Tap CHOOSE MY AVATAR below", self.sent[-1][1])
            app.on_callback({"id":"2","from":{"id":42,"first_name":"Ada"},"data":"fz:leaderboard"})
            self.assertIn("leaderboard", self.sent[-1][1].lower())

    def test_funzone_always_one_tap_away(self):
        # persistent main keyboard keeps Fun Zone visible
        self.assertTrue(app.MAIN_KEYBOARD["is_persistent"])
        kb = [b["text"] for row in app.MAIN_KEYBOARD["keyboard"] for b in row]
        self.assertIn("Fun Zone", kb)
        for fn in (app.do_status, app.do_help, app.do_contact):
            self.sent.clear(); fn(42)
            data = {b.get("callback_data") for b in buttons(self.sent[-1][2])}
            self.assertIn("fz:hub", data, fn.__name__)
        data = {b.get("callback_data") for b in buttons(app.student_markup())}
        self.assertIn("fz:hub", data)
        data = {b.get("callback_data") for b in buttons(app.level_keyboard())}
        self.assertIn("fz:hub", data)

    def test_avatar_assign_shuffle_choose_display(self):
        app.db("DELETE FROM avatars")
        app.do_funzone_hub(42)  # assigns random on first open
        first = app.avatar_of(42)
        self.assertTrue(first)
        self.assertIn(first, self.sent[-1][1])
        data = {b["callback_data"] for b in buttons(self.sent[-1][2])}
        self.assertIn("fz:avatar", data)
        app.do_funzone_hub(42)  # stable, not re-randomised
        self.assertEqual(app.avatar_of(42), first)
        app.handle_funzone_callback(42, "avatar_shuffle")
        self.assertNotEqual(app.avatar_of(42), first)
        app.handle_funzone_callback(42, "av:0")
        self.assertIn("Hero", app.avatar_of(42))
        app.do_avatar(42)
        grid = {b["callback_data"] for b in buttons(self.sent[-1][2])}
        self.assertIn("fz:avatar_shuffle", grid)
        self.assertTrue(any(c.startswith("fz:av:") for c in grid))
        # display in leaderboard + quiz result
        app.db("INSERT INTO users (tg_id,first_name,username) VALUES (42,'Ada','ada') "
               "ON CONFLICT(tg_id) DO UPDATE SET first_name='Ada'")
        app.add_score(42, 50, quiz=True)
        self.assertIn("Hero", app.leaderboard_text())
        app.handle_funzone_callback(42, "quiz")
        app.drill_answer(42, "mitochondrion")
        self.assertTrue(any("Hero" in t for _, t, _ in self.sent))

    def test_image_avatar_photo_and_plentiful_picker(self):
        self.assertEqual(len(app.AVATARS), 12)
        self.assertEqual(len(app.AVATAR_IMAGE_KEYS), 6)
        app.send_avatar_photo = self._photo  # real photo path for this test
        with mock.patch.object(app.requests, "post", return_value=FakeResp({"ok": True})) as post:
            app.handle_funzone_callback(42, "av:0")  # Hero image
            self.assertTrue(post.called)
            self.assertIn("sendPhoto", post.call_args.args[0])
            self.assertTrue(post.call_args.kwargs["files"]["photo"][1].startswith(b"\xff\xd8"))
        # icon-only avatar falls back to text, never blank
        self.sent.clear()
        idx = [n for _, n in app.AVATARS].index("Falcon")
        app.handle_funzone_callback(42, f"av:{idx}")
        self.assertIn("Falcon", self.sent[-2][1])

    def test_avatar_picker_unmissable_and_begin_next(self):
        app.do_avatar(42)
        text, markup = self.sent[-1][1], self.sent[-1][2]
        self.assertIn("CHOOSE MY AVATAR - tap one below", text)
        labels = [b["text"] for b in buttons(markup)]
        self.assertIn("BEGIN YOUR JOURNEY", labels)
        app.handle_funzone_callback(42, "av:1")
        labels = [b["text"] for b in buttons(self.sent[-2][2])]
        self.assertEqual(labels[0], "BEGIN YOUR JOURNEY")

    def test_privacy_rules_no_admin_alert(self):
        self.assertIn("No DM spam", app.GROUP_RULES)
        self.assertIn("report to admin", app.GROUP_RULES)
        self.assertIn("Phone Number to Nobody", app.GROUP_RULES)
        self.assertFalse(hasattr(app, "hide_members_check"))  # Juno handles silently, no alert

    def test_first_entrance_card_auto_and_avatar_button(self):
        app.do_start(42, {"first_name": "Ada"})
        texts = [x[1] for x in self.sent]
        self.assertTrue(any("Step 1: Tap CHOOSE MY AVATAR below" in x for x in texts))
        self.assertTrue(app._fz_card_seen(42))
        self.sent.clear(); app.do_start(42, {"first_name": "Ada"})
        self.assertFalse(any("Step 1: Tap CHOOSE MY AVATAR below" in x[1] for x in self.sent))
        # choose Falcon -> persistent button becomes avatar icon + Fun Zone, routes to card
        idx = [n for _, n in app.AVATARS].index("Falcon")
        self.sent.clear(); app.handle_funzone_callback(42, f"av:{idx}")
        kb = [b["text"] for row in self.sent[-1][2]["keyboard"] for b in row]
        self.assertIn("\U0001F985 Fun Zone", kb)
        self.assertTrue(self.sent[-1][2]["is_persistent"])
        self.assertTrue(app.is_fun_btn("\U0001F985 Fun Zone"))
        self.sent.clear()
        app.on_message({"from": {"id": 42, "first_name": "Ada"}, "chat": {"id": 42, "type": "private"},
                        "text": "\U0001F985 Fun Zone"})
        labels = [b["text"] for b in buttons(self.sent[-1][2])]
        self.assertEqual(labels[:2], ["CHOOSE MY AVATAR", "BEGIN YOUR JOURNEY"])

if __name__ == "__main__":
    unittest.main()
