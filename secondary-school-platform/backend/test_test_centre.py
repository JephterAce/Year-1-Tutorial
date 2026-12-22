import os
import unittest
from unittest import mock


class TestCentreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.pop("DATABASE_URL", None)
        from app import app
        cls.client = app.test_client()

    def test_timing_pro_rated(self):
        from test_centre import minutes_for
        self.assertEqual(minutes_for(60), 40)
        self.assertEqual(minutes_for(30), 20)
        self.assertEqual(minutes_for(15), 10)
        self.assertEqual(minutes_for(1), 1)
        self.assertEqual(minutes_for(90), 60)

    def test_catalogue_years_and_label(self):
        data = self.client.get("/api/v1/test-centre").get_json()
        self.assertIn("not JAMB/WAEC/BECE past questions", data["label"])
        self.assertEqual(data["exams"]["JAMB"]["years"][0], 1978)
        self.assertEqual(data["exams"]["JAMB"]["years"][-1], 2026)
        self.assertEqual(data["exams"]["WAEC"]["years"][0], 1952)
        self.assertEqual(len(data["exams"]["JAMB"]["subjects"]), 27)
        self.assertTrue(any("third time" in r for r in data["rules"]))

    def test_modules_218(self):
        data = self.client.get("/api/v1/modules").get_json()
        self.assertEqual(data["total_topics"], 1190)
        self.assertEqual(len(data["groups"]), 132)

    def test_exam_flow_auto_marked_and_violations(self):
        # rules agreement required
        r = self.client.post("/api/v1/test-centre/attempts", json={
            "kind": "exam", "exam": "JAMB", "subject_slug": "biology",
            "question_count": 5, "agreed": False})
        self.assertEqual(r.status_code, 400)
        r = self.client.post("/api/v1/test-centre/attempts", json={
            "kind": "exam", "exam": "JAMB", "subject_slug": "biology",
            "year_style": 2024, "question_count": 5, "agreed": True})
        self.assertEqual(r.status_code, 201, r.data)
        attempt = r.get_json()
        self.assertEqual(attempt["total"], 5)
        self.assertEqual(attempt["minutes_allowed"], 4)
        self.assertNotIn("answer_index", str(attempt["questions"]))
        aid = attempt["attempt_id"]
        qid = attempt["questions"][0]["id"]
        r = self.client.put(
            f"/api/v1/test-centre/attempts/{aid}/answers/{qid}",
            json={"answer": 0})
        self.assertEqual(r.status_code, 200)
        for expected in (1, 2):
            r = self.client.post(
                f"/api/v1/test-centre/attempts/{aid}/violation", json={})
            self.assertEqual(r.get_json()["warning"], expected)
        r = self.client.post(
            f"/api/v1/test-centre/attempts/{aid}/violation", json={})
        result = r.get_json()
        self.assertEqual(result["status"], "ended_left_screen")
        self.assertTrue(result["logout"])
        self.assertIn("score", result)
        self.assertEqual(len(result["review"]), 5)

    def test_module_after_test_student_chooses_count(self):
        r = self.client.post("/api/v1/test-centre/attempts", json={
            "kind": "module", "subject_slug": "physics", "class_level": "SS1",
            "question_count": 12, "agreed": True})
        self.assertEqual(r.status_code, 201, r.data)
        attempt = r.get_json()
        self.assertEqual(attempt["total"], 12)
        self.assertEqual(attempt["minutes_allowed"], 8)
        r = self.client.post(
            f"/api/v1/test-centre/attempts/{attempt['attempt_id']}/submit",
            json={})
        result = r.get_json()
        self.assertEqual(result["status"], "submitted")
        self.assertEqual(result["total"], 12)
        history = self.client.get("/api/v1/test-centre/history").get_json()
        self.assertTrue(history["items"])

    def test_question_counts_seeded(self):
        from test_centre import exam_questions, module_questions
        qs = exam_questions()
        self.assertEqual(len(qs), 1500)
        self.assertEqual(sum(1 for q in qs if q["exam"]=="JAMB"),180)
        self.assertEqual(sum(1 for q in qs if q["exam"]=="WAEC"),810)
        self.assertEqual(sum(1 for q in qs if q["exam"]=="BECE"),510)
        self.assertGreaterEqual(len(module_questions()), 600)

    def test_registration_no_age_gate_by_default(self):
        # Account page has no birth/guardian fields.
        page = self.client.get("/account").data.decode()
        self.assertNotIn("birthYearMonth", page)
        self.assertNotIn("guardianFields", page)
        # Route ignores birth/guardian data when the flag is off: a minor
        # birth month is not passed to the identity service.
        with mock.patch.dict(os.environ, {"STUDENT_REGISTRATION_ENABLED": "true"},
                             clear=False):
            os.environ.pop("GUARDIAN_CONSENT_ENABLED", None)
            with mock.patch("identity_service.register_student") as reg, \
                    mock.patch("identity_email.send_identity_link"):
                reg.return_value = {
                    "student": {"email": "a@example.com"},
                    "verification_token": "x", "guardian_token": None}
                r = self.client.post("/api/v1/auth/register", json={
                    "email": "a@example.com", "username": "abc",
                    "display_name": "A B", "class_level": "SS1",
                    "password": "longpassword1", "accept_terms": True,
                    "accept_privacy": True, "birth_year_month": "2012-01",
                    "guardian_email": "g@example.com"})
                self.assertEqual(r.status_code, 202, r.data)
                kwargs = reg.call_args.kwargs
                self.assertIsNone(kwargs["birth_year_month"])
                self.assertIsNone(kwargs["guardian_email"])


if __name__ == "__main__":
    unittest.main()
