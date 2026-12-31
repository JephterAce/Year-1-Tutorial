import os,sys,tempfile,unittest,json
from pathlib import Path
from unittest import mock
ROOT=Path(__file__).resolve().parent.parent;sys.path.insert(0,str(ROOT))
os.environ["DB_PATH"]=os.path.join(tempfile.mkdtemp(),"combos.db")
for k,v in {"BOT_TOKEN":"test","PAYSTACK_SECRET_KEY":"sk_test","TG_WEBHOOK_SECRET":"s","ADMIN_IDS":"999","GROUP_ID":"-1001","CHANNEL_ID":"-1002","GROUP_ID_Y2":"-1003","GROUP_ID_Y3":"-1004","GROUP_ID_Y4":"-1005"}.items():os.environ.setdefault(k,v)
class R:
 def json(self):return {"ok":True,"result":{"username":"Ustpaymentbot","invite_link":"https://t.me/+x"}}
with mock.patch("requests.post",return_value=R()):import app

def pay_ref(uid,plan,level,order_id=None,price=None):
 price=price or app.COMBO_PACKS[plan]["price"]; days=app.COMBO_PACKS[plan]["days"]
 ref=f"combo_{uid}_{plan}"
 app.db("INSERT INTO refs (ref,tg_id,email,created,level,amount_kobo,days,plan,combo_order_id) VALUES (?,?,?,?,?,?,?,?,?)",
        (ref,uid,"a@b.com",app.now().isoformat(),level,price*100,days,plan,order_id))
 return ref,price

