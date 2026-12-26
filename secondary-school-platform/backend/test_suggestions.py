import unittest
from suggestions import validate,summarize,digest_text,SuggestionError
class T(unittest.TestCase):
 def test_validate(self):
  v=validate({"category":"practical","section":"lesson","title":"Add titration practical","subject":"Chemistry"})
  self.assertEqual(v["category"],"practical")
  with self.assertRaises(SuggestionError): validate({"title":"x"})
 def test_ranked_summary(self):
  rows=[{"title":"More Physics practicals","details":"lab","category":"practical","section":"modules","class_level":"SS2","subject":"Physics","status":"new","student_id":i,"created_at":"2026-12-24"} for i in range(3)]
  rows.append({"title":"JAMB mock","details":"exam","category":"exam","section":"test_centre","class_level":"SS3","subject":None,"status":"new","student_id":9,"created_at":"2026-12-24"})
  s=summarize(rows); self.assertEqual(s["total"],4); self.assertEqual(s["top_ranked"][0]["students"],3)
  self.assertIn("Think Tank suggestions",digest_text(s))
if __name__=="__main__": unittest.main()
