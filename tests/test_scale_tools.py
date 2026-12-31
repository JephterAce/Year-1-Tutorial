import os,sys,tempfile,unittest
from pathlib import Path
from unittest import mock
ROOT=Path(__file__).resolve().parent.parent;sys.path.insert(0,str(ROOT))
os.environ["DB_PATH"]=os.path.join(tempfile.mkdtemp(),"scale.db")
for k,v in {"BOT_TOKEN":"test","PAYSTACK_SECRET_KEY":"sk_test","TG_WEBHOOK_SECRET":"s","ADMIN_IDS":"999","GROUP_ID":"-1001","CHANNEL_ID":"-1002","GROUP_ID_Y2":"-1003","GROUP_ID_Y3":"-1004","GROUP_ID_Y4":"-1005"}.items():os.environ.setdefault(k,v)
class R:
 def json(self):return {"ok":True,"result":{"username":"Ustpaymentbot","invite_link":"https://t.me/+x"}}
with mock.patch("requests.post",return_value=R()):import app

class T(unittest.TestCase):
 def setUp(self):
  self.sent=[];self.docs=[];self._s=app.send;self._d=app.send_document;self._tg=app.tg
  app.send=lambda c,t,m=None,html_mode=True:self.sent.append((c,t,m)) or True
  app.send_document=lambda c,f,d,cap="":self.docs.append((c,f,d,cap)) or True
  app.tg=lambda m,**k:{"ok":True,"result":{"invite_link":"https://t.me/+x"}}
  app.grant(50,30,level=app.SIWES_LEVEL);app.grant(50,30,level=app.PRACTICAL_LEVEL);app.grant(50,30,level=app.FUNZONE_LEVEL)
 def tearDown(self):app.send=self._s;app.send_document=self._d;app.tg=self._tg
 def texts(self):return "\n".join(t for _,t,_ in self.sent)
 def flow(self,uid,kind,answers,fmt=""):
  app.tool_start(uid,kind,fmt)
  for a in answers:app.tool_text(uid,a)
 def test_logbook_weekly_pdf(self):
  self.flow(50,"logbook",["today","RSU Farm","Planted maize plots","Measured spacing 75x25cm with supervisor","Spacing affects yield; rain delayed work"])
  self.assertIn("SIWES LOGBOOK ENTRY",self.texts());self.assertIn("cannot sign",self.texts())
  app.logbook_weekly(50);self.assertIn("WEEKLY SUMMARY",self.texts())
  eid=app.db("SELECT MAX(id) m FROM tool_entries WHERE tg_id=50",(),"one")["m"]
  app.handle_tool_callback(50,f"tool:pdf:{eid}")
  self.assertTrue(self.docs[-1][2].startswith(b"%PDF"))
 def test_report_project_practical_cv_calc(self):
  self.flow(50,"report",["Agro Ltd, crop production","Field unit","12","Planting, weeding, record keeping"])
  self.assertIn("CHAPTER FIVE",self.texts())
  self.flow(50,"project",["tissue culture","cassava"])
  self.assertIn("in vitro",self.texts());self.assertIn("CHAPTER GUIDE",self.texts())
  self.flow(50,"practical",["Gram staining","Identify bacteria","Slides, crystal violet","Smear, stain, rinse, observe","Purple cocci seen","none"],"micro")
  self.assertIn("PRACTICAL REPORT (micro format)",self.texts());self.assertIn("Sterility",self.texts())
  self.flow(50,"cv",["microscopy, tissue culture","SIWES at Agro Ltd","internship"])
  self.assertIn("CORE SKILLS",self.texts())
  app.calc_text(50,"12 15 13 14");self.assertIn("Mean: <b>13.50</b>",self.texts())
 def test_defence_visit_human_queue(self):
  app.do_defence(50);self.assertIn("Defence Simulator",self.texts())
  app.drill_answer(50,"I worked at a farm unit doing planting")
  self.assertIn("Marking scheme",self.texts())
  app.do_visit_prep(50);self.assertIn("Supervisor Visit Prep",self.texts())
  self.flow(50,"human",["My supervisor never sign my logbook"])
  self.assertIn("human queue",self.texts())
  self.assertIn("never sign",app.human_queue_text())
  self.assertIn("Human queue",str(app.admin_markup()))
 def test_mock_marking_weak_areas(self):
  app._sessions[50]={"kind":"mock","qs":[{"course":"BIO101","question":"Powerhouse?","answer":"Mitochondrion produces ATP"}],
    "idx":0,"score":0,"started":0,"daily":False,"missed":[]}
  app.drill_answer(50,"nucleus")
  t=self.texts();self.assertIn("Marking scheme",t);self.assertIn("Weak areas",t);self.assertIn("BIO101",t)
 def test_tutor_fallback_queue_and_studyplan(self):
  app.GEMINI_API_KEY=""
  app.ai_tutor(50,"zzqqxx unknown topic nowhere")
  self.assertIn("queue",self.texts().lower())
  self.assertIsNotNone(app.db("SELECT * FROM human_queue WHERE tg_id=50 AND kind LIKE 'ai-tutor%'",(),"one"))
  app.db("INSERT INTO students (tg_id,weak_courses) VALUES (50,'BIO101, CHM101') ON CONFLICT(tg_id) DO UPDATE SET weak_courses='BIO101, CHM101'")
  app.do_studyplan(50,7);t=self.texts()
  self.assertIn("Weak courses first",t);self.assertIn("Day 7",t)
 def test_gates_and_menus(self):
  app.do_siwes_tools(77);self.assertIn("SIWES",self.texts())  # upsell, no tools
  self.assertNotIn("Logbook builder",self.texts())
  app.do_siwes_tools(50);self.assertIn("Logbook builder",str(self.sent[-1][2]))
  app.do_practical_tools(50);self.assertIn("Microbiology format",str(self.sent[-1][2]))
