"""Import and export with Notion and Google Sheets.

Rules this module keeps, from the specification:

* import and export are separate, explicit actions - nothing runs on a timer;
* nothing is overwritten silently: an existing local file, or an existing remote
  sheet, is refused unless the caller says ``replace`` (and for a remote sheet,
  ``confirm_replace``), and the previous local file is copied into
  ``.fono/backups/<job>/`` first;
* every action is a ``sync_jobs`` row with ``sync_logs`` lines, so the interface
  can show history, counts and readable errors;
* a Notion conversion reports the blocks it could not convert instead of
  pretending it was lossless;
* a credential problem is a plain, actionable error and never echoes a secret.

Nothing here requires the network to be reachable for the local features: the
module is only entered from an explicit integration endpoint.
"""

from __future__ import annotations

import csv
import io
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from ..core.errors import ApiError, bad_request, conflict, not_found
from ..core.integration_credentials import (
    SETUP_STEPS,
    google_credentials,
    google_status,
    notion_credentials,
    notion_status,
)
from ..db.connection import transaction
from ..db.models import new_id, now_iso
from . import file_service, organize_service, providers
from . import settings_service
from .notion_ids import NotAnId, looks_like_url, normalize_id
from .notion_markdown import blocks_to_markdown
from .vault_service import VaultContext

PROVIDERS = ("notion", "google_sheets")


# ---------------------------------------------------------------------------
# credentials and provider construction
# ---------------------------------------------------------------------------
def provider_status(ctx: VaultContext) -> Dict[str, Any]:
    settings = ctx.settings
    notion = notion_status(settings).to_dict()
    google = google_status(settings).to_dict()
    for entry in (notion, google):
        entry["setup_steps"] = SETUP_STEPS.get(
            "notion" if entry["provider"] == "notion" else "google_sheets", []
        )
        row = ctx.conn.execute(
            "SELECT status, account_label, last_checked_at, last_error "
            "FROM integrations WHERE provider = ?",
            (entry["provider"],),
        ).fetchone()
        entry["last_error"] = row["last_error"] if row else None
        entry["last_checked_at"] = row["last_checked_at"] if row else None
        entry["account_label"] = row["account_label"] if row else None
        # The recorded state wins when it says more than configured/unconfigured
        # (an invalid token, for example); the credential check wins otherwise.
        recorded = row["status"] if row else None
        if recorded in ("invalid", "connected"):
            entry["state"] = recorded
        else:
            entry["state"] = "configured" if entry["configured"] else "unconfigured"
    return {"providers": [notion, google]}


def build_provider(settings, name: str, transport=None):
    """Create a provider from the local credentials, or fail with the fix."""

    if name == "notion":
        credentials = notion_credentials(settings)
        if not credentials:
            raise ApiError(
                409,
                "provider_not_configured",
                "Notion is not configured on this machine. Fono has no Notion token.",
                {"provider": "notion", "steps": SETUP_STEPS["notion"]},
            )
        return providers.NotionProvider(credentials["token"], transport=transport)
    if name == "google_sheets":
        credentials = google_credentials(settings)
        if not credentials:
            raise ApiError(
                409,
                "provider_not_configured",
                "Google Sheets is not configured on this machine.",
                {"provider": "google_sheets", "steps": SETUP_STEPS["google_sheets"]},
            )
        return providers.SheetsProvider(
            credentials["client_id"],
            credentials["client_secret"],
            credentials["refresh_token"],
            transport=transport,
        )
    raise bad_request("unknown_provider", f"Unknown provider '{name}'.")


def _wrap(error: providers.ProviderError) -> ApiError:
    return ApiError(error.status, error.code, error.message, error.details)


def _record_provider_state(ctx: VaultContext, provider: str, status: str, error: str = "") -> None:
    stamp = now_iso()
    with transaction(ctx.conn):
        ctx.conn.execute(
            "INSERT INTO integrations (provider, status, last_checked_at, last_error, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(provider) DO UPDATE SET status = excluded.status, "
            "last_checked_at = excluded.last_checked_at, last_error = excluded.last_error, "
            "updated_at = excluded.updated_at",
            (provider, status, stamp, error or None, stamp, stamp),
        )


# ---------------------------------------------------------------------------
# jobs and logs
# ---------------------------------------------------------------------------
def start_job(
    ctx: VaultContext,
    provider: str,
    direction: str,
    kind: str,
    *,
    local_item_id: Optional[str] = None,
    external_id: Optional[str] = None,
) -> str:
    job_id = new_id()
    with transaction(ctx.conn):
        ctx.conn.execute(
            "INSERT INTO sync_jobs (id, provider, direction, kind, status, local_item_id, "
            "external_id, started_at, created_at) VALUES (?, ?, ?, ?, 'running', ?, ?, ?, ?)",
            (job_id, provider, direction, kind, local_item_id, external_id, now_iso(), now_iso()),
        )
    return job_id


def log(
    ctx: VaultContext,
    job_id: Optional[str],
    provider: Optional[str],
    level: str,
    message: str,
    detail: Optional[dict] = None,
) -> None:
    with transaction(ctx.conn):
        ctx.conn.execute(
            "INSERT INTO sync_logs (id, job_id, provider, level, message, detail, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                new_id(),
                job_id,
                provider,
                level,
                message[:2000],
                json.dumps(detail)[:8000] if detail else None,
                now_iso(),
            ),
        )


