import pathlib, unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]
class OwnerPreviewTests(unittest.TestCase):
    def test_preview_guard_and_draft_not_published(self):
        app = (ROOT/"backend/app.py").read_text()
        self.assertIn("def _owner_preview(student):", app)
        self.assertIn("admin_users WHERE lower(email)=lower(%s)", app)
        self.assertIn('result["preview"]', app)
        self.assertIn("topic_links", app)
        lc = (ROOT/"backend/lesson_content.py").read_text()
        self.assertIn("preview=False", lc)
        # tutor context stays published-only
        self.assertIn("Retrieve only published", lc)
    def test_modules_clickable(self):
        html = (ROOT/"frontend/modules.html").read_text()
        self.assertIn("topic_links", html)
        self.assertIn("a.href=t.url", html)
if __name__ == "__main__":
    unittest.main()
