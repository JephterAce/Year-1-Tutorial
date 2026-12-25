"""Multi-level PSB bot tests. Telegram + Paystack mocked, sqlite temp DB.

Run: python -m unittest discover -s tests -v
Chat IDs come from ~/workspace/psb-bot/chat-ids.json when present (local
fixture), otherwise distinct dummy IDs. No real IDs are hardcoded here.
"""
import hashlib, hmac, json, os, sqlite3, sys, tempfile, unittest
from datetime import timedelta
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
    "PRICE_NAIRA_Y2": "6000",  # prove per-level env pricing; others default 5000
})
for lvl in (2, 3, 4):
    os.environ[f"GROUP_ID_Y{lvl}"] = str(CHATS[lvl][0])
    os.environ[f"CHANNEL_ID_Y{lvl}"] = str(CHATS[lvl][1])


class FakeResp:
    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload


# app.setup() runs at import and calls Telegram; stub it out.
with mock.patch("requests.post", return_value=FakeResp({"ok": True, "result": {"username": "testbot"}})):
    import app  # noqa: E402


class MultiLevelTest(unittest.TestCase):
    def setUp(self):
        for table in ("subs", "refs", "payments", "users", "emails", "meta"):
            app.db(f"DELETE FROM {table}")
        self.sent, self.tg_calls, self.alerts = [], [], []
        self._patches = [
            mock.patch.object(app, "send", side_effect=lambda uid, text, markup=None, **k:
                              self.sent.append((uid, text, markup)) or True),
            mock.patch.object(app, "alert_admins", side_effect=lambda text: self.alerts.append(text)),
            mock.patch.object(app, "tg", side_effect=self._fake_tg),
        ]
        for p in self._patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self._patches])

    def _fake_tg(self, method, **params):
        self.tg_calls.append((method, params))
        if method == "createChatInviteLink":
            return {"ok": True, "result": {"invite_link": f"https://t.me/+{params['chat_id']}"}}
        return {"ok": True, "result": {}}

    def invite_chat_ids(self):
        return [p["chat_id"] for m, p in self.tg_calls if m == "createChatInviteLink"]

    def mock_verify(self, ref, amount, level, uid=42, status="success"):
        payload = {"status": True, "data": {"status": status, "reference": ref, "amount": amount,
                                            "currency": "NGN", "channel": "card",
                                            "metadata": {"telegram_id": uid, "level": level}}}
        return mock.patch.object(app.requests, "get", return_value=FakeResp(payload))

    def make_ref(self, ref, level, uid=42):
        app.db("INSERT INTO refs (ref,tg_id,email,created,level) VALUES (?,?,?,?,?)",
               (ref, uid, "s@example.com", app.now().isoformat(), level))

    # --- level selection / pricing ---
    def test_level_selection_price_env_configurable(self):
        captured = {}

        def fake_post(url, headers=None, json=None, timeout=None):
            captured.update(json)
            return FakeResp({"status": True, "data": {"authorization_url": "https://paystack.example/x"}})

        with mock.patch.object(app.requests, "post", side_effect=fake_post):
            app.do_pay(42, "s@example.com", level=2)
        self.assertEqual(captured["amount"], 600000)  # PRICE_NAIRA_Y2=6000
        self.assertEqual(captured["metadata"]["level"], 2)
        self.assertTrue(captured["reference"].startswith("sub_y2_"))
        self.assertIn("₦6,000", self.sent[-1][1])
        self.assertIn("Year 2", self.sent[-1][1])
        row = app.db("SELECT level FROM refs WHERE ref=?", (captured["reference"],), "one")
        self.assertEqual(row["level"], 2)
        # Default price for other levels is ₦5,000/30 days.
        self.assertEqual(app.PACKAGES[1]["price"], 5000)
        self.assertEqual(app.PACKAGES[3]["days"], 30)

    def test_start_offers_four_levels(self):
        app.do_start(42, {"first_name": "Test"})
        markups = [m for _, _, m in self.sent if m and "inline_keyboard" in m]
        callbacks = [b["callback_data"] for m in markups for row in m["inline_keyboard"] for b in row]
        self.assertEqual(callbacks, ["level:1", "level:2", "level:3", "level:4", "funzone:pay", "fz:hub", "fz:avatar", "fz:begin", "fz:perks"])  # + first-entrance Fun Zone card

    # --- webhook grant / duplicate / wrong amount ---
    def signed_webhook(self, ref):
        body = json.dumps({"event": "charge.success", "data": {"reference": ref}}).encode()
        sig = hmac.new(b"sk_test_secret", body, hashlib.sha512).hexdigest()
        return app.app.test_client().post("/paystack", data=body,
                                          headers={"x-paystack-signature": sig,
                                                   "Content-Type": "application/json"})

    def test_webhook_grants_only_that_level_chats(self):
        self.make_ref("sub_y3_abc", level=3)
        with self.mock_verify("sub_y3_abc", 500000, level=3):
            resp = self.signed_webhook("sub_y3_abc")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(sorted(self.invite_chat_ids()), sorted(CHATS[3]))
        self.assertIsNotNone(app.get_sub(42, 3))
        self.assertIsNone(app.get_sub(42, 1))
        pay = app.db("SELECT level, amount FROM payments WHERE ref='sub_y3_abc'", (), "one")
        self.assertEqual((pay["level"], pay["amount"]), (3, 5000))

    def test_duplicate_webhook_no_double_grant(self):
        self.make_ref("sub_y2_dup", level=2)
        with self.mock_verify("sub_y2_dup", 600000, level=2):
            self.assertEqual(app.process_payment("sub_y2_dup"), "ok")
            expiry1 = app.get_sub(42, 2)["expiry"]
            invites1 = len(self.invite_chat_ids())
            self.assertEqual(app.process_payment("sub_y2_dup"), "duplicate")
        self.assertEqual(app.get_sub(42, 2)["expiry"], expiry1)
        self.assertEqual(len(self.invite_chat_ids()), invites1)

    def test_wrong_amount_no_grant(self):
        self.make_ref("sub_y4_bad", level=4)
        with self.mock_verify("sub_y4_bad", 10000, level=4):  # ₦100 instead of ₦5,000
            self.assertEqual(app.process_payment("sub_y4_bad"), "mismatch")
        self.assertIsNone(app.get_sub(42, 4))
        self.assertEqual(self.invite_chat_ids(), [])

    def test_bad_signature_rejected(self):
        self.make_ref("sub_y1_sig", level=1)
        body = json.dumps({"event": "charge.success", "data": {"reference": "sub_y1_sig"}}).encode()
        resp = app.app.test_client().post("/paystack", data=body,
                                          headers={"x-paystack-signature": "deadbeef"})
        self.assertEqual(resp.status_code, 401)
        self.assertIsNone(app.get_sub(42, 1))

    # --- legacy Year 1 + migration ---
    def test_year1_legacy_subscription_still_works(self):
        self.make_ref("sub_legacy", level=1)
        with self.mock_verify("sub_legacy", 500000, level=1):
            self.assertEqual(app.process_payment("sub_legacy"), "ok")
        self.assertEqual(sorted(self.invite_chat_ids()), sorted(CHATS[1]))
        app.do_status(42)
        self.assertIn("Year 1", self.sent[-1][1])
        app.do_receipts(42)
        self.assertIn("Year 1", self.sent[-1][1])

    def test_legacy_db_migration_no_data_loss(self):
        legacy = os.path.join(_tmp, "legacy.db")
        con = sqlite3.connect(legacy)
        con.executescript(
            "CREATE TABLE subs (tg_id INTEGER PRIMARY KEY, email TEXT, expiry TEXT,"
            " last_reminded TEXT, removed INTEGER DEFAULT 0);"
            "CREATE TABLE refs (ref TEXT PRIMARY KEY, tg_id INTEGER, email TEXT,"
            " processed INTEGER DEFAULT 0, created TEXT);"
            "CREATE TABLE payments (ref TEXT PRIMARY KEY, tg_id INTEGER, email TEXT,"
            " amount INTEGER, channel TEXT, paid_at TEXT);"
            "INSERT INTO subs VALUES (7,'old@example.com','2027-01-01',NULL,0);"
            "INSERT INTO refs VALUES ('oldref',7,'old@example.com',1,'2026-01-01');"
            "INSERT INTO payments VALUES ('oldref',7,'old@example.com',2000,'card','2026-01-01');")
        con.commit(); con.close()
        old_path, app.DB_PATH = app.DB_PATH, legacy
        try:
            app._migrate_db()
            app._migrate_db()  # idempotent
            row = app.get_sub(7, 1)
            self.assertEqual(row["expiry"], "2027-01-01")
            self.assertEqual(app.db("SELECT level FROM refs WHERE ref='oldref'", (), "one")["level"], 1)
            self.assertEqual(app.db("SELECT level FROM payments WHERE ref='oldref'", (), "one")["level"], 1)
            # Composite key: same user can now also hold Year 2.
            app.grant(7, 30, level=2)
            self.assertEqual(len(app.get_subs(7)), 2)
        finally:
            app.DB_PATH = old_path

    # --- multiple levels, renewal stacking, expiry isolation ---
    def test_multiple_levels_and_renewal_stacks_per_level(self):
        exp1 = app.grant(42, 30, level=1)
        exp2 = app.grant(42, 30, level=2)
        exp2b = app.grant(42, 30, level=2)
        self.assertEqual(exp2b, exp2 + timedelta(days=30))
        self.assertEqual(app.get_sub(42, 1)["expiry"], exp1.isoformat())

    def test_expiry_removes_only_that_level(self):
        app.grant(42, 30, level=1)
        app.db("INSERT INTO subs (tg_id,level,email,expiry,removed) VALUES (42,2,'s@example.com',?,0)",
               ((app.today() - timedelta(days=app.GRACE_DAYS + 2)).isoformat(),))
        app.daily_job()
        banned = [p["chat_id"] for m, p in self.tg_calls if m == "banChatMember"]
        self.assertEqual(sorted(banned), sorted(CHATS[2]))
        self.assertEqual(app.get_sub(42, 2)["removed"], 1)
        self.assertEqual(app.get_sub(42, 1)["removed"], 0)

    def test_admin_grant_revoke_default_year1_and_level_arg(self):
        app.admin_command(999, "/grant", ["55", "30"], "55 30")  # asks level, then confirm
        app.handle_admin_callback(999, "adm:level:1")
        app.handle_admin_callback(999, "adm:confirm")
        self.assertIsNotNone(app.get_sub(55, 1))
        app.admin_command(999, "/grant", ["55", "30", "4"], "55 30 4")
        app.handle_admin_callback(999, "adm:confirm")
        self.assertIsNotNone(app.get_sub(55, 4))
        app.admin_command(999, "/revoke", ["55", "4"], "55 4")
        app.handle_admin_callback(999, "adm:confirm")
        self.assertEqual(app.get_sub(55, 4)["removed"], 1)
        self.assertEqual(app.get_sub(55, 1)["removed"], 0)
        self.assertIn("Y1:", app.stats_text())


if __name__ == "__main__":
    unittest.main()
