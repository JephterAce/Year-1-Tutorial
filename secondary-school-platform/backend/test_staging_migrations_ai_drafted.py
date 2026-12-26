import os
import unittest
from pathlib import Path
from unittest.mock import patch

import app as app_module
from curriculum_import import validate_curriculum_row, AI_DRAFTED_LABEL, DRAFT_VERSION
from staging_migrations import (discover_migrations, apply_staging_migrations,
    MigrationApplyError, MigrationChecksumError, MigrationDiscoveryError,
    db_diagnostic, migration_status, safe_sqlstate)

ROOT = Path(__file__).resolve().parent


def ai_row(**over):
    row = {
        "class_level": "SS1", "subject_slug": "biology", "title": "Cells",
        "curriculum_version": DRAFT_VERSION,
        "source_title": f"Outline — {AI_DRAFTED_LABEL}",
        "source_url": "https://example.org/free-outline",
        "source_kind": "ai_drafted_unofficial", "source_section": "Cells",
        "review_status": "teacher_review", "term_mapping_status": "not_assigned",
        "learning_outcomes": ["Describe a cell"],
    }
    row.update(over)
    return row


class AiDraftedImportTests(unittest.TestCase):
    def test_ai_drafted_draft_row_valid(self):
        self.assertTrue(validate_curriculum_row(ai_row()).valid)

    def test_ai_drafted_requires_label_and_draft_version(self):
        self.assertFalse(validate_curriculum_row(ai_row(source_title="Outline")).valid)
        self.assertFalse(validate_curriculum_row(
            ai_row(curriculum_version="nerdc_ssec_2025")).valid)

    def test_ai_drafted_never_approved_or_published(self):
        self.assertFalse(validate_curriculum_row(ai_row(review_status="approved")).valid)
        result = validate_curriculum_row(ai_row(), for_publication=True)
        self.assertTrue(any("must not be published or sold" in e for e in result.errors))

    def test_migration_024_blocks_approval_publish_sale(self):
        sql = (ROOT / "migrations" / "024_ai_drafted_unofficial.sql").read_text()
        for needle in ("ai_drafted_unofficial", "ai_drafted_unofficial_draft",
                       AI_DRAFTED_LABEL, "cannot be approved",
                       "cannot be published", "cannot be sold"):
            self.assertIn(needle, sql)


class FakeConn:
    def __init__(self, recorded=None):
        self.recorded = recorded or {}
        self.executed = []

    def execute(self, sql, params=None):
        self.executed.append((sql, params))
        outer = self

        class Result:
            def fetchall(self):
                return [{"version": k, "sha256": v} for k, v in outer.recorded.items()]
        return Result()


