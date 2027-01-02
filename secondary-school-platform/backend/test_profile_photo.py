import base64
import io
import unittest
from pathlib import Path
from unittest.mock import patch

import profile_photo as pp
from profile_photo import ProfilePhotoError

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16 + b"\x00\x00\x00\x00IEND\xaeB`\x82"
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 16 + b"\xff\xd9"
WEBP_BODY = b"WEBP" + b"\x00" * 8
WEBP = b"RIFF" + len(WEBP_BODY).to_bytes(4, "little") + WEBP_BODY


class Cursor:
    def __init__(self, row=None):
        self.row = row

    def fetchone(self):
        return self.row


class Connection:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, sql, params=()):
        self.calls.append((sql, params))
        return Cursor(self.responses.pop(0) if self.responses else None)


def owner(status="not_required", avatar_id=None, has_photo=False):
    return {"guardian_consent_status": status,
            "avatar_id": avatar_id, "has_photo": has_photo}


class ValidationTests(unittest.TestCase):
    def test_magic_bytes_accept_png_jpeg_webp(self):
        self.assertEqual(pp.validate_photo(PNG)[1], "image/png")
        self.assertEqual(pp.validate_photo(JPEG)[1], "image/jpeg")
        self.assertEqual(pp.validate_photo(WEBP)[1], "image/webp")

    def test_rejects_other_types_truncated_and_appended_payloads(self):
        for bad in (b"GIF89a" + b"\x00" * 20, b"not an image",
                    PNG[:-4], JPEG[:-2], WEBP + b"extra", PNG + b"<script>"):
            with self.assertRaises(ProfilePhotoError) as caught:
                pp.validate_photo(bad)
            self.assertEqual(caught.exception.status, 415)

    def test_size_cap_and_empty(self):
        big = b"\xff\xd8\xff" + b"\x00" * pp.MAX_PHOTO_BYTES + b"\xff\xd9"
        with self.assertRaises(ProfilePhotoError) as caught:
            pp.validate_photo(big)
        self.assertEqual(caught.exception.status, 413)
        with self.assertRaises(ProfilePhotoError):
            pp.validate_photo(b"")

    def test_thirty_six_unique_avatar_ids(self):
        # Original 12 icons + 24 original archetypes (migration 030).
        self.assertEqual(len(pp.AVATAR_IDS), 36)
        self.assertEqual(len(set(pp.AVATAR_IDS)), 36)
        for avatar_id in ("avatar-ninja-scholar", "avatar-fashion-star",
                          "avatar-sea-buddy", "avatar-afro-queen",
                          "avatar-king-scholar", "avatar-robot-pal"):
            self.assertIn(avatar_id, pp.AVATAR_IDS)


