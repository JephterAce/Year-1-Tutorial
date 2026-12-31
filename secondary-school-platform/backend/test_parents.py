import pathlib, unittest
from parents import (PARENT_OPTIONS, CHILD_INVITE_STEPS, PARENT_HOME_STEPS,
                     PARENT_TWIN_GUIDE, TWIN_NOT_MOVING, EMMANUEL_REMINDER,
                     REFINERY_FOR_PARENTS, option_terms, ParentError,
                     _chat_body, record_parent_fulfilment)
from help_bot import answer
ROOT = pathlib.Path(__file__).resolve().parent.parent

class FakeCursor:
    def __init__(self, row=None): self._row = row
    def fetchone(self): return self._row
    def fetchall(self): return []

class FakeConn:
    """Records SQL; parent_payments row configurable."""
    def __init__(self, prow):
        self.prow, self.sql = prow, []
    def execute(self, sql, params=()):
        self.sql.append((sql, params))
        if "to_regclass" in sql:
            return FakeCursor({"t": "parent_payments"})
        if "FROM parent_payments" in sql:
            return FakeCursor(self.prow)
        if "FROM students" in sql:
            return FakeCursor({"display_name": "Ada",
                               "email": "ada@example.com"})
        return FakeCursor(None)
    def transaction(self):
        import contextlib; return contextlib.nullcontext()

def prow(**kw):
    base = {"id": "pp1", "kind": "all_access", "amount_kobo": 399900,
            "status": "initialized", "link_id": "l1",
            "student_id": "s1", "payer_email": "mama@example.com",
            "service_code": "all_access", "weeks": 1,
            "skill": None, "plan": None}
    base.update(kw); return base

PAY = {"id": "pay1", "provider_reference": "lw_x", "amount_kobo": 399900}