class StagingMigrationTests(unittest.TestCase):
    def test_discovery_starts_at_022_and_includes_024(self):
        versions = [m["version"] for m in discover_migrations()]
        self.assertTrue(versions[0].startswith("022_"))
        self.assertTrue(any(v.startswith("024_") for v in versions))

    def test_apply_is_idempotent_and_audited(self):
        conn = FakeConn()
        first = apply_staging_migrations(conn, "admin-1")
        self.assertEqual(len(first["applied"]), len(discover_migrations()))
        recorded = {m["version"]: m["sha256"] for m in discover_migrations()}
        second = apply_staging_migrations(FakeConn(recorded), "admin-1")
        self.assertEqual(second["applied"], [])
        self.assertTrue(any("pg_advisory_xact_lock" in s for s, _ in conn.executed))
        self.assertTrue(any("audit_events" in s for s, _ in conn.executed))

    def test_checksum_mismatch_fails_closed(self):
        recorded = {m["version"]: "0" * 64 for m in discover_migrations()}
        with self.assertRaises(MigrationChecksumError):
            apply_staging_migrations(FakeConn(recorded), "admin-1")

    def test_tracking_table_permission_denied_fails_closed(self):
        class Denied(Exception):
            sqlstate = "42501"
        class Conn:
            def __init__(self): self.sql = []
            def execute(self, sql, params=None):
                self.sql.append(sql)
                if "CREATE TABLE IF NOT EXISTS learnwise_schema_migrations" in sql:
                    raise Denied("permission denied for schema public; dsn=secret")
                class R:
                    def fetchall(self): return []
                return R()
        conn = Conn()
        with self.assertRaises(MigrationApplyError) as ctx:
            apply_staging_migrations(conn, "admin-1")
        self.assertEqual(ctx.exception.code,
                         "db_permission_denied_at_tracking_table")
        self.assertEqual(ctx.exception.sqlstate, "42501")
        self.assertNotIn("secret", str(ctx.exception))
        # Fail closed: no migration SQL was attempted.
        self.assertFalse(any("ALTER TABLE" in q for q in conn.sql))

    def test_migration_phase_named_in_diagnostic(self):
        class Boom(Exception):
            sqlstate = "23514"
        class Conn(FakeConn):
            def execute(self, sql, params=None):
                if "synthetic_qa" in sql and "ALTER TABLE" in sql:
                    raise Boom("check violated")
                return super().execute(sql, params)
        with self.assertRaises(MigrationApplyError) as ctx:
            apply_staging_migrations(Conn(), "admin-1")
        self.assertEqual(ctx.exception.code, "db_error_23514_at_migration_022")

    def test_safe_sqlstate_rejects_garbage(self):
        class E(Exception):
            sqlstate = "x'; DROP"
        self.assertEqual(safe_sqlstate(E()), "")
        self.assertEqual(db_diagnostic(E()), "db_error")

    def test_operations_ui_displays_diagnostic(self):
        html = (ROOT.parent / "admin" / "operations.html").read_text()
        self.assertIn("e.payload.diagnostic", html)
        self.assertIn("migrationError(e)", html)

    def test_routes_404_outside_staging(self):
        client = app_module.app.test_client()
        with patch.dict(os.environ, {"APP_ENV": "production"}):
            self.assertEqual(client.get("/api/v1/admin/staging-migrations").status_code, 404)
            self.assertEqual(
                client.post("/api/v1/admin/staging-migrations/apply", json={}).status_code, 404)


class ContainerLayoutTests(unittest.TestCase):
    def test_migrations_found_in_container_layout(self):
        # Simulate image: /app/staging_migrations.py + /app/migrations/*.sql
        import importlib.util, shutil, tempfile
        with tempfile.TemporaryDirectory() as tmp:
            app_dir = Path(tmp) / "app"; (app_dir / "migrations").mkdir(parents=True)
            shutil.copy(ROOT / "staging_migrations.py", app_dir)
            for sql in (ROOT / "migrations").glob("*.sql"):
                shutil.copy(sql, app_dir / "migrations")
            spec = importlib.util.spec_from_file_location(
                "sm_container", app_dir / "staging_migrations.py")
            mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
            versions = [m["version"] for m in mod.discover_migrations()]
            self.assertTrue(any(v.startswith("022_") for v in versions))
            self.assertTrue(any(v.startswith("023_") for v in versions))
            self.assertTrue(any(v.startswith("024_") for v in versions))

    def test_missing_dir_diagnostic(self):
        with self.assertRaises(MigrationDiscoveryError) as ctx:
            discover_migrations("/nonexistent/migrations")
        self.assertEqual(ctx.exception.code, "migrations_dir_missing")

    def test_db_diagnostic_codes_no_secrets(self):
        class E(Exception):
            sqlstate = "42501"
        self.assertEqual(db_diagnostic(E("secret dsn")), "db_permission_denied")
        self.assertEqual(db_diagnostic(Exception("x")), "db_error")

    def test_status_read_only_when_tracking_absent(self):
        class Conn:
            def execute(self, sql, params=None):
                assert "CREATE" not in sql.upper()
                class R:
                    def fetchone(self): return {"reg": None}
                return R()
        status = migration_status(Conn())
        self.assertEqual(status["pending_count"], len(status["migrations"]))
        self.assertGreaterEqual(status["pending_count"], 3)

    def test_dockerfile_bundles_and_asserts_migrations(self):
        dockerfile = (ROOT / "Dockerfile").read_text()
        self.assertIn("COPY backend/migrations/ ./migrations/", dockerfile)
        self.assertIn("discover_migrations", dockerfile)


if __name__ == "__main__":
    unittest.main()
