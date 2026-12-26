import base64, unittest
from logo_asset import LOGO_PNG_B64, FAVICON_PNG_B64
class LogoAssetTests(unittest.TestCase):
    def test_logo_png_small(self):
        d=base64.b64decode(LOGO_PNG_B64); self.assertTrue(d.startswith(b"\x89PNG")); self.assertLess(len(d),20000)
    def test_favicon_png_small(self):
        d=base64.b64decode(FAVICON_PNG_B64); self.assertTrue(d.startswith(b"\x89PNG")); self.assertLess(len(d),5000)
    def test_email_html_has_logo(self):
        from growth import render_email
        r=render_email("welcome_1"); self.assertIn("/assets/think-tank-logo.png", r["html"])
if __name__=="__main__": unittest.main()
