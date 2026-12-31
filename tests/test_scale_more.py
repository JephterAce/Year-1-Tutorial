import os,sys,tempfile,unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock
ROOT=Path(__file__).resolve().parent.parent;sys.path.insert(0,str(ROOT))
os.environ["DB_PATH"]=os.path.join(tempfile.mkdtemp(),"scale2.db")
for k,v in {"BOT_TOKEN":"test","PAYSTACK_SECRET_KEY":"sk_test","TG_WEBHOOK_SECRET":"s","ADMIN_IDS":"999","GROUP_ID":"-1001","CHANNEL_ID":"-1002","GROUP_ID_Y2":"-1003","GROUP_ID_Y3":"-1004","GROUP_ID_Y4":"-1005"}.items():os.environ.setdefault(k,v)
class R:
 def json(self):return {"ok":True,"result":{"username":"Ustpaymentbot","invite_link":"https://t.me/+x"}}
with mock.patch("requests.post",return_value=R()):import app

class T(unittest.TestCase):
 def setUp(self):
  self.sent=[];self._s=app.send;self._tg=app.tg
  app.send=lambda c,t,m=None,html_mode=True:self.sent.append((c,t,m)) or True
  app.tg=lambda m,**k:{"ok":True,"result":{"invite_link":"https://t.me/+x"}}
  app.grant(50,30,level=app.SIWES_LEVEL);app.grant(50,30,level=app.PRACTICAL_LEVEL);app.grant(50,30,level=app.FUNZONE_LEVEL)
 def tearDown(self):app.send=self._s;app.tg=self._tg
 def texts(self):return "\n".join(t for _,t,_ in self.sent)

 def test_rename_offer2(self):
  t=app.offers_text()
  self.assertIn("One Month Level Access",t);self.assertNotIn("Year Monthly",t)
  self.assertIn("4,999",t)
  self.assertIn("2 One Month Level Access",str(app.offers_markup()))

 def test_human_sla_draft_send(self):
  qid=app.queue_human(50,"human-help","My supervisor never sign my logbook, placement wahala")
  r=app.db("SELECT * FROM human_queue WHERE id=?",(qid,),"one")
  self.assertEqual(r["priority"],"urgent");self.assertTrue(r["draft"]);self.assertTrue(r["sla_due"])
  self.assertIn("urgent",app.human_queue_text());self.assertIn("Draft:",app.human_queue_text())
  self.assertIn(f"hq:draft:{qid}",str(app.human_queue_markup()))
  app.handle_hq_callback(999,f"hq:draft:{qid}")
  r=app.db("SELECT * FROM human_queue WHERE id=?",(qid,),"one")
  self.assertEqual(r["status"],"answered");self.assertIn("Emmanuel don reply",self.texts())
  # typed reply path
  qid2=app.queue_human(50,"human-help","Question about defence")
  app.handle_hq_callback(999,f"hq:reply:{qid2}")
  self.assertTrue(app.hq_reply_text(999,"Practise your 3-minute summary."))
  self.assertEqual(app.db("SELECT status FROM human_queue WHERE id=?",(qid2,),"one")["status"],"answered")

 def test_sla_overdue_alert_once(self):
  qid=app.queue_human(51,"human-help","payment access locked")
  old=(app.now()-timedelta(hours=30)).isoformat()
  app.db("UPDATE human_queue SET created=? WHERE id=?",(old,qid))
  n1=app.sla_alert_job();n2=app.sla_alert_job()
  self.assertGreaterEqual(n1,1);self.assertEqual(n2,0)
  self.assertIn("SLA overdue",self.texts())

 def test_complaint_draft(self):
  app.complaint_category(60,0)
  app.complaint_text(60,"I paid but access never open ref xyz")
  cid=app.db("SELECT MAX(id) m FROM complaints WHERE tg_id=60",(),"one")["m"]
  r=app.db("SELECT * FROM complaints WHERE id=?",(cid,),"one")
  self.assertEqual(r["priority"],"urgent");self.assertTrue(r["draft"])
  app.handle_complaint_callback(999,f"comp:draft:{cid}")
  self.assertEqual(app.db("SELECT status FROM complaints WHERE id=?",(cid,),"one")["status"],"answered")

 def test_payout_prep_pack(self):
  app.db("INSERT INTO payouts (tg_id,amount,bank,acct_no,acct_name,status,created) VALUES (50,2500,'GTBank','0123456789','Ada Student','pending',?)",(app.now().isoformat(),))
  pid=app.db("SELECT MAX(id) m FROM payouts",(),"one")["m"]
  r=app.db("SELECT * FROM payouts WHERE id=?",(pid,),"one")
  t=app.payout_prep_text(r)
  self.assertIn("Fraud checks",t);self.assertIn("<code>0123456789</code>",t)
  self.assertIn("manual",t);self.assertIn("Narration",t)
  app.handle_payout_admin(999,f"adm:pay:prep:{pid}")
  self.assertIn("Payout prep pack",self.texts())

 def test_richer_marking_plan_review(self):
  app._sessions[50]={"kind":"mock","qs":[
    {"course":"BIO101","question":"Powerhouse of cell?","answer":"Mitochondrion produces ATP"},
    {"course":"CHM101","question":"Symbol for sodium?","answer":"Na"}],
   "idx":0,"score":0,"started":0,"daily":False,"missed":[],"results":[]}
  app.drill_answer(50,"nucleus")
  self.assertIn("Your answer missed",self.texts())
  app.drill_answer(50,"Na")
  t=self.texts()
  self.assertIn("weak-topic plan",t);self.assertIn("Question-by-question review",t)
  self.assertIn("Day 1",t)

 def test_more_formats(self):
  app.do_practical_tools(50)
  m=str(self.sent[-1][2])
  for x in ("Anatomy","Ecology","Genetics","Soil science","Tissue culture","Physiology"):
   self.assertIn(x,m)
  app.tool_start(50,"practical","genetics")
  for a in ["Pea cross","Inheritance ratio","Seeds, pots","Cross tall x short","3 tall 1 short","chi-square"]:
   app.tool_text(50,a)
  self.assertIn("Punnett",self.texts())
  app.do_siwes_tools(50);self.assertIn("Seminar slides",str(self.sent[-1][2]))
  app.tool_start(50,"seminar")
  for a in ["Agro Ltd field unit","Planting, records","Rain delayed planting, rescheduled"]:
   app.tool_text(50,a)
  self.assertIn("SEMINAR SLIDES",self.texts())
  app.tool_start(50,"letter")
  for a in ["Agro Ltd","Field unit","June to November 2026"]:
   app.tool_text(50,a)
  self.assertIn("PLACEMENT REQUEST",self.texts());self.assertIn("no fit replace school",self.texts())

 def test_tutor_multi_fallback(self):
  app.GEMINI_API_KEY="test-key"
  calls=[]
  class Resp:
   def __init__(self,ok):self.ok=ok
   def json(self):
    if not self.ok: raise ValueError("bad")
    return {"candidates":[{"content":{"parts":[{"text":"Tutor answer: mitochondria make ATP."}]}}]}
  def fake_post(url,**k):
   calls.append(url)
   return Resp(len(calls)>=2)  # first model fails, second works
  with mock.patch("requests.post",side_effect=fake_post):
   app.ai_tutor(50,"Explain mitochondria ATP production")
  self.assertGreaterEqual(len(calls),2)
  self.assertIn("Tutor answer",self.texts())
  app.GEMINI_API_KEY=""

 def test_padi_nudge_and_renewal_check(self):
  app.db("INSERT INTO combo_orders (tg_id,combo,year,friend_id,friend_year,status,created,updated) VALUES (50,'combo_padi',2,51,2,'paid',?,?)",
         ((app.now()-timedelta(days=1)).isoformat(),(app.now()-timedelta(days=1)).isoformat()))
  n=app.padi_nudge_job()
  self.assertEqual(n,2);self.assertIn("day 1",self.texts())
  self.assertEqual(app.padi_nudge_job(),0)  # no repeat
  # renewal check: expiring sub without reminder today is flagged
  app.db("INSERT INTO subs (tg_id,level,expiry,last_reminded,removed) VALUES (52,1,?,NULL,0) ON CONFLICT(tg_id,level) DO UPDATE SET expiry=excluded.expiry,last_reminded=NULL",
         ((app.today()+timedelta(days=2)).isoformat(),))
  self.assertGreaterEqual(app.renewal_check_job(),1)
  self.assertIn("Renewal automation check",self.texts())

if __name__=="__main__":unittest.main()
