"""The Vault watcher: notice changes made outside Fono and index them.

Design notes:

* It is a **poller**, not an OS event hook. The specification suggests watchdog;
  a 3 second poll needs no dependency, works on network drives and removable
  media where inotify/FSEvents silently stop reporting, and cannot miss an event
  it never received. The deviation is recorded in docs/decisions.md.
* It only ever indexes what changed: the diff between two snapshots becomes a
  handful of item ids, and those are the only files read.
* A full rescan and rebuild are still there for the cases a poll cannot cover
  (a Vault that was offline while files changed elsewhere).
"""

from __future__ import annotations

import logging
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from ..core.config import Settings
from ..core.paths import FONO_DIR_NAME, VaultRoot
from ..db.connection import connect, transaction
from ..db.models import now_iso
from . import organize_service
from .index_service import _entry_from_stat, _upsert_entries, ScanResult

logger = logging.getLogger("fono.watcher")

Snapshot = Dict[str, Tuple[str, int, int]]  # rel_path -> (kind, mtime_ns, size)


@dataclass
class WatcherStatus:
    running: bool = False
    interval_seconds: float = 3.0
    last_tick_at: Optional[str] = None
    last_change_at: Optional[str] = None
    last_error: Optional[str] = None
    ticks: int = 0
    changes_applied: int = 0
    files_watched: int = 0
    pending: int = 0
    extra: Dict[str, object] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, object]:
        return {
            "running": self.running,
            "mode": "poll",
            "interval_seconds": self.interval_seconds,
            "last_tick_at": self.last_tick_at,
            "last_change_at": self.last_change_at,
            "last_error": self.last_error,
            "ticks": self.ticks,
            "changes_applied": self.changes_applied,
            "files_watched": self.files_watched,
            "pending": self.pending,
        }


def take_snapshot(root: Path) -> Snapshot:
    snapshot: Snapshot = {}
    stack: List[Tuple[str, Path]] = [("", root)]
    while stack:
        rel_dir, abs_dir = stack.pop()
        try:
            with os.scandir(abs_dir) as iterator:
                for entry in iterator:
                    try:
                        if entry.is_symlink():
                            continue
                        if rel_dir == "" and entry.name == FONO_DIR_NAME:
                            continue
                        rel = f"{rel_dir}/{entry.name}" if rel_dir else entry.name
                        stat_result = entry.stat(follow_symlinks=False)
                        if entry.is_dir(follow_symlinks=False):
                            snapshot[rel] = ("folder", int(stat_result.st_mtime_ns), 0)
                            stack.append((rel, Path(entry.path)))
                        elif entry.is_file(follow_symlinks=False):
                            snapshot[rel] = (
                                "file",
                                int(stat_result.st_mtime_ns),
                                int(stat_result.st_size),
                            )
                    except OSError:
                        continue
        except OSError:
            continue
    return snapshot


