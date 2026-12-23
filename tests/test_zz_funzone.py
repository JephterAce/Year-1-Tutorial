import os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "fz.db"))
os.environ.setdefault("GROUP_ID_FUNZONE", "-100999")
for k, v in {"BOT_TOKEN":"test","PAYSTACK_SECRET_KEY":"sk_test","TG_WEBHOOK_SECRET":"s","ADMIN_IDS":"999","GROUP_ID":"-1001","CHANNEL_ID":"-1002"}.items():
    os.environ.setdefault(k, v)
class FakeResp:
    def __init__(self, p): self._p = p
    def json(self): return self._p
with mock.patch("requests.post", return_value=FakeResp({"ok": True, "result": {"username": "testbot"}})):
    import app

class FunZoneTest(unittest.TestCase):
    def setUp(self):
        for t in ("subs","refs","payments","users","emails","scores","birthdays","referrals","partners","ai_usage","funzone_reminders"):
            app.db(f"DELETE FROM {t}")
        self.sent = []
        self._send = app.send
        app.send = lambda chat, text, markup=None, html_mode=True: self.sent.append((chat, text, markup)) or True
        app.BOT_USERNAME = "testbot"
    def tearDown(self):
        app.send = self._send
        app._sessions.clear(); app._battles.clear(); app._awaiting.clear()

    def test_package_and_terms(self):
        self.assertEqual(app.PACKAGES[5]["price"], 3000)
        self.assertEqual(app.plan_terms(1, "semester"), (15000, 120))
        self.assertEqual(app.plan_terms(5, "semester"), (3000, 30))

    def test_perks_no_emoji_indented(self):
        txt = app.perks_text()
        self.assertIn("    1. Daily Plant Quiz", txt)
        self.assertIn("CBT Test Driller", txt)
        self.assertTrue(all(ord(c) < 0x2500 for c in txt))

    def test_referral_reward_once(self):
        app.db("INSERT INTO referrals (referee,referrer,created) VALUES (42,7,'2026-01-01')")
        self.assertTrue(app.reward_referral(42, 1))
        self.assertIsNotNone(app.get_sub(7, 1))
        exp = app.get_sub(7, 1)["expiry"]
        self.assertFalse(app.reward_referral(42, 1))
        self.assertEqual(app.get_sub(7, 1)["expiry"], exp)

    def test_birthday_flow(self):
        app.do_birthday(42); app.birthday_date(42, "14/02"); app.birthday_photo(42, "file123")
        r = app.db("SELECT * FROM birthdays WHERE tg_id=42", (), "one")
        self.assertEqual((r["month"], r["day"], r["photo_file_id"]), (2, 14, "file123"))

    def test_cbt_gate_and_scoring(self):
        app.start_drill(42)  # no funzone -> upsell, no session
        self.assertNotIn(42, app._sessions)
        app.grant(42, 30, level=5)
        app._QBANK = [{"course":"BIO101","topic":"T","question":"Powerhouse?","answer":"Mitochondrion produces ATP"}]
        app.start_drill(42, "cbt", 1)
        self.assertTrue(app.drill_answer(42, "mitochondrion"))
        row = app.db("SELECT points FROM scores WHERE tg_id=42", (), "one")
        self.assertEqual(row["points"], 10)

    def test_battle_multiplayer_3(self):
        for uid in (1,2,3): app.grant(uid, 30, level=5)
        app._QBANK = [{"course":"BIO101","topic":"T","question":"Q?","answer":"Mitochondrion ATP"}]
        code = app.battle_create(1, 3)
        self.assertTrue(app.battle_join(2, code)); self.assertTrue(app.battle_join(3, code))
        self.assertTrue(app._battles[code]["started"])
        # answer all 10 (same question sampled once -> 1 question)
        app.battle_answer(2, "mitochondrion")
        self.assertNotIn(code, app._battles)

    def test_partner_pairing(self):
        app.grant(1, 30, level=1); app.grant(2, 30, level=1)
        app.do_partner(1); app.do_partner(2)
        self.assertEqual(app.db("SELECT partner FROM partners WHERE tg_id=1", (), "one")["partner"], 2)

    def test_ai_tutor_no_key_grounded(self):
        app.grant(42, 30, level=5)
        app._NOTES = [{"course":"BIO101","title":"Cells","text":"Mitochondria produce ATP in cells."}]
        old = app.GEMINI_API_KEY; app.GEMINI_API_KEY = ""
        try: app.ai_tutor(42, "mitochondria ATP cells")
        finally: app.GEMINI_API_KEY = old
        self.assertIn("Mitochondria", self.sent[-1][1])

    def test_certificate_pdf(self):
        pdf = app.certificate_pdf("Emmanuel", 100)
        self.assertTrue(pdf.startswith(b"%PDF")); self.assertIn(b"Emmanuel", pdf)

    def test_semester_payment_amount(self):
        with mock.patch.object(app.requests, "post", return_value=FakeResp(
                {"status": True, "data": {"authorization_url": "https://pay.example"}})) as post:
            url = app.start_payment(42, "a@b.com", level=2, plan="semester")
        self.assertEqual(url, "https://pay.example")
        self.assertEqual(post.call_args.kwargs["json"]["amount"], 1500000)
        row = app.db("SELECT amount_kobo, days FROM refs WHERE tg_id=42", (), "one")
        self.assertEqual((row["amount_kobo"], row["days"]), (1500000, 120))

if __name__ == "__main__":
    unittest.main()
