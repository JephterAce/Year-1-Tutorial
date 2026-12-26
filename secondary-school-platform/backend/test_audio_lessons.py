import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

import payment_orders
from audio_lessons import (
    AUDIO_PRODUCTS, AudioLessonError, audio_options, build_seed_metadata,
    normalise_audio_style, validate_audio_upload,
)
from payment_orders import PaymentOrderError, create_topic_checkout

TOPIC_ID = "00000000-0000-0000-0000-0000000000aa"
COLUMNS = {
    "payment_transactions": {"product_code", "audio_style", "provider_payload"},
    "entitlements": {"audio_style"},
}


class FakeCursor:
    def __init__(self, row, rows=None):
        self._row, self._rows = row, rows or []
    def fetchone(self):
        return self._row
    def fetchall(self):
        return self._rows


class FakeConnection:
    def __init__(self, calls, owned=False):
        self.calls, self.owned = calls, owned
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return False
    def execute(self, sql, params=None):
        flat = " ".join(sql.split())
        self.calls.append((flat, params))
        if "information_schema.columns" in flat:
            return FakeCursor(None, [
                {"table_name": t, "column_name": c}
                for t in (params or ()) for c in sorted(COLUMNS.get(t, ()))])
        if "FROM students" in flat:
            return FakeCursor({"email": "student@example.com"})
        if "FROM topics" in flat:
            return FakeCursor({"id": TOPIC_ID, "title": "Fractions",
                               "price_kobo": 999999, "currency": "NGN",
                               "source_kind": "nerdc", "version_code": "nerdc_ssec_2025"})
        if "FROM entitlements" in flat:
            return FakeCursor({"?column?": 1} if self.owned else None)
        return FakeCursor(None)


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return False
    def read(self):
        return json.dumps(self.payload).encode()


def opener(seen):
    def _open(request, timeout):
        body = json.loads(request.data.decode())
        seen.update(body)
        return FakeResponse({"status": True, "data": {
            "reference": body["reference"],
            "authorization_url": "https://checkout.paystack.com/x",
            "access_code": "abc"}})
    return _open


def checkout(calls, seen, owned=False, **kwargs):
    env = {"APP_ENV": "staging", "PAYSTACK_SECRET_KEY": "sk_test_dummy",
           "PUBLIC_APP_URL": "https://learnwise.example"}
    with patch.dict(os.environ, env, clear=True), \
            patch.object(payment_orders, "connection",
                         lambda: FakeConnection(calls, owned=owned)):
        return create_topic_checkout("student-1", TOPIC_ID,
                                     opener=opener(seen), **kwargs)


class AudioCatalogTests(unittest.TestCase):
    def test_prices_are_fixed_server_side(self):
        self.assertEqual(AUDIO_PRODUCTS["normal"]["price_kobo"], 100000)
        self.assertEqual(AUDIO_PRODUCTS["podcast"]["price_kobo"], 200000)
        self.assertIn("After-exam", " ".join(AUDIO_PRODUCTS["normal"]["includes"]))
        podcast = " ".join(AUDIO_PRODUCTS["podcast"]["includes"]).lower()
        for phrase in ("two-host", "basic", "advanced", "pro", "q&a", "ai teaching"):
            self.assertIn(phrase, podcast)

    def test_style_normalisation_fails_closed(self):
        self.assertEqual(normalise_audio_style(None), "normal")
        self.assertEqual(normalise_audio_style(" Podcast "), "podcast")
        with self.assertRaises(AudioLessonError):
            normalise_audio_style("free")

    def test_options_show_pending_honestly_before_payment(self):
        options = audio_options(owned_styles=["normal"], availability={})
        by_style = {o["audio_style"]: o for o in options}
        self.assertTrue(by_style["normal"]["owned"])
        self.assertEqual(by_style["podcast"]["audio_status"], "pending")
        self.assertIn("audio pending", by_style["podcast"]["audio_status_label"].lower())
        self.assertEqual(by_style["podcast"]["price_naira"], 2000)

    def test_seed_covers_218_topics_both_styles_all_pending(self):
        slots = build_seed_metadata()
        self.assertEqual(len(slots), 2380)
        self.assertEqual(len({(s["subject_slug"], s["class_level"],
                               s["topic_title"]) for s in slots}), 1190)
        self.assertTrue(all(s["status"] == "pending" for s in slots))
        self.assertEqual({s["audio_style"] for s in slots}, {"normal", "podcast"})
        seed_file = json.loads((Path(__file__).parent / "audio_lesson_seed.json")
                               .read_text())
        self.assertEqual(seed_file["total_slots"], 2380)

    def test_migration_031_seeds_slots_and_style_columns(self):
        sql = (Path(__file__).parent / "migrations"
               / "031_topic_audio_lessons.sql").read_text()
        self.assertIn("topic_audio_slots", sql)
        self.assertIn("audio_style", sql)
        self.assertEqual(sql.count("'topic_audio_normal'"), 218 + 1)  # + CHECK
        self.assertEqual(sql.count("'topic_audio_podcast'"), 218 + 1)


