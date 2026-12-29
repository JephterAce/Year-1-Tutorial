import os,sys,tempfile,unittest
from pathlib import Path
from unittest import mock
from datetime import timedelta
ROOT=Path(__file__).resolve().parent.parent;sys.path.insert(0,str(ROOT))
os.environ["DB_PATH"]=os.path.join(tempfile.mkdtemp(),"up.db")
for k,v in {"BOT_TOKEN":"test","PAYSTACK_SECRET_KEY":"sk_test","TG_WEBHOOK_SECRET":"s","ADMIN_IDS":"999","GROUP_ID":"-1001","CHANNEL_ID":"-1002","GROUP_ID_Y2":"-1003","GROUP_ID_Y3":"-1004","GROUP_ID_Y4":"-1005"}.items():os.environ.setdefault(k,v)
class R:
 def json(self):return {"ok":True,"result":{"username":"Ustpaymentbot"}}
with mock.patch("requests.post",return_value=R()):import app
class T(unittest.TestCase):
 def setUp(self):
  self.sent=[];self._s=app.send;app.send=lambda c,t,m=None,html_mode=True:self.sent.append((c,t,m)) or True
 def tearDown(self):app.send=self._s
 def test_packages_prices(self):
  self.assertEqual((app.package(6)["price"],app.package(6)["days"]),(2999,7))
  self.assertEqual(app.package(7)["price"],1999);self.assertEqual(app.package(8)["price"],4999)
  self.assertEqual(app.plan_terms(2,"bundle"),(6999,30))
  self.assertIn("Offers",str(app.level_keyboard()));self.assertIn("Bundle",app.offers_text())
 def test_gating(self):
  app.handle_funzone_callback(21,"templates");self.assertIn("Practical Mastery",self.sent[-1][1])
  app.grant(21,30,level=7);app.handle_funzone_callback(21,"practical");self.assertIn("Sample data",self.sent[-1][1])
  app.handle_funzone_callback(22,"siwes");self.assertIn("SIWES",self.sent[-1][1])
  app.grant(22,30,level=8);app.handle_funzone_callback(22,"siwes");self.assertIn("Logbook",self.sent[-1][1])
  app.grant(23,7,level=6);app.start_drill(23,"mock",2);self.assertTrue(any("Mock Exam begins" in b for _,b,_ in self.sent))
 def test_certcv_and_admin_levels(self):
  app.grant(24,30,level=5);app.handle_funzone_callback(24,"certcv");self.assertIn("Certificate + CV",self.sent[-1][1])
  app._ask_level(999,{"action":"grant","target":24});self.assertIn("adm:level:8",str(self.sent[-1][2]))
 def test_winback_and_upsell_weekly(self):
  exp=(app.today()-timedelta(days=3)).isoformat()
  app.db("INSERT OR REPLACE INTO subs (tg_id,level,expiry,removed) VALUES (25,1,?,0)",(exp,))
  self.assertEqual(app.winback_job(),1);self.assertEqual(app.winback_job(),0)
  self.assertIn("3 days ago",self.sent[-1][1])
  app.db("INSERT OR IGNORE INTO users (tg_id,first_name,joined,blocked) VALUES (26,'A',?,0)",(app.today().isoformat(),))
  app.grant(26,30,level=1)
  self.assertGreaterEqual(app.private_upsell_job(),1);n=len(self.sent)
  app.private_upsell_job();self.assertEqual(len(self.sent),n)  # weekly cap
 def test_group_rotation(self):
  self.assertGreaterEqual(len(app.SIDE_HUSTLE_SCRIPTS),24)
  joined=" ".join(app.SIDE_HUSTLE_SCRIPTS+app.OFFERS_SCRIPTS);self.assertIn("Side Hustle",joined);self.assertIn("Offers",joined)
if __name__=="__main__":unittest.main()
