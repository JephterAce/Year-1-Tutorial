import unittest
from pathlib import Path

from audio_lessons import AUDIO_PRODUCTS, audio_options
from video_lessons import (VideoLessonError, band_for_duration,
                           build_podcast_notes, parse_video_url,
                           public_video, unlocked_bands, validate_band,
                           validate_slot)


class VideoLessonsTest(unittest.TestCase):
    def test_youtube_forms_embed_nocookie_with_poster(self):
        for url in ("https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                    "https://youtu.be/dQw4w9WgXcQ",
                    "https://www.youtube.com/shorts/dQw4w9WgXcQ"):
            v = parse_video_url(url)
            self.assertEqual(v["provider"], "youtube")
            self.assertIn("youtube-nocookie.com/embed/", v["embed_url"])
            self.assertIn("i.ytimg.com", v["poster_url"])

    def test_vimeo_and_rejects_arbitrary_hosts(self):
        v = parse_video_url("https://vimeo.com/123456789")
        self.assertEqual(v["provider"], "vimeo")
        self.assertIn("dnt=1", v["embed_url"])
        for bad in ("https://evil.example/watch?v=dQw4w9WgXcQ", "", "notaurl"):
            with self.assertRaises(VideoLessonError):
                parse_video_url(bad)

    def test_slot_limits_normal_one_podcast_three(self):
        self.assertEqual(validate_slot("normal", 1), 1)
        self.assertEqual(validate_slot("podcast", 3), 3)
        with self.assertRaises(VideoLessonError):
            validate_slot("normal", 2)
        with self.assertRaises(VideoLessonError):
            validate_slot("podcast", 4)

    def test_podcast_advantages_shown_before_payment(self):
        options = {o["audio_style"]: o for o in audio_options()}
        self.assertEqual(options["normal"]["video_count"], 1)
        self.assertEqual(options["podcast"]["video_count"], 3)
        joined = " ".join(options["podcast"]["advantages"] +
                          options["podcast"]["includes"]).lower()
        for perk in ("two hosts", "basic", "advanced", "pro", "q&a",
                     "short", "medium", "long", "lesson notes",
                     "transcript", "memory tricks", "exam trap",
                     "chapter", "badge"):
            self.assertIn(perk, joined)
        self.assertEqual(AUDIO_PRODUCTS["podcast"]["price_naira"], 2000)

    def test_podcast_notes_chapters_traps_mnemonic(self):
        record = {"topic_title": "Cells", "class_level": "SS1",
                  "subject": "Biology",
                  "script": "Host 1: Basic level. Cells are units.\n"
                            "Host 2: Advanced level. Organelles work.\n"
                            "Host 1: Common exam question: what is a cell?\n"
                            "Host 2: Recap the key terms."}
        notes = build_podcast_notes(record)
        self.assertTrue(notes["chapters"])
        self.assertTrue(any("?" in t for t in notes["exam_traps"]))
        self.assertIn("FULL TRANSCRIPT", notes["notes"])
        self.assertIn("unofficial", notes["notes"])

    def test_duration_bands_and_unlock_gate(self):
        self.assertEqual(band_for_duration(480), "short")
        self.assertEqual(band_for_duration(540), "medium")
        self.assertEqual(band_for_duration(1500), "medium")
        self.assertEqual(band_for_duration(1560), "long")
        self.assertIsNone(band_for_duration(None))
        self.assertEqual(unlocked_bands(["normal"]), ["short"])
        self.assertEqual(unlocked_bands(["podcast"]),
                         ["short", "medium", "long"])
        self.assertEqual(unlocked_bands([]), [])
        self.assertEqual(validate_band("medium", 900), "medium")
        with self.assertRaises(VideoLessonError):
            validate_band("short", 3600)
        with self.assertRaises(VideoLessonError):
            validate_band("tiny")

    def test_public_video_locked_hides_embed(self):
        row = {"audio_style": "podcast", "slot_index": 2, "band": "medium",
               "provider": "youtube", "title": "Cells explained",
               "channel_name": "Teacher TV", "duration_seconds": 754,
               "embed_url": "https://www.youtube-nocookie.com/embed/x",
               "poster_url": None, "status": "ready"}
        locked = public_video(row, locked=True)
        self.assertNotIn("embed_url", locked)
        self.assertEqual(locked["band_label"], "Medium")
        self.assertEqual(locked["duration_label"], "12:34")
        self.assertEqual(locked["channel_name"], "Teacher TV")
        self.assertIn("embed_url", public_video(row))

    def test_migration_038_bands_external_only(self):
        sql = (Path(__file__).parent / "migrations" /
               "038_video_recommendation_bands.sql").read_text()
        for needle in ("band", "channel_name", "duration_seconds",
                       "'JSS1'", "'short'", "'medium'", "'long'"):
            self.assertIn(needle, sql)
        self.assertNotIn("bytea", sql.lower())

    def test_migration_external_only(self):
        sql = (Path(__file__).parent / "migrations" /
               "034_topic_video_aids.sql").read_text()
        self.assertIn("topic_video_slots", sql)
        self.assertIn("slot_index BETWEEN 1 AND 3", sql)
        self.assertNotIn("bytea", sql.lower())


if __name__ == "__main__":
    unittest.main()
