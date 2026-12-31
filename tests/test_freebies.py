import os,sys,tempfile,unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock
ROOT=Path(__file__).resolve().parent.parent;sys.path.insert(0,str(ROOT))
os.environ["DB_PATH"]=os.path.join(tempfile.mkdtemp(),"freebies.db")
for k,v in {"BOT_TOKEN":"test","PAYSTACK_SECRET_KEY":"sk_test","TG_WEBHOOK_SECRET":"s","ADMIN_IDS":"999"}.items():os.environ[k]=v
class R:
 def json(self):return {"ok":True,"result":{"username":"Ustpaymentbot"}}
with mock.patch("requests.post",return_value=R()):import app

class T(unittest.TestCase):
 def setUp(self):
  self.sent=[];self._s=app.send
  app.send=lambda c,t,m=None,html_mode=True:self.sent.append((c,t,m)) or True
  app.db("DELETE FROM freebies")
 def tearDown(self):app.send=self._s

 def test_combo_packs_live_offers_unchanged(self):
  self.assertEqual(len(app.COMBO_PACKS),5)
  self.assertEqual(len(app.offers_list()),8)
  self.assertEqual(app.grant_freebies_for_payment(11,1,"monthly","ref_none"),[])

 def test_grant_announces_immediately_never_expires_idempotent(self):
  row=app.grant_freebie(12,"mock_exam","Test Combo","ref_1","Free Mock Exam")
  self.assertIsNotNone(row);self.assertIsNone(row["used_at"])
  self.assertTrue(any("never expire" in t for _,t,_ in self.sent))
  self.assertIsNone(app.grant_freebie(12,"mock_exam","Test Combo","ref_1"))
  self.assertEqual(len(app.freebies_of(12)),1)
  cols={r["name"] for r in app.db("PRAGMA table_info(freebies)",(),"all")}
  self.assertTrue({"tg_id","type","source_pack","payment_ref","granted_at","used_at"}<=cols)
  self.assertNotIn("expiry",cols)

 def test_combo_hook_grants_all_and_announces_once(self):
  app.COMBO_PACKS["testcombo"]={"name":"Test Combo","freebies":[{"type":"mock_exam","title":"Free Mock Exam"},"viva_drill"]}
  try:
   granted=app.grant_freebies_for_payment(13,2,"testcombo","ref_2")
   self.assertEqual(len(granted),2)
   self.assertEqual(app.grant_freebies_for_payment(13,2,"testcombo","ref_2"),[])
   self.assertEqual(len(app.freebies_of(13,unused_only=True)),2)
   self.assertTrue(any("My Freebies" in t for _,t,_ in self.sent))
  finally:app.COMBO_PACKS.pop("testcombo",None)

 def test_wallet_button_command_and_mark_used_flow(self):
  kb=[b["text"] for row in app.main_keyboard(14)["keyboard"] for b in row]
  self.assertIn("My Freebies",kb)
  row=app.grant_freebie(14,"cv_review","Test Combo","ref_3","Free CV Review",announce=False)
  app.on_message({"chat":{"type":"private"},"from":{"id":14,"first_name":"D"},"text":"/freebies"})
  self.assertTrue(any("My Freebies wallet" in t for _,t,_ in self.sent))
  app.on_callback({"id":"1","from":{"id":14},"data":f"freebie:use:{row['id']}"})
  self.assertTrue(any("Mark" in t and "as used" in t for _,t,_ in self.sent))
  app.on_callback({"id":"2","from":{"id":14},"data":f"freebie:confirm:{row['id']}"})
  self.assertIsNotNone(app.freebies_of(14)[0]["used_at"])
  self.assertFalse(app.mark_freebie_used(15,row["id"]))  # not theirs

 def test_daily_reminder_repeats_until_used(self):
  row=app.grant_freebie(16,"study_plan","Test Combo","ref_4","Free Study Plan")
  self.assertEqual(app.freebie_reminder_job(),0)  # grant day: immediate already sent
  app.db("UPDATE freebies SET granted_at=? WHERE id=?",
         ((app.now()-timedelta(days=2)).isoformat(),row["id"]))
  self.assertEqual(app.freebie_reminder_job(),1)
  self.assertEqual(app.freebie_reminder_job(),0)  # once per day
  r=app.freebies_of(16)[0]
  self.assertGreaterEqual(r["announcement_count"],2);self.assertEqual(r["reminder_count"],1)
  app.mark_freebie_used(16,row["id"])
  app.db("UPDATE freebies SET last_reminded_at=NULL WHERE id=?",(row["id"],))
  self.assertEqual(app.freebie_reminder_job(),0)  # stops once used

 def test_refinery_visibility(self):
  app.grant_freebie(17,"mock_exam","Test Combo","ref_5",announce=False)
  text=app.admin_freebies_text()
  self.assertIn("Total granted: <b>1</b>",text);self.assertIn("Unused: <b>1</b>",text)
  kb=[b["text"] for row in app.admin_markup()["inline_keyboard"] for b in row]
  self.assertTrue(any(t.startswith("Freebies / Combos (") for t in kb))

if __name__=="__main__":unittest.main()
