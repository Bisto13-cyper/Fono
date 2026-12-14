"""Folder creation and the lazy folder tree."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query

from ...schemas.files import FolderCreateRequest
from ...schemas.items import FolderTreeResponse, ItemOut
from ...services import file_service
from ...services.vault_service import VaultContext
from ..deps import get_ctx

router = APIRouter(prefix="/folders", tags=["folders"])


@router.post("", response_model=ItemOut, status_code=201)
def create_folder(
    payload: FolderCreateRequest, ctx: VaultContext = Depends(get_ctx)
) -> ItemOut:
    """Create a new folder."""

    return ItemOut(**file_service.create_folder(ctx, payload.parent_id, payload.name))


@router.get("/tree", response_model=FolderTreeResponse)
def folder_tree(
    parent_id: Optional[str] = Query(
        None, description="Folder to expand. Omit or use 'root' for the Vault root."
    ),
    ctx: VaultContext = Depends(get_ctx),
) -> FolderTreeResponse:
    """Immediate child folders of one folder.

    The tree asks for one folder per expansion; it never fetches the whole
    tree.
    """

    return FolderTreeResponse(**file_service.folder_children(ctx, parent_id))
