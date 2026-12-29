import os,sys,tempfile,unittest
from pathlib import Path
from unittest import mock
from datetime import timedelta
ROOT=Path(__file__).resolve().parent.parent;sys.path.insert(0,str(ROOT))
os.environ["DB_PATH"]=os.path.join(tempfile.mkdtemp(),"ref.db")
for k,v in {"BOT_TOKEN":"test","PAYSTACK_SECRET_KEY":"sk_test","TG_WEBHOOK_SECRET":"s","ADMIN_IDS":"999","GROUP_ID":"-1001","CHANNEL_ID":"-1002","GROUP_ID_Y2":"-1003","GROUP_ID_Y3":"-1004","GROUP_ID_Y4":"-1005"}.items():os.environ.setdefault(k,v)
class R:
 def json(self):return {"ok":True,"result":{"username":"Ustpaymentbot"}}
with mock.patch("requests.post",return_value=R()):import app
class T(unittest.TestCase):
 def setUp(self):
  self.sent=[];self._s=app.send;app.send=lambda c,t,m=None,html_mode=True:self.sent.append((c,t,m)) or True
 def tearDown(self):app.send=self._s
 def pay(self,uid,ref,amt=12999):
  app.db("INSERT OR IGNORE INTO payments (ref,tg_id,email,amount,channel,paid_at,level) VALUES (?,?,?,?,'card',?,1)",(ref,uid,"a@b.c",amt,app.now().isoformat()))
 def test_first_payment_only_hold_and_bonus(self):
  app.db("INSERT OR IGNORE INTO referrals (referee,referrer,created) VALUES (20,10,?)",(app.now().isoformat(),))
  self.pay(20,"r1");self.assertTrue(app.reward_referral(20,1,12999,"r1"))
  w=app.wallet(10);self.assertEqual((w["hold"],w["available"],w["count"]),(1299,0,1))
  self.pay(20,"r2",4999);app.reward_referral(20,1,4999,"r2")
  self.assertEqual(app.wallet(10)["earned"],1299)  # no second commission/bonus
 def test_self_and_free_grant_no_commission(self):
  app.db("INSERT OR IGNORE INTO referrals (referee,referrer,created) VALUES (30,30,?)",(app.now().isoformat(),))
  self.pay(30,"r3");self.assertFalse(app.reward_referral(30,1,4999,"r3"))
  app.db("INSERT OR IGNORE INTO referrals (referee,referrer,created) VALUES (31,11,?)",(app.now().isoformat(),))
  app.reward_referral(31,1)  # free grant path: no amount
  self.assertEqual(app.wallet(11)["earned"],0)
 def test_min_payout_flow_and_admin_paid(self):
  for i,referee in enumerate((40,41)):
   app.db("INSERT OR IGNORE INTO referrals (referee,referrer,created) VALUES (?,12,?)",(referee,app.now().isoformat()))
   self.pay(referee,f"rp{i}");app.reward_referral(referee,1,12999,f"rp{i}")
  app.start_payout(12);self.assertIn("Payout opens",self.sent[-1][1])  # still on hold
  app.db("UPDATE commissions SET available_at=? WHERE referrer=12",(app.today().isoformat(),))
  self.assertEqual(app.wallet(12)["available"],2598)
  app.start_payout(12);app.handle_payout_text(12,"GTBank");app.handle_payout_text(12,"0123456789");app.handle_payout_text(12,"Test User")
  app.confirm_payout(12);self.assertEqual(app.wallet(12)["available"],0)
  app.admin_payouts(999);self.assertTrue(any("Payout #" in b for _,b,_ in self.sent))
  pid=app.db("SELECT id FROM payouts WHERE tg_id=12",(),"one")["id"]
  app.handle_admin_callback(999,f"adm:pay:approve:{pid}")
  app.handle_admin_callback(999,f"adm:pay:paid:{pid}")
  self.assertEqual(app.wallet(12)["paid"],2598)
  self.assertTrue(any("Paid." in b for c,b,_ in self.sent if c==12))
 def test_reject_and_reverse_and_daily(self):
  app.db("INSERT OR IGNORE INTO referrals (referee,referrer,created) VALUES (50,13,?)",(app.now().isoformat(),))
  self.pay(50,"rr1");app.reward_referral(50,5,2999,"rr1")
  self.assertEqual(app.wallet(13)["hold"],299)
  self.assertTrue(app.reverse_commission("rr1"));self.assertEqual(app.wallet(13)["earned"],0)
  txt=app.wallet_daily_reminder();self.assertIn("daily reminder",txt);self.assertIn("waiting",txt)
  app.do_refer(13);self.assertIn("how your wallet works",self.sent[-1][1]);self.assertIn("ref_13",self.sent[-1][1])
if __name__=="__main__":unittest.main()
