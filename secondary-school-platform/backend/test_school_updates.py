import unittest
from datetime import date
import school_updates as su

class ValidateTests(unittest.TestCase):
    def test_valid_published_deadline_with_source(self):
        v = su.validate({"category":"jamb","title":"UTME registration closes",
          "body":"Confirm on the official JAMB site.","status":"published",
          "source_name":"JAMB","source_url":"https://www.jamb.gov.ng",
          "deadline_date":"2027-01-17","pinned":True})
        self.assertEqual(v["deadline_date"], "2027-01-17")
        self.assertTrue(v["pinned"])
    def test_deadline_without_source_rejected(self):
        with self.assertRaises(su.SchoolUpdateError) as cm:
            su.validate({"title":"Deadline","body":"Something ends soon.",
                         "deadline_date":"2027-01-17"})
        self.assertEqual(cm.exception.code, "deadline_needs_source")
    def test_bad_category_and_http_source_rejected(self):
        with self.assertRaises(su.SchoolUpdateError):
            su.validate({"category":"rumour","title":"Big news","body":"Body text"})
        with self.assertRaises(su.SchoolUpdateError):
            su.validate({"title":"Big news","body":"Body text",
                         "source_url":"http://example.com"})
    def test_daily_tip_rotates_and_has_no_dates(self):
        a = su.daily_tip(date(2026,12,25)); b = su.daily_tip(date(2026,12,26))
        self.assertNotEqual(a["tip"], b["tip"])
        for tip in su.DAILY_TIPS:
            self.assertNotRegex(tip, r"20\d\d")
    def test_official_sources_are_https(self):
        for s in su.OFFICIAL_SOURCES:
            self.assertTrue(s["url"].startswith("https://"), s)

if __name__ == "__main__":
    unittest.main()
