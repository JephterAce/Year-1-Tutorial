import os,sys,tempfile,unittest
from pathlib import Path
from unittest import mock
ROOT=Path(__file__).resolve().parent.parent;sys.path.insert(0,str(ROOT))
os.environ["DB_PATH"]=os.path.join(tempfile.mkdtemp(),"onb.db")
for k,v in {"BOT_TOKEN":"test","PAYSTACK_SECRET_KEY":"sk_test","TG_WEBHOOK_SECRET":"s","ADMIN_IDS":"999","BUSINESS_NAME":"Year 1 Tutorials"}.items():os.environ[k]=v
class R:
 def json(self):return {"ok":True,"result":{"username":"Ustpaymentbot"}}
with mock.patch("requests.post",return_value=R()):import app
class T(unittest.TestCase):
 def setUp(self):
  self.sent=[];self._s=app.send;app.send=lambda c,t,m=None,html_mode=True:self.sent.append((c,t,m)) or True
  self._e=app.send_explainer;app.send_explainer=lambda uid:True  # video-first covered in test_explainer
 def tearDown(self):app.send=self._s;app.send_explainer=self._e
 def test_business_name_years14(self):
  self.assertEqual(app.BUSINESS,"PSB Tutorials Years 1-4")
 def test_start_explains_before_buttons(self):
  app.do_start(11,{"first_name":"Ada"})
  first=self.sent[0][1]
  for x in ("Years 1, 2, 3 and 4","What is Fun Zone?","practice arena","Free Demo Access","Fun Zone Pass","2,999","Side Hustle","Offers","Exam Crash","Practical Mastery","SIWES","Announcements"):
   self.assertIn(x,first)
  self.assertNotIn("Year 1 Tutorials",first)
  # explanation is first message, choose-level buttons come after
  self.assertIn("Choose your year",self.sent[1][1])
 def test_offers_explain_funzone(self):
  t=app.offers_text()
  self.assertIn("practice arena inside this bot",t)
  self.assertIn("Free Demo Access free first",t)
  self.assertIn("even if you are not subscribed",t)
 def test_help_years14(self):
  app.do_help(12);t=self.sent[-1][1]
  self.assertIn("Years 1-4",t);self.assertIn("practice arena",t)
if __name__=="__main__":unittest.main()
