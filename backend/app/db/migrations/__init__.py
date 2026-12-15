"""Versioned schema migrations.

Each migration is a numbered ``.sql`` file applied once, in order, inside a
transaction. ``schema_migrations`` records what has been applied and
``PRAGMA user_version`` mirrors the highest version for quick checks.

Rules:

* migrations are append only - never edit a file that has shipped;
* each file is applied inside a single transaction, so a failure leaves the
  database on the previous version;
* the database is rebuildable from the filesystem (a rescan recreates
  ``items``), so a lost index is never lost data.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import List, NamedTuple, Optional

MIGRATIONS_DIR = Path(__file__).resolve().parent


class Migration(NamedTuple):
    version: int
    name: str
    filename: str


#: Ordered list of migrations. Append new entries; never renumber.
MIGRATIONS: List[Migration] = [
    Migration(1, "initial", "001_initial.sql"),
    Migration(2, "pages_and_search", "002_pages_and_search.sql"),
    Migration(3, "integrations", "003_integrations.sql"),
    Migration(4, "settings", "004_settings.sql"),
]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def split_statements(script: str) -> List[str]:
    """Split a SQL script into single statements.

    ``executescript`` commits implicitly, which would break the per-migration
    transaction, so statements are executed one at a time instead. Comment-only
    lines are dropped and multi-line statements are kept together.
    """

    statements: List[str] = []
    buffer = ""
    for line in script.splitlines():
        if line.strip().startswith("--"):
            continue
        buffer += line + "\n"
        if sqlite3.complete_statement(buffer):
            statement = buffer.strip()
            if statement and statement != ";":
                statements.append(statement)
            buffer = ""
    leftover = buffer.strip()
    if leftover and leftover != ";":
        statements.append(leftover)
    return statements


def current_version(conn: sqlite3.Connection) -> int:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version    INTEGER PRIMARY KEY,
            name       TEXT NOT NULL,
            applied_at TEXT NOT NULL
        )
        """
    )
    row = conn.execute("SELECT MAX(version) AS version FROM schema_migrations").fetchone()
    if row is None or row["version"] is None:
        return 0
    return int(row["version"])


def pending(conn: sqlite3.Connection) -> List[Migration]:
    applied = current_version(conn)
    return [m for m in MIGRATIONS if m.version > applied]


def apply_migrations(conn: sqlite3.Connection, target: Optional[int] = None) -> int:
    """Apply every pending migration (or up to ``target``) and return the version."""

    current_version(conn)  # ensures schema_migrations exists
    applied = 0
    for migration in MIGRATIONS:
        if target is not None and migration.version > target:
            break
        exists = conn.execute(
            "SELECT 1 FROM schema_migrations WHERE version = ?", (migration.version,)
        ).fetchone()
        if exists:
            continue
        sql_path = MIGRATIONS_DIR / migration.filename
        if not sql_path.exists():  # pragma: no cover - packaging error
            raise RuntimeError(f"Missing migration file: {sql_path}")
        script = sql_path.read_text(encoding="utf-8")
        conn.execute("BEGIN IMMEDIATE")
        try:
            for statement in split_statements(script):
                conn.execute(statement)
            conn.execute(
                "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
                (migration.version, migration.name, _now()),
            )
            conn.execute(f"PRAGMA user_version = {int(migration.version)}")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        else:
            conn.execute("COMMIT")
        applied = migration.version
    return current_version(conn)