class T(unittest.TestCase):
 def setUp(self):
  self.sent=[];self._s=app.send;self._tg=app.tg
  app.send=lambda c,t,m=None,html_mode=True:self.sent.append((c,t,m)) or True
  app.tg=lambda m,**k:{"ok":True,"result":{"invite_link":"https://t.me/+x"}}
 def tearDown(self):app.send=self._s;app.tg=self._tg
 def verify(self,ref,price,uid,level):
  resp=mock.Mock();resp.json=lambda:{"status":True,"data":{"status":"success","reference":ref,"amount":price*100,"currency":"NGN","channel":"card","metadata":{"telegram_id":uid,"level":level}}}
  with mock.patch("requests.get",return_value=resp):return app.process_payment(ref)
 def test_exact_packs_prices_freebies_offers_unchanged(self):
  exp={"combo_carryover":5999,"combo_lab":3499,"combo_padi":11999,"combo_sewes":9999,"combo_firstclass":24999}
  self.assertEqual({k:v["price"] for k,v in app.COMBO_PACKS.items()},exp)
  self.assertEqual(len(app.offers_list()),8)
  self.assertIn("12,999",app.offers_text());self.assertIn("Combos",app.offers_text())
  app.do_combos(1);t=self.sent[-1][1]
  for x in ("Carryover Clearance","5,999","Lab Report Saver","3,499","Read With Your Padi","11,999","SIWES/Project Buddy","9,999","First Class Journey","24,999","never expire","swap 1-2"):self.assertIn(x,t)
  self.assertNotIn("Sewes",t);self.assertNotIn("Sewes",app.offers_text())  # written SIWES caps; Sewes is spoken only
 def test_hand_smart_surprise_picks_recorded(self):
  app.combo_start(10,"combo_carryover");oid=app.db("SELECT MAX(id) m FROM combo_orders WHERE tg_id=10",(),"one")["m"]
  app.combo_year(10,oid,2);app.combo_style(10,oid,"hand")
  app.combo_course(10,oid,"PSB201");app.combo_course(10,oid,"BCH201");app.combo_summary(10,oid)
  o=app.combo_order(oid);self.assertEqual(app._combo_picks(o),["PSB201","BCH201"]);self.assertEqual(o["pick_style"],"hand")
  app.combo_start(11,"combo_firstclass");oid2=app.db("SELECT MAX(id) m FROM combo_orders WHERE tg_id=11",(),"one")["m"]
  app.db("INSERT INTO students (tg_id,weak_courses) VALUES (11,'BIO101, CHM101') ON CONFLICT(tg_id) DO UPDATE SET weak_courses='BIO101, CHM101'")
  app.combo_year(11,oid2,1);app.combo_style(11,oid2,"smart")
  self.assertEqual(app._combo_picks(app.combo_order(oid2))[:2],["BIO101","CHM101"])
  app.combo_start(12,"combo_lab");oid3=app.db("SELECT MAX(id) m FROM combo_orders WHERE tg_id=12",(),"one")["m"]
  app.combo_year(12,oid3,3);app.combo_style(12,oid3,"surprise")
  self.assertEqual(len(app._combo_picks(app.combo_order(oid3))),4)
 def test_carryover_payment_grants_and_freebies_swap_then_lock(self):
  app.combo_start(20,"combo_carryover");oid=app.db("SELECT MAX(id) m FROM combo_orders WHERE tg_id=20",(),"one")["m"]
  app.combo_year(20,oid,2);app.combo_style(20,oid,"smart")
  ref,price=pay_ref(20,"combo_carryover",2,oid)
  self.assertEqual(self.verify(ref,price,20,2),"ok")
  self.assertEqual(self.verify(ref,price,20,2),"duplicate")
  self.assertIsNotNone(app.get_sub(20,2));self.assertIsNotNone(app.get_sub(20,5))
  self.assertEqual(len(app.freebies_of(20)),4)
  picks=app._combo_picks(app.combo_order(oid));old=picks[0]
  new=[c for c in app.COMBO_COURSES[2] if c not in picks][0]
  app.combo_swap_in(20,oid,old,new);self.assertIn(new,app._combo_picks(app.combo_order(oid)))
  app.combo_begin(20,oid)
  picks2=app._combo_picks(app.combo_order(oid))
  app.combo_swap_in(20,oid,picks2[0],[c for c in app.COMBO_COURSES[2] if c not in picks2][0])
  self.assertEqual(app._combo_picks(app.combo_order(oid)),picks2)  # locked after start
 def test_padi_both_granted_freebies_both(self):
  app.db("INSERT OR IGNORE INTO users (tg_id,first_name,username,joined) VALUES (31,'Padi','padi31',?)",(app.now().isoformat(),))
  app.combo_start(30,"combo_padi");oid=app.db("SELECT MAX(id) m FROM combo_orders WHERE tg_id=30",(),"one")["m"]
  app.combo_year(30,oid,2);app.combo_year(30,oid,3,friend=True)
  self.assertTrue(app.combo_friend_text(30,"@padi31"))
  app.combo_style(30,oid,"surprise")
  ref,price=pay_ref(30,"combo_padi",2,oid)
  self.assertEqual(self.verify(ref,price,30,2),"ok")
  for uid,lvl in ((30,2),(31,3)):
   self.assertIsNotNone(app.get_sub(uid,lvl));self.assertIsNotNone(app.get_sub(uid,5))
   self.assertEqual(len(app.freebies_of(uid)),4)
 def test_lab_sewes_firstclass_grants(self):
  for uid,plan,level,check in ((40,"combo_lab",7,7),(41,"combo_sewes",8,8),(42,"combo_firstclass",4,4)):
   app.combo_start(uid,plan);oid=app.db("SELECT MAX(id) m FROM combo_orders WHERE tg_id=?",(uid,),"one")["m"]
   app.combo_year(uid,oid,4 if plan!="combo_sewes" else 4);app.combo_style(uid,oid,"smart")
   ref,price=pay_ref(uid,plan,level,oid)
   self.assertEqual(self.verify(ref,price,uid,level),"ok",plan)
   self.assertIsNotNone(app.get_sub(uid,check),plan)
   self.assertTrue(len(app.freebies_of(uid))>=4,plan)
  self.assertIsNotNone(app.get_sub(41,5));self.assertIsNotNone(app.get_sub(42,5))
 def test_mismatch_no_grant_and_refinery(self):
  ref,price=pay_ref(50,"combo_lab",7)
  resp=mock.Mock();resp.json=lambda:{"status":True,"data":{"status":"success","reference":ref,"amount":100,"currency":"NGN","metadata":{"telegram_id":50,"level":7}}}
  with mock.patch("requests.get",return_value=resp):self.assertEqual(app.process_payment(ref),"mismatch")
  self.assertIsNone(app.get_sub(50,7))
  self.assertIn("Combo orders",app.admin_freebies_text())
if __name__=="__main__":unittest.main()

class Briefs(unittest.TestCase):
 def setUp(self):
  self.sent=[];self._s=app.send
  app.send=lambda c,t,m=None,html_mode=True:self.sent.append((c,t,m)) or True
 def tearDown(self):app.send=self._s
 def test_every_offer_and_combo_has_indented_writeup(self):
  for n,title,brief in app.offers_list():
   self.assertGreater(len(brief),80,(n,title))
  text=app.offers_text()
  for n,title,brief in app.offers_list():
   self.assertIn(f"    {n}. <b>{title}</b>\n        {brief}",text)
  for key in app.COMBO_ORDER:
   c=app.COMBO_PACKS[key]
   self.assertGreater(len(c["brief"]),80,key)
   self.assertIn(f"            {c['brief']}",text)  # indented under combo in Offers
  app.do_combos(99);ct=self.sent[-1][1]
  for i,key in enumerate(app.COMBO_ORDER,1):
   c=app.COMBO_PACKS[key]
   self.assertIn(f"    {i}. <b>{c['name']} - {app.naira(c['price'])}</b>\n        {c['brief']}\n        Free:",ct)
