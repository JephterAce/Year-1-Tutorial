import os,sys,tempfile,unittest
from pathlib import Path
from unittest import mock
ROOT=Path(__file__).resolve().parent.parent;sys.path.insert(0,str(ROOT))
os.environ["DB_PATH"]=os.path.join(tempfile.mkdtemp(),"off.db")
for k,v in {"BOT_TOKEN":"test","PAYSTACK_SECRET_KEY":"sk_test","TG_WEBHOOK_SECRET":"s","ADMIN_IDS":"999","GROUP_ID":"-1001","CHANNEL_ID":"-1002","GROUP_ID_Y2":"-1003","GROUP_ID_Y3":"-1004","GROUP_ID_Y4":"-1005"}.items():os.environ.setdefault(k,v)
class R:
 def json(self):return {"ok":True,"result":{"username":"Ustpaymentbot"}}
with mock.patch("requests.post",return_value=R()):import app
class T(unittest.TestCase):
 def setUp(self):
  self.sent=[];self._s=app.send;app.send=lambda c,t,m=None,html_mode=True:self.sent.append((c,t,m)) or True
 def tearDown(self):app.send=self._s
 def msg(self,uid,text):app.on_message({"chat":{"type":"private","id":uid},"from":{"id":uid,"first_name":"A"},"text":text})
 def test_offers_list_keyboard_and_plain(self):
  kb=[b["text"] for row in app.main_keyboard(1)["keyboard"] for b in row];self.assertIn("Offers",kb)
  app.do_offers(1);t=self.sent[-1][1]
  for x in ("1.","Semester","12,999","3 months","BEST VALUE","6,999","Fun Zone Pass","Exam Crash","Practical Mastery","SIWES","8.","Side Hustle","10%","1,4"):self.assertIn(x,t)
  self.assertNotIn("Refer & Earn",t)
  self.msg(2,"offers");self.assertIn("OFFERS",self.sent[-1][1])
  self.msg(2,"/offers");self.assertIn("OFFERS",self.sent[-1][1])
 def test_type_number_and_multiple(self):
  app.do_offers(3);self.msg(3,"3");self.assertIn("Which year",self.sent[-1][1])
  app.offer_year_chosen(3,2,3)  # no email -> asks email, bundle plan stored
  self.assertEqual(app.awaiting_email[3],(2,"bundle"))
  app.do_offers(4);self.msg(4,"1,8")
  self.assertTrue(any("You picked 1, 8" in b for _,b,_ in self.sent))
  self.assertEqual(app._offer_queue[4],[8])
  app.start_next_offer(4);self.assertTrue(any("Side Hustle - how your wallet" in b for _,b,_ in self.sent))
  self.assertEqual(app.parse_offer_numbers("1, 4,4"),[1,4]);self.assertIsNone(app.parse_offer_numbers("9"))
 def test_side_hustle_rename(self):
  app.do_refer(5);self.assertIn("Side Hustle",self.sent[-1][1])
  self.assertIn("Side Hustle",str(app.funzone_free_markup(5)))
  self.msg(5,"side hustle");self.assertIn("Side Hustle",self.sent[-1][1])
 def test_script_pools_no_repeat(self):
  self.assertGreaterEqual(len(app.SIDE_HUSTLE_SCRIPTS),24);self.assertGreaterEqual(len(app.OFFERS_SCRIPTS),24)
  self.assertEqual(len(set(app.SIDE_HUSTLE_SCRIPTS)),len(app.SIDE_HUSTLE_SCRIPTS))
  self.assertEqual(len(set(app.OFFERS_SCRIPTS)),len(app.OFFERS_SCRIPTS))
  for pool in app.SCRIPT_POOLS.values():
   for s in pool:self.assertIn("{guide}",s);self.assertIn("{cta}",s)
  seen=[app.next_script("side_hustle","test:aud","GUIDE","CTA") for _ in range(24)]
  self.assertEqual(len(set(seen)),24)
  nxt=app.next_script("side_hustle","test:aud","GUIDE","CTA")  # new cycle, season variant
  self.assertTrue(any(nxt.startswith(x) for x in ("New season","Exam season","New session","This season")))
 def test_group_alternates_side_hustle(self):
  app.db("DELETE FROM meta WHERE k IN ('group_notice_last','group_notice_idx')")
  self.assertTrue(app.group_notice_job())
  first=[b for c,b,_ in self.sent if str(c).startswith("-100")]
  self.assertTrue(all("Side Hustle" in b for b in first))
  app.db("DELETE FROM meta WHERE k='group_notice_last'");self.sent=[]
  self.assertTrue(app.group_notice_job())
  second=[b for c,b,_ in self.sent if str(c).startswith("-100")]
  self.assertTrue(all("Offers" in b for b in second))
  self.assertTrue(all("type it" in b or "type /offers" in b for b in second))
 def test_declutter(self):
  self.assertNotIn("Exam Crash",str(app.level_keyboard()));self.assertIn("Offers",str(app.level_keyboard()))
  self.assertNotIn("Exam Crash Pass",str(app.funzone_pass_markup(1)))
  self.assertIn("Offers",str(app.funzone_pass_markup(1)))
if __name__=="__main__":unittest.main()
class Security(unittest.TestCase):
 def setUp(self):
  self.sent=[];self._s=app.send;app.send=lambda c,t,m=None,html_mode=True:self.sent.append((c,t,m)) or True
 def tearDown(self):app.send=self._s
 def test_not_subscribed_copy(self):
  app.do_refer(777);self.assertIn("not need an active subscription",self.sent[-1][1])
  self.assertIn("not currently subscribed",app.next_script("side_hustle","sec:1","G","C"))
 def test_flagged_hold_freeze_audit(self):
  app.db("INSERT OR IGNORE INTO emails (tg_id,email) VALUES (801,'same@x.com')")
  app.db("INSERT OR IGNORE INTO referrals (referee,referrer,created) VALUES (802,801,?)",(app.now().isoformat(),))
  app.db("INSERT OR IGNORE INTO payments (ref,tg_id,email,amount,channel,paid_at,level) VALUES ('sec1',802,'same@x.com',12999,'card',?,1)",(app.now().isoformat(),))
  app.reward_referral(802,1,12999,"sec1")
  row=app.db("SELECT * FROM commissions WHERE referee=802",(),"one")
  self.assertIn("same email",row["flagged"])
  from datetime import timedelta
  self.assertEqual(row["available_at"],(app.today()+timedelta(days=21)).isoformat())
  self.assertTrue(app.db("SELECT 1 FROM audit_log WHERE action='commission_earned' AND target=802",(),"one"))
  app.handle_payout_admin(999,"adm:pay:freeze:801");self.assertTrue(app.wallet(801)["frozen"])
  app.start_payout(801);self.assertIn("paused",self.sent[-1][1])
  app.handle_payout_admin(999,"adm:pay:unfreeze:801");self.assertFalse(app.wallet(801)["frozen"])