class UploadValidationTests(unittest.TestCase):
    def test_accepts_mp3_m4a_wav_with_matching_signature(self):
        self.assertEqual(validate_audio_upload("a.mp3", "audio/mpeg", 10, b"ID3xxxx"),
                         (".mp3", "audio/mpeg"))
        self.assertEqual(validate_audio_upload("a.m4a", "audio/mp4", 10, b"\0\0\0\0ftypM4A"),
                         (".m4a", "audio/mp4"))
        self.assertEqual(validate_audio_upload("a.wav", "audio/wav", 10, b"RIFF\0\0\0\0WAVE"),
                         (".wav", "audio/wav"))

    def test_rejects_wrong_type_mismatch_and_oversize(self):
        for args in [("a.ogg", "audio/ogg", 10, b"OggS"),
                     ("a.mp3", "audio/wav", 10, b"ID3"),
                     ("a.mp3", "audio/mpeg", 10, b"not audio!"),
                     ("a.mp3", "audio/mpeg", 101 * 1024 * 1024, b"ID3"),
                     ("a.mp3", "audio/mpeg", 0, b"ID3")]:
            with self.assertRaises(AudioLessonError, msg=str(args)):
                validate_audio_upload(*args)


class TopicAudioCheckoutTests(unittest.TestCase):
    def test_normal_checkout_charges_1000_not_topic_price(self):
        calls, seen = [], {}
        result = checkout(calls, seen, audio_style="normal")
        self.assertEqual(result["amount_kobo"], 100000)
        self.assertEqual(seen["amount"], 100000)
        self.assertEqual(seen["metadata"]["audio_style"], "normal")
        insert = [c for c in calls if c[0].startswith("INSERT INTO payment_transactions")]
        self.assertIn("topic_audio_normal", insert[0][1])
        self.assertIn("normal", insert[0][1])

    def test_podcast_checkout_charges_2000(self):
        calls, seen = [], {}
        result = checkout(calls, seen, audio_style="podcast")
        self.assertEqual(result["amount_kobo"], 200000)
        self.assertEqual(result["product_code"], "topic_audio_podcast")
        self.assertEqual(seen["amount"], 200000)

    def test_no_choice_defaults_to_normal_and_bad_choice_rejected(self):
        calls, seen = [], {}
        self.assertEqual(checkout(calls, seen)["audio_style"], "normal")
        with self.assertRaises(PaymentOrderError):
            checkout([], {}, audio_style="free")

    def test_already_owned_style_is_rejected(self):
        with self.assertRaises(PaymentOrderError) as ctx:
            checkout([], {}, owned=True, audio_style="podcast")
        self.assertEqual(ctx.exception.code, "already_owned")

    def test_staging_refuses_live_paystack_key(self):
        env = {"APP_ENV": "staging", "PAYSTACK_SECRET_KEY": "sk_live_dummy",
               "PUBLIC_APP_URL": "https://learnwise.example"}
        with patch.dict(os.environ, env, clear=True):
            with self.assertRaises(PaymentOrderError):
                create_topic_checkout("student-1", TOPIC_ID,
                                      audio_style="normal", opener=opener({}))


