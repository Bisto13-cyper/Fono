"""File and folder operations.

Every function here follows the same shape:

1. validate the request (name, ids, path safety);
2. touch the filesystem, because the filesystem is the source of truth;
3. update the index inside one transaction;
4. undo the filesystem change if the database step fails.

Nothing in this module reads or writes file *content* except
``create_file``'s optional initial content. Phase 1 is a file manager, not an
editor.
"""

from __future__ import annotations

import os
import shutil
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ..core.errors import ApiError, bad_request, conflict, not_found
from ..core.paths import PathSafetyError, VaultRoot, validate_item_name
from ..db.connection import transaction
from ..db.models import new_id, now_iso
from .index_service import (
    detect_ext,
    detect_mime,
    index_subtree_in_transaction,
    is_folder_index,
    is_page,
)
from .vault_service import VaultContext

SORT_KEYS = {
    "name": "name COLLATE NOCASE",
    "type": "COALESCE(ext, '') COLLATE NOCASE",
    "size": "size_bytes",
    "modified": "COALESCE(modified_at, '')",
    "created": "COALESCE(created_at, '')",
}
DEFAULT_SORT = "name"


# ---------------------------------------------------------------------------
# lookups
# ---------------------------------------------------------------------------
def _subtree_ids(ctx: VaultContext, rel_path: str) -> List[str]:
    rows = ctx.conn.execute(
        "SELECT id FROM items WHERE vault_id = ? AND (rel_path = ? OR rel_path LIKE ?)",
        (ctx.vault_id, rel_path, rel_path + "/%"),
    ).fetchall()
    return [str(row["id"]) for row in rows]


def _derive_subtree(ctx: VaultContext, rel_path: str) -> None:
    """Refresh pages, tags, links and the search index for a changed subtree."""

    from . import organize_service

    ids = _subtree_ids(ctx, rel_path)
    if ids:
        organize_service.derive_items(ctx.conn, ctx, ids)


def item_payload(row: sqlite3.Row, has_children: Optional[bool] = None) -> Dict[str, Any]:
    payload = {
        "id": row["id"],
        "parent_id": row["parent_id"],
        "kind": row["kind"],
        "name": row["name"],
        "rel_path": row["rel_path"],
        "ext": row["ext"],
        "mime_type": row["mime_type"],
        "size_bytes": row["size_bytes"],
        "created_at": row["created_at"],
        "modified_at": row["modified_at"],
        "is_page": bool(row["is_page"]),
        "is_folder_index": bool(row["is_folder_index"]),
        "has_children": has_children,
    }
    return payload


def get_item_row(
    conn: sqlite3.Connection, vault_id: str, item_id: str
) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM items WHERE vault_id = ? AND id = ?", (vault_id, item_id)
    ).fetchone()
    if row is None:
        raise not_found("item_not_found", "That item does not exist.", item_id=item_id)
    return row


def has_children(conn: sqlite3.Connection, item_id: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM items WHERE parent_id = ? LIMIT 1", (item_id,)
    ).fetchone()
    return row is not None


def resolve_folder(
    ctx: VaultContext, folder_id: Optional[str]
) -> sqlite3.Row:
    """Resolve a folder id, treating ``None`` and ``"root"`` as the Vault root."""

    if folder_id is None or folder_id == "" or folder_id == "root":
        return get_item_row(ctx.conn, ctx.vault_id, ctx.root_item_id)
    row = get_item_row(ctx.conn, ctx.vault_id, folder_id)
    if row["kind"] != "folder":
        raise bad_request(
            "not_a_folder",
            "That item is a file, not a folder.",
            item_id=folder_id,
        )
    return row


def breadcrumbs(ctx: VaultContext, folder_row: sqlite3.Row) -> List[Dict[str, Any]]:
    chain: List[Dict[str, Any]] = []
    current: Optional[sqlite3.Row] = folder_row
    seen = set()
    while current is not None:
        if current["id"] in seen:  # pragma: no cover - defensive against cycles
            break
        seen.add(current["id"])
        chain.append(
            {
                "id": current["id"],
                "name": current["name"],
                "rel_path": current["rel_path"],
                "kind": current["kind"],
            }
        )
        if current["parent_id"] is None:
            break
        current = ctx.conn.execute(
            "SELECT * FROM items WHERE id = ?", (current["parent_id"],)
        ).fetchone()
    chain.reverse()
    return chain


