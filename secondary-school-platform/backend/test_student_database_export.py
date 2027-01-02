import csv
import io
import os
import unittest
import zipfile
from datetime import date, datetime, timezone
from unittest.mock import patch
from xml.etree import ElementTree

import student_database_export as sde
from admin_policy import AdminPrincipal


class _Cursor:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return self._rows


class _FakeConn:
    """Dispatches on SQL shape; records every query for secret-column checks."""

    def __init__(self, columns, students, topics=(), bundles=()):
        self.columns = columns
        self.students = students
        self.topics = list(topics)
        self.bundles = list(bundles)
        self.queries = []

    def execute(self, sql, params=None):
        self.queries.append(sql)
        if "information_schema.columns" in sql:
            return _Cursor([
                {"table_name": table, "column_name": column}
                for table, cols in self.columns.items() for column in cols
                if table in (params or ())
            ])
        if "FROM entitlements" in sql:
            return _Cursor(self.topics)
        if "FROM bundle_entitlements" in sql:
            return _Cursor(self.bundles)
        if "FROM students" in sql:
            return _Cursor(self.students)
        raise AssertionError(sql)


FULL_COLUMNS = {
    "students": {"id", "display_name", "email", "gender", "date_of_birth",
                 "class_level", "school_name", "phone_number", "guardian_email",
                 "created_at", "is_synthetic_qa", "password_hash"},
    "entitlements": {"student_id", "topic_id", "revoked_at"},
    "bundle_entitlements": {"student_id", "service_code", "expires_at"},
    "topics": {"id", "title", "class_level"},
}
STUDENT = {
    "id": "11111111-1111-4111-8111-111111111111",
    "display_name": "=Formula Name", "email": "ada@example.test",
    "gender": "female", "date_of_birth": date(2012, 6, 15),
    "class_level": "JSS2", "school_name": "Example School",
    "phone_number": "+2348000000000", "guardian_email": "parent@example.test",
    "created_at": datetime(2026, 12, 1, 9, 30, tzinfo=timezone.utc),
}


class FetchRowsTests(unittest.TestCase):
    def test_full_fields_age_and_entitlements_without_secrets(self):
        conn = _FakeConn(
            FULL_COLUMNS, [STUDENT],
            topics=[{"student_id": STUDENT["id"], "title": "Cells", "class_level": "JSS2"}],
            bundles=[{"student_id": STUDENT["id"], "service_code": "all_access",
                      "expires_at": datetime(2099, 1, 1, tzinfo=timezone.utc)}])
        rows = sde.fetch_student_rows(conn=conn, today=date(2026, 12, 24))
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(list(row), sde.HEADERS)
        self.assertEqual(row["full_name"], "=Formula Name")
        self.assertEqual(row["gender"], "female")
        self.assertEqual(row["date_of_birth"], "2012-06-15")
        self.assertEqual(row["age"], 14)
        self.assertEqual(row["class"], "JSS2")
        self.assertEqual(row["school"], "Example School")
        self.assertEqual(row["phone"], "+2348000000000")
        self.assertEqual(row["parent_email"], "parent@example.test")
        self.assertEqual(row["registration_date"], "2026-12-01")
        self.assertIn("Topics: 1 active [Cells (JSS2)]", row["entitlements_summary"])
        self.assertIn("all_access (active until 2099-01-01)", row["entitlements_summary"])
        for query in conn.queries:
            self.assertNotIn("password", query.lower())
            self.assertNotIn("hash", query.lower())

    def test_missing_optional_columns_export_blank(self):
        columns = {"students": {"id", "display_name", "email", "class_level",
                                "guardian_email", "created_at", "is_synthetic_qa"}}
        student = {k: STUDENT[k] for k in columns["students"] if k in STUDENT}
        rows = sde.fetch_student_rows(
            conn=_FakeConn(columns, [student]), today=date(2026, 12, 24))
        self.assertEqual(rows[0]["gender"], "")
        self.assertEqual(rows[0]["date_of_birth"], "")
        self.assertEqual(rows[0]["age"], "")
        self.assertEqual(rows[0]["school"], "")
        self.assertEqual(rows[0]["phone"], "")
        self.assertEqual(rows[0]["entitlements_summary"], "None")


