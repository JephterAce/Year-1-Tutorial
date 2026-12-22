import unittest

from search_bank import search_bank, _index


class SearchBankTests(unittest.TestCase):
    def test_index_covers_all_topics(self):
        topics = [i for i in _index() if i["kind"] == "topic"]
        self.assertEqual(len(topics), 1190)

    def test_exact_first_and_related(self):
        result = search_bank("Summary")
        self.assertTrue(result["exact"])
        self.assertEqual(result["exact"][0]["title"], "Summary")
        self.assertIn("related", result)
        self.assertTrue(result["trending"])

    def test_searches_lessons_questions_subjects(self):
        for query in ("chemistry", "cells", "quadratic"):
            result = search_bank(query)
            self.assertTrue(result["exact"] or result["related"], query)

    def test_typo_tolerance_and_labels(self):
        result = search_bank("chemisty")
        self.assertTrue(result["exact"] or result["related"])
        for item in result["exact"] + result["related"]:
            self.assertTrue(item["label"])

    def test_short_query_trending(self):
        self.assertTrue(search_bank("")["trending"])


if __name__ == "__main__":
    unittest.main()
