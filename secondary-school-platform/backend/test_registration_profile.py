"""Registration/profile collection + help-bot auto avatar (migration 041)."""
import unittest
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from unittest.mock import patch

import identity_service
import student_profiles
from registration_profile import (
    PROFILE_COLUMNS, clean_gender, help_bot_avatar_for_gender,
    resolve_birth_details, validate_registration_profile,
)

ROOT = Path(__file__).resolve().parent
TODAY = date(2026, 12, 24)


class FakeCursor:
    def __init__(self, row=None, rows=None):
        self._row, self._rows = row, rows or []

    def fetchone(self):
        return self._row

    def fetchall(self):
        return self._rows


class FakeConn:
    def __init__(self, handler):
        self.handler, self.calls = handler, []

    def execute(self, sql, params=None):
        self.calls.append((sql, params))
        return self.handler(sql, params)


@contextmanager
def fake_connection(conn):
    yield conn


def profile_kwargs(**overrides):
    kwargs = dict(
        full_name="Adaeze Chiamaka Okafor", gender="female",
        date_of_birth="2011-06-15", school_name="Test Secondary School",
        phone_number="+234 801 234 5678", parent_email="Parent@Example.com",
        student_email="learner@example.com", today=TODAY)
    kwargs.update(overrides)
    return kwargs


class RegistrationProfileValidationTests(unittest.TestCase):
    def test_full_profile_cleaned_and_avatar_from_gender(self):
        profile = validate_registration_profile(**profile_kwargs())
        self.assertEqual(profile["gender"], "female")
        self.assertEqual(profile["age_years"], 15)
        self.assertEqual(profile["birth_year_month"], "2011-06")
        self.assertEqual(profile["phone_number"], "+2348012345678")
        self.assertEqual(profile["parent_email"], "parent@example.com")
        self.assertTrue(profile["help_bot_avatar"].startswith("female-"))
        self.assertEqual(profile["help_bot_avatar_gender"], "female")
        self.assertIn(profile["help_bot_avatar_index"], range(1, 11))

    def test_age_only_and_optional_fields(self):
        profile = validate_registration_profile(**profile_kwargs(
            gender="prefer_not_say", date_of_birth=None, age_years="14",
            phone_number="", parent_email=None))
        self.assertEqual(profile["declared_age_years"], 14)
        self.assertIsNone(profile["date_of_birth"])
        self.assertIsNone(profile["phone_number"])
        self.assertIsNone(profile["parent_email"])
        self.assertRegex(profile["help_bot_avatar"], r"^(male|female)-([1-9]|10)$")

    def test_gender_values(self):
        self.assertEqual(clean_gender("Male"), "male")
        self.assertEqual(clean_gender("prefer_not_to_say"), "prefer_not_say")
        with self.assertRaises(ValueError):
            clean_gender("other")
        with self.assertRaises(ValueError):
            clean_gender("")

    def test_dob_or_age_required_and_must_agree(self):
        with self.assertRaises(ValueError):
            resolve_birth_details(today=TODAY)
        with self.assertRaises(ValueError):
            resolve_birth_details("2011-06-15", 20, today=TODAY)
        with self.assertRaises(ValueError):
            resolve_birth_details("2999-01-01", today=TODAY)
        with self.assertRaises(ValueError):
            resolve_birth_details(age_years=3, today=TODAY)

    def test_parent_email_must_differ_and_phone_validated(self):
        with self.assertRaises(ValueError):
            validate_registration_profile(**profile_kwargs(
                parent_email="LEARNER@example.com"))
        with self.assertRaises(ValueError):
            validate_registration_profile(**profile_kwargs(phone_number="abc"))

    def test_help_bot_avatar_sets(self):
        for _ in range(50):
            self.assertTrue(help_bot_avatar_for_gender("male").startswith("male-"))
            self.assertTrue(help_bot_avatar_for_gender("female").startswith("female-"))
        self.assertEqual(help_bot_avatar_for_gender("male", index=10), "male-10")
        self.assertEqual(help_bot_avatar_for_gender("female", index=1), "female-1")


def register_handler(columns):
    def handler(sql, params):
        if "information_schema.columns" in sql:
            return FakeCursor(rows=[
                {"table_name": "students", "column_name": c} for c in columns])
        if "count(*) AS total" in sql:
            return FakeCursor({"total": 3})
        if "INSERT INTO students" in sql:
            return FakeCursor({
                "id": "student-1", "email": params[0], "username": params[1],
                "display_name": params[2], "class_level": params[3]})
        return FakeCursor()
    return handler