class ServiceTests(unittest.TestCase):
    def test_set_avatar_replaces_photo(self):
        fake = Connection([owner(has_photo=True),
                           owner(avatar_id="avatar-owl", has_photo=False)])
        with patch.object(pp, "connection", return_value=fake):
            state = pp.set_avatar("s1", "avatar-owl")
        self.assertEqual(state["avatar_id"], "avatar-owl")
        self.assertFalse(state["has_photo"])
        self.assertIn("profile_photo_data=NULL", fake.calls[1][0])
        self.assertEqual(fake.calls[1][1], ("avatar-owl", "s1"))

    def test_invalid_avatar_and_unknown_student(self):
        with self.assertRaises(ProfilePhotoError):
            pp.set_avatar("s1", "avatar-nope")
        fake = Connection([None])
        with patch.object(pp, "connection", return_value=fake):
            with self.assertRaises(ProfilePhotoError) as caught:
                pp.get_image_state("ghost")
        self.assertEqual(caught.exception.status, 404)

    def test_save_photo_stores_base64_and_mime_in_db(self):
        fake = Connection([owner(), owner(has_photo=True)])
        with patch.object(pp, "connection", return_value=fake):
            state = pp.save_photo("s1", PNG)
        self.assertTrue(state["has_photo"])
        self.assertEqual(state["photo_url"], "/api/v1/student/profile/photo")
        stored, mime, sid = fake.calls[1][1]
        self.assertEqual(base64.b64decode(stored), PNG)
        self.assertEqual((mime, sid), ("image/png", "s1"))

    def test_minor_cannot_upload_or_be_served_photo_but_can_use_avatar(self):
        fake = Connection([owner(status="granted")])
        with patch.object(pp, "connection", return_value=fake):
            with self.assertRaises(ProfilePhotoError) as caught:
                pp.save_photo("s1", PNG)
        self.assertEqual(caught.exception.status, 403)
        fake = Connection([{"guardian_consent_status": "granted",
                            "profile_photo_data": base64.b64encode(PNG).decode(),
                            "profile_photo_mime": "image/png"}])
        with patch.object(pp, "connection", return_value=fake):
            with self.assertRaises(ProfilePhotoError) as caught:
                pp.get_photo("s1")
        self.assertEqual(caught.exception.status, 404)
        fake = Connection([owner(status="granted"),
                           owner(status="granted", avatar_id="avatar-star")])
        with patch.object(pp, "connection", return_value=fake):
            state = pp.set_avatar("s1", "avatar-star")
        self.assertFalse(state["photo_allowed"])

    def test_get_photo_round_trip_and_delete(self):
        fake = Connection([{"guardian_consent_status": "not_required",
                            "profile_photo_data": base64.b64encode(JPEG).decode(),
                            "profile_photo_mime": "image/jpeg"}])
        with patch.object(pp, "connection", return_value=fake):
            self.assertEqual(pp.get_photo("s1"), (JPEG, "image/jpeg"))
        fake = Connection([owner(has_photo=True), owner(has_photo=False)])
        with patch.object(pp, "connection", return_value=fake):
            self.assertFalse(pp.delete_photo("s1")["has_photo"])
        self.assertIn("profile_photo_data=NULL", fake.calls[1][0])

    def test_get_photo_missing_or_corrupt_is_404(self):
        for row in ({"guardian_consent_status": "not_required",
                     "profile_photo_data": None, "profile_photo_mime": None},
                    {"guardian_consent_status": "not_required",
                     "profile_photo_data": "!!!not-base64!!!",
                     "profile_photo_mime": "image/png"}):
            fake = Connection([row])
            with patch.object(pp, "connection", return_value=fake):
                with self.assertRaises(ProfilePhotoError) as caught:
                    pp.get_photo("s1")
            self.assertEqual(caught.exception.status, 404)


class RouteTests(unittest.TestCase):
    def setUp(self):
        import app as app_module
        self.app_module = app_module
        self.client = app_module.app.test_client()

    def test_routes_require_auth_and_csrf(self):
        with patch.object(self.app_module, "_current_student", return_value=None):
            self.assertEqual(self.client.get(
                "/api/v1/student/profile/avatar").status_code, 401)
            self.assertEqual(self.client.get(
                "/api/v1/student/profile/photo").status_code, 401)
            self.assertEqual(self.client.put(
                "/api/v1/student/profile/avatar",
                json={"avatar_id": "avatar-owl"}).status_code, 401)
            self.assertEqual(self.client.delete(
                "/api/v1/student/profile/photo").status_code, 401)

    def test_upload_serve_delete_and_avatar_routes(self):
        student = {"student_id": "s1"}
        with patch.object(self.app_module, "_current_student",
                          return_value=student), \
             patch.object(pp, "save_photo",
                          return_value={"has_photo": True}) as save, \
             patch.object(pp, "get_photo", return_value=(PNG, "image/png")), \
             patch.object(pp, "delete_photo",
                          return_value={"has_photo": False}), \
             patch.object(pp, "set_avatar",
                          return_value={"avatar_id": "avatar-owl"}):
            resp = self.client.post(
                "/api/v1/student/profile/photo",
                data={"photo": (io.BytesIO(PNG), "me.png")},
                content_type="multipart/form-data")
            self.assertEqual(resp.status_code, 200)
            save.assert_called_once_with("s1", PNG)
            resp = self.client.get("/api/v1/student/profile/photo")
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.data, PNG)
            self.assertEqual(resp.content_type, "image/png")
            self.assertIn("no-store", resp.headers["Cache-Control"])
            self.assertEqual(resp.headers["X-Content-Type-Options"], "nosniff")
            self.assertEqual(self.client.delete(
                "/api/v1/student/profile/photo").get_json(),
                {"has_photo": False})
            self.assertEqual(self.client.put(
                "/api/v1/student/profile/avatar",
                json={"avatar_id": "avatar-owl"}).get_json(),
                {"avatar_id": "avatar-owl"})

    def test_upload_without_file_is_400(self):
        with patch.object(self.app_module, "_current_student",
                          return_value={"student_id": "s1"}):
            self.assertEqual(self.client.post(
                "/api/v1/student/profile/photo", data={},
                content_type="multipart/form-data").status_code, 400)


