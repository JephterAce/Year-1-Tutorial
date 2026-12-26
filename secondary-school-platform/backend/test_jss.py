import json, unittest
from pathlib import Path
import test_centre
BASE=Path(__file__).parent
class JssTest(unittest.TestCase):
 def test_catalogue(self):
  c=test_centre.catalogue()
  self.assertIn("BECE",c["exams"]); self.assertEqual(len(c["exams"]["BECE"]["subjects"]),17)
  self.assertTrue(all(s["practice_questions"]==30 for s in c["exams"]["BECE"]["subjects"]))
 def test_topics_lessons(self):
  d=json.loads((BASE/"ai_drafted_topics.json").read_text())
  j=[g for g in d["groups"] if g["class_level"].startswith("JSS")]
  self.assertEqual(len(j),51)
  total=0
  for slug,_ in test_centre.JSS_SUBJECTS:
   lessons=json.loads((BASE/"ai_drafted_lessons"/f"{slug}.json").read_text())["lessons"]
   self.assertIn(len(lessons),(24,30)); total+=sum(len(l["practice_questions"]) for l in lessons)
  self.assertGreater(total,900)
 def test_bece_attempt(self):
  r=test_centre.start_attempt(None,"exam",exam="BECE",subject_slug="basic-science",question_count=5,agreed=True)
  self.assertEqual(r["total"],5)
if __name__=="__main__": unittest.main()
