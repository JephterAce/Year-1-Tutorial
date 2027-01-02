import unittest
from teacher_verification import progress_counts, group_rows, decide, VerificationError

class T(unittest.TestCase):
    def test_progress(self):
        rows=[{"review_status":"approved","status":"draft"},
              {"review_status":"rejected","status":"draft"},
              {"review_status":"pending","status":"draft"},
              {"review_status":"pending","status":"published"}]
        p=progress_counts(rows)
        self.assertEqual((p["total"],p["approved"],p["pending"],p["reviewed_percent"]),(4,1,2,50.0))
    def test_grouping_subject_class(self):
        rows=[{"subject":"Biology","subject_slug":"biology","class_level":"SS1","review_status":"pending","status":"draft"},
              {"subject":"Biology","subject_slug":"biology","class_level":"SS1","review_status":"approved","status":"draft"}]
        g=group_rows(rows); self.assertEqual(len(g),1); self.assertEqual(g[0]["progress"]["reviewed_percent"],50.0)
    def test_reject_needs_note(self):
        with self.assertRaises(VerificationError): decide("a","t","rejected","")
    def test_invalid_decision(self):
        with self.assertRaises(VerificationError): decide("a","t","publish","x")
if __name__=="__main__": unittest.main()