class MigrationAndFrontendTests(unittest.TestCase):
    def test_migration_028_columns_and_checks(self):
        sql = (Path(__file__).parent / "migrations"
               / "028_profile_photo.sql").read_text()
        for column in ("avatar_id", "profile_photo_data",
                       "profile_photo_mime", "profile_photo_updated_at"):
            self.assertIn(column, sql)
        for avatar_id in pp.AVATAR_IDS[:12]:  # original set only
            self.assertIn(avatar_id, sql)
        self.assertIn("699052", sql)
        self.assertIn("students_profile_photo_complete_check", sql)

    def test_migration_030_expands_avatar_constraint(self):
        sql = (Path(__file__).parent / "migrations"
               / "030_expanded_avatars.sql").read_text()
        for avatar_id in pp.AVATAR_IDS:
            self.assertIn(avatar_id, sql)
        self.assertIn("DROP CONSTRAINT IF EXISTS students_avatar_id_check", sql)
        self.assertIn("ADD CONSTRAINT students_avatar_id_check", sql)

    def test_frontend_avatar_grid_and_upload_wiring(self):
        frontend = Path(__file__).resolve().parents[1] / "frontend"
        html = (frontend / "index.html").read_text()
        avatars_js = (frontend / "avatars.js").read_text()
        for avatar_id in pp.AVATAR_IDS:
            self.assertIn(avatar_id, avatars_js)
        # Gender-balanced grouped picker: 8 new For Him, 8 For Her,
        # 8 new For Everyone plus the original 12 icons.
        self.assertEqual(avatars_js.count('group: "him"'), 8)
        self.assertEqual(avatars_js.count('group: "her"'), 8)
        self.assertEqual(avatars_js.count('group: "everyone"'), 20)
        for label in ("For Him", "For Her", "For Everyone",
                      "Ninja Scholar", "Alien Hero", "Sea Buddy",
                      "Fashion Star", "Shadow Hunter", "Caped Guardian",
                      "Armoured Knight", "Magical Dreamer",
                      "Football Star", "Girl Scientist", "Boy Scientist",
                      "Princess Scholar", "Robot Pal", "Mermaid Scholar",
                      "Super Sprinter", "Afro Queen", "King Scholar",
                      "Anyone can choose any avatar"):
            self.assertIn(label, avatars_js)
        # Original archetypes only: no copyrighted character names.
        for banned in ("Naruto", "Ben 10", "Ben10", "SpongeBob", "Barbie",
                       "Marvel", "Solo Leveling", "Superman", "Batman",
                       "Spider-Man", "Iron Man"):
            self.assertNotIn(banned, avatars_js)
        # Inline SVG picker wired into profile, account and Fun Zone;
        # profile-photo upload remains on the profile page.
        for page, needles in (
                ("index.html", ('id="avatarGrid"', "chooseAvatar",
                                "deleteProfilePhoto", "512*1024", "FormData")),
                ("account.html", ('id="accountAvatarGrid"',
                                  "chooseAccountAvatar")),
                ("fun.html", ('id="funAvatarGrid"', "chooseFunAvatar",
                              "avatar_id"))):
            text = (frontend / page).read_text()
            self.assertIn("/assets/avatars.js", text, page)
            self.assertIn("/api/v1/student/profile/avatar", text, page)
            for needle in needles:
                self.assertIn(needle, text, page)
        self.assertIn("/api/v1/student/profile/photo", html)
        self.assertIn("X-CSRF-Token", html)


if __name__ == "__main__":
    unittest.main()
