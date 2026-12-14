"""File listing, metadata and creation."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query

from ...schemas.files import FileCreateRequest
from ...schemas.items import FileListResponse, ItemOut
from ...services import file_service
from ...services.vault_service import VaultContext
from ..deps import get_ctx

router = APIRouter(prefix="/files", tags=["files"])


@router.get("", response_model=FileListResponse)
def list_files(
    folder_id: Optional[str] = Query(
        None, description="Folder id to list. Omit or use 'root' for the Vault root."
    ),
    page: int = Query(1, ge=1, description="1-based page number."),
    page_size: Optional[int] = Query(
        None,
        ge=1,
        le=500,
        description="Items per page. Defaults to the server default (50).",
    ),
    sort: str = Query("name", description="name | type | size | modified | created"),
    order: str = Query("asc", description="asc | desc"),
    kind: Optional[str] = Query(None, description="Filter by 'file' or 'folder'."),
    folders_first: bool = Query(True, description="List folders before files."),
    ctx: VaultContext = Depends(get_ctx),
) -> FileListResponse:
    """List the direct children of a folder with page based pagination.

    Only one folder is ever returned per request: Fono never loads the whole
    Vault at once.
    """

    payload = file_service.list_items(
        ctx,
        folder_id=folder_id,
        page=page,
        page_size=page_size,
        sort=sort,
        order=order,
        kind=kind,
        folders_first=folders_first,
    )
    return FileListResponse(**payload)


@router.post("", response_model=ItemOut, status_code=201)
def create_file(
    payload: FileCreateRequest, ctx: VaultContext = Depends(get_ctx)
) -> ItemOut:
    """Create a new file, optionally with initial text."""

    return ItemOut(
        **file_service.create_file(ctx, payload.folder_id, payload.name, payload.content)
    )


@router.get("/{item_id}", response_model=ItemOut)
def get_file(item_id: str, ctx: VaultContext = Depends(get_ctx)) -> ItemOut:
    """Metadata for one file or folder."""

    return ItemOut(**file_service.get_item(ctx, item_id))