class VaultWatcher:
    """Watches one Vault for external changes."""

    def __init__(self, settings: Settings, root: VaultRoot, vault_id: str, root_item_id: str) -> None:
        self.settings = settings
        self.root = root
        self.vault_id = vault_id
        self.root_item_id = root_item_id
        self.status = WatcherStatus(interval_seconds=settings.watch_interval_seconds)
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._snapshot: Snapshot = {}

    # -- lifecycle ------------------------------------------------------
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._snapshot = take_snapshot(self.root.root)
        self.status.files_watched = len(self._snapshot)
        self.status.running = True
        self._thread = threading.Thread(
            target=self._loop, name=f"fono-watch-{self.vault_id[:8]}", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)
        self.status.running = False

    # -- loop -----------------------------------------------------------
    def _loop(self) -> None:
        interval = max(1.0, float(self.settings.watch_interval_seconds))
        while not self._stop.wait(interval):
            try:
                self.tick()
            except Exception as exc:  # pragma: no cover - defensive
                self.status.last_error = f"{type(exc).__name__}: {exc}"
                logger.warning("watch tick failed: %s", exc)

    def tick(self) -> Dict[str, int]:
        """One poll: diff, then index only what changed."""

        started = time.perf_counter()
        current = take_snapshot(self.root.root)
        previous = self._snapshot
        self.status.ticks += 1
        self.status.last_tick_at = now_iso()
        self.status.files_watched = len(current)

        added = [rel for rel in current if rel not in previous]
        removed = [rel for rel in previous if rel not in current]
        changed = [
            rel
            for rel, value in current.items()
            if rel in previous and previous[rel] != value
        ]
        self._snapshot = current
        self.status.pending = len(added) + len(removed) + len(changed)
        if not (added or removed or changed):
            return {"added": 0, "changed": 0, "removed": 0, "ms": int((time.perf_counter() - started) * 1000)}

        result = self.apply(added=added, changed=changed, removed=removed)
        self.status.changes_applied += result["added"] + result["changed"] + result["removed"]
        self.status.last_change_at = now_iso()
        result["ms"] = int((time.perf_counter() - started) * 1000)
        return result

    def _with_folder_pages(self, conn, item_ids: List[str]) -> List[str]:
        """Add the folder row when a changed item is a folder's `index.md`."""

        ids = list(item_ids)
        for item_id in item_ids:
            row = conn.execute(
                "SELECT name, parent_id FROM items WHERE id = ?", (item_id,)
            ).fetchone()
            if row is None or row["parent_id"] is None:
                continue
            if str(row["name"]).lower() in {"index.md", "index.markdown"}:
                if str(row["parent_id"]) not in ids:
                    ids.append(str(row["parent_id"]))
        return ids

    def apply(self, added: List[str], changed: List[str], removed: List[str]) -> Dict[str, int]:
        conn = connect(self.root.db_path)
        try:
            deleted_ids: List[str] = []
            touched_ids: List[str] = []
            with transaction(conn):
                if removed:
                    rows = conn.execute(
                        "SELECT id, rel_path FROM items WHERE vault_id = ?", (self.vault_id,)
                    ).fetchall()
                    for row in rows:
                        rel = str(row["rel_path"])
                        if rel in removed:
                            deleted_ids.append(str(row["id"]))
                    for item_id in deleted_ids:
                        conn.execute("DELETE FROM items WHERE id = ?", (item_id,))

                candidates = added + changed
                alive = take_snapshot_paths(candidates, self.root.root)
                targets = [rel for rel in candidates if rel in alive]
                if targets:
                    entries = build_entries(self.root.root, targets)
                    existing = {}
                    id_by_rel: Dict[str, str] = {"": self.root_item_id}
                    for row in conn.execute(
                        "SELECT id, rel_path, kind, name, parent_id, mtime_ns, size_bytes "
                        "FROM items WHERE vault_id = ?",
                        (self.vault_id,),
                    ).fetchall():
                        rel = str(row["rel_path"])
                        if rel:
                            id_by_rel[rel] = str(row["id"])
                            existing[rel] = row
                    scan = ScanResult()
                    _upsert_entries(conn, self.vault_id, entries, id_by_rel, existing, scan)
                    for rel in targets:
                        item_id = id_by_rel.get(rel)
                        if item_id:
                            touched_ids.append(item_id)
                    # A changed folder may have gained an index.md: refresh it too.
                    for rel in targets:
                        row = conn.execute(
                            "SELECT id FROM items WHERE vault_id = ? AND rel_path = ?",
                            (self.vault_id, rel),
                        ).fetchone()
                        if row:
                            touched_ids.append(str(row["id"]))

                if touched_ids:
                    organize_service._derive(
                        conn,
                        self.root,
                        self.vault_id,
                        self._with_folder_pages(conn, list(dict.fromkeys(touched_ids))),
                    )
                if deleted_ids:
                    organize_service.remove_derived(conn, deleted_ids)
        finally:
            conn.close()
        return {"added": len(added), "changed": len(changed), "removed": len(removed)}


def take_snapshot_paths(rels: List[str], root: Path) -> Set[str]:
    """Only paths that still exist and are not inside `.fono`."""

    alive: Set[str] = set()
    for rel in rels:
        if rel == FONO_DIR_NAME or rel.startswith(FONO_DIR_NAME + "/"):
            continue
        if (root / Path(*rel.split("/"))).exists():
            alive.add(rel)
    return alive


def build_entries(root: Path, rels: List[str]) -> List:
    entries = []
    for rel in sorted(rels, key=lambda value: (value.count("/"), value)):
        path = root / Path(*rel.split("/"))
        try:
            stat_result = path.stat()
        except OSError:
            continue
        kind = "folder" if path.is_dir() else "file"
        name = path.name
        entries.append(_entry_from_stat(rel, kind, name, stat_result))
    return entries