class SerialisationTests(unittest.TestCase):
    ROWS = [{header: "" for header in sde.HEADERS} | {
        "full_name": "=2+2", "email": "ada@example.test", "age": 14,
        "entitlements_summary": "None"}]

    def test_csv_headers_and_formula_neutralisation(self):
        payload = sde.rows_to_csv_bytes(self.ROWS)
        parsed = list(csv.reader(io.StringIO(payload.decode("utf-8-sig"))))
        self.assertEqual(parsed[0], sde.HEADERS)
        self.assertEqual(parsed[1][0], "'=2+2")
        self.assertEqual(parsed[1][4], "14")

    def test_xlsx_is_valid_workbook_with_values(self):
        payload = sde.rows_to_xlsx_bytes(self.ROWS)
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            self.assertIsNone(archive.testzip())
            sheet = archive.read("xl/worksheets/sheet1.xml")
        root = ElementTree.fromstring(sheet)
        ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
        texts = [node.text for node in root.findall(".//m:t", ns)]
        self.assertEqual(texts[:len(sde.HEADERS)], sde.HEADERS)
        self.assertIn("=2+2", texts)  # inlineStr: stored as text, never a formula
        self.assertIn("ada@example.test", texts)
        try:
            import openpyxl
        except ImportError:
            return
        workbook = openpyxl.load_workbook(io.BytesIO(payload))
        cells = list(workbook["Students"].iter_rows(values_only=True))
        self.assertEqual(list(cells[0]), sde.HEADERS)
        self.assertEqual(cells[1][1], "ada@example.test")
        self.assertEqual(cells[1][4], 14)


class RouteTests(unittest.TestCase):
    def setUp(self):
        from app import app
        self.client = app.test_client()
        self.admin = {
            "principal": AdminPrincipal("11111111-1111-4111-8111-111111111111", "owner", True),
            "admin_id": "11111111-1111-4111-8111-111111111111",
            "email": "owner@example.test", "role": "owner",
        }

    def test_unauthenticated_is_rejected(self):
        with patch("student_database_export._admin",
                   return_value=(None, ({"error": "unauthenticated"}, 401))):
            response = self.client.get("/api/v1/admin/student-database-export?format=csv")
        self.assertEqual(response.status_code, 401)

    def test_invalid_format_rejected_before_database(self):
        with patch("student_database_export._admin", return_value=(self.admin, None)):
            response = self.client.get("/api/v1/admin/student-database-export?format=pdf")
        self.assertEqual(response.status_code, 400)

    def test_download_is_audited_no_store_attachment(self):
        rows = SerialisationTests.ROWS
        with patch("student_database_export._admin", return_value=(self.admin, None)), \
                patch("student_database_export.fetch_student_rows", return_value=rows), \
                patch("admin_auth.record_admin_audit") as audit:
            response = self.client.get("/api/v1/admin/student-database-export?format=xlsx")
        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", response.headers["Content-Disposition"])
        self.assertIn(".xlsx", response.headers["Content-Disposition"])
        self.assertEqual(response.headers["Cache-Control"], "no-store, private")
        self.assertEqual(response.headers["X-Record-Count"], "1")
        audit.assert_called_once()
        self.assertNotIn("ada@example.test", str(audit.call_args))


class MonthlyEmailTests(unittest.TestCase):
    def test_email_has_both_attachments_and_owner_recipient(self):
        with patch.dict(os.environ, {}, clear=True):
            message = sde.build_monthly_email(
                SerialisationTests.ROWS,
                when=datetime(2026, 12, 31, tzinfo=timezone.utc))
        self.assertEqual(message["To"], "emmanuelbjephter@gmail.com")
        names = [part.get_filename() for part in message.iter_attachments()]
        self.assertEqual(names, ["think-tank-students-2026-12-31.xlsx",
                                 "think-tank-students-2026-12-31.csv"])

    def test_sending_is_off_by_default(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError):
                sde.send_monthly_export(rows=[])


if __name__ == "__main__":
    unittest.main()
