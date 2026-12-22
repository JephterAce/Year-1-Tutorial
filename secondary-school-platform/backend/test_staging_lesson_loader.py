import os
import unittest
from pathlib import Path
from unittest.mock import patch

import app as app_module
from staging_lesson_loader import (LABEL, SUBJECT_SLUGS, expected_counts,
                                   load_ai_drafted_lessons, load_lesson_files,
                                   validate_lesson)
from staging_topic_loader import load_groups

ROOT = Path(__file__).resolve().parent


class FakeConn:
    """Topics pre-loaded from ai_drafted_topics.json; lessons persist."""

    def __init__(self):
        self.topics = {}   # subject_slug -> rows
        self.lessons = set()
        self.questions = 0
        self.executed = []
        self._n = 0
        for group in load_groups():
            rows = self.topics.setdefault(group["subject_slug"], [])
            for title in group["topics"]:
                self._n += 1
                rows.append({"id": f"topic-{self._n}", "t": title.lower(),
                             "class_level": group["class_level"],
                             "has_lesson": False})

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
        if "FROM subjects" in sql:
            return R(many=[{"id": f"subj-{s}", "slug": s}
                           for s in SUBJECT_SLUGS])
        if "FROM topics t" in sql:
            slug = params[0].removeprefix("subj-")
            rows = []
            for r in outer.topics[slug]:
                row = dict(r)
                row["has_lesson"] = r["id"] in outer.lessons
                rows.append(row)
            return R(many=rows)
        if "INSERT INTO topic_lesson_content" in sql:
            assert "'draft'" in sql
            outer.lessons.add(params[0])
            return R(one={"id": f"content-{params[0]}"})
        if "INSERT INTO lesson_practice_questions" in sql:
            assert "'draft'" in sql
            outer.questions += 1
            return R()
        if "audit_events" in sql:
            return R()
        raise AssertionError(sql)


class StagingLessonLoaderTests(unittest.TestCase):
    def test_all_218_lessons_valid_and_match_topics(self):
        counts = expected_counts()
        self.assertEqual(counts["total"], 1190)
        expected = {(g["subject_slug"], g["class_level"], t)
                    for g in load_groups() for t in g["topics"]}
        seen = set()
        for data in load_lesson_files():
            self.assertEqual(data["label"], LABEL)
            for lesson in data["lessons"]:
                validate_lesson(lesson)
                key = (data["subject_slug"], lesson["class_level"],
                       lesson["title"])
                self.assertNotIn(key, seen)
                seen.add(key)
        self.assertEqual(seen, expected)

    def test_load_all_then_idempotent(self):
        conn = FakeConn()
        first = load_ai_drafted_lessons(conn, "admin-1", "owner@example.com")
        self.assertEqual(first["lessons_created"], 1190)
        self.assertEqual(first["lessons_skipped"], 0)
        self.assertEqual(first["topics_missing"], 0)
        self.assertGreaterEqual(first["practice_questions_created"], 654)
        self.assertEqual(first["label"], LABEL)
        second = load_ai_drafted_lessons(conn, "admin-1")
        self.assertEqual(second["lessons_created"], 0)
        self.assertEqual(second["lessons_skipped"], 1190)
        self.assertTrue(any("audit_events" in s for s, _ in conn.executed))

    def test_route_404_outside_staging(self):
        client = app_module.app.test_client()
        with patch.dict(os.environ, {"APP_ENV": "production"}):
            self.assertEqual(client.post(
                "/api/v1/admin/staging-ai-drafted-lessons/load",
                json={}).status_code, 404)

    def test_operations_card_two_tap(self):
        html = (ROOT.parent / "admin" / "operations.html").read_text()
        self.assertIn("stagingLessonsCard", html)
        self.assertIn("Tap again to confirm loading all draft lessons", html)
        self.assertIn(LABEL, html)
        self.assertNotIn("confirm(", html)


if __name__ == "__main__":
    unittest.main()
