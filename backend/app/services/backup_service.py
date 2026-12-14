"""Vault backup, validation and restore.

A backup is a directory that holds:

    manifest.json        counts, sizes, checksums, schema version, app version
    database.sqlite      a consistent copy made with SQLite's own backup API
    vault/               every file and folder of the Vault, minus .fono

Why a directory and not a zip: a restore is a plain copy, a user can look inside,
and a partial copy is obvious instead of hidden behind an archive. The database is
copied with `sqlite3.Connection.backup`, which is safe while Fono is running - it
takes a transactionally consistent snapshot rather than copying a file that may be
mid-write.

Restore rules, from the specification:

* a backup is validated before anything is written;
* a restore never overwrites the active Vault unless the caller confirms it;
* a restore goes to a location the user chooses, and it never deletes anything
  that was already there without saying so.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..core.config import VERSION
from ..core.errors import ApiError, bad_request, not_found
from ..core.paths import FONO_DIR_NAME, VaultRoot
from .vault_service import VaultContext

MANIFEST_NAME = "manifest.json"
DATABASE_NAME = "database.sqlite"
FILES_DIR = "vault"
BACKUP_FORMAT = 1


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 256), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _default_backup_root(ctx: VaultContext) -> Path:
    return ctx.root.fono_dir / "backups"


def _count_files(root: Path) -> tuple:
    files = 0
    total = 0
    for path in root.rglob("*"):
        if path.is_dir():
            continue
        if FONO_DIR_NAME in path.relative_to(root).parts[:1]:
            continue
        files += 1
        try:
            total += path.stat().st_size
        except OSError:  # pragma: no cover - a file that vanished mid-walk
            continue
    return files, total


def create_backup(
    ctx: VaultContext,
    destination: Optional[str] = None,
    label: str = "manual",
) -> Dict[str, Any]:
    """Copy the Vault and a consistent database snapshot into a backup folder."""

    started = datetime.now(timezone.utc)
    if destination:
        target = Path(destination).expanduser()
        if not target.is_absolute():
            raise bad_request(
                "invalid_destination",
                "Give an absolute path for the backup destination.",
                destination=destination,
            )
        if target.exists() and any(target.iterdir()):
            raise ApiError(
                409,
                "destination_not_empty",
                "That folder already has something in it. Choose an empty folder or a new one.",
                {"destination": str(target)},
            )
        target.mkdir(parents=True, exist_ok=True)
    else:
        stamp = started.strftime("%Y%m%d-%H%M%S")
        target = _default_backup_root(ctx) / f"{label}-{stamp}"
        target.mkdir(parents=True, exist_ok=False)

    # 1. a consistent database snapshot
    database_target = target / DATABASE_NAME
    source_db = ctx.root.db_path
    if source_db.exists():
        source = sqlite3.connect(str(source_db))
        try:
            destination_db = sqlite3.connect(str(database_target))
            try:
                source.backup(destination_db)
            finally:
                destination_db.close()
        finally:
            source.close()

    # 2. the files, without .fono (which holds the database and the trash)
    files_target = target / FILES_DIR
    files_target.mkdir(parents=True, exist_ok=True)
    copied = 0
    for path in sorted(ctx.root.root.rglob("*")):
        relative = path.relative_to(ctx.root.root)
        if relative.parts and relative.parts[0] == FONO_DIR_NAME:
            continue
        if path.is_dir():
            (files_target / relative).mkdir(parents=True, exist_ok=True)
            continue
        if path.is_symlink():
            continue
        destination_file = files_target / relative
        destination_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, destination_file)
        copied += 1

    file_count, total_bytes = _count_files(files_target)
    manifest = {
        "format": BACKUP_FORMAT,
        "created_at": _now(),
        "label": label,
        "app_version": VERSION,
        "vault_name": ctx.vault.name,
        "vault_root": str(ctx.root.root),
        "schema_version": ctx.vault.schema_version,
        "files": file_count,
        "bytes": total_bytes,
        "database": {
            "present": database_target.exists(),
            "bytes": database_target.stat().st_size if database_target.exists() else 0,
            "sha256": _sha256(database_target) if database_target.exists() else None,
        },
        "duration_ms": int((datetime.now(timezone.utc) - started).total_seconds() * 1000),
    }
    (target / MANIFEST_NAME).write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return {
        "path": str(target),
        "manifest": manifest,
        "files_copied": copied,
    }


def validate_backup(path: str) -> Dict[str, Any]:
    """Read a backup and check it before anyone restores from it."""

    root = Path(path).expanduser()
    if not root.exists() or not root.is_dir():
        raise not_found("backup_not_found", "That backup folder does not exist.", path=str(root))
    manifest_path = root / MANIFEST_NAME
    if not manifest_path.exists():
        raise bad_request(
            "not_a_backup",
            "That folder has no manifest.json, so it is not a Fono backup.",
            path=str(root),
        )
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise bad_request("invalid_manifest", "The backup manifest is not valid JSON.") from exc

    problems: List[str] = []
    warnings: List[str] = []

    if manifest.get("format") != BACKUP_FORMAT:
        problems.append(f"Unknown backup format {manifest.get('format')!r}.")
    if int(manifest.get("schema_version") or 0) > 3:
        warnings.append(
            "The backup was made by a newer Fono schema; open it with that version."
        )

    database = root / DATABASE_NAME
    if manifest.get("database", {}).get("present"):
        if not database.exists():
            problems.append("The database file named in the manifest is missing.")
        else:
            expected = manifest["database"].get("sha256")
            if expected and _sha256(database) != expected:
                problems.append("The database checksum does not match the manifest.")
            try:
                probe = sqlite3.connect(str(database))
                try:
                    check = probe.execute("PRAGMA integrity_check").fetchone()
                    if not check or check[0] != "ok":
                        problems.append(f"SQLite integrity check failed: {check}.")
                    tables = {
                        row[0]
                        for row in probe.execute(
                            "SELECT name FROM sqlite_master WHERE type = 'table'"
                        )
                    }
                    if "items" not in tables:
                        problems.append("The database has no items table.")
                finally:
                    probe.close()
            except sqlite3.DatabaseError as exc:
                problems.append(f"The database could not be read: {exc}")

    files_dir = root / FILES_DIR
    if not files_dir.exists():
        problems.append("The vault folder is missing from the backup.")
    else:
        found, total = _count_files(files_dir)
        if manifest.get("files") is not None and found != manifest["files"]:
            problems.append(
                f"The backup has {found} files but the manifest says {manifest['files']}."
            )
        if manifest.get("bytes") is not None and total != manifest["bytes"]:
            warnings.append(
                f"Total size is {total} bytes, the manifest says {manifest['bytes']}."
            )

    return {
        "path": str(root),
        "valid": not problems,
        "problems": problems,
        "warnings": warnings,
        "manifest": manifest,
    }


def restore_backup(
    ctx: VaultContext,
    path: str,
    destination: str,
    confirm_overwrite_active: bool = False,
    overwrite_destination: bool = False,
) -> Dict[str, Any]:
    """Copy a validated backup to `destination`, then say what to do next."""

    report = validate_backup(path)
    if not report["valid"]:
        raise bad_request(
            "backup_invalid",
            "That backup did not pass validation, so nothing was restored.",
            problems=report["problems"],
        )

    target = Path(destination).expanduser()
    if not target.is_absolute():
        raise bad_request(
            "invalid_destination",
            "Give an absolute path for the restore destination.",
            destination=destination,
        )
    active_root = ctx.root.root.resolve()
    if target.resolve() == active_root:
        if not confirm_overwrite_active:
            raise ApiError(
                409,
                "restore_over_active_vault",
                "That is the Vault Fono has open. Restoring over it would replace "
                "every file. Close the Vault, or confirm the overwrite explicitly.",
                {"destination": str(target), "active_vault": str(active_root)},
            )
    if target.exists() and any(target.iterdir()) and not overwrite_destination:
        raise ApiError(
            409,
            "destination_not_empty",
            "That folder already has something in it. Choose an empty folder, "
            "or confirm the overwrite.",
            {"destination": str(target)},
        )

    target.mkdir(parents=True, exist_ok=True)
    source_root = Path(path).expanduser()
    files_source = source_root / FILES_DIR
    restored = 0
    for item in sorted(files_source.rglob("*")):
        relative = item.relative_to(files_source)
        if item.is_dir():
            (target / relative).mkdir(parents=True, exist_ok=True)
            continue
        destination_file = target / relative
        destination_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(item, destination_file)
        restored += 1

    # The database goes back into .fono, where Fono expects it. Its vault row is
    # pointed at the new location, so opening the restored folder finds the same
    # vault id and the same items - including manual page titles.
    restored_db = None
    database_source = source_root / DATABASE_NAME
    if database_source.exists():
        fono_dir = target / FONO_DIR_NAME
        fono_dir.mkdir(parents=True, exist_ok=True)
        restored_database = fono_dir / "database.sqlite"
        shutil.copy2(database_source, restored_database)
        try:
            conn = sqlite3.connect(str(restored_database))
            try:
                with conn:
                    conn.execute(
                        "UPDATE vaults SET root_path = ?", (str(target),)
                    )
            finally:
                conn.close()
        except sqlite3.DatabaseError:  # pragma: no cover - validated above
            pass
        restored_db = str(restored_database)

    return {
        "path": str(target),
        "files_restored": restored,
        "database_restored": restored_db,
        "manifest": report["manifest"],
        "next_step": "Open this folder as a Vault in Fono, then run a rescan.",
        "restored_over_active_vault": target.resolve() == active_root,
    }


def list_backups(ctx: VaultContext) -> Dict[str, Any]:
    """Backups Fono made itself, newest first, with their manifest."""

    root = _default_backup_root(ctx)
    entries: List[Dict[str, Any]] = []
    if root.exists():
        for folder in sorted(root.iterdir(), reverse=True):
            if not folder.is_dir():
                continue
            manifest_path = folder / MANIFEST_NAME
            manifest = None
            if manifest_path.exists():
                try:
                    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                except ValueError:
                    manifest = None
            entries.append(
                {
                    "path": str(folder),
                    "name": folder.name,
                    "manifest": manifest,
                    "valid": bool(manifest) and (folder / FILES_DIR).exists(),
                }
            )
    return {"backups": entries, "root": str(root)}


def rebuild_database(root_path: str) -> Dict[str, Any]:
    """Recreate the database from the files when it is missing or damaged.

    Used by the recovery path: the files are the source of truth, so a deleted
    database is not lost data. This closes the current connection, moves any old
    database aside, and lets the next open build a fresh one.
    """

    from ..db.migrations import apply_migrations
    from ..db.connection import connect

    root = Path(root_path).expanduser()
    if not root.exists() or not root.is_dir():
        raise not_found(
            "vault_not_found", "That Vault folder does not exist.", path=str(root)
        )
    db_path = VaultRoot(root).db_path
    moved_aside = None
    if db_path.exists():
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        moved_aside = db_path.with_name(f"database.broken-{stamp}.sqlite")
        try:
            shutil.move(str(db_path), str(moved_aside))
        except OSError as exc:  # pragma: no cover - a locked database
            raise ApiError(
                409,
                "database_busy",
                "The database could not be moved aside. Close Fono and try again.",
                {"reason": str(exc)},
            ) from exc

    conn = connect(db_path)
    try:
        apply_migrations(conn)
    finally:
        conn.close()
    return {
        "database": str(db_path),
        "moved_aside": str(moved_aside) if moved_aside else None,
        "next_step": "Reopen the Vault so Fono rescans the files into the new database.",
    }