# ---------------------------------------------------------------------------
# listing
# ---------------------------------------------------------------------------
def list_items(
    ctx: VaultContext,
    folder_id: Optional[str] = None,
    page: int = 1,
    page_size: Optional[int] = None,
    sort: str = DEFAULT_SORT,
    order: str = "asc",
    kind: Optional[str] = None,
    folders_first: bool = True,
) -> Dict[str, Any]:
    """List the direct children of a folder with page based pagination."""

    if sort not in SORT_KEYS:
        raise bad_request(
            "invalid_sort",
            f"Sort must be one of: {', '.join(sorted(SORT_KEYS))}.",
            sort=sort,
        )
    if order not in ("asc", "desc"):
        raise bad_request("invalid_order", "Order must be 'asc' or 'desc'.", order=order)
    if kind is not None and kind not in ("file", "folder"):
        raise bad_request("invalid_kind", "Kind must be 'file' or 'folder'.", kind=kind)

    size = page_size or ctx.settings.default_page_size
    if size < 1:
        raise bad_request("invalid_page_size", "Page size must be at least 1.")
    if size > ctx.settings.max_page_size:
        raise bad_request(
            "invalid_page_size",
            f"Page size may not exceed {ctx.settings.max_page_size}.",
            max_page_size=ctx.settings.max_page_size,
        )
    if page < 1:
        raise bad_request("invalid_page", "Page must be 1 or greater.", page=page)

    folder = resolve_folder(ctx, folder_id)

    where = ["vault_id = ?", "parent_id = ?"]
    params: List[Any] = [ctx.vault_id, folder["id"]]
    if kind:
        where.append("kind = ?")
        params.append(kind)
    where_sql = " AND ".join(where)

    total = ctx.conn.execute(
        f"SELECT COUNT(*) AS total FROM items WHERE {where_sql}", params
    ).fetchone()["total"]

    direction = "ASC" if order == "asc" else "DESC"
    order_parts = []
    if folders_first:
        order_parts.append("CASE WHEN kind = 'folder' THEN 0 ELSE 1 END ASC")
    order_parts.append(f"{SORT_KEYS[sort]} {direction}")
    order_parts.append("name COLLATE NOCASE ASC")
    order_parts.append("id ASC")
    order_sql = ", ".join(order_parts)

    offset = (page - 1) * size
    rows = ctx.conn.execute(
        f"""
        SELECT *, EXISTS (SELECT 1 FROM items c WHERE c.parent_id = items.id) AS child_flag
          FROM items
         WHERE {where_sql}
         ORDER BY {order_sql}
         LIMIT ? OFFSET ?
        """,
        [*params, size, offset],
    ).fetchall()

    items = [
        item_payload(row, has_children=bool(row["child_flag"]) if row["kind"] == "folder" else None)
        for row in rows
    ]

    return {
        "folder": {
            "id": folder["id"],
            "name": folder["name"],
            "rel_path": folder["rel_path"],
            "kind": folder["kind"],
        },
        "breadcrumbs": breadcrumbs(ctx, folder),
        "items": items,
        "pagination": {
            "page": page,
            "page_size": size,
            "total": int(total),
            "returned": len(items),
            "total_pages": (int(total) + size - 1) // size if total else 0,
            "has_more": offset + len(items) < int(total),
            "has_previous": page > 1,
        },
        "sort": {"sort": sort, "order": order, "folders_first": folders_first},
    }


def folder_children(
    ctx: VaultContext, parent_id: Optional[str] = None
) -> Dict[str, Any]:
    """Return the immediate child folders of one folder.

    This is what the lazy tree calls: one request per expanded folder, never the
    whole tree.
    """

    parent = resolve_folder(ctx, parent_id)
    rows = ctx.conn.execute(
        """
        SELECT *, EXISTS (
                   SELECT 1 FROM items c
                    WHERE c.parent_id = items.id AND c.kind = 'folder'
               ) AS child_flag
          FROM items
         WHERE vault_id = ? AND parent_id = ? AND kind = 'folder'
         ORDER BY name COLLATE NOCASE ASC
        """,
        (ctx.vault_id, parent["id"]),
    ).fetchall()
    return {
        "parent": {
            "id": parent["id"],
            "name": parent["name"],
            "rel_path": parent["rel_path"],
        },
        "folders": [
            {
                "id": row["id"],
                "name": row["name"],
                "rel_path": row["rel_path"],
                "has_children": bool(row["child_flag"]),
            }
            for row in rows
        ],
    }


