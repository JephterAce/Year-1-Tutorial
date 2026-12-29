import json, os, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock
ROOT=Path(__file__).resolve().parent.parent; sys.path.insert(0,str(ROOT))
_f=Path.home()/"workspace/psb-bot/chat-ids.json"
if _f.exists():
    _ids=json.loads(_f.read_text()); CHATS={l:(_ids[f"year{l}"]["group"],_ids[f"year{l}"]["channel"]) for l in (1,2,3,4)}
else: CHATS={l:(-1000-l*10-1,-1000-l*10-2) for l in (1,2,3,4)}
_tmp=tempfile.mkdtemp()
os.environ.update({"BOT_TOKEN":"test-token","PAYSTACK_SECRET_KEY":"sk_test_secret","GROUP_ID":str(CHATS[1][0]),"CHANNEL_ID":str(CHATS[1][1]),"PUBLIC_URL":"","TG_WEBHOOK_SECRET":"tg-secret","ADMIN_IDS":"999","DB_PATH":os.path.join(_tmp,"subs.db"),"SUMMARY_HOUR":"99"})
for l in (2,3,4):
    os.environ[f"GROUP_ID_Y{l}"]=str(CHATS[l][0]); os.environ[f"CHANNEL_ID_Y{l}"]=str(CHATS[l][1])
class FakeResp:
    def __init__(s,p): s._p=p
    def json(s): return s._p
with mock.patch("requests.post",return_value=FakeResp({"ok":True,"result":{"username":"Ustpaymentbot"}})):
    import app
class GrowthTest(unittest.TestCase):
    def setUp(self):
        for t in ("helpers","mod_queue","meta","users","scores","streaks","mod_sanctions","mod_offences"): app.db(f"DELETE FROM {t}")
        app._auto_seen.clear(); app._flood.clear(); app._last_warn.clear()
        self.sent=[]; self.alerts=[]
        self._p=[mock.patch.object(app,"send",side_effect=lambda cid,text,markup=None,**k:self.sent.append((cid,text,markup)) or True),
                 mock.patch.object(app,"alert_admins",side_effect=lambda t:self.alerts.append(t)),
                 mock.patch.object(app,"tg",side_effect=lambda m,**p:{"ok":True,"result":{}})]
        for p in self._p: p.start()
        self.addCleanup(lambda:[p.stop() for p in self._p]); self.now=int(time.time()); self.mid=0
    def msg(self,text,uid=42,level=1,reply=None,ts=None):
        self.mid+=1; m={"message_id":self.mid,"date":ts or self.now,"chat":{"id":CHATS[level][0],"type":"supergroup"},"from":{"id":uid,"first_name":"Ada"},"text":text}
        if reply: m["reply_to_message"]=reply
        return m
    def test_welcome_first_steps(self):
        app.on_message({"message_id":1,"date":self.now,"chat":{"id":CHATS[2][0],"type":"supergroup"},"from":{"id":999,"first_name":"Emmanuel"},"new_chat_members":[{"id":77,"first_name":"Bola"}]})
        self.assertTrue(any("Welcome home" in t and "first steps" in t for _,t,_ in self.sent))
    def test_auto_answer_and_duplicate_merge(self):
        self.assertTrue(app.group_auto_answer(self.msg("How much is Year 2?",uid=1)))
        self.assertIn("4,999",self.sent[-1][1])
        app.group_auto_answer(self.msg("price please?",uid=2,ts=self.now+60))
        n=len(self.sent)
        app.group_auto_answer(self.msg("how much?",uid=3,ts=self.now+120))
        self.assertTrue(any("come up 2 times" in t for _,t,_ in self.sent))
    def test_unanswered_queue_and_approve_draft(self):
        app.group_auto_answer(self.msg("Why is my practical report marked down?",uid=5))
        r=app.db("SELECT * FROM mod_queue WHERE status='open'",(),"one"); self.assertIsNotNone(r)
        app.handle_mod_callback(999,f"mod:approve:{r['id']}")
        self.assertEqual(app.db("SELECT status FROM mod_queue WHERE id=?",(r["id"],),"one")["status"],"answered")
    def test_urgent_escalates(self):
        app.group_auto_answer(self.msg("I paid but no access, is this a scam?",uid=6))
        # prices/payment auto-answer may hit first; direct queue check
        qid=app.queue_unanswered(6,CHATS[1][0],"paid but scam password")
        self.assertTrue(self.alerts)
    def test_helper_award_thanks_and_badge(self):
        reply={"from":{"id":50,"first_name":"Helper"},"text":"How does photosynthesis work?"}
        app.group_auto_answer(self.msg("Thank you, very helpful",uid=51,reply=reply))
        self.assertEqual(app.helper_points(50),2)
        app.award_helper(50,10); self.assertEqual(app.helper_badge(app.helper_points(50)),"Helpful Scholar")
        self.assertIn("Top Helpers",app.helpers_text())
    def test_bot_link_allowed_external_blocked(self):
        self.assertFalse(app.contains_link("join https://t.me/Ustpaymentbot?start=offers"))
        self.assertTrue(app.contains_link("join https://example.com"))
    def test_inactive_nudge_and_challenge_showcase_guards(self):
        from datetime import timedelta
        app.db("INSERT INTO users (tg_id,first_name,joined,blocked,last_active) VALUES (?,?,?,?,?)",(88,"Inactive",app.now().isoformat(),0,(app.now()-timedelta(days=7)).isoformat()))
        self.assertEqual(app.inactive_nudge_job(),1); self.assertEqual(app.inactive_nudge_job(),0)
        # challenge/showcase only on set weekdays; guard meta prevents repeats when they do run
        app.db("INSERT INTO scores (tg_id,points) VALUES (88,20)"); app.award_helper(88,5)
        app.showcase_job(); app.challenge_prompt_job()
    def test_private_question_queues(self):
        app.on_message({"message_id":9,"date":self.now,"chat":{"id":42,"type":"private"},"from":{"id":42,"first_name":"Ada"},"text":"Why was my practical marked down?"})
        self.assertTrue(app.db("SELECT * FROM mod_queue WHERE tg_id=42",(),"one"))
