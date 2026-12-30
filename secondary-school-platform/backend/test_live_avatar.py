import pathlib, struct, unittest, zlib
from live_avatar import (SECTION_NAME, STYLES, VOICES, ANIMATIONS,
                         RESTRICTIONS, UPSELL, PERK_SUMMARY,
                         NOTIFICATION_TEXTS, GROUP_TEXT, EMAIL_SNIPPET,
                         moderate_upload, image_dimensions, LiveAvatarError)
from help_bot import answer
ROOT = pathlib.Path(__file__).resolve().parent.parent

def png(w=400, h=400):
    def chunk(kind, data):
        c = struct.pack(">I", len(data)) + kind + data
        return c + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + b"\x73\xc2\x19" * w for _ in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))

OK = dict(consent=True, own_photo=True, decent=True, no_impersonation=True)

class T(unittest.TestCase):
    def test_name_config_and_options(self):
        self.assertEqual(SECTION_NAME, "My AI Twin")
        self.assertTrue(any(s["id"].startswith("exact") for s in STYLES))
        self.assertTrue(any(s["id"].startswith("playful") for s in STYLES))
        self.assertEqual({v["id"] for v in VOICES},
                         {"warm_teacher", "playful_friend", "calm_coach",
                          "energetic_champion", "nigerian_friendly"})
        self.assertEqual(set(ANIMATIONS),
                         {"greet", "celebrate", "encourage", "explain", "react"})
        for a in ANIMATIONS.values():
            self.assertTrue(a["css"] and a["speech"])

    def test_moderation_accepts_decent_own_photo(self):
        raw, mime, flags = moderate_upload(png(), **OK)
        self.assertEqual((mime, flags), ("image/png", []))
        self.assertEqual(image_dimensions(raw, mime), (400, 400))

    def test_moderation_rejects(self):
        cases = [
            (png(), dict(OK, consent=False)),
            (png(), dict(OK, own_photo=False)),
            (png(), dict(OK, no_impersonation=False)),
            (png(), dict(OK, decent=False)),
            (png(), dict(OK, is_minor=True, parent_consent=False)),
            (b"not an image", OK),
            (png(50, 50), OK),
            (png(1200, 200), OK),
        ]
        for data, kw in cases:
            with self.assertRaises(LiveAvatarError):
                moderate_upload(data, **kw)
        # minor with parent consent passes
        moderate_upload(png(), is_minor=True, parent_consent=True, **OK)

    def test_safety_copy(self):
        text = " ".join(RESTRICTIONS).lower()
        for word in ("impersonation", "sexualised", "private by default",
                     "delete", "parent", "flagged"):
            self.assertIn(word, text)

    def test_upsell_plain_and_missing(self):
        for text in (UPSELL, PERK_SUMMARY, GROUP_TEXT, EMAIL_SNIPPET,
                     *NOTIFICATION_TEXTS):
            self.assertIn("Fun Zone", text)
        self.assertIn("1,999", UPSELL)
        self.assertIn("Your twin is not moving yet. Make your twin alive.", UPSELL)
        self.assertIn("parents", PERK_SUMMARY.lower())

    def test_help_bot(self):
        r = answer("What is My AI Twin live avatar voice?")
        self.assertIn("My AI Twin", r["reply"])
        self.assertIn("not moving yet", r["reply"])
        self.assertIn("Fun Zone", r["reply"])

    def test_wiring(self):
        app = (ROOT / "backend/app.py").read_text()
        for route in ("/my-ai-twin", "/api/v1/live-avatar",
                      "/api/v1/live-avatar/animation",
                      "/api/v1/live-avatar/parent-view",
                      "/api/v1/admin/live-avatar/action"):
            self.assertIn(route, app)
        self.assertIn("Server-side Fun Zone gate", app)
        cr = (ROOT / "backend/control_room.py").read_text()
        self.assertIn("alive_me", cr); self.assertIn("avatars_flagged", cr)
        growth = (ROOT / "backend/growth.py").read_text()
        self.assertIn('"alive_me"', growth)
        page = (ROOT / "frontend/my-ai-twin.html").read_text()
        for word in ("Preview voice", "speechSynthesis", "alive-celebrate",
                     "Delete my photo", "parent code", "Exact-professional"):
            self.assertIn(word, page)
        self.assertTrue((ROOT / "backend/migrations/047_live_avatar.sql").exists())
        self.assertIn("My AI Twin", (ROOT / "frontend/index.html").read_text())
        self.assertIn("My AI Twin", (ROOT / "frontend/fun.html").read_text())
        self.assertIn("summaryAliveMe", (ROOT / "admin/refinery.html").read_text())
        index = (ROOT / "frontend/index.html").read_text()
        self.assertIn("My Space", index); self.assertIn("/api/v1/my-space", index)
        self.assertIn("/api/v1/my-space", app); self.assertIn("my_space", app)

if __name__ == "__main__":
    unittest.main()