def get_item(ctx: VaultContext, item_id: str) -> Dict[str, Any]:
    row = get_item_row(ctx.conn, ctx.vault_id, item_id)
    return item_payload(
        row,
        has_children(ctx.conn, row["id"]) if row["kind"] == "folder" else None,
    )


# ---------------------------------------------------------------------------
# creation
# ---------------------------------------------------------------------------
def create_file(
    ctx: VaultContext,
    folder_id: Optional[str],
    name: str,
    content: Optional[str] = None,
) -> Dict[str, Any]:
    folder = resolve_folder(ctx, folder_id)
    clean_name = validate_item_name(name)
    rel_path = f"{folder['rel_path']}/{clean_name}" if folder["rel_path"] else clean_name
    target = ctx.root.absolute(rel_path)
    if target.exists():
        raise conflict(
            "name_conflict",
            f"'{clean_name}' already exists in this folder.",
            path=rel_path,
            suggested_name=ctx.root.unique_name(folder["rel_path"], clean_name),
        )
    existing = ctx.conn.execute(
        "SELECT 1 FROM items WHERE vault_id = ? AND rel_path = ?",
        (ctx.vault_id, rel_path),
    ).fetchone()
    if existing:
        raise conflict(
            "name_conflict",
            f"'{clean_name}' already exists in this folder.",
            path=rel_path,
        )

    try:
        ctx.root.atomic_write_text(target, content if content is not None else "")
    except OSError as exc:
        raise ApiError(
            500, "write_failed", "Could not write the file.", {"reason": str(exc)}
        ) from exc

    try:
        with transaction(ctx.conn):
            index_subtree_in_transaction(ctx.conn, ctx.root, ctx.vault_id, rel_path)
            row = ctx.conn.execute(
                "SELECT * FROM items WHERE vault_id = ? AND rel_path = ?",
                (ctx.vault_id, rel_path),
            ).fetchone()
            if row is None:  # pragma: no cover - defensive
                raise RuntimeError("The created file was not indexed.")
    except BaseException:
        try:
            if target.exists():
                target.unlink()
        except OSError:  # pragma: no cover - best effort
            pass
        raise
    # Index the new page straight away: a search right after creating it must
    # find it, without waiting for the watcher's next poll.
    _derive_subtree(ctx, rel_path)
    return item_payload(row)


def create_folder(
    ctx: VaultContext, parent_id: Optional[str], name: str
) -> Dict[str, Any]:
    parent = resolve_folder(ctx, parent_id)
    clean_name = validate_item_name(name)
    rel_path = f"{parent['rel_path']}/{clean_name}" if parent["rel_path"] else clean_name
    target = ctx.root.absolute(rel_path)
    if target.exists():
        raise conflict(
            "name_conflict",
            f"'{clean_name}' already exists in this folder.",
            path=rel_path,
            suggested_name=ctx.root.unique_name(parent["rel_path"], clean_name),
        )
    try:
        target.mkdir(parents=False, exist_ok=False)
    except FileExistsError as exc:
        raise conflict(
            "name_conflict", f"'{clean_name}' already exists in this folder.", path=rel_path
        ) from exc
    except OSError as exc:
        raise ApiError(
            500, "mkdir_failed", "Could not create the folder.", {"reason": str(exc)}
        ) from exc

    try:
        with transaction(ctx.conn):
            index_subtree_in_transaction(ctx.conn, ctx.root, ctx.vault_id, rel_path)
            row = ctx.conn.execute(
                "SELECT * FROM items WHERE vault_id = ? AND rel_path = ?",
                (ctx.vault_id, rel_path),
            ).fetchone()
            if row is None:  # pragma: no cover - defensive
                raise RuntimeError("The created folder was not indexed.")
    except BaseException:
        try:
            if target.exists():
                target.rmdir()
        except OSError:  # pragma: no cover - best effort
            pass
        raise
    _derive_subtree(ctx, rel_path)
    return item_payload(row, has_children=False)


# ---------------------------------------------------------------------------
# rename / move / copy
# ---------------------------------------------------------------------------
def _reindex_descendants(
    conn: sqlite3.Connection, vault_id: str, old_rel: str, new_rel: str
) -> None:
    conn.execute(
        """
        UPDATE items
           SET rel_path = ? || substr(rel_path, ?)
         WHERE vault_id = ? AND rel_path LIKE ?
        """,
        (new_rel, len(old_rel) + 1, vault_id, old_rel + "/%"),
    )


