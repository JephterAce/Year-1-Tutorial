import os, unittest
os.environ.pop("DATABASE_URL", None)
import exam_resources as er
class ExamResourcesTest(unittest.TestCase):
    def test_tiers_30min_deep(self):
        for tier, drills in (("basic",8),("advanced",12),("pro",15)):
            s = er.session("NECO","biology",tier)
            self.assertEqual(s["total_minutes"],30)
            self.assertEqual(sum(p["minutes"] for p in s["phases"]),30)
            self.assertEqual(len(s["drills"]),drills)
            self.assertTrue(s["teaching"]["sections"])
            self.assertTrue(s["worked_solutions"])
            self.assertTrue(s["traps"])
    def test_intl_and_topic(self):
        s = er.session("SAT","general-mathematics","pro")
        self.assertEqual(s["price_kobo"],500000)
        self.assertTrue(er.topics_for("biology"))
if __name__=="__main__": unittest.main()
