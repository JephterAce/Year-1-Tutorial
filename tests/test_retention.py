import os,sys,tempfile,unittest
from pathlib import Path
from unittest import mock
from datetime import timedelta
ROOT=Path(__file__).resolve().parent.parent; sys.path.insert(0,str(ROOT))
os.environ["DB_PATH"]=os.path.join(tempfile.mkdtemp(),"ret.db")
for k,v in {"BOT_TOKEN":"test","PAYSTACK_SECRET_KEY":"sk_test","TG_WEBHOOK_SECRET":"s","ADMIN_IDS":"999","GROUP_ID":"-1001","CHANNEL_ID":"-1002","GROUP_ID_Y2":"-1003","GROUP_ID_Y3":"-1004","GROUP_ID_Y4":"-1005"}.items(): os.environ.setdefault(k,v)
class R:
 def json(self): return {"ok":True,"result":{"username":"Ustpaymentbot"}}
with mock.patch("requests.post",return_value=R()): import app
class T(unittest.TestCase):
 def setUp(self):
  self.sent=[]; self._s=app.send
  app.send=lambda c,t,m=None,html_mode=True: self.sent.append((c,t,m)) or True
 def tearDown(self): app.send=self._s
 def test_streak_consecutive_and_reset(self):
  t=app.today()
  self.assertEqual(app.record_quiz_streak(7,t-timedelta(days=2)),1)
  self.assertEqual(app.record_quiz_streak(7,t-timedelta(days=1)),2)
  self.assertEqual(app.record_quiz_streak(7,t),3)
  self.assertEqual(app.record_quiz_streak(7,t),3)  # same day no double
  self.assertEqual(app.streak_of(7),3)
  self.assertIn("3 day",app.streak_line(7))
  app.record_quiz_streak(8,t-timedelta(days=5)); self.assertEqual(app.streak_of(8),0)
 def test_streak_reminder_evening_once(self):
  t=app.today(); app.record_quiz_streak(9,t-timedelta(days=1))
  app.db("INSERT OR IGNORE INTO users (tg_id,first_name,joined) VALUES (9,'A',?)",(t.isoformat(),))
  with mock.patch.object(app,"now",return_value=app.datetime.combine(t,app.datetime.min.time()).replace(hour=19,tzinfo=app.TZ)):
   self.assertEqual(app.streak_reminder_job(),1); self.assertEqual(app.streak_reminder_job(),0)
  self.assertIn("at risk",self.sent[0][1])
 def test_weekly_shoutout_monday_only_once(self):
  app.add_score(11,50,quiz=True); app.record_quiz_streak(11)
  app.db("INSERT OR IGNORE INTO users (tg_id,first_name,joined) VALUES (11,'Champion',?)",(app.today().isoformat(),))
  monday=app.today()-timedelta(days=app.today().weekday())
  with mock.patch.object(app,"today",return_value=monday):
   self.assertTrue(app.weekly_leaderboard_shoutout()); self.assertFalse(app.weekly_leaderboard_shoutout())
  self.assertEqual(len(self.sent),4); self.assertIn("Weekly Leaderboard Shoutout",self.sent[0][1])
 def test_newdrop_flow_and_post(self):
  self.assertIn("Announce new drop",str(app.admin_markup()))
  app._ask_newdrop_year(999); app.handle_admin_callback(999,"adm:drop:2")
  app.handle_admin_text(999,"New BIO201 audio is live")
  self.assertTrue(any("Please confirm" in b for _,b,_ in self.sent))
  self.sent.clear(); app.handle_admin_callback(999,"adm:confirm")
  self.assertEqual(self.sent[0][0],"-1003"); self.assertIn("NEW DROP - Year 2",self.sent[0][1])
 def test_progress_line(self):
  app.add_score(12,30,quiz=True); app.record_quiz_streak(12)
  self.assertIn("1-day streak",app.progress_line(12)); self.assertIn("30 leaderboard",app.progress_line(12))
if __name__=="__main__": unittest.main()
