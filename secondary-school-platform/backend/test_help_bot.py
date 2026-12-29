import unittest
from help_bot import answer


class HelpBotTests(unittest.TestCase):
    def test_prices_exact(self):
        r = answer("how much is podcast")
        self.assertIn("₦1,999", r["reply"])
        self.assertIn("₦49,999", r["reply"])
        self.assertFalse(r["escalate"])

    def test_topic_suggestions(self):
        r = answer("quadratic equations")
        self.assertTrue(r["topics"])

    def test_refinery_is_student_tech_skills(self):
        r = answer("what is refinery")
        self.assertIn("tech skills", r["reply"])
        self.assertNotIn("Students do not need", r["reply"])

    def test_empty(self):
        self.assertFalse(answer("")["escalate"])


if __name__ == "__main__":
    unittest.main()