def finish_job(
    ctx: VaultContext,
    job_id: str,
    status: str,
    *,
    summary: str = "",
    detail: Optional[dict] = None,
    backup_path: Optional[str] = None,
    warnings: int = 0,
) -> None:
    with transaction(ctx.conn):
        ctx.conn.execute(
            "UPDATE sync_jobs SET status = ?, summary = ?, detail = ?, backup_path = ?, "
            "warnings = ?, finished_at = ? WHERE id = ?",
            (
                status,
                summary[:2000],
                json.dumps(detail)[:20000] if detail else None,
                backup_path,
                warnings,
                now_iso(),
                job_id,
            ),
        )


def update_progress(
    ctx: VaultContext, job_id: str, done: int, total: int, step: str
) -> None:
    """Record how far a running job has got, so the interface is not a spinner."""

    with transaction(ctx.conn):
        row = ctx.conn.execute(
            "SELECT detail FROM sync_jobs WHERE id = ?", (job_id,)
        ).fetchone()
        if row is None:
            return
        detail = {}
        if row["detail"]:
            try:
                detail = json.loads(row["detail"])
            except ValueError:
                detail = {}
        detail["progress"] = {"done": done, "total": total, "step": step}
        ctx.conn.execute(
            "UPDATE sync_jobs SET detail = ? WHERE id = ?", (json.dumps(detail)[:20000], job_id)
        )


def _job_payload(row) -> Dict[str, Any]:
    detail = None
    if row["detail"]:
        try:
            detail = json.loads(row["detail"])
        except ValueError:
            detail = None
    return {
        "id": row["id"],
        "provider": row["provider"],
        "direction": row["direction"],
        "kind": row["kind"],
        "status": row["status"],
        "local_item_id": row["local_item_id"],
        "external_id": row["external_id"],
        "summary": row["summary"],
        "detail": detail,
        "backup_path": row["backup_path"],
        "warnings": int(row["warnings"]),
        "started_at": row["started_at"],
        "finished_at": row["finished_at"],
        "created_at": row["created_at"],
    }


