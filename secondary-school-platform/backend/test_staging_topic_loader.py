import os
import unittest
from pathlib import Path
from unittest.mock import patch

import app as app_module
from staging_topic_loader import (LABEL, expected_counts, load_groups,
                                  load_ai_drafted_topics)

ROOT = Path(__file__).resolve().parent
SUBJECTS = ["english-language", "general-mathematics", "further-mathematics",
            "biology", "chemistry", "physics"]


class FakeConn:
    """In-memory stand-in: sources/topics persist across loader runs."""
    def __init__(self):
        self.sources = {}   # (subject_id,class,title) -> row
        self.topics = []    # dicts subject_id,class,title,slug
        self.executed = []
        self._n = 0

    def execute(self, sql, params=None):
        self.executed.append((sql, params))
        outer = self

        class R:
            def __init__(self, one=None, many=None):
                self._one, self._many = one, many or []
            def fetchone(self): return self._one
            def fetchall(self): return self._many

        if "pg_advisory_xact_lock" in sql:
            return R()
        if "FROM curriculum_versions" in sql:
            return R(one={"id": "version-1"})
        if "FROM subjects" in sql:
            return R(many=[{"id": f"subj-{s}", "slug": s} for s in SUBJECTS])
        if "FROM curriculum_source_records" in sql:
            return R(one=outer.sources.get((params[0], params[1], params[2])))
        if "INSERT INTO curriculum_source_records" in sql:
            outer._n += 1
            row = {"id": f"source-{outer._n}", "source_url": params[3],
                   "source_section": params[4]}
            outer.sources[(params[0], params[1], params[2])] = row
            assert "ai_drafted_unofficial" in sql and LABEL in params[2]
            return R(one=row)
        if "FROM topics" in sql:
            return R(many=[{"t": t["title"].lower(), "slug": t["slug"]}
                           for t in outer.topics
                           if t["subject_id"] == params[0]
                           and t["class_level"] == params[1]])
        if "INSERT INTO topics" in sql:
            assert "'draft'" in sql and "not_assigned" in sql
            outer.topics.append({"subject_id": params[0],
                                 "class_level": params[1],
                                 "slug": params[2], "title": params[3]})
            return R()
        if "audit_events" in sql:
            return R()
        raise AssertionError(sql)


class StagingTopicLoaderTests(unittest.TestCase):
    def test_data_covers_18_groups(self):
        counts = expected_counts()
        self.assertEqual(counts["groups"], 18)
        self.assertGreater(counts["topics"], 200)
        combos = {(g["subject_slug"], g["class_level"]) for g in load_groups()}
        self.assertEqual(len(combos), 18)

    def test_load_all_then_idempotent(self):
        conn = FakeConn()
        first = load_ai_drafted_topics(conn, "admin-1")
        expected = expected_counts()["topics"]
        self.assertEqual(first["sources_created"], 18)
        self.assertEqual(first["topics_created"], expected)
        self.assertEqual(first["topics_skipped"], 0)
        self.assertEqual(first["label"], LABEL)
        second = load_ai_drafted_topics(conn, "admin-1")
        self.assertEqual(second["sources_created"], 0)
        self.assertEqual(second["sources_existing"], 18)
        self.assertEqual(second["topics_created"], 0)
        self.assertEqual(second["topics_skipped"], expected)
        self.assertTrue(any("audit_events" in s for s, _ in conn.executed))

    def test_route_404_outside_staging(self):
        client = app_module.app.test_client()
        with patch.dict(os.environ, {"APP_ENV": "production"}):
            self.assertEqual(client.post(
                "/api/v1/admin/staging-ai-drafted-topics/load",
                json={}).status_code, 404)

    def test_operations_card_two_tap(self):
        html = (ROOT.parent / "admin" / "operations.html").read_text()
        self.assertIn("stagingTopicsCard", html)
        self.assertIn("Tap again to confirm loading all draft topics", html)
        self.assertIn(LABEL, html)
        self.assertNotIn("confirm(", html)


if __name__ == "__main__":
    unittest.main()