class FrontendChoiceCardTests(unittest.TestCase):
    def test_lesson_page_shows_choice_before_checkout_and_pending_state(self):
        root = Path(__file__).resolve().parents[1]
        lesson = (root / "frontend" / "lesson.html").read_text()
        for phrase in ("You pay only for the style you choose", "audio_style",
                       "audio_status_label", "₦1,000", "₦2,000",
                       "Lesson notes",
                       "AI-drafted, unofficial, not NERDC-authorised",
                       "Video recommendations", "Short (8 min or less)",
                       "Medium (9–25 min)", "Long (26+ min)",
                       "Normal (₦1,000) unlocks Short",
                       "Podcast (₦2,000) unlocks Short + Medium + Long",
                       "basic to advanced to pro", "exam traps"):
            self.assertIn(phrase, lesson)
        modules = (root / "frontend" / "modules.html").read_text()
        self.assertIn("Normal audio — ₦1,000 per topic", modules)
        self.assertIn("Podcast audio — ₦2,000 per topic", modules)


if __name__ == "__main__":
    unittest.main()


class AudioScriptTests(unittest.TestCase):
    def test_all_436_scripts_and_manifest_agree(self):
        import hashlib
        from audio_scripts import load_scripts, MANIFEST_PATH
        scripts = load_scripts()
        manifest = json.loads(MANIFEST_PATH.read_text())["items"]
        self.assertEqual(len(scripts), 2380)
        self.assertEqual(len(manifest), 2380)
        by_key = {(m["subject_slug"], m["class_level"], m["topic_title"],
                   m["audio_style"]): m for m in manifest}
        for record in scripts:
            item = by_key[(record["subject_slug"], record["class_level"],
                           record["topic_title"], record["audio_style"])]
            self.assertEqual(item["status"], "pending")
            self.assertEqual(item["output_filename"], record["output_filename"])
            self.assertTrue(item["output_filename"].endswith(
                f"-{record['audio_style']}.mp3"))
            self.assertEqual(
                hashlib.sha256(record["script_text"].encode()).hexdigest(),
                record["script_sha256"])
            self.assertEqual(item["words"], len(record["script_text"].split()))
            self.assertGreater(item["estimated_minutes"], 1)

    def test_scripts_store_is_base64_text_not_binary(self):
        # Snapshot push is UTF-8 text only: the committed store must be
        # base64 text wrapping gzipped JSON, with no binary .gz beside it.
        import base64
        import gzip as gzip_module
        import audio_scripts
        self.assertEqual(audio_scripts.SCRIPTS_PATH.name,
                         "audio_scripts.json.gz.b64")
        text = audio_scripts.SCRIPTS_PATH.read_text(encoding="ascii")
        payload = json.loads(gzip_module.decompress(
            base64.b64decode(text)).decode("utf-8"))
        self.assertEqual(payload["total_scripts"], 2380)
        self.assertEqual(len(payload["scripts"]), 2380)
        self.assertFalse(audio_scripts.SCRIPTS_GZ_PATH.exists())

    def test_load_scripts_falls_back_to_legacy_gz(self):
        import gzip as gzip_module
        import tempfile
        import audio_scripts
        payload = {"scripts": [{"topic_title": "Legacy", "audio_style": "normal"}]}
        with tempfile.TemporaryDirectory() as tmp:
            gz_path = Path(tmp) / "audio_scripts.json.gz"
            with gzip_module.open(gz_path, "wt", encoding="utf-8") as fh:
                json.dump(payload, fh)
            with patch.object(audio_scripts, "SCRIPTS_PATH",
                              Path(tmp) / "audio_scripts.json.gz.b64"), \
                    patch.object(audio_scripts, "SCRIPTS_GZ_PATH", gz_path):
                self.assertEqual(audio_scripts.load_scripts(),
                                 payload["scripts"])
            with patch.object(audio_scripts, "SCRIPTS_PATH",
                              Path(tmp) / "missing.b64"), \
                    patch.object(audio_scripts, "SCRIPTS_GZ_PATH",
                                 Path(tmp) / "missing.gz"):
                with self.assertRaises(FileNotFoundError):
                    audio_scripts.load_scripts()

    def test_normal_is_direct_and_podcast_is_two_host_levels_qna(self):
        from audio_scripts import load_scripts
        scripts = load_scripts()
        normal = next(s for s in scripts if s["audio_style"] == "normal")
        podcast = next(s for s in scripts if s["audio_style"] == "podcast"
                       and s["topic_title"] == normal["topic_title"])
        self.assertNotIn("Host 1:", normal["script_text"])
        self.assertIn("after-exam", normal["script_text"].lower())
        text = podcast["script_text"]
        for phrase in ("Host 1:", "Host 2:", "Level one, the basics",
                       "Level two, advanced", "Level three, pro",
                       "questions and answers"):
            self.assertIn(phrase, text)
        self.assertLess(text.index("Level one"), text.index("Level two"))
        self.assertLess(text.index("Level two"), text.index("Level three"))
        self.assertLess(text.index("Level three"),
                        text.index("questions and answers"))

    def test_scripts_are_deep_long_and_diverse(self):
        from audio_scripts import load_scripts
        scripts = load_scripts()
        normal = [x for x in scripts if x["audio_style"] == "normal"]
        podcast = [x for x in scripts if x["audio_style"] == "podcast"]
        self.assertGreaterEqual(min(x["words"] for x in normal), 1300)
        self.assertGreaterEqual(min(x["words"] for x in podcast), 1850)
        for record in (normal[0], podcast[0]):
            text = record["script_text"].lower()
            for phrase in ("exam", "trap", "recap questions", "memory hook"):
                self.assertIn(phrase, text)
        self.assertEqual(len({x["script_sha256"] for x in scripts}), 2380)

    def test_batch_script_selects_and_builds_tts_commands(self):
        import argparse
        import generate_audio_batch as batch
        items = [{"audio_style": "normal", "subject_slug": "biology",
                  "class_level": "SS1"},
                 {"audio_style": "podcast", "subject_slug": "biology",
                  "class_level": "SS1"},
                 {"audio_style": "podcast", "subject_slug": "physics",
                  "class_level": "SS2"}]
        self.assertEqual(len(batch.select(items, style="podcast")), 2)
        self.assertEqual(len(batch.select(items, subject="biology", limit=1)), 1)
        args = argparse.Namespace(tts="/opt/hatch/bin/tts",
                                  normal_voice="v1", host1_voice="h1",
                                  host2_voice="h2")
        normal_cmd = batch.command_for({"audio_style": "normal"}, "x.mp3", args)
        self.assertIn("speak", normal_cmd)
        self.assertIn("--text-stdin", normal_cmd)
        podcast_cmd = batch.command_for({"audio_style": "podcast"}, "x.mp3", args)
        self.assertIn("synthesize-script", podcast_cmd)
        self.assertIn("Host 1=h1", podcast_cmd)
        self.assertIn("Host 2=h2", podcast_cmd)

    def test_generation_queue_migration_and_endpoint_exist(self):
        root = Path(__file__).resolve().parent
        sql = (root / "migrations" / "032_audio_generation_queue.sql").read_text()
        self.assertIn("audio_generation_requests", sql)
        self.assertIn("UNIQUE (topic_id, audio_style)", sql)
        app_source = (root / "app.py").read_text()
        self.assertIn("/audio/<audio_style>/request", app_source)
        self.assertIn("audio_not_entitled", app_source)