class RegisterStudentProfileTests(unittest.TestCase):
    def register(self, columns, **overrides):
        conn = FakeConn(register_handler(columns))
        kwargs = dict(
            email="learner@example.com", username="learner_1",
            display_name="Adaeze", class_level="SS1",
            password="a sufficiently long password",
            full_name="Adaeze Chiamaka Okafor", gender="female",
            date_of_birth="2011-06-15", school_name="Test Secondary School",
            phone_number="08012345678", parent_email="parent@example.com",
            require_profile=True)
        kwargs.update(overrides)
        with patch.object(identity_service, "connection",
                          lambda: fake_connection(conn)), \
                patch.object(identity_service, "_rate_limit"):
            result = identity_service.register_student(**kwargs)
        return result, conn

    def test_profile_stored_when_migration_041_applied(self):
        columns = {"email", "username", "display_name", "class_level",
                   "birth_year_month", "school", "phone"} | set(PROFILE_COLUMNS)
        result, conn = self.register(columns)
        self.assertTrue(result["registration_profile_stored"])
        self.assertEqual(result["gender"], "female")
        insert_sql, params = next(
            (sql, p) for sql, p in conn.calls if "INSERT INTO students" in sql)
        for column in PROFILE_COLUMNS:
            self.assertIn(column, insert_sql)
        self.assertIn("Adaeze Chiamaka Okafor", params)
        self.assertIn("Test Secondary School", params)  # school_name + school
        self.assertIn("parent@example.com", params)
        self.assertTrue(any(
            isinstance(p, str) and p.startswith("female-") for p in params))

    def test_registration_still_works_before_migration_041(self):
        result, conn = self.register({"email", "username", "display_name",
                                      "class_level", "birth_year_month"})
        self.assertFalse(result["registration_profile_stored"])
        insert_sql, _ = next(
            (sql, p) for sql, p in conn.calls if "INSERT INTO students" in sql)
        self.assertNotIn("full_name", insert_sql)
        self.assertIn("birth_year_month", insert_sql)

    def test_require_profile_rejects_missing_gender_or_school(self):
        with self.assertRaises(ValueError):
            self.register(set(), gender=None)
        with self.assertRaises(ValueError):
            self.register(set(), school_name="")
        with self.assertRaises(ValueError):
            self.register(set(), date_of_birth=None, age_years=None)


class StudentProfileTests(unittest.TestCase):
    def test_update_profile_gender_reassigns_help_bot_set(self):
        columns = {"id", "email", "display_name", "username", "class_level",
                   "bio", "profile_visibility", "profile_photo_key",
                   "created_at", "guardian_consent_status",
                   "school", "phone"} | set(PROFILE_COLUMNS)
        updated = {
            "id": "s1", "email": "learner@example.com", "display_name": "Ada",
            "username": "ada_1", "class_level": "SS2", "bio": None,
            "profile_visibility": "private", "profile_photo_key": None,
            "created_at": None, "guardian_consent_status": "not_assessed",
            "full_name": "Adaeze Okafor", "gender": "female",
            "date_of_birth": date(2011, 6, 15), "declared_age_years": None,
            "school_name": "Test Secondary School", "phone_number": None,
            "parent_email": None, "help_bot_avatar": "female-3",
            "help_bot_avatar_gender": "female", "help_bot_avatar_index": 3,
            "school": "Test Secondary School", "phone": None}

        def handler(sql, params):
            if "information_schema.columns" in sql:
                return FakeCursor(rows=[
                    {"table_name": "students", "column_name": c}
                    for c in columns])
            if sql.strip().startswith("SELECT gender"):
                return FakeCursor({"gender": "male",
                                   "help_bot_avatar": "male-2",
                                   "help_bot_avatar_gender": "male",
                                   "help_bot_avatar_index": 2})
            if "UPDATE students" in sql:
                return FakeCursor(updated)
            return FakeCursor()

        conn = FakeConn(handler)
        with patch.object(student_profiles, "connection",
                          lambda: fake_connection(conn)):
            profile = student_profiles.update_profile("s1", {
                "full_name": "Adaeze Okafor", "gender": "female",
                "date_of_birth": "2011-06-15", "class_level": "SS2",
                "school_name": "Test Secondary School"})
        self.assertTrue(profile["profile_complete"])
        self.assertFalse(profile["profile_migration_pending"])
        self.assertEqual(profile["help_bot_avatar_url"],
                         "/assets/help-bot/female-3.jpg")
        update_params = next(
            p for sql, p in conn.calls if "UPDATE students" in sql)
        self.assertTrue(any(
            isinstance(p, str) and p.startswith("female-")
            for p in update_params))

    def test_profile_rejects_bad_gender_and_unknown_field(self):
        with self.assertRaises(student_profiles.ProfileError):
            student_profiles.update_profile("s1", {"gender": "other"})
        with self.assertRaises(student_profiles.ProfileError):
            student_profiles.update_profile("s1", {"email": "x@example.com"})


class RegistrationUiAndMigrationTests(unittest.TestCase):
    def test_account_page_collects_registration_profile(self):
        html = (ROOT.parent / "frontend" / "account.html").read_text()
        for field in ("full_name", "email", "gender", "date_of_birth",
                      "age_years", "class_level", "school_name",
                      "phone_number", "parent_email"):
            self.assertIn(f'name="{field}"', html)
        for value in ("male", "female", "prefer_not_say"):
            self.assertIn(f'value="{value}"', html)
        self.assertIn("setHelpBotForGender", html)

    def test_index_profile_collects_fields(self):
        html = (ROOT.parent / "frontend" / "index.html").read_text()
        for element_id in ("profileFullName", "profileGender", "profileDob",
                           "profileAge", "profileClass", "profileSchool",
                           "profilePhone", "profileParentEmail"):
            self.assertIn(f'id="{element_id}"', html)

    def test_migration_041_shape(self):
        sql = (ROOT / "migrations" / "041_student_registration_profile.sql").read_text()
        for needle in ("full_name", "gender", "prefer_not_say",
                       "date_of_birth", "declared_age_years", "school_name",
                       "phone_number", "parent_email", "help_bot_avatar",
                       "help_bot_avatar_gender", "help_bot_avatar_index",
                       "DB APPLY NEEDED"):
            self.assertIn(needle, sql)


if __name__ == "__main__":
    unittest.main()