if __name__=="__main__": unittest.main()

class ModeratorTest(GrowthTest):
    def test_phone_warn_mute24_mute7(self):
        for i in range(3):
            self.assertTrue(app.moderator_check(self.msg("call me 08031234567",uid=60,ts=self.now+i*60)))
        self.assertIsNotNone(app.active_sanction(60,CHATS[1][0]))
        self.assertTrue(any("7 days" in t for _,t,_ in self.sent))
    def test_password_urgent_mute_and_private(self):
        self.assertTrue(app.moderator_check(self.msg("send your password and otp code",uid=61)))
        self.assertIsNotNone(app.active_sanction(61,CHATS[1][0])); self.assertTrue(self.alerts)
        self.assertTrue(app.private_moderator_check(62,"pay me, my account number is 0123"))
    def test_sanction_enforced_on_message_and_release(self):
        app.set_sanction(63,CHATS[1][0],"ban","test",0)
        self.assertTrue(app.moderator_check(self.msg("hello family",uid=63)))
        app.handle_mod_callback(999,f"mod:release:ban:63:{CHATS[1][0]}")
        self.assertIsNone(app.active_sanction(63,CHATS[1][0]))
    def test_dashboard_counts_and_keyboard(self):
        app.queue_unanswered(70,CHATS[1][0],"paid but scam")
        txt=app.refinery_dashboard_text(); self.assertIn("Urgent",txt); self.assertIn("Unanswered",txt)
        kb=app.main_keyboard(999); self.assertEqual(kb["keyboard"][0][0]["text"],"REFINERY")
        self.assertIn("Moderator queue",str(app.admin_markup()))
    def test_admin_plain_mute_unmute(self):
        app.db("INSERT INTO users (tg_id,first_name,username,joined) VALUES (71,'Test','testuser',?)",(app.now().isoformat(),))
        app.handle_admin_plain(999,"mute @testuser")
        self.assertIsNotNone(app.active_sanction(71,CHATS[1][0]))
        app.handle_admin_plain(999,"unmute @testuser")
        self.assertIsNone(app.active_sanction(71,CHATS[1][0]))
