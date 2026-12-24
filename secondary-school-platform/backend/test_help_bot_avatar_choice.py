import unittest

from help_bot_avatar_choice import AvatarChoiceError, random_choice, validate


class HelpBotAvatarChoiceTests(unittest.TestCase):
    def test_validate_accepts_both_sets(self):
        self.assertEqual(validate({"gender": "male", "index": 1}),
                         {"gender": "male", "index": 1})
        self.assertEqual(validate({"gender": "Female", "index": "10"}),
                         {"gender": "female", "index": 10})

    def test_validate_rejects_bad(self):
        for bad in ({"gender": "other", "index": 1},
                    {"gender": "male", "index": 0},
                    {"gender": "female", "index": 11},
                    {"gender": "male"}, None):
            with self.assertRaises(AvatarChoiceError):
                validate(bad)

    def test_random_default_by_gender(self):
        for _ in range(50):
            self.assertEqual(random_choice("male")["gender"], "male")
            self.assertEqual(random_choice("female")["gender"], "female")
            c = random_choice(None)
            self.assertIn(c["gender"], ("male", "female"))
            self.assertTrue(1 <= c["index"] <= 10)


if __name__ == "__main__":
    unittest.main()
