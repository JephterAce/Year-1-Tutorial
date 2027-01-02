import unittest

import refinery_skills as r


class RefinerySkillsTest(unittest.TestCase):
    def test_catalog_five_skills_180_lessons(self):
        catalog = r.catalog([], [], [], signed_in=True)
        self.assertEqual([s["slug"] for s in catalog["skills"]],
                         list(r.SKILL_SLUGS))
        self.assertEqual(sum(s["lessons_total"]
                             for s in catalog["skills"]), 180)
        for skill in catalog["skills"]:
            self.assertEqual([l["slug"] for l in skill["levels"]],
                             ["basic", "advanced", "pro"])

    def test_pricing_three_paths_pro_best_value(self):
        self.assertEqual(r.PLANS["basic"]["amount_kobo"], 999900)
        self.assertEqual(r.PLANS["advanced"]["amount_kobo"], 2499900)
        self.assertEqual(r.PLANS["pro"]["amount_kobo"], 4999900)
        self.assertTrue(r.PLANS["pro"]["best_value"])
        self.assertFalse(r.PLANS["basic"]["certificate"])
        self.assertFalse(r.PLANS["advanced"]["certificate"])  # no Think Tank certificate promised
        self.assertTrue(r.PLANS["pro"]["bonus"])

    def test_free_basic_tasting_only(self):
        lesson = r.lesson_detail([], "graphic-design:basic:0:0")
        self.assertTrue(lesson["preview"])
        with self.assertRaises(r.RefineryError):
            r.lesson_detail([], "graphic-design:basic:0:1")
        with self.assertRaises(r.RefineryError):
            r.lesson_detail([], "graphic-design:advanced:0:0")

    def test_level_scope_access(self):
        basic = [{"skill": "data-analysis", "plan": "basic",
                  "expires_at": None}]
        self.assertTrue(r.access_covers(basic, "data-analysis", "basic"))
        self.assertFalse(r.access_covers(basic, "data-analysis", "pro"))
        pro = [{"skill": "data-analysis", "plan": "pro",
                "expires_at": None}]
        self.assertTrue(r.access_covers(pro, "data-analysis", "pro"))
        self.assertFalse(r.access_covers(pro, "video-editing", "pro"))

    def test_certificate_rules(self):
        self.assertFalse(r.certificate_ready(
            "ai-automation",
            r.level_lesson_ids("ai-automation", "basic"), "basic"))
        self.assertTrue(r.certificate_ready(
            "ai-automation",
            r.level_lesson_ids("ai-automation", "pro"), "pro"))
        html = r.certificate_html("Ada Student", "AI Automation", "Pro",
                                  "TT-REF-TEST", "2026-12-29")
        self.assertIn("think tank", html)
        self.assertIn("REFINERY", html)
        self.assertIn("Jephter Emmanuel Baribe", html)

    def test_curated_link_validation(self):
        clean = r.validate_curated_link({
            "skill": "video-editing", "level": "pro",
            "title": "Emmanuel pick", "provider": "Udemy",
            "url": "https://www.udemy.com/course/example/"})
        self.assertEqual(clean["level"], "pro")
        with self.assertRaises(r.RefineryError):
            r.validate_curated_link({
                "skill": "video-editing", "level": "pro",
                "title": "Bad", "provider": "X", "url": "http://x.test"})

    def test_community_safeguarding_no_dm(self):
        self.assertEqual(r.validate_community_post(
            "Please explain colour theory")["kind"], "community")
        for bad in ("call me 08012345678", "dm me for answers",
                    "my password is secret"):
            with self.assertRaises(r.RefineryError):
                r.validate_community_post(bad)

    def test_fun_tasting_caps_and_upsell(self):
        status = r.tasting_status({"quiz_questions": 5, "battles": 1},
                                  False)
        self.assertEqual(status["quiz_questions_left_today"], 0)
        self.assertEqual(status["upsell_price_kobo"], 199900)
        with self.assertRaises(r.RefineryError):
            r.tasting_claim({"quiz_questions": 5}, "quiz", False)
        with self.assertRaises(r.RefineryError):
            r.tasting_claim({"battles": 1}, "battle", False)
        self.assertTrue(r.tasting_claim({}, "quiz", True)["unlimited"])

    def test_external_links_labelled(self):
        for link in r.EXTERNAL_FREE:
            self.assertTrue(link["url"].startswith("https://"))
            self.assertNotIn(link["provider"], ("Alison", "Coursera"))
            self.assertIn(link["certification"],
                          ("certificate", "badge", "learning"))


    def test_catalog_no_duplicate_curated_field(self):
        # Dedup audit 2026-12-29: curated links appear once, split by
        # tier, not again in a duplicate combined field.
        skill = r.catalog()["skills"][0]
        self.assertNotIn("curated_links", skill)
        self.assertIn("advanced_certificate_ready", skill)


if __name__ == "__main__":
    unittest.main()
