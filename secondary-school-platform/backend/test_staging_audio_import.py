import hashlib
import os
import unittest
from unittest.mock import patch

from flask import Flask

import staging_audio_import as sai


class StagingAudioImportTests(unittest.TestCase):
    def setUp(self):
        app = Flask(__name__)
        app.register_blueprint(sai.staging_audio_import)
        self.client = app.test_client()
        self.token = "test-token"
        self.hash_patch = patch.object(
            sai, "TOKEN_SHA256", hashlib.sha256(self.token.encode()).hexdigest())
        self.hash_patch.start()

    def tearDown(self):
        self.hash_patch.stop()

    def test_production_is_404(self):
        with patch.dict(os.environ, {"APP_ENV": "production"}):
            r = self.client.post("/api/v1/staging/audio-import",
                                 json={"items": [{}]},
                                 headers={"X-Import-Token": self.token})
        self.assertEqual(r.status_code, 404)

    def test_bad_token_401(self):
        with patch.dict(os.environ, {"APP_ENV": "staging"}):
            r = self.client.get("/api/v1/staging/audio-import/status",
                                headers={"X-Import-Token": "wrong"})
        self.assertEqual(r.status_code, 401)

    def test_fetch_rejects_non_allowlisted_host(self):
        with self.assertRaises(ValueError):
            sai._fetch("https://example.com/a.mp3", 3, "0" * 64)

    def test_fetch_validates_size_sha_mp3(self):
        data = b"ID3" + b"x" * 100
        sha = hashlib.sha256(data).hexdigest()

        class Resp:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def geturl(self): return "https://muse.ai/f/a.mp3"
            def read(self, n=-1): return data

        with patch.object(sai.urllib.request, "urlopen", return_value=Resp()):
            self.assertEqual(sai._fetch("https://muse.ai/f/a.mp3", len(data), sha), data)
            with self.assertRaises(ValueError):
                sai._fetch("https://muse.ai/f/a.mp3", len(data), "0" * 64)
            with self.assertRaises(ValueError):
                sai._fetch("https://muse.ai/f/a.mp3", len(data) + 1, sha)


if __name__ == "__main__":
    unittest.main()
