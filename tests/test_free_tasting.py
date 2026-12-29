import os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
ROOT=Path(__file__).resolve().parent.parent; sys.path.insert(0,str(ROOT))
os.environ.setdefault("DB_PATH",os.path.join(tempfile.mkdtemp(),"taste.db"))
for k,v in {"BOT_TOKEN":"test","PAYSTACK_SECRET_KEY":"sk_test","TG_WEBHOOK_SECRET":"s","ADMIN_IDS":"999","GROUP_ID":"-1001","CHANNEL_ID":"-1002"}.items(): os.environ.setdefault(k,v)
class R:
 def json(self): return {"ok":True,"result":{"username":"testbot"}}
with mock.patch("requests.post",return_value=R()): import app
class T(unittest.TestCase):
 def setUp(self):
  for t in ("subs","taste_usage","scores","avatars","meta","ai_usage"): app.db(f"DELETE FROM {t}")
  self.sent=[]; self._s=app.send; app.send=lambda c,t,m=None,html_mode=True:self.sent.append((c,t,m)) or True
  app._QBANK=[{"course":"BIO101","question":"Powerhouse?","answer":"Mitochondrion ATP"}]*30
  app._sessions.clear(); app._battles.clear()
 def tearDown(self): app.send=self._s; app._sessions.clear(); app._battles.clear()
 def test_card_shows_remaining(self):
  app.do_funzone_tasting(42); txt=self.sent[-1][1]
  self.assertIn("FREE DEMO ACCESS",txt); self.assertIn("3 questions daily - 1 demo left",txt)
  self.assertIn("not subscribed",txt)
  data={b["callback_data"] for r in self.sent[-1][2]["inline_keyboard"] for b in r}
  self.assertIn("funzone:pay",data); self.assertIn("fz:cbt",data)
 def test_cbt_taste_then_upsell(self):
  app.start_drill(42,"cbt",10); self.assertEqual(len(app._sessions[42]["qs"]),3)
  app._sessions.clear(); app.start_drill(42,"cbt",10)
  self.assertNotIn(42,app._sessions); self.assertIn("choose number 4",self.sent[-1][1]); self.assertIn("Side Hustle",self.sent[-1][1])
 def test_tutor_two_per_day(self):
  app.ai_tutor(42,"mitochondrion"); app.ai_tutor(42,"mitochondrion")
  self.assertEqual(app.taste_remaining(42,"tutor"),0)
  app.ai_tutor(42,"mitochondrion"); self.assertIn("finished for today",self.sent[-1][1])
 def test_mock_viva_battle_limits(self):
  app.start_drill(42,"mock",20); self.assertEqual(len(app._sessions[42]["qs"]),5); app._sessions.clear()
  app.start_drill(42,"mock",20); self.assertNotIn(42,app._sessions)
  app.start_drill(42,"viva",10); self.assertIn(42,app._sessions); app._sessions.clear()
  code=app.battle_create(42,2); self.assertTrue(code)
  self.assertIsNone(app.battle_create(42,2))
 def test_reset_next_period(self):
  app.taste_consume(42,"cbt"); self.assertEqual(app.taste_remaining(42,"cbt"),0)
  app.db("UPDATE taste_usage SET period='2000-01-01' WHERE tg_id=42")
  self.assertEqual(app.taste_remaining(42,"cbt"),1)
 def test_pass_bypass(self):
  app.db("INSERT INTO subs (tg_id,level,expiry,removed) VALUES (42,5,'2099-01-01',0)")
  for _ in range(3): app.start_drill(42,"cbt",10); app._sessions.clear()
  self.assertEqual(app.taste_remaining(42,"cbt"),999)
  rows=app.db("SELECT * FROM taste_usage WHERE tg_id=42",(),"all"); self.assertEqual(rows,[])
if __name__=="__main__": unittest.main()
