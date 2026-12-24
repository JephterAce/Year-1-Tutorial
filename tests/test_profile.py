import os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "prof.db"))
for k, v in {"BOT_TOKEN":"test","PAYSTACK_SECRET_KEY":"sk_test","TG_WEBHOOK_SECRET":"s",
             "ADMIN_IDS":"999","GROUP_ID":"-1001","CHANNEL_ID":"-1002"}.items():
    os.environ.setdefault(k, v)
class FakeResp:
    def __init__(s,p): s._p=p
    def json(s): return s._p
with mock.patch("requests.post", return_value=FakeResp({"ok":True,"result":{"username":"t"}})):
    import app

class ProfileTest(unittest.TestCase):
    def setUp(self):
        for t in ("students","users","subs","payments","scores","suggestions","emails","birthdays"):
            app.db(f"DELETE FROM {t}")
        self.sent=[]; self._send=app.send
        app.send=lambda c,t,m=None,html_mode=True: self.sent.append((c,t,m)) or True
    def tearDown(self):
        app.send=self._send; app._profile_state.clear()
    def msg(self,uid,text):
        app.on_message({"chat":{"type":"private"},"from":{"id":uid,"first_name":"Ada"},"text":text})
    def cb(self,uid,data):
        app.on_callback({"id":"1","from":{"id":uid,"first_name":"Ada"},"data":data})
    def test_full_flow(self):
        app.grant(7,30,level=2); app.save_email(7,"ada@example.com")
        self.assertTrue(app.profile_missing(7)); self.assertTrue(app.prompt_profile(7))
        self.cb(7,"prof:start"); self.msg(7,"Adaeze Chiamaka Okafor")
        self.cb(7,"prof:gender:female"); self.msg(7,"2004-05-17")
        self.msg(7,"Rivers State University"); self.msg(7,"Plant Science and Biotechnology")
        self.cb(7,"prof:level:2"); self.msg(7,"Rivers"); self.msg(7,"08031234567")
        self.msg(7,"BIO101, genetics"); self.cb(7,"prof:target:exams"); self.cb(7,"prof:ref:friend")
        r=app.get_student(7)
        self.assertEqual((r["full_name"],r["gender"],r["study_level"],r["profile_complete"]),
                         ("Adaeze Chiamaka Okafor","female",2,1))
        self.assertFalse(app.profile_missing(7))
        bd=app.db("SELECT * FROM birthdays WHERE tg_id=7",(),"one")
        self.assertEqual((bd["month"],bd["day"]),(5,17))
        self.assertIn("Profile complete", self.sent[-1][1])
    def test_skip_and_validation(self):
        self.cb(8,"prof:start"); self.msg(8,"Ada")  # one name rejected
        self.assertIn(8, app._profile_state)
        self.msg(8,"Ada Okafor"); self.cb(8,"prof:gender:prefer_not_say")
        self.msg(8,"not-a-date"); self.msg(8,"21")  # age accepted
        for _ in range(2): self.cb(8,"prof:skip")  # school, department
        self.cb(8,"prof:level:1")
        for _ in range(3): self.cb(8,"prof:skip")  # state phone weak
        self.cb(8,"prof:target:siwes"); self.cb(8,"prof:ref:other")
        r=app.get_student(8); self.assertEqual((r["age"],r["target"],r["profile_complete"]),(21,"siwes",1))
    def test_report_csv_endpoint(self):
        app.record_user({"id":7,"first_name":"Ada","username":"ada"})
        app.grant(7,30,level=2); app.save_email(7,"ada@example.com")
        app.db("INSERT INTO students (tg_id,full_name,gender,age,school,study_level,weak_courses,target,profile_complete) VALUES (7,'Ada Okafor','female',21,'RSU',2,'BIO101','exams',1)")
        app.db("INSERT INTO payments (ref,tg_id,email,amount,paid_at,level) VALUES ('r1',7,'ada@example.com',5000,'2026-12-01',2)")
        rep=app.students_report()
        for x in ("Profiles complete: <b>1/1</b>","female: 1","Y2: 1","BIO101: 1"): self.assertIn(x,rep)
        csv_text=app.students_csv().decode("utf-8-sig")
        self.assertIn("full_name",csv_text); self.assertIn("Ada Okafor",csv_text)
        self.assertIn("ada@example.com",csv_text)
        c=app.app.test_client()
        app.EXPORT_TOKEN=""
        self.assertEqual(c.get("/export/students.csv?token=x").status_code,404)
        app.EXPORT_TOKEN="sekret"
        self.assertEqual(c.get("/export/students.csv?token=wrong").status_code,404)
        ok=c.get("/export/students.csv",headers={"X-Export-Token":"sekret"})
        self.assertEqual(ok.status_code,200); self.assertIn(b"Ada Okafor",ok.data)
        app.EXPORT_TOKEN=""
if __name__=="__main__": unittest.main()
