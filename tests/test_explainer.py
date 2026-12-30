import os,sys,tempfile,unittest
from pathlib import Path
from unittest import mock
ROOT=Path(__file__).resolve().parent.parent;sys.path.insert(0,str(ROOT))
os.environ["DB_PATH"]=os.path.join(tempfile.mkdtemp(),"exp.db")
for k,v in {"BOT_TOKEN":"test","PAYSTACK_SECRET_KEY":"sk_test","TG_WEBHOOK_SECRET":"s","ADMIN_IDS":"999"}.items():os.environ[k]=v
class R:
 def json(self):return {"ok":True,"result":{"username":"Ustpaymentbot"}}
with mock.patch("requests.post",return_value=R()):import app

class T(unittest.TestCase):
 def setUp(self):
  self.events=[];self._s=app.send;self._e=app.send_explainer
  app.send=lambda c,t,m=None,html_mode=True:self.events.append(("text",t)) or True
 def tearDown(self):app.send=self._s;app.send_explainer=self._e

 def test_first_start_video_first_then_text_then_choose(self):
  app.send_explainer=lambda uid:self.events.append(("video",uid)) or app._explainer_mark_seen(uid) or True
  app.do_start(21,{"first_name":"Ada"})
  self.assertEqual(self.events[0][0],"video")
  self.assertIn("What is Fun Zone?",self.events[1][1])
  self.assertIn("Choose your year",self.events[2][1])

 def test_returning_skips_video(self):
  app._explainer_mark_seen(22)
  app.send_explainer=lambda uid:self.events.append(("video",uid)) or True
  app.do_start(22,{"first_name":"Bola"})
  self.assertNotIn("video",[e[0] for e in self.events])
  self.assertTrue(any("What is Fun Zone?" in e[1] for e in self.events if e[0]=="text"))

 def test_video_failure_falls_back_to_text(self):
  app.send_explainer=lambda uid:False
  app.do_start(23,{"first_name":"Chidi"})
  texts=[e[1] for e in self.events if e[0]=="text"]
  self.assertTrue(any("What is Fun Zone?" in t for t in texts))
  self.assertTrue(any("Choose your year" in t for t in texts))

 def test_upload_caches_file_id_and_reuses(self):
  app.EXPLAINER_VIDEO_FILE_ID=""
  app.db("DELETE FROM meta WHERE k='explainer_video_file_id'")
  posts=[]
  class DL:
   content=b"\x00\x00\x00\x18ftypisom"+b"x"*200000
   def raise_for_status(self):pass
  class UP:
   def json(self):return {"ok":True,"result":{"video":{"file_id":"FID123"}}}
  def fake_post(url,**kw):posts.append((url,kw));return UP()
  with mock.patch.object(app.requests,"get",return_value=DL()), \
       mock.patch.object(app.requests,"post",side_effect=fake_post):
   self.assertTrue(self._e(24))
  self.assertEqual(app._explainer_file_id(),"FID123")
  self.assertTrue(app._explainer_seen(24))
  self.assertIn("sendVideo",posts[0][0])
  # second send reuses cached file_id via tg, no download
  seen=[]
  app_tg=app.tg;app.tg=lambda m,**kw:seen.append((m,kw)) or {"ok":True}
  try:
   with mock.patch.object(app.requests,"get",side_effect=AssertionError("no download")):
    self.assertTrue(self._e(25))
  finally:app.tg=app_tg
  self.assertEqual(seen[0][1]["video"],"FID123")

 def test_replay_button_and_command(self):
  kb=[b["text"] for row in app.main_keyboard(1)["keyboard"] for b in row]
  self.assertIn("Watch explainer",kb)
  app.send_explainer=lambda uid:self.events.append(("video",uid)) or True
  app.on_message({"chat":{"type":"private"},"from":{"id":26,"first_name":"D"},"text":"/explainer"})
  app.on_message({"chat":{"type":"private"},"from":{"id":26,"first_name":"D"},"text":"Watch explainer"})
  app.on_message({"chat":{"type":"private"},"from":{"id":26,"first_name":"D"},"text":"/start explainer"})
  self.assertEqual([e[0] for e in self.events].count("video"),3)

if __name__=="__main__":unittest.main()