if __name__=="__main__":unittest.main()

class ComplaintT(unittest.TestCase):
 def setUp(self):
  self.sent=[];self._s=app.send;self._tg=app.tg
  app.send=lambda c,t,m=None,html_mode=True:self.sent.append((c,t,m)) or True
  app.tg=lambda m,**k:{"ok":True,"result":{"invite_link":"https://t.me/+x"}}
 def tearDown(self):app.send=self._s;app.tg=self._tg
 def texts(self):return "\n".join(t for _,t,_ in self.sent)
 def test_complaint_flow_reply_close(self):
  app.do_complaint(60);self.assertIn("Payment / access",str(self.sent[-1][2]))
  app.complaint_category(60,0)
  self.assertTrue(app.complaint_text(60,"I paid yesterday but links never come, ref abc123"))
  self.assertIn("don reach Emmanuel",self.texts())
  self.assertIn("links never come",app.complaints_text())
  self.assertIn("Complaints",str(app.admin_markup()))
  cid=app.db("SELECT MAX(id) m FROM complaints WHERE tg_id=60",(),"one")["m"]
  app.handle_complaint_callback(999,f"comp:reply:{cid}")
  self.assertTrue(app.complaint_reply_text(999,"Sorry my friend, links don resend. Check My links."))
  r=app.db("SELECT * FROM complaints WHERE id=?",(cid,), "one")
  self.assertEqual(r["status"],"answered");self.assertIn("don reply your complaint",self.texts())
 def test_complaint_reminders_everywhere(self):
  self.assertIn("Complaint",app.onboarding_text("Ada"))
  self.assertIn("Complaint",app.offers_text())
  self.assertIn("comp:open",str(app.offers_markup()))
  self.assertIn("Complaint",str(app.main_keyboard(60)))
  app.do_help(60);self.assertIn("/complaint",self.texts())
  app.announce_freebies(60,[{"id":99999,"type":"mock","title":"Mock","source_pack":""}])
  self.assertIn("Complaint",self.texts())
