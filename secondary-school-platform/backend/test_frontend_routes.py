"""Every frontend page must be served (guardian.html regression)."""
import unittest
from pathlib import Path


class FrontendRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app import app
        cls.client = app.test_client()

    def test_all_frontend_pages_served(self):
        frontend = Path(__file__).resolve().parents[1] / "frontend"
        pages = sorted(p.name for p in frontend.glob("*.html"))
        self.assertIn("guardian.html", pages)
        for page in pages:
            with self.subTest(page=page):
                response = self.client.get("/" + page)
                self.assertEqual(response.status_code, 200)
                self.assertIn(b"<html", response.data.lower())

    def test_guardian_clean_url_served(self):
        response = self.client.get("/guardian")
        self.assertEqual(response.status_code, 200)


if __name__ == "__main__":
    unittest.main()
