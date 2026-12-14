"""Filesystem scanner and index reconciliation.

The scanner walks the Vault and records metadata only: name, path, kind, size,
timestamps and a MIME guess. File bodies are never read, so indexing a large
Vault stays cheap and never touches the user's content.

External changes are reconciled by comparing the filesystem with the ``items``
table: new paths are inserted, changed paths are updated, missing paths are
removed. The filesystem always wins, because the filesystem is the source of
truth.
"""

from __future__ import annotations

import mimetypes
import os
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from ..core.paths import FONO_DIR_NAME, VaultRoot
from ..db.connection import transaction
from ..db.models import iso_from_timestamp, new_id, now_iso

#: Extensions treated as a page (see docs/file-page-mapping.md).
PAGE_EXTENSIONS = {".md", ".markdown", ".html", ".htm"}

#: Folder-backed page index file.
FOLDER_INDEX_NAMES = {"index.md", "index.markdown"}

#: Explicit MIME types where the stdlib guess is missing or wrong.
MIME_OVERRIDES = {
    ".md": "text/markdown",
    ".markdown": "text/markdown",
    ".csv": "text/csv",
    ".json": "application/json",
    ".txt": "text/plain",
    ".html": "text/html",
    ".htm": "text/html",
    ".css": "text/css",
    ".js": "text/javascript",
    ".svg": "image/svg+xml",
    ".webp": "image/webp",
    ".yaml": "application/yaml",
    ".yml": "application/yaml",
}

#: Top-level entries that are Fono's own state, never user content.
SKIP_TOP_LEVEL = {FONO_DIR_NAME}


def detect_ext(name: str) -> Optional[str]:
    suffix = Path(name).suffix
    return suffix.lower() if suffix else None


def detect_mime(name: str) -> Optional[str]:
    ext = detect_ext(name)
    if ext and ext in MIME_OVERRIDES:
        return MIME_OVERRIDES[ext]
    guessed, _ = mimetypes.guess_type(name)
    return guessed


def is_page(name: str) -> bool:
    ext = detect_ext(name)
    return bool(ext and ext in PAGE_EXTENSIONS)


def is_folder_index(name: str) -> bool:
    return name.lower() in FOLDER_INDEX_NAMES


@dataclass
class ScanEntry:
    rel_path: str
    kind: str
    name: str
    size_bytes: int
    mtime_ns: int
    modified_at: Optional[str]
    created_at: Optional[str]


@dataclass
class ScanResult:
    scanned: int = 0
    added: int = 0
    updated: int = 0
    removed: int = 0
    skipped_symlinks: int = 0
    skipped_other: int = 0
    errors: List[str] = None  # type: ignore[assignment]
    duration_ms: int = 0

    def __post_init__(self) -> None:
        if self.errors is None:
            self.errors = []

    def to_dict(self) -> dict:
        return {
            "scanned": self.scanned,
            "added": self.added,
            "updated": self.updated,
            "removed": self.removed,
            "skipped_symlinks": self.skipped_symlinks,
            "skipped_other": self.skipped_other,
            "errors": self.errors,
            "duration_ms": self.duration_ms,
        }


def _entry_from_stat(rel_path: str, kind: str, name: str, stat_result: os.stat_result) -> ScanEntry:
    return ScanEntry(
        rel_path=rel_path,
        kind=kind,
        name=name,
        size_bytes=int(stat_result.st_size) if kind == "file" else 0,
        mtime_ns=int(stat_result.st_mtime_ns),
        modified_at=iso_from_timestamp(stat_result.st_mtime),
        created_at=iso_from_timestamp(getattr(stat_result, "st_birthtime", None) or stat_result.st_ctime),
    )