def rename_item(ctx: VaultContext, item_id: str, name: str) -> Dict[str, Any]:
    row = get_item_row(ctx.conn, ctx.vault_id, item_id)
    if row["parent_id"] is None:
        raise bad_request("root_not_allowed", "The Vault root cannot be renamed.")
    clean_name = validate_item_name(name)
    if clean_name == row["name"]:
        return item_payload(
            row,
            has_children(ctx.conn, row["id"]) if row["kind"] == "folder" else None,
        )

    parent = ctx.conn.execute(
        "SELECT * FROM items WHERE id = ?", (row["parent_id"],)
    ).fetchone()
    parent_rel = parent["rel_path"] if parent else ""
    new_rel = f"{parent_rel}/{clean_name}" if parent_rel else clean_name
    source = ctx.root.absolute(row["rel_path"])
    target = ctx.root.absolute(new_rel)

    if target.exists():
        raise conflict(
            "name_conflict",
            f"'{clean_name}' already exists in this folder.",
            path=new_rel,
            suggested_name=ctx.root.unique_name(parent_rel, clean_name),
        )
    if not source.exists():
        raise not_found(
            "file_missing",
            "The file is missing on disk. Run a rescan to refresh the index.",
            rel_path=row["rel_path"],
        )

    os.rename(source, target)
    try:
        with transaction(ctx.conn):
            ctx.conn.execute(
                "UPDATE items SET name = ?, rel_path = ?, ext = ?, mime_type = ?, "
                "is_page = ?, is_folder_index = ? WHERE id = ?",
                (
                    clean_name,
                    new_rel,
                    detect_ext(clean_name) if row["kind"] == "file" else None,
                    detect_mime(clean_name) if row["kind"] == "file" else None,
                    1 if row["kind"] == "file" and is_page(clean_name) else 0,
                    1 if row["kind"] == "file" and is_folder_index(clean_name) else 0,
                    row["id"],
                ),
            )
            if row["kind"] == "folder":
                _reindex_descendants(ctx.conn, ctx.vault_id, row["rel_path"], new_rel)
    except BaseException:
        os.rename(target, source)
        raise

    _derive_subtree(ctx, new_rel)
    updated = get_item_row(ctx.conn, ctx.vault_id, item_id)
    return item_payload(
        updated,
        has_children(ctx.conn, item_id) if updated["kind"] == "folder" else None,
    )


def move_item(
    ctx: VaultContext, item_id: str, destination_folder_id: Optional[str]
) -> Dict[str, Any]:
    row = get_item_row(ctx.conn, ctx.vault_id, item_id)
    if row["parent_id"] is None:
        raise bad_request("root_not_allowed", "The Vault root cannot be moved.")
    # Omitting the destination means "the folder it already lives in", so a
    # missing field can never silently move a file to the Vault root.
    destination = resolve_folder(ctx, destination_folder_id or row["parent_id"])

    if destination["id"] == row["parent_id"]:
        raise bad_request(
            "same_parent", "The item is already in that folder.", item_id=item_id
        )
    if row["kind"] == "folder":
        if destination["id"] == row["id"]:
            raise bad_request(
                "invalid_destination", "A folder cannot be moved into itself."
            )
        if destination["rel_path"] == row["rel_path"] or destination["rel_path"].startswith(
            row["rel_path"] + "/"
        ):
            raise bad_request(
                "invalid_destination",
                "A folder cannot be moved inside one of its own subfolders.",
            )

    new_rel = (
        f"{destination['rel_path']}/{row['name']}"
        if destination["rel_path"]
        else row["name"]
    )
    source = ctx.root.absolute(row["rel_path"])
    target = ctx.root.absolute(new_rel)
    if target.exists():
        raise conflict(
            "name_conflict",
            f"'{row['name']}' already exists in the destination folder.",
            path=new_rel,
            suggested_name=ctx.root.unique_name(destination["rel_path"], row["name"]),
        )
    if not source.exists():
        raise not_found(
            "file_missing",
            "The file is missing on disk. Run a rescan to refresh the index.",
            rel_path=row["rel_path"],
        )

    os.rename(source, target)
    try:
        with transaction(ctx.conn):
            ctx.conn.execute(
                "UPDATE items SET parent_id = ?, rel_path = ? WHERE id = ?",
                (destination["id"], new_rel, row["id"]),
            )
            if row["kind"] == "folder":
                _reindex_descendants(ctx.conn, ctx.vault_id, row["rel_path"], new_rel)
    except BaseException:
        os.rename(target, source)
        raise

    _derive_subtree(ctx, new_rel)
    updated = get_item_row(ctx.conn, ctx.vault_id, item_id)
    return item_payload(
        updated,
        has_children(ctx.conn, item_id) if updated["kind"] == "folder" else None,
    )


