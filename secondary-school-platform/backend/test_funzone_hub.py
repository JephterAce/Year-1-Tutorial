"""Fun Zone journey hub + floating pop-up button (static, no payment code)."""
import pathlib, unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]
FUN = (ROOT / "frontend" / "fun.html").read_text()
JS = (ROOT / "frontend" / "think-tank-features.js").read_text()
CSS = (ROOT / "frontend" / "think-tank-features.css").read_text()

class FunZoneHubTest(unittest.TestCase):
    def test_hub_under_hero_with_groups(self):
        self.assertLess(FUN.index('id="heroTitle"'), FUN.index('id="fun-hub"'))
        self.assertLess(FUN.index('id="fun-hub"'), FUN.index('id="countdown"'))
        for text in ("Begin your journey", "Free to start", "Fun Zone Pass",
                     "TEST DRILLER", "Join / Upgrade", "hubStatus", "hubSearch"):
            self.assertIn(text, FUN)
    def test_section_anchors_exist(self):
        for anchor in ("daily-challenge","leaderboard","badges","lesson-cards",
                       "invite","avatar","study-partners","exam-plan","plans",
                       "battle","countdown"):
            self.assertIn(f'id="{anchor}"', FUN)
            self.assertIn(f'data-target="{anchor}"', FUN)
    def test_locked_and_search_never_blank(self):
        self.assertIn('data-locked="study_partners"', FUN)
        self.assertIn('data-locked="exam_plan"', FUN)
        self.assertIn("here are all your options", FUN)
        self.assertIn("Coming soon, honestly", FUN)
    def test_floating_button_and_sheet(self):
        for text in ("ttFunBtn", "ttFunSheet", "Begin your journey, champion",
                     "Free to start", "Fun Zone Pass", "TEST DRILLER",
                     "ttFunSearch", "ttFunClose", "ttFunBack",
                     "/api/v1/advanced/bundle/status", "__ttOpenFunZone"):
            self.assertIn(text, JS)
        self.assertIn(".tt-fun-btn{position:fixed;left:14px;bottom:14px", CSS)
        self.assertIn(".tt-fun-sheet{position:fixed;left:14px", CSS)
        # help bot stays bottom-right: no overlap
        self.assertIn(".tt-bot-wrap{position:fixed;right:14px;bottom:14px", CSS)
    def test_no_checkout_change_in_hub(self):
        hub = FUN[FUN.index('id="fun-hub"'):FUN.index('id="countdown"')]
        self.assertNotIn("checkout", hub.lower().replace("secure checkout", ""))
        self.assertNotIn("paystack", hub.lower())

if __name__ == "__main__":
    unittest.main()
