"""Staging-only, owner-triggered migration runner (migrations >= 022).

Migrations before 022 were applied historically outside this runner and are
never replayed here. Each pending migration runs in the caller's single
transaction under an advisory lock; checksums are recorded in
learnwise_schema_migrations and verified on re-runs, so applying twice is a
no-op. No secrets are read or returned.
"""
import hashlib
import re
from pathlib import Path

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"
MINIMUM_VERSION = 22
_NAME = re.compile(r"^(\d{3})_[a-z0-9_]+\.sql$")
_LOCK_KEY = "think-tank-staging-migrations"


class MigrationChecksumError(RuntimeError):
    pass


class MigrationDiscoveryError(RuntimeError):
    """Safe, secret-free diagnostic for bundled migration files."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def db_diagnostic(exc):
    """Map a DB exception to a safe code; never leak message/DSN."""
    sqlstate = getattr(exc, "sqlstate", None) or ""
    if sqlstate == "42501":
        return "db_permission_denied"
    if sqlstate == "42P01":
        return "db_table_missing"
    if sqlstate.startswith("08"):
        return "db_connection_failed"
    if sqlstate:
        return "db_error_" + sqlstate.lower()
    return "db_error"


def discover_migrations(directory=None):
    directory = Path(directory) if directory else MIGRATIONS_DIR
    if not directory.is_dir():
        raise MigrationDiscoveryError("migrations_dir_missing")
    found = []
    for path in sorted(directory.iterdir()):
        match = _NAME.match(path.name)
        if match and int(match.group(1)) >= MINIMUM_VERSION:
            sql = path.read_text(encoding="utf-8")
            found.append({
                "version": path.name,
                "number": int(match.group(1)),
                "sha256": hashlib.sha256(sql.encode()).hexdigest(),
                "sql": sql,
            })
    if not found:
        raise MigrationDiscoveryError("migrations_empty")
    numbers = [m["number"] for m in found]
    if numbers != sorted(set(numbers)):
        raise MigrationChecksumError("Duplicate staging migration numbers")
    return found


def _ensure_tracking(conn):
    conn.execute(
        """CREATE TABLE IF NOT EXISTS learnwise_schema_migrations (
             version TEXT PRIMARY KEY, sha256 CHAR(64) NOT NULL,
             applied_at TIMESTAMPTZ NOT NULL DEFAULT now())"""
    )


def _recorded(conn, create=True):
    if create:
        _ensure_tracking(conn)
    rows = conn.execute(
        "SELECT version, sha256 FROM learnwise_schema_migrations"
    ).fetchall()
    return {r["version"]: str(r["sha256"]).strip() for r in rows}


def migration_status(conn):
    # Discover first so a missing bundle is reported even if DB is fine,
    # and stay read-only: GET must not require CREATE privilege.
    migrations = discover_migrations()
    exists = conn.execute(
        "SELECT to_regclass('learnwise_schema_migrations') AS reg"
    ).fetchone()
    recorded = _recorded(conn, create=False) if exists and exists["reg"] else {}
    items = []
    for migration in migrations:
        prior = recorded.get(migration["version"])
        if prior is None:
            state = "pending"
        elif prior != migration["sha256"]:
            state = "checksum_mismatch"
        else:
            state = "applied"
        items.append({"version": migration["version"], "state": state})
    return {"migrations": items,
            "pending_count": sum(1 for i in items if i["state"] == "pending")}


def apply_staging_migrations(conn, admin_id):
    """Apply pending migrations >=022; caller owns the transaction."""
    from psycopg.types.json import Jsonb
    conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (_LOCK_KEY,))
    recorded = _recorded(conn)
    applied, skipped = [], []
    for migration in discover_migrations():
        prior = recorded.get(migration["version"])
        if prior is not None:
            if prior != migration["sha256"]:
                raise MigrationChecksumError(
                    f"Checksum changed for applied migration {migration['version']}")
            skipped.append(migration["version"])
            continue
        conn.execute(migration["sql"])
        conn.execute(
            "INSERT INTO learnwise_schema_migrations(version,sha256) VALUES (%s,%s)",
            (migration["version"], migration["sha256"]),
        )
        applied.append(migration["version"])
    conn.execute(
        """INSERT INTO audit_events(actor_admin_id,event_type,entity_type,entity_id,details)
           VALUES (%s,'admin.staging_migrations.applied','schema_migrations','staging',%s)""",
        (admin_id, Jsonb({"applied": applied, "skipped": skipped})),
    )
    return {"applied": applied, "skipped": skipped}
