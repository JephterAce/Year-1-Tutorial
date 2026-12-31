import random
import unittest
from combo_offers import (PACKS, ComboError, catalog, pack_terms,
                          smart_pick, surprise_pick, swap_topics,
                          validate_selection)

EXACT = {"weekend_catch_up": 2999, "two_subjects_one_plan": 9999,
         "waec_jamb_ready": 19999, "holiday_brain_gym": 7999,
         "parent_child_duo": 24999}


class T(unittest.TestCase):
    def test_exact(self):
        self.assertEqual(
            {k: v["price_kobo"] // 100 for k, v in PACKS.items()}, EXACT)
        self.assertEqual(len(catalog()["packs"]), 5)

    def test_freebies(self):
        for p in catalog()["packs"]:
            self.assertGreaterEqual(len(p["freebies"]), 4)
            self.assertIn("never expire", p["freebies_plain"])

    def test_class_first(self):
        with self.assertRaises(ComboError):
            validate_selection("weekend_catch_up", "Primary6",
                               ["mathematics"], ["a", "b", "c"])
        ok = validate_selection("weekend_catch_up", "SS1",
                                ["mathematics"], ["a", "b", "c"], "smart")
        self.assertEqual(ok["amount_kobo"], 299900)
        self.assertTrue(ok["freebie_keys"])

    def test_dupes(self):
        with self.assertRaises(ComboError):
            validate_selection("holiday_brain_gym", "JSS2",
                               ["mathematics"], ["a"] * 6)

    def test_surprise_pool(self):
        picked = surprise_pick(["a", "b", "c", "d"], 3,
                               rng=random.Random(1))
        self.assertTrue(set(picked) <= {"a", "b", "c", "d"})

    def test_smart(self):
        self.assertEqual(smart_pick(["c", "a"], ["a", "b", "c"], 2),
                         ["c", "a"])

    def test_swaps(self):
        self.assertEqual(swap_topics(["a", "b", "c"],
                                     [{"out": "a", "in": "z"}]),
                         ["z", "b", "c"])
        with self.assertRaises(ComboError):
            swap_topics(["a", "b"], [{"out": "a", "in": "z"}], ["a"])

    def test_unknown(self):
        with self.assertRaises(ComboError):
            pack_terms("free_everything")
        self.assertEqual(pack_terms("parent_child_duo")["amount_kobo"],
                         2499900)


if __name__ == "__main__":
    unittest.main()