def scan_directory(
    root: Path, base_rel: str = "", skip_top_level: Iterable[str] = SKIP_TOP_LEVEL
) -> Tuple[List[ScanEntry], ScanResult]:
    """Walk ``root/base_rel`` and return metadata entries plus counters.

    Symlinks are never followed and never indexed: a link that points outside
    the Vault would otherwise let the index describe files Fono must not touch.
    """

    result = ScanResult()
    entries: List[ScanEntry] = []
    skip = set(skip_top_level)
    base = Path(root) / Path(*base_rel.split("/")) if base_rel else Path(root)

    stack: List[Tuple[str, Path]] = [(base_rel, base)]
    while stack:
        rel_dir, abs_dir = stack.pop()
        try:
            with os.scandir(abs_dir) as iterator:
                for direntry in iterator:
                    try:
                        if direntry.is_symlink():
                            result.skipped_symlinks += 1
                            continue
                        child_rel = f"{rel_dir}/{direntry.name}" if rel_dir else direntry.name
                        if rel_dir == "" and direntry.name in skip:
                            continue
                        if direntry.is_dir(follow_symlinks=False):
                            stat_result = direntry.stat(follow_symlinks=False)
                            entries.append(
                                _entry_from_stat(child_rel, "folder", direntry.name, stat_result)
                            )
                            stack.append((child_rel, Path(direntry.path)))
                        elif direntry.is_file(follow_symlinks=False):
                            stat_result = direntry.stat(follow_symlinks=False)
                            entries.append(
                                _entry_from_stat(child_rel, "file", direntry.name, stat_result)
                            )
                        else:
                            result.skipped_other += 1
                    except OSError as exc:
                        result.errors.append(f"{direntry.path}: {exc}")
        except OSError as exc:
            result.errors.append(f"{abs_dir}: {exc}")

    result.scanned = len(entries)
    return entries, result


def ensure_root_item(conn: sqlite3.Connection, vault_id: str, root_name: str) -> str:
    """Return the id of the Vault's root item, creating it if needed.

    The root is a real row (``rel_path = ''``) so that listing, breadcrumbs and
    the folder tree all work with the same item ids and no special cases.
    """

    row = conn.execute(
        "SELECT id FROM items WHERE vault_id = ? AND rel_path = ''", (vault_id,)
    ).fetchone()
    if row is not None:
        return str(row["id"])
    root_id = new_id()
    conn.execute(
        """
        INSERT INTO items (id, vault_id, parent_id, kind, name, rel_path, ext,
                           mime_type, size_bytes, created_at, modified_at,
                           mtime_ns, is_page, is_folder_index, indexed_at)
        VALUES (?, ?, NULL, 'folder', ?, '', NULL, NULL, 0, ?, ?, NULL, 0, 0, ?)
        """,
        (root_id, vault_id, root_name, now_iso(), now_iso(), now_iso()),
    )
    return root_id


def _parent_rel(rel_path: str) -> str:
    if "/" not in rel_path:
        return ""
    return rel_path.rsplit("/", 1)[0]


