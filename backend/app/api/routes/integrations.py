"""Integration endpoints: credentials, browsing, import, export, history."""

from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, Body, Depends, Query

from ...services import integration_service
from ...services.vault_service import VaultContext
from ..deps import get_ctx

router = APIRouter(prefix="/integrations", tags=["integrations"])


@router.get("")
def list_providers(ctx: VaultContext = Depends(get_ctx)) -> Dict[str, Any]:
    """Which providers are configured, and what is missing.

    A credential is never returned. `configured` says whether Fono can use it,
    `source` says where it came from, and `setup_steps` says how to create one.
    """

    return integration_service.provider_status(ctx)


@router.post("/{provider}/test")
def test_connection(provider: str, ctx: VaultContext = Depends(get_ctx)) -> Dict[str, Any]:
    """Test a credential and report what it found.

    This is the button to press right after creating a token: it answers with
    something recognisable (the Notion bot's name, the first spreadsheets) or with
    the error and what to do next.
    """

    return integration_service.test_connection(ctx, provider)


@router.get("/export/candidates")
def export_candidates(ctx: VaultContext = Depends(get_ctx)) -> Dict[str, Any]:
    """Files that can be exported, for the export picker."""

    return integration_service.export_candidates(ctx)


@router.get("/choices")
def remembered_choices(ctx: VaultContext = Depends(get_ctx)) -> Dict[str, Any]:
    """The Notion parent page and spreadsheet picked last time."""

    return integration_service.choices(ctx)


@router.get("/mappings")
def list_mappings(
    provider: Optional[str] = Query(None),
    ctx: VaultContext = Depends(get_ctx),
) -> Dict[str, Any]:
    """Local item ids mapped to Notion or Google resources."""

    return integration_service.list_mappings(ctx, provider=provider)


@router.get("/items/{item_id}/mappings")
def item_mappings(item_id: str, ctx: VaultContext = Depends(get_ctx)) -> Dict[str, Any]:
    return {"item_id": item_id, "mappings": integration_service.mappings_for_item(ctx, item_id)}


@router.get("/jobs")
def list_jobs(
    limit: int = Query(25, ge=1, le=200),
    provider: Optional[str] = Query(None),
    ctx: VaultContext = Depends(get_ctx),
) -> Dict[str, Any]:
    """Import and export history, newest first."""

    return integration_service.list_jobs(ctx, limit=limit, provider=provider)


@router.get("/jobs/{job_id}")
def get_job(job_id: str, ctx: VaultContext = Depends(get_ctx)) -> Dict[str, Any]:
    """One job with its log lines."""

    return integration_service.get_job(ctx, job_id)


@router.get("/logs")
def list_logs(
    limit: int = Query(50, ge=1, le=500),
    level: Optional[str] = Query(None),
    ctx: VaultContext = Depends(get_ctx),
) -> Dict[str, Any]:
    return integration_service.list_logs(ctx, limit=limit, level=level)


# ---------------------------------------------------------------------------
# Notion
# ---------------------------------------------------------------------------
@router.get("/notion/pages")
def notion_pages(
    query: str = Query("", description="Words to look for in Notion titles."),
    ctx: VaultContext = Depends(get_ctx),
) -> Dict[str, Any]:
    """Pages this integration can see. `imported` marks the ones already local."""

    return integration_service.browse_notion(ctx, query)


@router.post("/notion/import")
def notion_import(
    page_id: str = Body(..., embed=True),
    folder_id: Optional[str] = Body(None, embed=True),
    replace: bool = Body(False, embed=True),
    ctx: VaultContext = Depends(get_ctx),
) -> Dict[str, Any]:
    """Import one Notion page as Markdown, with its attachments.

    An already imported page is refused unless `replace` is true, and a replaced
    file is backed up first.
    """

    return integration_service.import_notion_page(
        ctx, page_id, folder_id=folder_id, replace=replace
    )


@router.post("/notion/export")
def notion_export(
    item_id: str = Body(..., embed=True),
    parent_page_id: str = Body(..., embed=True),
    ctx: VaultContext = Depends(get_ctx),
) -> Dict[str, Any]:
    """Export a local Markdown page as a new Notion page under a parent page."""

    return integration_service.export_notion_page(ctx, item_id, parent_page_id)


# ---------------------------------------------------------------------------
# Google Sheets
# ---------------------------------------------------------------------------
@router.get("/sheets/spreadsheets")
def sheets_list(ctx: VaultContext = Depends(get_ctx)) -> Dict[str, Any]:
    return integration_service.browse_sheets(ctx)


@router.get("/sheets/{spreadsheet_id}/tabs")
def sheets_tabs(spreadsheet_id: str, ctx: VaultContext = Depends(get_ctx)) -> Dict[str, Any]:
    return integration_service.sheet_names(ctx, spreadsheet_id)


@router.post("/sheets/import")
def sheets_import(
    spreadsheet_id: str = Body(..., embed=True),
    sheet: str = Body(..., embed=True),
    folder_id: Optional[str] = Body(None, embed=True),
    file_name: Optional[str] = Body(None, embed=True),
    replace: bool = Body(False, embed=True),
    ctx: VaultContext = Depends(get_ctx),
) -> Dict[str, Any]:
    """Copy a sheet into a local CSV. An existing file is refused unless `replace`."""

    return integration_service.import_sheet(
        ctx,
        spreadsheet_id,
        sheet,
        folder_id=folder_id,
        file_name=file_name,
        replace=replace,
    )


@router.post("/sheets/export")
def sheets_export(
    item_id: str = Body(..., embed=True),
    spreadsheet_id: str = Body(..., embed=True),
    sheet: str = Body(..., embed=True),
    mode: str = Body("append", embed=True),
    confirm_replace: bool = Body(False, embed=True),
    create_sheet: bool = Body(False, embed=True),
    ctx: VaultContext = Depends(get_ctx),
) -> Dict[str, Any]:
    """Send a local CSV to a sheet.

    `append` adds rows. `replace` overwrites the sheet, needs `confirm_replace`
    and stores the sheet's previous values in the job record first.
    """

    return integration_service.export_csv(
        ctx,
        item_id,
        spreadsheet_id,
        sheet,
        mode=mode,
        confirm_replace=confirm_replace,
        create_sheet=create_sheet,
    )