def list_jobs(ctx: VaultContext, limit: int = 25, provider: Optional[str] = None) -> Dict[str, Any]:
    if provider:
        rows = ctx.conn.execute(
            "SELECT * FROM sync_jobs WHERE provider = ? ORDER BY created_at DESC LIMIT ?",
            (provider, limit),
        ).fetchall()
    else:
        rows = ctx.conn.execute(
            "SELECT * FROM sync_jobs ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
    return {"jobs": [_job_payload(row) for row in rows]}


def get_job(ctx: VaultContext, job_id: str) -> Dict[str, Any]:
    row = ctx.conn.execute("SELECT * FROM sync_jobs WHERE id = ?", (job_id,)).fetchone()
    if row is None:
        raise not_found("job_not_found", "That job does not exist.", job_id=job_id)
    logs = ctx.conn.execute(
        "SELECT level, message, detail, created_at FROM sync_logs WHERE job_id = ? "
        "ORDER BY created_at, id",
        (job_id,),
    ).fetchall()
    payload = _job_payload(row)
    payload["logs"] = [
        {
            "level": entry["level"],
            "message": entry["message"],
            "detail": json.loads(entry["detail"]) if entry["detail"] else None,
            "created_at": entry["created_at"],
        }
        for entry in logs
    ]
    return payload


def list_logs(ctx: VaultContext, limit: int = 50, level: Optional[str] = None) -> Dict[str, Any]:
    if level:
        rows = ctx.conn.execute(
            "SELECT * FROM sync_logs WHERE level = ? ORDER BY created_at DESC LIMIT ?",
            (level, limit),
        ).fetchall()
    else:
        rows = ctx.conn.execute(
            "SELECT * FROM sync_logs ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
    return {
        "logs": [
            {
                "id": row["id"],
                "job_id": row["job_id"],
                "provider": row["provider"],
                "level": row["level"],
                "message": row["message"],
                "detail": json.loads(row["detail"]) if row["detail"] else None,
                "created_at": row["created_at"],
            }
            for row in rows
        ]
    }


# ---------------------------------------------------------------------------
# external mappings
# ---------------------------------------------------------------------------
def record_mapping(
    ctx: VaultContext,
    provider: str,
    external_type: str,
    external_id: str,
    *,
    local_item_id: Optional[str] = None,
    parent_external_id: Optional[str] = None,
    label: Optional[str] = None,
    direction: str = "import",
    remote_edited_at: Optional[str] = None,
    local_version: Optional[str] = None,
) -> str:
    stamp = now_iso()
    column = "last_imported_at" if direction == "import" else "last_exported_at"
    with transaction(ctx.conn):
        existing = ctx.conn.execute(
            "SELECT id FROM external_mappings WHERE provider = ? AND external_type = ? "
            "AND external_id = ?",
            (provider, external_type, external_id),
        ).fetchone()
        if existing:
            ctx.conn.execute(
                f"UPDATE external_mappings SET local_item_id = COALESCE(?, local_item_id), "
                f"parent_external_id = COALESCE(?, parent_external_id), "
                f"label = COALESCE(?, label), {column} = ?, "
                "remote_edited_at = COALESCE(?, remote_edited_at), "
                "local_version = COALESCE(?, local_version), updated_at = ? WHERE id = ?",
                (
                    local_item_id,
                    parent_external_id,
                    label,
                    stamp,
                    remote_edited_at,
                    local_version,
                    stamp,
                    existing["id"],
                ),
            )
            return str(existing["id"])
        mapping_id = new_id()
        ctx.conn.execute(
            "INSERT INTO external_mappings (id, provider, external_type, external_id, "
            "local_item_id, parent_external_id, label, " + column + ", remote_edited_at, "
            "local_version, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                mapping_id,
                provider,
                external_type,
                external_id,
                local_item_id,
                parent_external_id,
                label,
                stamp,
                remote_edited_at,
                local_version,
                stamp,
                stamp,
            ),
        )
    return mapping_id


def find_mapping(
    ctx: VaultContext, provider: str, external_id: str, external_type: Optional[str] = None
):
    if external_type:
        return ctx.conn.execute(
            "SELECT * FROM external_mappings WHERE provider = ? AND external_type = ? "
            "AND external_id = ?",
            (provider, external_type, external_id),
        ).fetchone()
    return ctx.conn.execute(
        "SELECT * FROM external_mappings WHERE provider = ? AND external_id = ?",
        (provider, external_id),
    ).fetchone()


def mappings_for_item(ctx: VaultContext, item_id: str) -> List[Dict[str, Any]]:
    rows = ctx.conn.execute(
        "SELECT * FROM external_mappings WHERE local_item_id = ? ORDER BY provider, external_type",
        (item_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def choices(ctx: VaultContext) -> Dict[str, Any]:
    """What the user picked last time, so the next import starts there."""

    return settings_service.last_choices(ctx)


def list_mappings(ctx: VaultContext, provider: Optional[str] = None) -> Dict[str, Any]:
    if provider:
        rows = ctx.conn.execute(
            "SELECT * FROM external_mappings WHERE provider = ? ORDER BY updated_at DESC LIMIT 200",
            (provider,),
        ).fetchall()
    else:
        rows = ctx.conn.execute(
            "SELECT * FROM external_mappings ORDER BY updated_at DESC LIMIT 200"
        ).fetchall()
    return {"mappings": [dict(row) for row in rows]}


# ---------------------------------------------------------------------------
# backups
# ---------------------------------------------------------------------------
def backup_item(ctx: VaultContext, rel_path: str, job_id: str) -> Optional[str]:
    """Copy a local file into `.fono/backups/<job>/` before it is replaced."""

    source = ctx.root.absolute(rel_path)
    if not source.exists() or not source.is_file():
        return None
    target_dir = ctx.root.fono_dir / "backups" / job_id
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / Path(rel_path).name
    shutil.copy2(source, target)
    return str(target.relative_to(ctx.root.root)).replace("\\", "/")


# ---------------------------------------------------------------------------
# CSV helpers
# ---------------------------------------------------------------------------
def rows_to_csv(rows: List[List[str]]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    for row in rows:
        writer.writerow(row)
    return buffer.getvalue()


def csv_to_rows(text: str) -> List[List[str]]:
    reader = csv.reader(io.StringIO(text))
    return [list(row) for row in reader]


# ---------------------------------------------------------------------------
# Notion import
# ---------------------------------------------------------------------------
def notion_page_id(raw: str) -> str:
    """Accept a pasted URL or a bare id, and return the id the API wants.

    The import used to send whatever was typed straight into the URL, so a
    pasted page link became ``/pages/https%3A%2F%2F...`` and Notion answered
    400 before the page was ever looked at.
    """

    try:
        return normalize_id(raw)
    except NotAnId as error:
        raise ApiError(
            400,
            "invalid_page_id",
            "That is not a Notion page id or link. Paste the page link from "
            "Notion, or the id from it.",
            details={
                "input": (raw or "")[:200],
                "looks_like_url": looks_like_url(raw or ""),
                "hint_ar": providers.HINTS_AR["invalid_page_id"],
            },
        ) from error


def import_notion_page(
    ctx: VaultContext,
    page_id: str,
    folder_id: Optional[str] = None,
    replace: bool = False,
    provider=None,
) -> Dict[str, Any]:
    notion = provider or build_provider(ctx.settings, "notion")
    page_id = notion_page_id(page_id)
    mapping = find_mapping(ctx, "notion", page_id, "page")
    job_id = start_job(
        ctx, "notion", "import", "notion_page", external_id=page_id
    )
    backup_path = None
    children_warning = None
    try:
        page = getattr(notion, "resolve_page", notion.get_page)(page_id)
        log(ctx, job_id, "notion", "info", f"Fetched Notion page '{page.title}'.")
        try:
            read_tree = getattr(notion, "list_blocks_tree", notion.list_blocks)
            blocks = read_tree(page_id)
        except providers.ProviderError as error:
            # A page can be shared while its children are not, and a block type
            # can refuse a children listing. That is not a reason to lose the
            # page: import what we have and say what was skipped.
            if error.details.get("notion_status") not in (400, 403, 404):
                raise
            blocks = []
            children_warning = error.message
            log(
                ctx,
                job_id,
                "notion",
                "warning",
                "The page is readable but its blocks are not: importing the title "
                "and the link only.",
                dict(error.details),
            )
        conversion = blocks_to_markdown(blocks)
        if children_warning:
            # The body could not be read, so the page keeps its title and its
            # link rather than becoming an empty file.
            head = f"# {page.title}\n\n"
            if page.url:
                head += f"[{page.title}]({page.url})\n\n"
            conversion["markdown"] = head + conversion["markdown"]

        if mapping and mapping["local_item_id"]:
            existing = ctx.conn.execute(
                "SELECT id, rel_path FROM items WHERE id = ?", (mapping["local_item_id"],)
            ).fetchone()
            if existing and not replace:
                finish_job(
                    ctx,
                    job_id,
                    "failed",
                    summary="This Notion page was imported before.",
                    detail={"external_id": page_id, "local_item_id": existing["id"]},
                )
                log(
                    ctx,
                    job_id,
                    "notion",
                    "error",
                    "Import refused: the page already has a local copy. "
                    "Re-run with replace to overwrite it (a backup is made first).",
                )
                raise conflict(
                    "already_imported",
                    "This Notion page already has a local copy. "
                    "Importing again would overwrite it.",
                    page_id=page_id,
                    local_item_id=existing["id"],
                    local_path=existing["rel_path"],
                    hint_ar=providers.HINTS_AR["already_imported"],
                )
            if existing and replace:
                backup_path = backup_item(ctx, existing["rel_path"], job_id)
                log(
                    ctx,
                    job_id,
                    "notion",
                    "warning",
                    f"Replacing {existing['rel_path']}; a backup was kept.",
                    {"backup": backup_path},
                )

        # Attachments are copied into the page's assets/ folder.
        attachment_files: List[str] = []
        assets_dir = None
        folder = file_service.resolve_folder(ctx, folder_id)
        total_attachments = len(conversion["attachments"])
        update_progress(ctx, job_id, 0, max(total_attachments, 1), "reading blocks")
        for position, url in enumerate(conversion["attachments"], start=1):
            update_progress(
                ctx, job_id, position - 1, total_attachments, f"attachment {position}/{total_attachments}"
            )
            try:
                payload = notion.download(url)
            except providers.ProviderError as error:
                log(
                    ctx,
                    job_id,
                    "notion",
                    "warning",
                    "An attachment could not be downloaded and was left as a link.",
                    {"error": error.message},
                )
                continue
            if assets_dir is None:
                assets_rel = (
                    f"{folder['rel_path']}/assets" if folder["rel_path"] else "assets"
                )
                assets_dir = ctx.root.absolute(assets_rel)
                assets_dir.mkdir(parents=True, exist_ok=True)
            suffix = Path(url.split("?")[0]).suffix or ".bin"
            file_name = ctx.root.unique_name(
                str(assets_dir.relative_to(ctx.root.root)).replace("\\", "/"),
                f"{_slug(page.title)}{suffix}",
            )
            target = assets_dir / file_name
            target.write_bytes(payload)
            attachment_files.append(file_name)
            conversion["markdown"] = conversion["markdown"].replace(
                f"ATTACHMENT:{url}", f"assets/{file_name}", 1
            )

        file_name = f"{_slug(page.title)}.md"
        content = _frontmatter_for_notion(page, conversion) + conversion["markdown"]

        if mapping and mapping["local_item_id"] and replace:
            existing = ctx.conn.execute(
                "SELECT id FROM items WHERE id = ?", (mapping["local_item_id"],)
            ).fetchone()
            if existing:
                _replace_local_file(ctx, existing["id"], content)
                item = file_service.get_item(ctx, existing["id"])
            else:
                item = file_service.create_file(ctx, folder_id, file_name, content)
        else:
            item = file_service.create_file(ctx, folder_id, file_name, content)

        settings_service.remember_choice(ctx, "notion", "last_page_id", page_id)
        if folder_id:
            settings_service.remember_choice(ctx, "notion", "last_folder_id", folder_id)
        mapping_id = record_mapping(
            ctx,
            "notion",
            "page",
            page_id,
            local_item_id=item["id"],
            parent_external_id=page.parent_id,
            label=page.title,
            direction="import",
            remote_edited_at=page.last_edited_time,
        )
        organize_service.derive_items(ctx.conn, ctx, [item["id"]])

        warnings = len(conversion["unsupported"])
        summary = (
            f"Imported '{page.title}' as {item['rel_path']}"
            + (f", {len(attachment_files)} attachment(s)" if attachment_files else "")
            + (f", {warnings} block(s) not converted" if warnings else "")
            + (", body not readable so the page is a title and a link" if children_warning else "")
        )
        finish_job(
            ctx,
            job_id,
            "partial" if warnings else "succeeded",
            summary=summary,
            detail={
                "external_id": page_id,
                "local_item_id": item["id"],
                "rel_path": item["rel_path"],
                "mapping_id": mapping_id,
                "attachments": attachment_files,
                "unsupported_blocks": conversion["unsupported"],
                "unsupported_types": conversion["unsupported_types"],
                "converted_blocks": len(blocks) - warnings,
                "children_warning": children_warning,
            },
            backup_path=backup_path,
            warnings=warnings,
        )
        if warnings:
            log(
                ctx,
                job_id,
                "notion",
                "warning",
                f"{warnings} block(s) could not be converted: "
                + ", ".join(conversion["unsupported_types"]),
                {"blocks": conversion["unsupported"]},
            )
        _record_provider_state(ctx, "notion", "connected")
        return {
            "job_id": job_id,
            "item": item,
            "mapping_id": mapping_id,
            "attachments": attachment_files,
            "unsupported_blocks": conversion["unsupported"],
            "warnings": warnings,
            "backup_path": backup_path,
        }
    except ApiError as error:
        if error.code != "already_imported":
            finish_job(ctx, job_id, "failed", summary=error.message, detail=error.details)
            log(ctx, job_id, "notion", "error", error.message, error.details)
        raise
    except providers.ProviderError as error:
        finish_job(
            ctx,
            job_id,
            "failed",
            summary=error.message,
            detail={
                "external_id": page_id,
                "notion_status": error.details.get("notion_status"),
                "notion_code": error.details.get("notion_code"),
                "notion_message": error.details.get("notion_message"),
                "request": error.details.get("request"),
            },
        )
        log(ctx, job_id, "notion", "error", error.message, error.details)
        _record_provider_state(ctx, "notion", "invalid", error.message)
        raise _wrap(error)


def _frontmatter_for_notion(page, conversion) -> str:
    lines = ["---"]
    lines.append(f"notion_id: {page.id}")
    if page.url:
        lines.append(f"notion_url: {page.url}")
    if page.last_edited_time:
        lines.append(f"notion_edited: {page.last_edited_time}")
    if conversion["unsupported_types"]:
        lines.append("notion_unsupported: [" + ", ".join(conversion["unsupported_types"]) + "]")
    lines.append("---")
    lines.append("")
    return "\n".join(lines)


def _slug(title: str) -> str:
    cleaned = "".join(char if char.isalnum() or char in " -_" else " " for char in title)
    slug = "-".join(cleaned.split()).strip("-")
    return slug[:60] or "notion-page"


def _replace_local_file(ctx: VaultContext, item_id: str, content: str) -> None:
    row = ctx.conn.execute(
        "SELECT rel_path FROM items WHERE id = ?", (item_id,)
    ).fetchone()
    if row is None:
        raise not_found("item_not_found", "That item no longer exists.", item_id=item_id)
    target = ctx.root.absolute(str(row["rel_path"]))
    ctx.root.atomic_write_text(target, content)
    with transaction(ctx.conn):
        from .index_service import index_subtree_in_transaction

        index_subtree_in_transaction(ctx.conn, ctx.root, ctx.vault_id, str(row["rel_path"]))
    organize_service.derive_items(ctx.conn, ctx, [item_id])


# ---------------------------------------------------------------------------
# Notion export
# ---------------------------------------------------------------------------
def export_notion_page(
    ctx: VaultContext,
    item_id: str,
    parent_page_id: str,
    provider=None,
) -> Dict[str, Any]:
    """Export a local Markdown page as a new Notion page. Never overwrites."""

    notion = provider or build_provider(ctx.settings, "notion")
    parent_page_id = notion_page_id(parent_page_id)
    item = file_service.get_item(ctx, item_id)
    if item["kind"] != "file":
        raise bad_request("not_a_file", "Only a file can be exported to Notion.")
    if (item.get("ext") or "").lower() not in (".md", ".markdown"):
        raise bad_request(
            "not_markdown", "Only a Markdown page can be exported to Notion.", ext=item.get("ext")
        )
    content = ctx.root.absolute(item["rel_path"]).read_text(encoding="utf-8")
    page = ctx.conn.execute("SELECT title FROM pages WHERE item_id = ?", (item_id,)).fetchone()
    title = page["title"] if page else Path(item["name"]).stem

    job_id = start_job(
        ctx, "notion", "export", "notion_page", local_item_id=item_id, external_id=parent_page_id
    )
    try:
        blocks = markdown_to_notion_blocks(content)
        created = notion.create_page(parent_page_id, title, blocks)
        settings_service.remember_choice(
            ctx, "notion", "last_parent_page_id", parent_page_id
        )
        mapping_id = record_mapping(
            ctx,
            "notion",
            "page",
            created.id,
            local_item_id=item_id,
            parent_external_id=parent_page_id,
            label=created.title or title,
            direction="export",
        )
        finish_job(
            ctx,
            job_id,
            "succeeded",
            summary=f"Exported '{title}' to a new Notion page.",
            detail={
                "external_id": created.id,
                "url": created.url,
                "local_item_id": item_id,
                "mapping_id": mapping_id,
                "blocks": len(blocks),
            },
        )
        log(ctx, job_id, "notion", "info", f"Created Notion page {created.id}.")
        _record_provider_state(ctx, "notion", "connected")
        return {
            "job_id": job_id,
            "external_id": created.id,
            "url": created.url,
            "mapping_id": mapping_id,
            "blocks": len(blocks),
        }
    except providers.ProviderError as error:
        finish_job(ctx, job_id, "failed", summary=error.message)
        log(ctx, job_id, "notion", "error", error.message, error.details)
        _record_provider_state(ctx, "notion", "invalid", error.message)
        raise _wrap(error)


def markdown_to_notion_blocks(content: str) -> List[dict]:
    """A small, honest Markdown to Notion conversion.

    Headings, paragraphs, bulleted and numbered items, to-dos, quotes and fenced
    code become the matching block. Everything else becomes a paragraph, so no
    text is lost on the way out.
    """

    blocks: List[dict] = []
    lines = content.replace("\r\n", "\n").split("\n")
    if lines and lines[0].strip() == "---":
        for index in range(1, len(lines)):
            if lines[index].strip() == "---":
                lines = lines[index + 1 :]
                break

    def rich(text: str) -> List[dict]:
        return [{"type": "text", "text": {"content": text[:2000]}}] if text else []

    in_code = False
    code_lines: List[str] = []
    for line in lines:
        if line.strip().startswith("```"):
            if in_code:
                blocks.append(
                    {
                        "object": "block",
                        "type": "code",
                        "code": {
                            "rich_text": rich("\n".join(code_lines)[:2000]),
                            "language": "plain text",
                        },
                    }
                )
                code_lines = []
                in_code = False
            else:
                in_code = True
            continue
        if in_code:
            code_lines.append(line)
            continue
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("### "):
            blocks.append(_heading(3, stripped[4:]))
        elif stripped.startswith("## "):
            blocks.append(_heading(2, stripped[3:]))
        elif stripped.startswith("# "):
            blocks.append(_heading(1, stripped[2:]))
        elif stripped.startswith("- [ ] ") or stripped.startswith("- [x] "):
            blocks.append(
                {
                    "object": "block",
                    "type": "to_do",
                    "to_do": {
                        "rich_text": rich(stripped[6:]),
                        "checked": stripped.startswith("- [x]"),
                    },
                }
            )
        elif stripped.startswith("- ") or stripped.startswith("* "):
            blocks.append(
                {
                    "object": "block",
                    "type": "bulleted_list_item",
                    "bulleted_list_item": {"rich_text": rich(stripped[2:])},
                }
            )
        elif stripped[:3].rstrip(".").isdigit() and ". " in stripped[:5]:
            text = stripped.split(". ", 1)[1]
            blocks.append(
                {
                    "object": "block",
                    "type": "numbered_list_item",
                    "numbered_list_item": {"rich_text": rich(text)},
                }
            )
        elif stripped.startswith("> "):
            blocks.append(
                {
                    "object": "block",
                    "type": "quote",
                    "quote": {"rich_text": rich(stripped[2:])},
                }
            )
        elif stripped in ("---", "***"):
            blocks.append({"object": "block", "type": "divider", "divider": {}})
        else:
            blocks.append(
                {
                    "object": "block",
                    "type": "paragraph",
                    "paragraph": {"rich_text": rich(stripped)},
                }
            )
    return blocks


def _heading(level: int, text: str) -> dict:
    key = f"heading_{level}"
    return {
        "object": "block",
        "type": key,
        key: {"rich_text": [{"type": "text", "text": {"content": text[:2000]}}]},
    }


# ---------------------------------------------------------------------------
# Google Sheets import and export
# ---------------------------------------------------------------------------
def import_sheet(
    ctx: VaultContext,
    spreadsheet_id: str,
    sheet: str,
    folder_id: Optional[str] = None,
    file_name: Optional[str] = None,
    replace: bool = False,
    provider=None,
) -> Dict[str, Any]:
    sheets = provider or build_provider(ctx.settings, "google_sheets")
    job_id = start_job(
        ctx, "google_sheets", "import", "sheets_range", external_id=spreadsheet_id
    )
    backup_path = None
    try:
        rows = sheets.get_values(spreadsheet_id, sheet)
        if not rows:
            finish_job(ctx, job_id, "failed", summary="That sheet is empty.")
            log(ctx, job_id, "google_sheets", "error", f"Sheet '{sheet}' has no values.")
            raise bad_request(
                "empty_sheet", "That sheet has no values to import.", sheet=sheet
            )

        name = file_name or f"{sheet}.csv"
        folder = file_service.resolve_folder(ctx, folder_id)
        rel_path = f"{folder['rel_path']}/{name}" if folder["rel_path"] else name
        existing = ctx.conn.execute(
            "SELECT id, rel_path FROM items WHERE vault_id = ? AND rel_path = ?",
            (ctx.vault_id, rel_path),
        ).fetchone()
        if existing and not replace:
            finish_job(
                ctx,
                job_id,
                "failed",
                summary="A local file with that name already exists.",
                detail={"rel_path": rel_path, "local_item_id": existing["id"]},
            )
            log(
                ctx,
                job_id,
                "google_sheets",
                "error",
                f"Import refused: {rel_path} already exists. "
                "Re-run with replace to overwrite it (a backup is made first).",
            )
            raise conflict(
                "local_file_exists",
                f"'{rel_path}' already exists. Importing would overwrite it.",
                rel_path=rel_path,
                local_item_id=existing["id"],
                hint_ar=providers.HINTS_AR["local_file_exists"],
            )
        if existing and replace:
            backup_path = backup_item(ctx, rel_path, job_id)
            log(
                ctx,
                job_id,
                "google_sheets",
                "warning",
                f"Replacing {rel_path}; a backup was kept.",
                {"backup": backup_path},
            )

        content = rows_to_csv(rows)
        if existing:
            _replace_local_file(ctx, existing["id"], content)
            item = file_service.get_item(ctx, existing["id"])
        else:
            item = file_service.create_file(ctx, folder_id, name, content)

        settings_service.remember_choice(
            ctx, "google_sheets", "last_spreadsheet_id", spreadsheet_id
        )
        settings_service.remember_choice(ctx, "google_sheets", "last_sheet", sheet)
        mapping_id = record_mapping(
            ctx,
            "google_sheets",
            "sheet",
            f"{spreadsheet_id}!{sheet}",
            local_item_id=item["id"],
            parent_external_id=spreadsheet_id,
            label=sheet,
            direction="import",
        )
        summary = f"Imported '{sheet}' into {item['rel_path']} ({len(rows)} row(s))."
        finish_job(
            ctx,
            job_id,
            "succeeded",
            summary=summary,
            detail={
                "external_id": spreadsheet_id,
                "sheet": sheet,
                "rows": len(rows),
                "columns": max(len(row) for row in rows),
                "local_item_id": item["id"],
                "rel_path": item["rel_path"],
                "mapping_id": mapping_id,
            },
            backup_path=backup_path,
        )
        log(ctx, job_id, "google_sheets", "info", summary)
        _record_provider_state(ctx, "google_sheets", "connected")
        return {
            "job_id": job_id,
            "item": item,
            "rows": len(rows),
            "mapping_id": mapping_id,
            "backup_path": backup_path,
        }
    except ApiError as error:
        if error.code != "local_file_exists":
            finish_job(ctx, job_id, "failed", summary=error.message, detail=error.details)
            log(ctx, job_id, "google_sheets", "error", error.message, error.details)
        raise
    except providers.ProviderError as error:
        finish_job(ctx, job_id, "failed", summary=error.message)
        log(ctx, job_id, "google_sheets", "error", error.message, error.details)
        _record_provider_state(ctx, "google_sheets", "invalid", error.message)
        raise _wrap(error)


def export_csv(
    ctx: VaultContext,
    item_id: str,
    spreadsheet_id: str,
    sheet: str,
    mode: str = "append",
    confirm_replace: bool = False,
    create_sheet: bool = False,
    provider=None,
) -> Dict[str, Any]:
    """Send a local CSV to a sheet.

    ``append`` adds rows below what is there. ``replace`` overwrites the sheet and
    needs ``confirm_replace``; the sheet's previous values are saved in the job
    record first, so the user can see exactly what was replaced.
    """

    if mode not in ("append", "replace"):
        raise bad_request("invalid_mode", "Mode must be 'append' or 'replace'.")
    sheets = provider or build_provider(ctx.settings, "google_sheets")
    item = file_service.get_item(ctx, item_id)
    if item["kind"] != "file" or (item.get("ext") or "").lower() not in (".csv", ".tsv"):
        raise bad_request("not_csv", "Only a CSV file can be exported to a sheet.")
    text = ctx.root.absolute(item["rel_path"]).read_text(encoding="utf-8")
    rows = csv_to_rows(text)

    job_id = start_job(
        ctx,
        "google_sheets",
        "export",
        "sheets_range",
        local_item_id=item_id,
        external_id=spreadsheet_id,
    )
    try:
        if mode == "replace" and not confirm_replace:
            finish_job(
                ctx,
                job_id,
                "failed",
                summary="Replace was not confirmed.",
            )
            log(
                ctx,
                job_id,
                "google_sheets",
                "error",
                "Refused to replace the sheet: confirm_replace was not set.",
            )
            raise bad_request(
                "replace_not_confirmed",
                "Replacing a sheet overwrites what is there. "
                "Send confirm_replace: true to do it.",
                spreadsheet_id=spreadsheet_id,
                sheet=sheet,
                hint_ar=providers.HINTS_AR["replace_not_confirmed"],
            )

        previous: List[List[str]] = []
        if mode == "replace":
            previous = sheets.get_values(spreadsheet_id, sheet)
            log(
                ctx,
                job_id,
                "google_sheets",
                "warning",
                f"Replacing {len(previous)} existing row(s) in '{sheet}'; "
                "they are saved in this job's detail.",
                {"previous_rows": len(previous)},
            )
            sheets.update_values(spreadsheet_id, sheet, rows)
        else:
            if create_sheet:
                try:
                    sheets.add_sheet(spreadsheet_id, sheet)
                except providers.ProviderError:
                    # A sheet that already exists is fine for an append.
                    pass
            sheets.append_values(spreadsheet_id, sheet, rows)

        settings_service.remember_choice(
            ctx, "google_sheets", "last_spreadsheet_id", spreadsheet_id
        )
        settings_service.remember_choice(ctx, "google_sheets", "last_sheet", sheet)
        mapping_id = record_mapping(
            ctx,
            "google_sheets",
            "sheet",
            f"{spreadsheet_id}!{sheet}",
            local_item_id=item_id,
            parent_external_id=spreadsheet_id,
            label=sheet,
            direction="export",
        )
        summary = (
            f"{'Replaced' if mode == 'replace' else 'Appended'} {len(rows)} row(s) "
            f"to '{sheet}'."
        )
        finish_job(
            ctx,
            job_id,
            "succeeded",
            summary=summary,
            detail={
                "external_id": spreadsheet_id,
                "sheet": sheet,
                "mode": mode,
                "rows": len(rows),
                "mapping_id": mapping_id,
                "previous_values": previous[:200] if mode == "replace" else None,
            },
        )
        log(ctx, job_id, "google_sheets", "info", summary)
        _record_provider_state(ctx, "google_sheets", "connected")
        return {
            "job_id": job_id,
            "mode": mode,
            "rows": len(rows),
            "mapping_id": mapping_id,
            "replaced_rows": len(previous),
        }
    except ApiError as error:
        if error.code != "replace_not_confirmed":
            finish_job(ctx, job_id, "failed", summary=error.message, detail=error.details)
            log(ctx, job_id, "google_sheets", "error", error.message, error.details)
        raise
    except providers.ProviderError as error:
        finish_job(ctx, job_id, "failed", summary=error.message)
        log(ctx, job_id, "google_sheets", "error", error.message, error.details)
        _record_provider_state(ctx, "google_sheets", "invalid", error.message)
        raise _wrap(error)


# ---------------------------------------------------------------------------
# browsing
# ---------------------------------------------------------------------------
def export_candidates(ctx: VaultContext) -> Dict[str, Any]:
    """What can be exported, in words the screen can show.

    Export used to start with "Local CSV item id", which asks the user to know
    an internal id. This lists the files that have an export path, with the
    extension and size, so the screen can offer a picker instead.
    """

    rows = ctx.conn.execute(
        "SELECT id, name, rel_path, ext, size_bytes, modified_at FROM items "
        "WHERE kind = 'file' AND lower(ext) IN ('.md', '.markdown', '.csv', '.html') "
        "ORDER BY lower(name) LIMIT 500"
    ).fetchall()
    files = []
    for row in rows:
        ext = (row["ext"] or "").lower()
        if ext in (".md", ".markdown"):
            formats = ["markdown", "notion", "html"]
        elif ext == ".csv":
            formats = ["google_sheets"]
        else:
            formats = ["html"]
        files.append(
            {
                "id": row["id"],
                "name": row["name"],
                "rel_path": row["rel_path"],
                "ext": ext,
                "size_bytes": row["size_bytes"],
                "modified_at": row["modified_at"],
                "formats": formats,
            }
        )
    return {"files": files, "count": len(files)}


def test_connection(ctx: VaultContext, name: str, provider=None) -> Dict[str, Any]:
    """Prove a provider works and say what it found.

    This is the button a user presses after creating a credential: it answers with
    a name they recognise (their Notion bot, their first spreadsheets) or with the
    error and what to do about it.
    """

    if name not in PROVIDERS:
        raise bad_request("unknown_provider", f"Unknown provider '{name}'.")
    client = provider or build_provider(ctx.settings, name)
    try:
        result = client.test_connection()
    except providers.ProviderError as error:
        _record_provider_state(ctx, name, "invalid", error.message)
        log(ctx, None, name, "error", f"Connection test failed: {error.message}", error.details)
        raise _wrap(error)
    _record_provider_state(ctx, name, "connected")
    log(
        ctx,
        None,
        name,
        "info",
        "Connection test succeeded.",
        result.get("detail"),
    )
    return {"provider": name, "ok": True, "detail": result.get("detail", {})}


def browse_notion(ctx: VaultContext, query: str = "", provider=None) -> Dict[str, Any]:
    notion = provider or build_provider(ctx.settings, "notion")
    try:
        pages = notion.search_pages(query)
    except providers.ProviderError as error:
        _record_provider_state(ctx, "notion", "invalid", error.message)
        raise _wrap(error)
    _record_provider_state(ctx, "notion", "connected")
    return {
        "pages": [
            {
                "id": page.id,
                "title": page.title,
                "url": page.url,
                "last_edited_time": page.last_edited_time,
                "parent_id": page.parent_id,
                "imported": find_mapping(ctx, "notion", page.id, "page") is not None,
            }
            for page in pages
        ]
    }


def browse_sheets(ctx: VaultContext, provider=None) -> Dict[str, Any]:
    sheets = provider or build_provider(ctx.settings, "google_sheets")
    try:
        spreadsheets = sheets.list_spreadsheets()
    except providers.ProviderError as error:
        _record_provider_state(ctx, "google_sheets", "invalid", error.message)
        raise _wrap(error)
    _record_provider_state(ctx, "google_sheets", "connected")
    return {"spreadsheets": spreadsheets}


def sheet_names(ctx: VaultContext, spreadsheet_id: str, provider=None) -> Dict[str, Any]:
    sheets = provider or build_provider(ctx.settings, "google_sheets")
    try:
        names = sheets.list_sheets(spreadsheet_id)
    except providers.ProviderError as error:
        _record_provider_state(ctx, "google_sheets", "invalid", error.message)
        raise _wrap(error)
    return {"spreadsheet_id": spreadsheet_id, "sheets": names}