def _upsert_entries(
    conn: sqlite3.Connection,
    vault_id: str,
    entries: List[ScanEntry],
    id_by_rel: Dict[str, str],
    existing: Dict[str, sqlite3.Row],
    result: ScanResult,
) -> None:
    # Shallow paths first so a child always finds its parent's id.
    for entry in sorted(entries, key=lambda item: (item.rel_path.count("/"), item.rel_path)):
        parent_rel = _parent_rel(entry.rel_path)
        parent_id = id_by_rel.get(parent_rel)
        if parent_id is None:
            # A parent folder that was not scanned (permission error, race).
            result.errors.append(f"Skipped {entry.rel_path}: parent folder is not indexed.")
            continue

        ext = detect_ext(entry.name) if entry.kind == "file" else None
        mime = detect_mime(entry.name) if entry.kind == "file" else None
        page_flag = 1 if entry.kind == "file" and is_page(entry.name) else 0
        index_flag = 1 if entry.kind == "file" and is_folder_index(entry.name) else 0
        stamp = now_iso()

        row = existing.get(entry.rel_path)
        if row is None:
            item_id = new_id()
            conn.execute(
                """
                INSERT INTO items (id, vault_id, parent_id, kind, name, rel_path,
                                   ext, mime_type, size_bytes, created_at,
                                   modified_at, mtime_ns, is_page,
                                   is_folder_index, indexed_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    item_id,
                    vault_id,
                    parent_id,
                    entry.kind,
                    entry.name,
                    entry.rel_path,
                    ext,
                    mime,
                    entry.size_bytes,
                    entry.created_at,
                    entry.modified_at,
                    entry.mtime_ns,
                    page_flag,
                    index_flag,
                    stamp,
                ),
            )
            id_by_rel[entry.rel_path] = item_id
            result.added += 1
            continue

        id_by_rel[entry.rel_path] = str(row["id"])
        changed = (
            row["mtime_ns"] != entry.mtime_ns
            or row["size_bytes"] != entry.size_bytes
            or row["name"] != entry.name
            or row["kind"] != entry.kind
            or row["parent_id"] != parent_id
        )
        if changed:
            conn.execute(
                """
                UPDATE items
                   SET parent_id = ?, kind = ?, name = ?, ext = ?, mime_type = ?,
                       size_bytes = ?, created_at = ?, modified_at = ?,
                       mtime_ns = ?, is_page = ?, is_folder_index = ?, indexed_at = ?
                 WHERE id = ?
                """,
                (
                    parent_id,
                    entry.kind,
                    entry.name,
                    ext,
                    mime,
                    entry.size_bytes,
                    entry.created_at,
                    entry.modified_at,
                    entry.mtime_ns,
                    page_flag,
                    index_flag,
                    stamp,
                    row["id"],
                ),
            )
            result.updated += 1


def reconcile(
    conn: sqlite3.Connection,
    vault: VaultRoot,
    vault_id: str,
    root_item_id: str,
) -> ScanResult:
    """Reconcile the whole Vault with the index and return scan counters."""

    started = time.perf_counter()
    entries, result = scan_directory(vault.root)

    with transaction(conn):
        rows = conn.execute(
            "SELECT id, rel_path, kind, name, parent_id, mtime_ns, size_bytes "
            "FROM items WHERE vault_id = ?",
            (vault_id,),
        ).fetchall()
        existing = {str(row["rel_path"]): row for row in rows}
        id_by_rel: Dict[str, str] = {"": root_item_id}
        for rel_path, row in existing.items():
            if rel_path:
                id_by_rel[rel_path] = str(row["id"])

        _upsert_entries(conn, vault_id, entries, id_by_rel, existing, result)

        scanned_paths = {entry.rel_path for entry in entries}
        stale = [rel for rel in existing if rel and rel not in scanned_paths]
        # Deepest first so removing a folder never orphans a child row.
        for rel_path in sorted(stale, key=lambda value: value.count("/"), reverse=True):
            conn.execute("DELETE FROM items WHERE id = ?", (existing[rel_path]["id"],))
            result.removed += 1

        conn.execute(
            "UPDATE vaults SET last_scan_at = ? WHERE id = ?", (now_iso(), vault_id)
        )

    result.duration_ms = int((time.perf_counter() - started) * 1000)
    return result


def index_subtree(
    conn: sqlite3.Connection, vault: VaultRoot, vault_id: str, base_rel: str
) -> int:
    """Index one subtree (or one file) inside its own transaction."""

    with transaction(conn):
        return index_subtree_in_transaction(conn, vault, vault_id, base_rel)


def index_subtree_in_transaction(
    conn: sqlite3.Connection, vault: VaultRoot, vault_id: str, base_rel: str
) -> int:
    """Index one subtree (or one file) using the caller's open transaction.

    ``base_rel`` may point at a folder or at a single file.
    """

    base_abs = vault.absolute(base_rel)
    if base_abs.is_file():
        stat_result = base_abs.stat()
        entries = [_entry_from_stat(base_rel, "file", base_abs.name, stat_result)]
    else:
        entries, _ = scan_directory(vault.root, base_rel=base_rel)
        if base_rel:
            # The subtree root itself must be indexed too, otherwise an empty
            # folder would never appear in the index.
            entries.insert(
                0,
                _entry_from_stat(
                    base_rel, "folder", base_abs.name, base_abs.stat()
                ),
            )

    rows = conn.execute(
        "SELECT id, rel_path, kind, name, parent_id, mtime_ns, size_bytes "
        "FROM items WHERE vault_id = ? AND (rel_path = ? OR rel_path LIKE ?)",
        (vault_id, base_rel, base_rel + "/%"),
    ).fetchall()
    existing = {str(row["rel_path"]): row for row in rows}

    parent_rel = _parent_rel(base_rel)
    parent_row = conn.execute(
        "SELECT id FROM items WHERE vault_id = ? AND rel_path = ?",
        (vault_id, parent_rel),
    ).fetchone()
    if parent_row is None:  # pragma: no cover - defensive
        raise RuntimeError(f"Parent folder is not indexed: {parent_rel!r}")

    id_by_rel: Dict[str, str] = {parent_rel: str(parent_row["id"])}
    for rel_path, row in existing.items():
        id_by_rel[rel_path] = str(row["id"])

    result = ScanResult()
    _upsert_entries(conn, vault_id, entries, id_by_rel, existing, result)
    return result.added + result.updated