def copy_item(
    ctx: VaultContext,
    item_id: str,
    destination_folder_id: Optional[str],
    name: Optional[str] = None,
) -> Dict[str, Any]:
    row = get_item_row(ctx.conn, ctx.vault_id, item_id)
    if row["parent_id"] is None:
        raise bad_request("root_not_allowed", "The Vault root cannot be copied.")
    # Omitting the destination means "duplicate in place".
    destination = resolve_folder(ctx, destination_folder_id or row["parent_id"])

    if row["kind"] == "folder":
        if destination["id"] == row["id"] or destination["rel_path"].startswith(
            row["rel_path"] + "/"
        ):
            raise bad_request(
                "invalid_destination",
                "A folder cannot be copied inside itself or one of its subfolders.",
            )

    requested = validate_item_name(name) if name else row["name"]
    if requested == row["name"]:
        final_name = ctx.root.unique_name(destination["rel_path"], requested)
    else:
        final_name = requested

    new_rel = (
        f"{destination['rel_path']}/{final_name}"
        if destination["rel_path"]
        else final_name
    )
    source = ctx.root.absolute(row["rel_path"])
    target = ctx.root.absolute(new_rel)
    if target.exists():
        raise conflict(
            "name_conflict",
            f"'{final_name}' already exists in the destination folder.",
            path=new_rel,
            suggested_name=ctx.root.unique_name(destination["rel_path"], final_name),
        )
    if not source.exists():
        raise not_found(
            "file_missing",
            "The file is missing on disk. Run a rescan to refresh the index.",
            rel_path=row["rel_path"],
        )

    if row["kind"] == "file":
        shutil.copy2(source, target)
    else:
        shutil.copytree(source, target, symlinks=True)

    try:
        with transaction(ctx.conn):
            index_subtree_in_transaction(ctx.conn, ctx.root, ctx.vault_id, new_rel)
            created = ctx.conn.execute(
                "SELECT * FROM items WHERE vault_id = ? AND rel_path = ?",
                (ctx.vault_id, new_rel),
            ).fetchone()
            if created is None:  # pragma: no cover - defensive
                raise RuntimeError("The copy was not indexed.")
    except BaseException:
        try:
            if target.is_dir():
                shutil.rmtree(target, ignore_errors=True)
            elif target.exists():
                target.unlink()
        except OSError:  # pragma: no cover - best effort
            pass
        raise
    _derive_subtree(ctx, new_rel)
    return item_payload(
        created,
        has_children(ctx.conn, created["id"]) if created["kind"] == "folder" else None,
    )


# ---------------------------------------------------------------------------
# trash
# ---------------------------------------------------------------------------
def _subtree_size(conn: sqlite3.Connection, vault_id: str, row: sqlite3.Row) -> int:
    if row["kind"] == "file":
        return int(row["size_bytes"] or 0)
    total = conn.execute(
        "SELECT COALESCE(SUM(size_bytes), 0) AS total FROM items "
        "WHERE vault_id = ? AND rel_path LIKE ?",
        (vault_id, row["rel_path"] + "/%"),
    ).fetchone()["total"]
    return int(total or 0)


