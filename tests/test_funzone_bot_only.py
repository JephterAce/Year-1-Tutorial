import os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
ROOT=Path(__file__).resolve().parent.parent; sys.path.insert(0,str(ROOT))
os.environ.setdefault("DB_PATH",os.path.join(tempfile.mkdtemp(),"fz.db"))
os.environ["GROUP_ID_FUNZONE"]="-100999"  # stale env must be ignored
for k,v in {"BOT_TOKEN":"test","PAYSTACK_SECRET_KEY":"sk_test","TG_WEBHOOK_SECRET":"s","ADMIN_IDS":"999","GROUP_ID":"-1001","CHANNEL_ID":"-1002","GROUP_ID_Y2":"-1003","GROUP_ID_Y3":"-1004","GROUP_ID_Y4":"-1005"}.items(): os.environ.setdefault(k,v)
class R:
 def json(self): return {"ok":True,"result":{"username":"Ustpaymentbot"}}
with mock.patch("requests.post",return_value=R()): import app
class T(unittest.TestCase):
 def setUp(self):
  self.sent=[]; self._s=app.send
  app.send=lambda c,t,m=None,html_mode=True: self.sent.append((c,t,m)) or True
 def tearDown(self): app.send=self._s
 def test_bot_only_package(self):
  self.assertEqual(app.PACKAGES[5]["group_id"],"")
  self.assertNotIn(-100999,app.known_group_ids())
  self.assertEqual(app.invite_links(5),([],[]))
 def test_send_access_and_links_no_group(self):
  app.grant(42,30,level=5); app.send_access(42,"Welcome",level=5); app.do_links(42)
  self.assertTrue(all(c==42 for c,_,_ in self.sent))
  self.assertIn("inside the bot",self.sent[0][1])
 def test_remove_no_chat_calls(self):
  with mock.patch.object(app,"tg") as tg: app.remove_member(42,5); tg.assert_not_called()
 def test_notices_rotate_year_groups_only(self):
  app.db("DELETE FROM meta WHERE k LIKE 'group_notice%'")
  for i in range(3):
   self.sent.clear(); app.db("DELETE FROM meta WHERE k='group_notice_last'")
   self.assertTrue(app.group_notice_job())
   self.assertEqual([c for c,_,_ in self.sent],["-1001","-1003","-1004","-1005"])
  bodies=" ".join(b for _,b,_ in self.sent)
  self.assertIn("2,999",bodies)
  # rotation covered all three
  self.assertEqual(len(app.GROUP_NOTICES),8)
  self.assertIn("4,999",app.GROUP_NOTICES[1]); self.assertIn("12,999",app.GROUP_NOTICES[1])
  self.assertIn("/funzone",app.GROUP_NOTICES[0]); self.assertIn("daily plant quiz",app.GROUP_NOTICES[2].lower())
 def test_notice_not_due_within_2_days(self):
  app.db("INSERT INTO meta (k,v) VALUES ('group_notice_last',?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",(app.now().isoformat(),))
  self.assertFalse(app.group_notice_job())
 def test_daily_posts_no_funzone_group(self):
  with mock.patch.object(app,"tg",return_value={"ok":True}):
   app.daily_funzone_posts()
  self.assertNotIn("-100999",[str(c) for c,_,_ in self.sent])
  self.assertNotIn(-100999,[c for c,_,_ in self.sent])
if __name__=="__main__": unittest.main()
