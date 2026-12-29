import pathlib, unittest
from side_hustle import commission_kobo, hold_days, fraud_flags, validate_payout, SideHustleError, ANNOUNCE
ROOT=pathlib.Path(__file__).resolve().parent.parent
class T(unittest.TestCase):
 def test_commission(self): self.assertEqual(commission_kobo(499900),49990)
 def test_holds(self): self.assertEqual((hold_days([]),hold_days(['x'])),(7,21))
 def test_flags(self):
  self.assertIn('same_email',fraud_flags({'id':'1','email':'a@b.c'},{'id':'2','email':'A@b.c'}))
  self.assertIn('rapid_referrals_5_in_24h',fraud_flags({'id':'1'},{'id':'2'},5))
  self.assertIn('circular_referral',fraud_flags({'id':'1'},{'id':'2'},0,True))
 def test_payout_rules(self):
  self.assertTrue(validate_payout(200000,200000))
  for amt,avail,frozen in [(199999,999999,False),(5000001,9999999,False),(300000,200000,False),(200000,200000,True)]:
   with self.assertRaises(SideHustleError): validate_payout(amt,avail,frozen)
 def test_announce_not_subscribed(self): self.assertIn('not currently subscribed',ANNOUNCE)
 def test_wiring(self):
  app=(ROOT/'backend/app.py').read_text(); db=(ROOT/'backend/database.py').read_text()
  cr=(ROOT/'backend/control_room.py').read_text()
  self.assertIn('/api/v1/side-hustle/wallet',app); self.assertIn('credit_first_payment',db)
  self.assertIn('payouts_pending',cr)
  self.assertTrue((ROOT/'backend/migrations/046_side_hustle_referrals.sql').exists())
  self.assertTrue((ROOT/'frontend/side-hustle.html').exists())
if __name__=='__main__': unittest.main()