def trash_item(ctx: VaultContext, item_id: str) -> Dict[str, Any]:
    row = get_item_row(ctx.conn, ctx.vault_id, item_id)
    if row["parent_id"] is None:
        raise bad_request("root_not_allowed", "The Vault root cannot be deleted.")

    source = ctx.root.absolute(row["rel_path"])
    if not source.exists():
        raise not_found(
            "file_missing",
            "The file is missing on disk. Run a rescan to refresh the index.",
            rel_path=row["rel_path"],
        )

    trash_id = new_id()
    trash_dir = ctx.root.trash_dir / trash_id
    trash_target = trash_dir / row["name"]
    size = _subtree_size(ctx.conn, ctx.vault_id, row)
    deleted_at = now_iso()
    retention = ctx.settings.trash_retention_days
    expires_at = (
        datetime.now(timezone.utc) + timedelta(days=retention)
    ).isoformat(timespec="microseconds")

    trash_dir.mkdir(parents=True, exist_ok=False)
    try:
        shutil.move(str(source), str(trash_target))
    except OSError as exc:
        shutil.rmtree(trash_dir, ignore_errors=True)
        raise ApiError(
            500, "trash_failed", "Could not move the item to Trash.", {"reason": str(exc)}
        ) from exc

    subtree_ids = _subtree_ids(ctx, row["rel_path"])
    trash_rel = f".fono/trash/{trash_id}/{row['name']}"
    try:
        with transaction(ctx.conn):
            ctx.conn.execute(
                """
                INSERT INTO trash_items (id, vault_id, original_item_id, name, kind,
                                         original_rel_path, trash_rel_path,
                                         size_bytes, deleted_at, expires_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    trash_id,
                    ctx.vault_id,
                    row["id"],
                    row["name"],
                    row["kind"],
                    row["rel_path"],
                    trash_rel,
                    size,
                    deleted_at,
                    expires_at,
                ),
            )
            ctx.conn.execute("DELETE FROM items WHERE id = ?", (row["id"],))
            from . import organize_service

            organize_service.remove_derived(ctx.conn, subtree_ids)
    except BaseException:
        try:
            shutil.move(str(trash_target), str(source))
            trash_dir.rmdir()
        except OSError:  # pragma: no cover - best effort
            pass
        raise

    return {
        "id": trash_id,
        "name": row["name"],
        "kind": row["kind"],
        "original_rel_path": row["rel_path"],
        "size_bytes": size,
        "deleted_at": deleted_at,
        "expires_at": expires_at,
        "retention_days": retention,
    }


def list_trash(
    ctx: VaultContext, page: int = 1, page_size: Optional[int] = None
) -> Dict[str, Any]:
    size = page_size or ctx.settings.default_page_size
    if size < 1 or size > ctx.settings.max_page_size:
        raise bad_request(
            "invalid_page_size",
            f"Page size must be between 1 and {ctx.settings.max_page_size}.",
        )
    if page < 1:
        raise bad_request("invalid_page", "Page must be 1 or greater.", page=page)

    where = "vault_id = ? AND restored_at IS NULL"
    total = ctx.conn.execute(
        f"SELECT COUNT(*) AS total FROM trash_items WHERE {where}", (ctx.vault_id,)
    ).fetchone()["total"]
    offset = (page - 1) * size
    rows = ctx.conn.execute(
        f"""
        SELECT * FROM trash_items
         WHERE {where}
         ORDER BY deleted_at DESC, id ASC
         LIMIT ? OFFSET ?
        """,
        (ctx.vault_id, size, offset),
    ).fetchall()

    now = now_iso()
    items = [
        {
            "id": row["id"],
            "name": row["name"],
            "kind": row["kind"],
            "original_rel_path": row["original_rel_path"],
            "size_bytes": row["size_bytes"],
            "deleted_at": row["deleted_at"],
            "expires_at": row["expires_at"],
            "expired": bool(row["expires_at"] and row["expires_at"] <= now),
            "payload_present": (ctx.root.trash_dir / row["id"]).exists(),
            "retention_days": ctx.settings.trash_retention_days,
        }
        for row in rows
    ]
    return {
        "items": items,
        "pagination": {
            "page": page,
            "page_size": size,
            "total": int(total),
            "returned": len(items),
            "total_pages": (int(total) + size - 1) // size if total else 0,
            "has_more": offset + len(items) < int(total),
            "has_previous": page > 1,
        },
        "retention_days": ctx.settings.trash_retention_days,
    }


def _trash_row(ctx: VaultContext, trash_id: str) -> sqlite3.Row:
    row = ctx.conn.execute(
        "SELECT * FROM trash_items WHERE vault_id = ? AND id = ?",
        (ctx.vault_id, trash_id),
    ).fetchone()
    if row is None:
        raise not_found(
            "trash_item_not_found", "That Trash entry does not exist.", trash_id=trash_id
        )
    return row


def restore_trash(ctx: VaultContext, trash_id: str) -> Dict[str, Any]:
    row = _trash_row(ctx, trash_id)
    if row["restored_at"]:
        raise conflict(
            "already_restored",
            "That item was already restored.",
            restored_at=row["restored_at"],
        )

    trash_path = ctx.root.trash_dir / row["id"] / row["name"]
    if not trash_path.exists():
        raise not_found(
            "trash_payload_missing",
            "The Trash copy of that item is missing, so it cannot be restored.",
            trash_id=trash_id,
        )

    original_rel = row["original_rel_path"]
    parent_rel = original_rel.rsplit("/", 1)[0] if "/" in original_rel else ""
    parent_abs = ctx.root.absolute(parent_rel) if parent_rel else ctx.root.root
    note = None
    if parent_rel and not parent_abs.is_dir():
        # The original folder is gone; restore to the Vault root instead of
        # recreating a folder tree the user deleted on purpose.
        target_rel = ctx.root.unique_name("", row["name"])
        note = "The original folder no longer exists, so the item was restored to the Vault root."
    else:
        target_rel = original_rel
        if ctx.root.absolute(target_rel).exists():
            raise conflict(
                "name_conflict",
                f"'{row['name']}' already exists at that path.",
                path=target_rel,
                suggested_name=ctx.root.unique_name(parent_rel, row["name"]),
            )

    target_abs = ctx.root.absolute(target_rel)
    shutil.move(str(trash_path), str(target_abs))
    try:
        with transaction(ctx.conn):
            index_subtree_in_transaction(ctx.conn, ctx.root, ctx.vault_id, target_rel)
            ctx.conn.execute(
                "UPDATE trash_items SET restored_at = ? WHERE id = ?",
                (now_iso(), row["id"]),
            )
            created = ctx.conn.execute(
                "SELECT * FROM items WHERE vault_id = ? AND rel_path = ?",
                (ctx.vault_id, target_rel),
            ).fetchone()
    except BaseException:
        try:
            shutil.move(str(target_abs), str(trash_path))
        except OSError:  # pragma: no cover - best effort
            pass
        raise

    try:
        (ctx.root.trash_dir / row["id"]).rmdir()
    except OSError:  # pragma: no cover - best effort
        pass

    _derive_subtree(ctx, target_rel)
    payload = item_payload(
        created,
        has_children(ctx.conn, created["id"]) if created["kind"] == "folder" else None,
    )
    payload["restored_from_trash_id"] = row["id"]
    payload["note"] = note
    return payload


def purge_trash(ctx: VaultContext, trash_id: str, confirm: bool) -> Dict[str, Any]:
    if not confirm:
        raise bad_request(
            "confirmation_required",
            "Permanent delete needs an explicit confirmation. Send confirm=true.",
            trash_id=trash_id,
        )
    row = _trash_row(ctx, trash_id)
    entry_dir = ctx.root.trash_dir / row["id"]
    if entry_dir.exists():
        shutil.rmtree(entry_dir, ignore_errors=False)
    with transaction(ctx.conn):
        ctx.conn.execute("DELETE FROM trash_items WHERE id = ?", (row["id"],))
    return {
        "id": row["id"],
        "name": row["name"],
        "permanently_deleted": True,
        "original_rel_path": row["original_rel_path"],
    }


def purge_expired(ctx: VaultContext, confirm: bool) -> Dict[str, Any]:
    """Delete Trash entries past their retention date.

    Nothing is deleted automatically: retention is enforced by this explicit
    call so a user never loses a file without asking for it.
    """

    if not confirm:
        raise bad_request(
            "confirmation_required",
            "Purging expired Trash items needs an explicit confirmation. Send confirm=true.",
        )
    now = now_iso()
    rows = ctx.conn.execute(
        "SELECT * FROM trash_items WHERE vault_id = ? AND restored_at IS NULL "
        "AND expires_at IS NOT NULL AND expires_at <= ?",
        (ctx.vault_id, now),
    ).fetchall()
    purged = []
    for row in rows:
        entry_dir = ctx.root.trash_dir / row["id"]
        if entry_dir.exists():
            shutil.rmtree(entry_dir, ignore_errors=True)
        purged.append({"id": row["id"], "name": row["name"]})
    if purged:
        with transaction(ctx.conn):
            ctx.conn.executemany(
                "DELETE FROM trash_items WHERE id = ?", [(entry["id"],) for entry in purged]
            )
    return {"purged": purged, "count": len(purged)}
