"""Reading and writing file content.

Phase 2 turns Fono into an editor, so this module owns the rules that keep
editing safe:

* content is only edited when it is valid UTF-8 text (never silently mangled);
* every write carries a version (the SHA-256 of the bytes the client last saw),
  and a mismatch is refused with a conflict instead of overwriting;
* writes go through the Vault's temp file and atomic replace;
* a byte order mark, line ending style and final newline are preserved so a
  Windows file stays a Windows file;
* nothing outside the Vault is ever read or written, including assets referenced
  from a page.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from ..core.errors import ApiError, bad_request, conflict, not_found
from ..core.paths import PathSafetyError, normalize_rel_path, validate_item_name
from ..db.connection import transaction
from ..db.models import iso_from_timestamp, now_iso
from .file_service import get_item_row, item_payload
from .index_service import detect_mime, index_subtree_in_transaction
from .vault_service import VaultContext

#: Extensions the text editors can open. Anything else is previewed or raw.
TEXT_EXTENSIONS = {
    ".md", ".markdown", ".txt", ".json", ".csv", ".tsv", ".html", ".htm",
    ".css", ".js", ".mjs", ".yaml", ".yml", ".xml", ".svg", ".log", ".ini",
    ".toml", ".conf", ".env", ".sql", ".py", ".sh", ".bat", ".ps1",
}

#: Extensions the browser can render as an image.
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".bmp", ".avif"}

BOM = "\ufeff"


def is_text_name(name: str) -> bool:
    return Path(name).suffix.lower() in TEXT_EXTENSIONS


def is_image_name(name: str) -> bool:
    return Path(name).suffix.lower() in IMAGE_EXTENSIONS


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _detect_newline(text: str) -> str:
    index = text.find("\n")
    if index > 0 and text[index - 1] == "\r":
        return "\r\n"
    return "\n"


def _read_bytes(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except FileNotFoundError as exc:
        raise not_found(
            "file_missing",
            "The file is missing on disk. Run a rescan to refresh the index.",
            path=str(path),
        ) from exc
    except OSError as exc:
        raise ApiError(
            500, "read_failed", "Could not read the file.", {"reason": str(exc)}
        ) from exc


def _file_item(ctx: VaultContext, item_id: str) -> sqlite3.Row:
    row = get_item_row(ctx.conn, ctx.vault_id, item_id)
    if row["kind"] != "file":
        raise bad_request(
            "not_a_file",
            "That item is a folder, so it has no content to edit.",
            item_id=item_id,
        )
    return row


def content_payload(
    ctx: VaultContext,
    row: sqlite3.Row,
    *,
    include_content: bool = True,
) -> Dict[str, Any]:
    """Read one file and describe it for the editor."""

    target = ctx.root.absolute(row["rel_path"])
    raw = _read_bytes(target)
    version = sha256_bytes(raw)
    size = len(raw)
    limit = ctx.settings.max_edit_bytes
    text_like = is_text_name(row["name"])

    base: Dict[str, Any] = {
        "item": item_payload(row),
        "version": version,
        "size_bytes": size,
        "modified_at": row["modified_at"],
        "is_text": text_like,
        "editable": text_like and size <= limit,
        "encoding": "utf-8",
        "line_ending": "lf",
        "had_bom": False,
        "max_edit_bytes": limit,
    }
    if not text_like:
        base["reason"] = "This file type is previewed, not edited."
        return base
    if size > limit:
        base["reason"] = (
            f"This file is larger than the {limit // (1024 * 1024)} MB editing limit."
        )
        return base
    if not include_content:
        return base

    had_bom = raw.startswith(b"\xef\xbb\xbf")
    body = raw[3:] if had_bom else raw
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ApiError(
            415,
            "unsupported_encoding",
            "This file is not valid UTF-8, so Fono will not edit it and risk "
            "corrupting it. Convert it to UTF-8 first.",
            {"rel_path": row["rel_path"], "byte": exc.start},
        ) from exc

    # Text is handed to the editor with LF endings. line_ending records how the
    # file is stored, and the writer restores that on save, so a Windows file
    # stays a Windows file without the editor ever seeing CR.
    base["line_ending"] = "crlf" if _detect_newline(text) == "\r\n" else "lf"
    base["had_bom"] = had_bom
    base["content"] = text.replace("\r\n", "\n").replace("\r", "\n")
    return base


def get_content(ctx: VaultContext, item_id: str) -> Dict[str, Any]:
    row = _file_item(ctx, item_id)
    return content_payload(ctx, row)


def get_version(ctx: VaultContext, item_id: str) -> Dict[str, Any]:
    """Cheap check used to notice that a file changed underneath the editor."""

    row = _file_item(ctx, item_id)
    target = ctx.root.absolute(row["rel_path"])
    if not target.exists():
        raise not_found(
            "file_missing",
            "The file is missing on disk. Run a rescan to refresh the index.",
            rel_path=row["rel_path"],
        )
    stat_result = target.stat()
    return {
        "item_id": row["id"],
        "version": sha256_bytes(_read_bytes(target)),
        "size_bytes": int(stat_result.st_size),
        "modified_at": iso_from_timestamp(stat_result.st_mtime),
    }


def _normalize_for_disk(text: str, line_ending: str, had_bom: bool) -> bytes:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    if line_ending == "crlf":
        normalized = normalized.replace("\n", "\r\n")
    encoded = normalized.encode("utf-8")
    return (b"\xef\xbb\xbf" + encoded) if had_bom else encoded


def write_content(
    ctx: VaultContext,
    item_id: str,
    content: str,
    base_version: Optional[str],
    force: bool = False,
    line_ending: Optional[str] = None,
    had_bom: Optional[bool] = None,
) -> Dict[str, Any]:
    """Save content after checking that nobody changed the file first."""

    row = _file_item(ctx, item_id)
    if not is_text_name(row["name"]):
        raise ApiError(
            415,
            "not_editable",
            "This file type is previewed, not edited.",
            {"name": row["name"]},
        )
    if not isinstance(content, str):
        raise bad_request("invalid_content", "Content must be a string.")

    target = ctx.root.absolute(row["rel_path"])
    if not target.exists():
        raise not_found(
            "file_missing",
            "The file is missing on disk. Run a rescan to refresh the index.",
            rel_path=row["rel_path"],
        )

    current_bytes = _read_bytes(target)
    current_version = sha256_bytes(current_bytes)
    if not force:
        if not base_version:
            raise bad_request(
                "base_version_required",
                "Send base_version with the version you last read, or force=true "
                "to overwrite deliberately.",
                current_version=current_version,
            )
        if base_version != current_version:
            stat_result = target.stat()
            raise conflict(
                "content_conflict",
                "This file changed on disk since you opened it. Reload it, or "
                "save your version deliberately.",
                current_version=current_version,
                your_version=base_version,
                disk_size_bytes=int(stat_result.st_size),
                disk_modified_at=iso_from_timestamp(stat_result.st_mtime),
            )

    # Preserve the file's own conventions unless the client says otherwise.
    detected_ending = "crlf" if b"\r\n" in current_bytes else "lf"
    ending = line_ending if line_ending in ("lf", "crlf") else detected_ending
    bom = had_bom if isinstance(had_bom, bool) else current_bytes.startswith(b"\xef\xbb\xbf")

    payload = _normalize_for_disk(content, ending, bom)
    if len(payload) > ctx.settings.max_edit_bytes:
        raise ApiError(
            413,
            "content_too_large",
            f"Content is larger than the {ctx.settings.max_edit_bytes // (1024 * 1024)} MB limit.",
            {"max_edit_bytes": ctx.settings.max_edit_bytes},
        )

    # Keep the text being replaced, before it is replaced. This is the one
    # feature a local-first editor gets for free: history is files on disk, in
    # the Vault, readable without Fono.
    _snapshot_version(ctx, row, current_bytes)

    try:
        ctx.root.tmp_dir.mkdir(parents=True, exist_ok=True)
        temp = ctx.root.tmp_dir / f"{uuid.uuid4().hex}.save"
        with open(temp, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, target)
    except OSError as exc:
        raise ApiError(
            500, "write_failed", "Could not save the file.", {"reason": str(exc)}
        ) from exc
    finally:
        try:
            if "temp" in locals() and temp.exists():
                temp.unlink()
        except OSError:  # pragma: no cover - best effort
            pass

    stat_result = target.stat()
    with transaction(ctx.conn):
        ctx.conn.execute(
            "UPDATE items SET size_bytes = ?, mtime_ns = ?, modified_at = ?, "
            "created_at = COALESCE(created_at, ?), indexed_at = ? WHERE id = ?",
            (
                int(stat_result.st_size),
                int(stat_result.st_mtime_ns),
                iso_from_timestamp(stat_result.st_mtime),
                iso_from_timestamp(stat_result.st_ctime),
                now_iso(),
                row["id"],
            ),
        )

    from . import organize_service

    organize_service.derive_items(ctx.conn, ctx, _with_folder_page(ctx, item_id))
    updated = get_item_row(ctx.conn, ctx.vault_id, item_id)
    result = content_payload(ctx, updated)
    result["saved_at"] = now_iso()
    return result


# ---------------------------------------------------------------------------
# Version history
# ---------------------------------------------------------------------------
VERSIONS_DIR = "versions"
VERSIONS_KEEP = 50


def versions_root(ctx: VaultContext) -> Path:
    return ctx.root.fono_dir / VERSIONS_DIR


def _snapshot_version(ctx: VaultContext, row, raw: bytes) -> None:
    """Write the previous bytes to .fono/versions/<item>/<utc>-<hash>.md."""

    if not raw:
        return
    try:
        folder = versions_root(ctx) / row["id"]
        folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        name = f"{stamp}-{sha256_bytes(raw)[:8]}{Path(row['name']).suffix or '.md'}"
        (folder / name).write_bytes(raw)
        # Keep the newest N, so a busy night cannot fill the disk.
        existing = sorted(folder.iterdir(), key=lambda path: path.name)
        for old in existing[:-VERSIONS_KEEP]:
            old.unlink(missing_ok=True)
    except OSError:
        # History is a convenience: a read-only Vault still saves the file.
        pass


def list_versions(ctx: VaultContext, item_id: str) -> Dict[str, Any]:
    row = _file_item(ctx, item_id)
    folder = versions_root(ctx) / row["id"]
    if not folder.is_dir():
        return {"item_id": item_id, "versions": []}
    versions = []
    for path in sorted(folder.iterdir(), reverse=True):
        if not path.is_file():
            continue
        parts = path.stem.split("-", 1)
        versions.append(
            {
                "name": path.name,
                "saved_at": parts[0] if parts else "",
                "size_bytes": path.stat().st_size,
            }
        )
    return {"item_id": item_id, "versions": versions}


def read_version(ctx: VaultContext, item_id: str, name: str) -> Dict[str, Any]:
    _file_item(ctx, item_id)
    if "/" in name or "\\" in name or name.startswith("."):
        raise bad_request("invalid_version", "That version name is not valid.")
    path = versions_root(ctx) / item_id / name
    if not path.is_file():
        raise not_found("version_missing", "That version is not on disk.", name=name)
    return {
        "name": name,
        "content": path.read_text(encoding="utf-8", errors="replace"),
    }


def raw_path(ctx: VaultContext, item_id: str) -> Tuple[Path, str, int]:
    """Absolute path, MIME type and size of a file for preview or download."""

    row = _file_item(ctx, item_id)
    target = ctx.root.absolute(row["rel_path"])
    if not target.exists():
        raise not_found(
            "file_missing",
            "The file is missing on disk. Run a rescan to refresh the index.",
            rel_path=row["rel_path"],
        )
    return target, detect_mime(row["name"]) or "application/octet-stream", target.stat().st_size


def resolve_asset(ctx: VaultContext, item_id: str, rel_path: str) -> Tuple[Path, str]:
    """Resolve an asset referenced by a page, relative to that page.

    A Markdown page writes `![x](assets/logo.png)`, which the preview asks for as
    `path=assets/logo.png` on this endpoint. The path is resolved against the
    page's own folder and must stay inside the Vault.
    """

    row = get_item_row(ctx.conn, ctx.vault_id, item_id)
    base_rel = row["rel_path"] if row["kind"] == "folder" else (
        row["rel_path"].rsplit("/", 1)[0] if "/" in row["rel_path"] else ""
    )
    clean = normalize_rel_path(rel_path)
    if not clean:
        raise bad_request("asset_path_required", "An asset path is required.")
    combined = f"{base_rel}/{clean}" if base_rel else clean
    try:
        target = ctx.root.absolute(combined)
    except PathSafetyError as exc:
        raise ApiError(400, exc.code, exc.message, {"path": rel_path}) from exc
    if not target.is_file():
        raise not_found("asset_not_found", "That asset does not exist.", path=combined)
    return target, detect_mime(target.name) or "application/octet-stream"


def _with_folder_page(ctx: VaultContext, item_id: str) -> list:
    """The item, plus its folder when the item is that folder's `index.md`.

    A folder's page carries the text of its `index.md`, so saving that file has
    to refresh the folder row too.
    """

    ids = [item_id]
    row = get_item_row(ctx.conn, ctx.vault_id, item_id)
    if str(row["name"]).lower() in {"index.md", "index.markdown"} and row["parent_id"]:
        parent = ctx.conn.execute(
            "SELECT id, kind FROM items WHERE id = ?", (row["parent_id"],)
        ).fetchone()
        if parent is not None and parent["kind"] == "folder":
            ids.append(str(parent["id"]))
    return ids


def save_attachment(
    ctx: VaultContext,
    page_id: str,
    upload_name: str,
    stream,
    requested_name: Optional[str] = None,
) -> Dict[str, Any]:
    """Copy an uploaded file next to a page, inside an `assets/` folder.

    The destination rule is fixed so Markdown links stay predictable:
    `assets/<name>` beside the page (or inside the folder for a folder-backed
    page).
    """

    page = get_item_row(ctx.conn, ctx.vault_id, page_id)
    if page["kind"] == "folder":
        page_folder_rel = page["rel_path"]
        page_file_rel = f"{page['rel_path']}/index.md" if page["rel_path"] else "index.md"
    else:
        page_folder_rel = page["rel_path"].rsplit("/", 1)[0] if "/" in page["rel_path"] else ""
        page_file_rel = page["rel_path"]

    assets_rel = f"{page_folder_rel}/assets" if page_folder_rel else "assets"
    assets_abs = ctx.root.absolute(assets_rel)
    created_folder = False
    if not assets_abs.exists():
        assets_abs.mkdir(parents=False, exist_ok=False)
        created_folder = True

    candidate = validate_item_name(requested_name or upload_name or "attachment")
    final_name = ctx.root.unique_name(assets_rel, candidate)
    target = ctx.root.absolute(f"{assets_rel}/{final_name}")

    limit = ctx.settings.max_upload_bytes
    ctx.root.tmp_dir.mkdir(parents=True, exist_ok=True)
    temp = ctx.root.tmp_dir / f"{uuid.uuid4().hex}.upload"
    written = 0
    try:
        with open(temp, "wb") as handle:
            while True:
                chunk = stream.read(1024 * 256)
                if not chunk:
                    break
                written += len(chunk)
                if written > limit:
                    raise ApiError(
                        413,
                        "file_too_large",
                        f"Attachments are limited to {limit // (1024 * 1024)} MB.",
                        {"max_upload_bytes": limit},
                    )
                handle.write(chunk)
            handle.flush()
            os.fsync(handle.fileno())
        if written == 0:
            raise bad_request("empty_upload", "The uploaded file is empty.")
        os.replace(temp, target)
    except BaseException:
        for path in (temp, target):
            try:
                if path.exists():
                    path.unlink()
            except OSError:  # pragma: no cover - best effort
                pass
        if created_folder:
            try:
                assets_abs.rmdir()
            except OSError:  # pragma: no cover - best effort
                pass
        raise
    finally:
        try:
            if temp.exists():
                temp.unlink()
        except OSError:  # pragma: no cover - best effort
            pass

    rel_path = f"{assets_rel}/{final_name}"
    try:
        with transaction(ctx.conn):
            if created_folder:
                index_subtree_in_transaction(ctx.conn, ctx.root, ctx.vault_id, assets_rel)
            index_subtree_in_transaction(ctx.conn, ctx.root, ctx.vault_id, rel_path)
            created = ctx.conn.execute(
                "SELECT * FROM items WHERE vault_id = ? AND rel_path = ?",
                (ctx.vault_id, rel_path),
            ).fetchone()
            if created is None:  # pragma: no cover - defensive
                raise RuntimeError("The attachment was not indexed.")
    except BaseException:
        try:
            if target.exists():
                target.unlink()
        except OSError:  # pragma: no cover - best effort
            pass
        raise

    from . import organize_service

    organize_service.derive_items(
        ctx.conn,
        ctx,
        [str(created["id"])] + ([str(page["id"])] if created_folder else []),
    )
    markdown_path = f"assets/{final_name}"
    return {
        "item": item_payload(created),
        "markdown_path": markdown_path,
        "markdown_snippet": f"![{Path(final_name).stem}]({markdown_path})",
        "page_rel_path": page_file_rel,
        "bytes_written": written,
        "created_assets_folder": created_folder,
    }


def delete_asset(ctx: VaultContext, item_id: str) -> None:  # pragma: no cover - maintenance
    row = get_item_row(ctx.conn, ctx.vault_id, item_id)
    target = ctx.root.absolute(row["rel_path"])
    if target.exists():
        shutil.rmtree(target, ignore_errors=True)
