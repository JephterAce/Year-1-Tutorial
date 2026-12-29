import os,sys,tempfile,unittest
from pathlib import Path
from unittest import mock
ROOT=Path(__file__).resolve().parent.parent;sys.path.insert(0,str(ROOT))
os.environ["DB_PATH"]=os.path.join(tempfile.mkdtemp(),"tr.db")
for k,v in {"BOT_TOKEN":"test","PAYSTACK_SECRET_KEY":"sk_test","TG_WEBHOOK_SECRET":"s","ADMIN_IDS":"999","GROUP_ID":"-1001","CHANNEL_ID":"-1002","GROUP_ID_Y2":"-1003","GROUP_ID_Y3":"-1004","GROUP_ID_Y4":"-1005"}.items():os.environ.setdefault(k,v)
class R:
 def json(self):return {"ok":True,"result":{"username":"Ustpaymentbot"}}
with mock.patch("requests.post",return_value=R()):import app
class T(unittest.TestCase):
 def setUp(self):
  self.sent=[];self._s=app.send;app.send=lambda c,t,m=None,html_mode=True:self.sent.append((c,t,m)) or True
  for tb in ("meta","users","subs","script_usage","taste_usage"):app.db(f"DELETE FROM {tb}")
 def tearDown(self):app.send=self._s
 def test_pool(self):
  self.assertGreaterEqual(len(app.FREE_TASTING_SCRIPTS),12)
  self.assertEqual(len(set(app.FREE_TASTING_SCRIPTS)),len(app.FREE_TASTING_SCRIPTS))
  seen=[app.next_script("free_tasting","aud:x","G","C") for _ in range(len(app.FREE_TASTING_SCRIPTS))]
  self.assertEqual(len(set(seen)),len(seen))
  for s in seen:
   self.assertIn("Side Hustle",s);self.assertIn("not currently subscribed",s)
   self.assertIn("2,999",s);self.assertIn("number <b>4</b>",s);self.assertIn("number <b>8</b>",s)
 def test_group_rotation_tasting_every_other(self):
  kinds=[]
  for i in range(4):
   app.db("DELETE FROM meta WHERE k='group_notice_last'");self.sent=[]
   self.assertTrue(app.group_notice_job())
   txt=[b for c,b,_ in self.sent if str(c).startswith("-100")][0]
   kinds.append("tasting" if "Free Demo Access" in txt and "BEGIN YOUR JOURNEY" in txt else ("side" if "OPEN SIDE HUSTLE" in txt or "choose number <b>8" in txt else "offers"))
   if kinds[-1]=="tasting":
    self.assertIn("Side Hustle",txt);self.assertIn("remaining tries",txt)
  self.assertEqual(kinds,["tasting","side","tasting","offers"])
 def test_private_nonpayer_tasting(self):
  app.db("INSERT INTO users (tg_id,first_name,blocked) VALUES (42,'A',0)")
  self.assertEqual(app.private_upsell_job(),1)
  self.assertIn("Free Demo Access",self.sent[-1][1]);self.assertIn("Free Demo Access left",self.sent[-1][1])
  self.assertIn("Side Hustle",self.sent[-1][1])
  app.db("DELETE FROM meta WHERE k='upsell_last:42'");self.sent=[]
  app.private_upsell_job();self.assertIn("Side Hustle",self.sent[-1][1])
  app.db("DELETE FROM meta WHERE k='upsell_last:42'");self.sent=[]
  app.private_upsell_job();self.assertIn("Free Demo Access",self.sent[-1][1])
 def test_deep_link(self):
  app.on_message({"chat":{"type":"private","id":7},"from":{"id":7,"first_name":"A"},"text":"/start tasting"})
  self.assertIn("FREE DEMO ACCESS",self.sent[-1][1])
  self.assertIn("/tasting",app.GROUP_DEEP_LINKS)
if __name__=="__main__":unittest.main()