class T(unittest.TestCase):
    def test_pricing_decoy_middle_recommended(self):
        self.assertEqual([o["amount_kobo"] for o in PARENT_OPTIONS],
                         [199900, 399900, 1599600])
        self.assertTrue(PARENT_OPTIONS[1]["recommended"])
        self.assertEqual(option_terms("gift_month")["weeks"], 4)
        with self.assertRaises(ParentError):
            option_terms("cheap")

    def test_plain_steps_both_parties(self):
        child = " ".join(CHILD_INVITE_STEPS)
        self.assertIn("check your email", child)
        self.assertIn("No password", child)
        home = " ".join(PARENT_HOME_STEPS)
        self.assertIn("free", home)
        self.assertIn("Write Admin", home)
        self.assertIn("No stories", home)
        self.assertEqual(TWIN_NOT_MOVING,
                         "Pick a preset avatar. Fun Zone members can use "
                         "their own picture instead.")

    def test_parent_twin_free_guide(self):
        guide = " ".join(PARENT_TWIN_GUIDE)
        self.assertIn("preset", guide)
        self.assertIn("preset avatar", guide)
        self.assertIn("Fun Zone student members", guide)

    def test_chat_safety(self):
        self.assertEqual(_chat_body(" Well done! "), "Well done!")
        for bad in ("call 08031234567", "my password is x", "otp 1234"):
            with self.assertRaises(ParentError):
                _chat_body(bad)

    def test_fulfilment_receipt_once(self):
        conn = FakeConn(prow())
        out = record_parent_fulfilment(conn, PAY, "All-Access")
        self.assertTrue(out["parent_payment"])
        kinds = [p[3] if len(p) > 3 else "" for _, p in conn.sql]
        joined = " ".join(sql for sql, _ in conn.sql)
        self.assertIn("receipt_parent", joined)
        self.assertIn("receipt_child", joined)
        # Replay: already successful -> no second receipt queue.
        conn2 = FakeConn(prow(status="successful"))
        record_parent_fulfilment(conn2, PAY, "All-Access")
        self.assertNotIn("receipt_parent",
                         " ".join(sql for sql, _ in conn2.sql))

    def test_fulfilment_amount_mismatch_rejected(self):
        with self.assertRaises(ValueError):
            record_parent_fulfilment(FakeConn(prow()),
                                     dict(PAY, amount_kobo=1), "X")

    def test_gift_stacks_weeks_2_to_4_idempotent_sql(self):
        conn = FakeConn(prow(kind="gift_month", amount_kobo=1599600,
                             weeks=4))
        record_parent_fulfilment(
            conn, dict(PAY, amount_kobo=1599600), "Gift")
        gift = [p for sql, p in conn.sql
                if "bundle_entitlements" in sql and "INSERT" in sql]
        self.assertEqual(len(gift), 3)
        self.assertTrue(all("ON CONFLICT DO NOTHING" in sql
                            for sql, _ in conn.sql
                            if "bundle_entitlements" in sql))

    def test_parent_refinery_grants_parent_not_child(self):
        conn = FakeConn(prow(kind="parent_refinery", amount_kobo=4999900,
                             skill="ai-automation", plan="pro"))
        record_parent_fulfilment(
            conn, dict(PAY, amount_kobo=4999900), "Refinery")
        joined = " ".join(sql for sql, _ in conn.sql)
        self.assertIn("parent_refinery_entitlements", joined)
        self.assertNotIn("INSERT INTO refinery_entitlements", joined)

    def test_non_parent_payment_untouched(self):
        conn = FakeConn(None)
        self.assertIsNone(record_parent_fulfilment(conn, PAY, "X"))

    def test_help_bot_and_reminder(self):
        r = answer("How do I invite my parent and pay?")
        self.assertIn("check your email", r["reply"])
        self.assertIn("free deeper weekly report", r["reply"])
        self.assertIn("remind", EMMANUEL_REMINDER.lower())
        self.assertIn("49,999", REFINERY_FOR_PARENTS)

    def test_wiring_and_no_admin_email_exposed(self):
        app = (ROOT / "backend/app.py").read_text()
        for route in ("/parents.html", "/api/v1/parents/invite",
                      "/api/v1/parents/home", "/api/v1/parents/checkout",
                      "/api/v1/parents/write-admin",
                      "/api/v1/parents/twin/animation",
                      "/api/v1/parents/chat",
                      "/api/v1/parents/notifications",
                      "/api/v1/my-notifications",
                      "/api/v1/my-parent-chat",
                      "/api/v1/admin/parent-inbox"):
            self.assertIn(route, app)
        parents_html = (ROOT / "frontend/parents.html").read_text()
        for text in ("Write Admin", "preset avatar", "Chat my child",
                     "Notifications", "check your email"):
            self.assertIn(text, parents_html)
        for f in ("frontend/parents.html", "backend/parents.py"):
            text = (ROOT / f).read_text()
            self.assertNotIn("emmanuelbjephter@gmail.com", text)
            self.assertNotIn("jeffieace6@gmail.com", text)
        mig = (ROOT / "backend/migrations/048_parents.sql").read_text()
        for table in ("parent_links", "parent_payments", "parent_twins",
                      "parent_child_messages", "parent_notifications",
                      "parent_weekly_reports", "parent_admin_messages"):
            self.assertIn(table, mig)
        db = (ROOT / "backend/database.py").read_text()
        self.assertIn("record_parent_fulfilment", db)
        self.assertIn("gift_ok", db)

    def test_no_still_wording(self):
        for f in ("backend/parents.py", "backend/live_avatar.py",
                  "frontend/parents.html", "frontend/my-ai-twin.html",
                  "frontend/fun.html"):
            text = (ROOT / f).read_text()
            self.assertNotIn("standing still", text)
            self.assertNotIn("stands neat and still", text)

if __name__ == "__main__":
    unittest.main()

class TechLevelTests(unittest.TestCase):
    def test_choices_never_pro(self):
        from tech_level import CHOICES, QUESTION, clean_tech_level
        self.assertEqual(QUESTION, "How well do you understand tech?")
        self.assertEqual([c["label"] for c in CHOICES],
                         ["Beginner", "Intermediate", "Expert"])
        with self.assertRaises(ValueError):
            clean_tech_level("pro", required=True)
        self.assertEqual(clean_tech_level(None), "beginner")

    def test_guidance_adapts_plain_always(self):
        from tech_level import adapt_steps, guidance
        steps = ["one", "two", "three", "four", "five"]
        self.assertGreater(len(adapt_steps(steps, "beginner")),
                           len(adapt_steps(steps, "intermediate")))
        self.assertGreater(len(adapt_steps(steps, "intermediate")),
                           len(adapt_steps(steps, "expert")))
        for level in ("beginner", "intermediate", "expert"):
            self.assertTrue(guidance(level)["plain_terms"])
        self.assertIn("above", guidance("expert")["note"])

    def test_wiring(self):
        for f, needle in (
                ("frontend/account.html", "How well do you understand tech?"),
                ("frontend/index.html", "profileTechLevel"),
                ("frontend/parents.html", "techLevel"),
                ("backend/migrations/049_tech_level.sql", "tech_level"),
                ("backend/control_room.py", "student_tech_beginner"),
                ("backend/parents.py", "set_parent_tech_level")):
            self.assertIn(needle, (ROOT / f).read_text(), f)
