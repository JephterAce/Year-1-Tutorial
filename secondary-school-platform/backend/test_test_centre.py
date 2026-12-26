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
        self.assertIn("not past questions of any examination body", data["label"])
        self.assertIn("TEST DRILLER", data["label"])
        self.assertIn("simulated", data["label"])
        self.assertIn("prepare ahead", data["label"])
        self.assertEqual(data["exams"]["JAMB"]["years"][0], 1978)
        self.assertEqual(data["exams"]["JAMB"]["years"][-1], 2026)
        self.assertEqual(data["exams"]["WAEC"]["years"][0], 1952)
        self.assertEqual(len(data["exams"]["JAMB"]["subjects"]), 27)
        self.assertTrue(any("third time" in r for r in data["rules"]))

    def test_test_driller_disclaimer_in_page(self):
        html = self.client.get("/test-centre").get_data(as_text=True)
        self.assertIn("TEST DRILLER", html)
        self.assertIn("Disclaimer", html)
        self.assertIn("simulated", html)
        self.assertIn("NOT exact past questions", html)
        self.assertIn("prepare ahead", html)
        # disclaimer before the exam tabs and inside the section
        self.assertLess(html.index("Disclaimer — TEST DRILLER"),
                        html.index('id="examTabs"'))
        self.assertIn('id="sectionDisclaimer"', html)
        self.assertIn("JAMB TEST DRILLER", html)
        # module after-test stays distinct/free
        self.assertIn("Module after-test", html)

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
        self.assertEqual(len(qs), 3620)
        self.assertEqual(sum(1 for q in qs if q["exam"]=="JAMB"),390)
        self.assertEqual(sum(1 for q in qs if q["exam"]=="WAEC"),810)
        self.assertEqual(sum(1 for q in qs if q["exam"]=="BECE"),510)
        for code,total in (("NECO",350),("NABTEB",350),("GCE",350),("POSTUTME",200),("IJMB",200),("JUPEB",200)):
            self.assertEqual(sum(1 for q in qs if q["exam"]==code),total,code)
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
                    "full_name": "A B", "gender": "male", "age_years": 14,
                    "school_name": "Test Secondary School",
                    "password": "longpassword1", "accept_terms": True,
                    "accept_privacy": True, "birth_year_month": "2012-01",
                    "guardian_email": "g@example.com"})
                self.assertEqual(r.status_code, 202, r.data)
                kwargs = reg.call_args.kwargs
                self.assertIsNone(kwargs["birth_year_month"])
                self.assertIsNone(kwargs["guardian_email"])


if __name__ == "__main__":
    unittest.main()

class ExamSectionsTest(unittest.TestCase):
    def test_separate_exams_prices_questions(self):
        import test_centre as tc
        c = tc.catalogue()["exams"]
        for code in ("NECO","NABTEB","GCE","POSTUTME","IJMB","JUPEB"):
            self.assertEqual(c[code]["category"], "national")
            self.assertEqual(c[code]["price_kobo"], 500000)
            self.assertGreater(sum(s["practice_questions"] for s in c[code]["subjects"]), 0)
        for code in ("IGCSE","SAT","IELTS","TOEFL"):
            self.assertEqual(c[code]["category"], "international")
            self.assertEqual(c[code]["price_kobo"], 500000)
            self.assertGreater(sum(s["practice_questions"] for s in c[code]["subjects"]), 0)
        r = tc.start_attempt("s1","exam",exam="NECO",subject_slug="biology",question_count=5,agreed=True)
        self.assertEqual(r["total"], 5)
    def test_all_access_exams_separate(self):
        import advanced as a
        a._mem["bundle"].clear()
        a.grant_bundle("sx","test","r1",service_code="all_access")
        self.assertFalse(a.has_service("sx","neco_test"))
        self.assertTrue(a.has_service("sx","exam_plan"))
        self.assertFalse(a.has_service("sx","sat_test"))
        self.assertEqual(a.price_for("NG","ielts_test")["amount"], 5000)
