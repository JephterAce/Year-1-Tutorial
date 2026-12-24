"""Scaling basics: PWA shell, SEO topic pages, share buttons, data-light."""
import json
import unittest
from pathlib import Path

import scaling_public

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
BASE = "https://example.test"


class TopicPageTests(unittest.TestCase):
    def test_218_unique_topics(self):
        label, topics = scaling_public.load_topics()
        self.assertEqual(len(topics), 1190)
        self.assertEqual(len({t["path"] for t in topics}), 1190)
        self.assertIn("AI-drafted, unofficial, not NERDC-authorised", label)

    def test_topic_page_teaser_label_cta_and_share(self):
        _, topics = scaling_public.load_topics()
        page = scaling_public.render_topic_page(topics[0], BASE)
        self.assertIn(topics[0]["title"], page)
        self.assertIn("AI-drafted, unofficial, not NERDC-authorised", page)
        self.assertIn("What you will learn", page)
        self.assertIn("/account.html?ref=", page)
        self.assertIn("https://wa.me/?text=", page)
        self.assertIn("https://t.me/share/url?url=", page)
        self.assertIn('property="og:title"', page)
        self.assertIn(BASE + topics[0]["path"], page)  # canonical/OG URL

    def test_topics_index_lists_every_topic(self):
        _, topics = scaling_public.load_topics()
        page = scaling_public.render_topics_index(BASE)
        for topic in topics:
            self.assertIn(topic["path"], page)

    def test_sitemap_and_robots(self):
        sitemap = scaling_public.render_sitemap(BASE)
        self.assertEqual(sitemap.count("<url>"), 1190 + 6)
        self.assertIn(BASE + "/schools.html", sitemap)
        self.assertIn(BASE + "/modules.html", sitemap)
        self.assertIn(BASE + "/topics/ss1/", sitemap)
        robots = scaling_public.render_robots(BASE)
        self.assertIn("Disallow: /admin", robots)
        self.assertIn("Disallow: /api/", robots)
        self.assertIn("Sitemap: " + BASE + "/sitemap.xml", robots)


class PwaAssetTests(unittest.TestCase):
    def test_manifest_valid_and_icons_exist(self):
        manifest = json.loads((FRONTEND / "manifest.webmanifest").read_text())
        self.assertEqual(manifest["display"], "standalone")
        # Text-only snapshot: one original SVG (sizes="any") replaces the
        # former icon-192/512/maskable PNGs.
        self.assertEqual(len(manifest["icons"]), 1)
        icon = manifest["icons"][0]
        self.assertEqual(icon["src"], "/icons/icon.svg")
        self.assertEqual(icon["type"], "image/svg+xml")
        self.assertEqual(icon["sizes"], "any")
        self.assertIn("maskable", icon["purpose"])
        for entry in manifest["icons"]:
            self.assertTrue(entry["src"].endswith(".svg"), entry)
            self.assertTrue((FRONTEND / entry["src"].lstrip("/")).is_file(), entry)
        self.assertTrue((FRONTEND / "og-image.svg").is_file())
        for binary in ("icons/icon-192.png", "icons/icon-512.png",
                       "icons/icon-maskable-512.png", "og-image.png"):
            self.assertFalse((FRONTEND / binary).exists(), binary)

    def test_service_worker_caches_shell_not_api(self):
        sw = (FRONTEND / "sw.js").read_text()
        self.assertIn("/icons/icon.svg", sw)
        self.assertIn("/og-image.svg", sw)
        self.assertNotIn(".png", sw)
        self.assertIn("/offline.html", sw)
        self.assertIn('"/api/"', sw)  # in NEVER_CACHE
        self.assertIn("neverCache", sw)

    def test_scaling_js_features(self):
        js = (FRONTEND / "scaling.js").read_text()
        self.assertIn("tt-data-light", js)
        self.assertIn("localStorage", js)
        self.assertIn("data-light", js)
        self.assertIn("https://wa.me/?text=", js)
        self.assertIn("https://t.me/share/url", js)
        # Existing referral-code API, not an invented one.
        self.assertIn("/api/v1/gamification/summary", js)
        self.assertIn("referral_code", js)
        self.assertIn('serviceWorker.register("/sw.js")', js)

    def test_data_light_css_reduces_images_and_animation(self):
        css = (FRONTEND / "scaling.css").read_text()
        self.assertIn("html.data-light", css)
        self.assertIn("animation:none", css)
        self.assertIn("img:not([data-essential])", css)

    def test_public_pages_have_pwa_and_seo_head(self):
        for name in ("index.html", "test-centre.html", "fun.html"):
            page = (FRONTEND / name).read_text()
            with self.subTest(page=name):
                self.assertIn('rel="manifest"', page)
                self.assertIn('property="og:title"', page)
                self.assertIn("/scaling.js", page)
                self.assertEqual(page.count('name="description"'), 1)
        for name in ("account.html", "guardian.html", "assessment.html"):
            page = (FRONTEND / name).read_text()
            with self.subTest(page=name):
                self.assertIn("noindex", page)
                self.assertIn('rel="manifest"', page)


class ScalingRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app import app
        cls.client = app.test_client()

    def test_pwa_routes(self):
        manifest = self.client.get("/manifest.webmanifest")
        self.assertEqual(manifest.status_code, 200)
        self.assertIn("manifest", manifest.content_type)
        sw = self.client.get("/sw.js")
        self.assertEqual(sw.status_code, 200)
        self.assertEqual(sw.headers.get("Service-Worker-Allowed"), "/")
        for path in ("/offline.html", "/scaling.js", "/scaling.css",
                     "/icons/icon.svg", "/og-image.svg"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                if path.endswith(".svg"):
                    self.assertIn("image/svg+xml", response.content_type)
        for path in ("/icons/icon-192.png", "/icons/icon-512.png",
                     "/icons/icon-maskable-512.png", "/og-image.png"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 404)

    def test_seo_routes(self):
        robots = self.client.get("/robots.txt")
        self.assertEqual(robots.status_code, 200)
        self.assertIn(b"Sitemap:", robots.data)
        sitemap = self.client.get("/sitemap.xml")
        self.assertEqual(sitemap.status_code, 200)
        self.assertEqual(sitemap.data.count(b"<url>"), 1196)
        index = self.client.get("/topics")
        self.assertEqual(index.status_code, 200)
        _, topics = scaling_public.load_topics()
        page = self.client.get(topics[0]["path"])
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"AI-drafted, unofficial", page.data)
        self.assertEqual(
            self.client.get("/topics/ss1/english-language/nope").status_code, 404)


if __name__ == "__main__":
    unittest.main()
