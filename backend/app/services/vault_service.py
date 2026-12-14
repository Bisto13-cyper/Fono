"""Vault selection, validation and lifecycle.

A Vault is an ordinary folder the user picks. Opening it:

1. validates the path (must exist, must be a directory, must be writable);
2. creates the ``.fono`` support folders if they are missing;
3. opens ``.fono/database.sqlite`` and applies pending migrations;
4. records the Vault in the database and remembers it as the active Vault;
5. reconciles the filesystem with the index.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, Optional

from ..core.config import AppConfigStore, Settings, VERSION
from ..core.errors import ApiError, bad_request
from ..core.paths import FONO_DIR_NAME, PathSafetyError, VaultRoot
from ..db.connection import connect, transaction
from ..db.migrations import apply_migrations, current_version
from ..db.models import Vault, new_id, now_iso
from .index_service import ensure_root_item, reconcile


@dataclass
class VaultContext:
    """Everything a request needs: the open database, the root and the ids."""

    vault: Vault
    root: VaultRoot
    conn: sqlite3.Connection
    root_item_id: str
    settings: Settings
    last_scan: Optional[Dict[str, Any]] = None

    @property
    def vault_id(self) -> str:
        return self.vault.id


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def validate_vault_path(raw_path: Optional[str]) -> Path:
    """Validate a user supplied Vault folder path.

    Refuses paths that do not exist, are not directories, or are not writable.
    """

    if raw_path is None or not str(raw_path).strip():
        raise bad_request("vault_path_required", "A Vault folder path is required.")

    expanded = os.path.expandvars(os.path.expanduser(str(raw_path).strip()))
    path = Path(expanded)
    if not path.is_absolute():
        raise bad_request(
            "vault_path_not_absolute",
            "The Vault path must be absolute, for example C:\\Users\\you\\FonoVault "
            "or /Users/you/FonoVault.",
            path=str(path),
        )
    if not path.exists():
        raise ApiError(
            404,
            "vault_path_missing",
            "That folder does not exist. Create it first, then open it in Fono.",
            {"path": str(path)},
        )
    if not path.is_dir():
        raise bad_request(
            "vault_path_not_directory",
            "That path is a file, not a folder.",
            path=str(path),
        )
    if not os.access(path, os.W_OK):
        raise ApiError(
            403,
            "vault_path_not_writable",
            "That folder is not writable. Choose a folder Fono is allowed to change.",
            {"path": str(path)},
        )

    probe = path / f".fono-write-test-{uuid.uuid4().hex}"
    try:
        probe.write_text("fono", encoding="utf-8")
    except OSError as exc:
        raise ApiError(
            403,
            "vault_path_not_writable",
            "That folder is not writable. Choose a folder Fono is allowed to change.",
            {"path": str(path), "reason": str(exc)},
        ) from exc
    finally:
        if probe.exists():
            try:
                probe.unlink()
            except OSError:  # pragma: no cover - best effort
                pass
    return path.resolve()


def ensure_vault_layout(root: Path) -> None:
    fono = root / FONO_DIR_NAME
    for child in ("index", "cache", "cache/tmp", "backups", "logs", "trash"):
        (fono / child).mkdir(parents=True, exist_ok=True)


class VaultManager:
    """Owns the active Vault pointer and hands out request contexts."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.config = AppConfigStore(settings.config_path)
        # Imported lazily: these modules import VaultContext from this one.
        self.watcher: Optional[Any] = None

    # -- active vault ---------------------------------------------------
    def active(self) -> Optional[Dict[str, str]]:
        return self.config.active_vault()

    def close(self) -> None:
        self.stop_watcher()
        self.config.clear_active_vault()

    # -- watcher ---------------------------------------------------------
    def start_watcher(self, ctx: VaultContext) -> None:
        self.stop_watcher()
        if not self.settings.watch_enabled:
            return
        from .watcher_service import VaultWatcher

        try:
            watcher = VaultWatcher(self.settings, ctx.root, ctx.vault_id, ctx.root_item_id)
            watcher.start()
            self.watcher = watcher
        except Exception:  # pragma: no cover - a watcher must never block opening
            self.watcher = None

    def stop_watcher(self) -> None:
        if self.watcher is not None:
            try:
                self.watcher.stop()
            finally:
                self.watcher = None

    def watcher_status(self) -> Dict[str, Any]:
        if self.watcher is None:
            return {
                "running": False,
                "mode": "poll",
                "interval_seconds": self.settings.watch_interval_seconds,
                "enabled": self.settings.watch_enabled,
                "ticks": 0,
                "changes_applied": 0,
                "files_watched": 0,
                "last_tick_at": None,
                "last_change_at": None,
                "last_error": None,
                "pending": 0,
            }
        status = self.watcher.status.to_dict()
        status["enabled"] = True
        return status

    # -- open -----------------------------------------------------------
    def open(self, raw_path: Optional[str]) -> VaultContext:
        root_path = validate_vault_path(raw_path)
        ensure_vault_layout(root_path)

        vault_root = VaultRoot(root_path)
        config_file = vault_root.fono_dir / "config.json"
        vault_config: Dict[str, Any] = {}
        if config_file.exists():
            try:
                vault_config = json.loads(config_file.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                vault_config = {}
        vault_id = str(vault_config.get("vault_id") or new_id())
        vault_config.update(
            {
                "vault_id": vault_id,
                "name": root_path.name,
                "root_path": str(root_path),
                "fono_version": VERSION,
            }
        )
        vault_config.setdefault("created_at", _now())
        config_file.write_text(
            json.dumps(vault_config, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )

        conn = connect(vault_root.db_path)
        try:
            apply_migrations(conn)
            stamp = _now()
            conn.execute(
                """
                INSERT INTO vaults (id, root_path, name, schema_version,
                                    settings_json, created_at, last_opened_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(root_path) DO UPDATE SET
                    last_opened_at = excluded.last_opened_at,
                    name = excluded.name,
                    schema_version = excluded.schema_version
                """,
                (
                    vault_id,
                    str(root_path),
                    root_path.name,
                    current_version(conn),
                    "{}",
                    vault_config["created_at"],
                    stamp,
                ),
            )
            row = conn.execute(
                "SELECT * FROM vaults WHERE root_path = ?", (str(root_path),)
            ).fetchone()
            if row is None:  # pragma: no cover - defensive
                raise RuntimeError("Vault row was not created.")
            vault = Vault.from_row(row)

            conn.execute("BEGIN IMMEDIATE")
            try:
                root_item_id = ensure_root_item(conn, vault.id, vault.name)
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise

            scan_summary: Optional[Dict[str, Any]] = None
            if self.settings.scan_on_open:
                scan_summary = reconcile(
                    conn, vault_root, vault.id, root_item_id
                ).to_dict()
                row = conn.execute(
                    "SELECT * FROM vaults WHERE id = ?", (vault.id,)
                ).fetchone()
                vault = Vault.from_row(row)

            from .organize_service import ensure_derived
            from .pages_service import ensure_default_templates

            early = VaultContext(
                vault=vault,
                root=vault_root,
                conn=conn,
                root_item_id=root_item_id,
                settings=self.settings,
            )
            ensure_default_templates(early)
            ensure_derived(early)

            self.config.set_active_vault(vault.id, vault.root_path)
            context = VaultContext(
                vault=vault,
                root=vault_root,
                conn=conn,
                root_item_id=root_item_id,
                settings=self.settings,
                last_scan=scan_summary,
            )
            self.start_watcher(context)
            return context
        except BaseException:
            conn.close()
            raise

    # -- per request context --------------------------------------------
    @contextmanager
    def context(self) -> Iterator[VaultContext]:
        active = self.active()
        if active is None:
            raise ApiError(
                404,
                "vault_not_configured",
                "No Vault is open yet. Choose a folder to open as your Vault.",
            )
        root_path = Path(active["root_path"])
        if not root_path.exists() or not root_path.is_dir():
            raise ApiError(
                409,
                "vault_unavailable",
                "The Vault folder is not available. It may be on a disconnected "
                "drive. Reconnect it and reload, or open another Vault.",
                {"root_path": str(root_path)},
            )
        try:
            vault_root = VaultRoot(root_path)
        except PathSafetyError as exc:
            raise ApiError(409, "vault_unavailable", exc.message) from exc

        conn = connect(vault_root.db_path)
        try:
            apply_migrations(conn)
            row = conn.execute(
                "SELECT * FROM vaults WHERE id = ?", (active["id"],)
            ).fetchone()
            if row is None:
                row = conn.execute(
                    "SELECT * FROM vaults WHERE root_path = ?", (str(vault_root.root),)
                ).fetchone()
            if row is None:
                raise ApiError(
                    409,
                    "vault_unavailable",
                    "The Vault index is missing. Open the Vault again to rebuild it.",
                    {"root_path": str(vault_root.root)},
                )
            vault = Vault.from_row(row)
            conn.execute("BEGIN IMMEDIATE")
            try:
                root_item_id = ensure_root_item(conn, vault.id, vault.name)
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            yield VaultContext(
                vault=vault,
                root=vault_root,
                conn=conn,
                root_item_id=root_item_id,
                settings=self.settings,
            )
        finally:
            conn.close()

    # -- maintenance ----------------------------------------------------
    def rescan(self, ctx: VaultContext) -> Dict[str, Any]:
        from .organize_service import cleanup_orphans, rebuild_derived

        result = reconcile(ctx.conn, ctx.root, ctx.vault_id, ctx.root_item_id)
        with transaction(ctx.conn):
            cleanup_orphans(ctx.conn)
        rebuild_derived(ctx)
        row = ctx.conn.execute(
            "SELECT * FROM vaults WHERE id = ?", (ctx.vault_id,)
        ).fetchone()
        ctx.vault = Vault.from_row(row)
        return result.to_dict()


def remove_vault_state(root: Path) -> None:  # pragma: no cover - maintenance helper
    """Delete Fono's own state inside a Vault (keeps the user's files)."""

    fono = Path(root) / FONO_DIR_NAME
    if fono.exists():
        shutil.rmtree(fono)
