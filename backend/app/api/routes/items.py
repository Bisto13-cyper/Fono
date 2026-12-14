"""Rename, move, copy and delete for any item (file or folder)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from ...schemas.items import CopyRequest, ItemOut, ItemPatchRequest, MoveRequest
from ...schemas.trash import TrashItemOut
from ...services import file_service
from ...services.vault_service import VaultContext
from ..deps import get_ctx

router = APIRouter(prefix="/items", tags=["items"])


@router.patch("/{item_id}", response_model=ItemOut)
def rename_item(
    item_id: str, payload: ItemPatchRequest, ctx: VaultContext = Depends(get_ctx)
) -> ItemOut:
    """Rename a file or a folder. The id stays the same; only the path changes."""

    return ItemOut(**file_service.rename_item(ctx, item_id, payload.name))


@router.post("/{item_id}/move", response_model=ItemOut)
def move_item(
    item_id: str, payload: MoveRequest, ctx: VaultContext = Depends(get_ctx)
) -> ItemOut:
    """Move an item into another folder."""

    return ItemOut(**file_service.move_item(ctx, item_id, payload.destination_folder_id))


@router.post("/{item_id}/copy", response_model=ItemOut, status_code=201)
def copy_item(
    item_id: str, payload: CopyRequest, ctx: VaultContext = Depends(get_ctx)
) -> ItemOut:
    """Copy a file or a folder, including a whole folder tree."""

    return ItemOut(
        **file_service.copy_item(
            ctx, item_id, payload.destination_folder_id, payload.name
        )
    )


@router.delete("/{item_id}", response_model=TrashItemOut)
def delete_item(item_id: str, ctx: VaultContext = Depends(get_ctx)) -> TrashItemOut:
    """Move an item to Trash. Nothing is deleted permanently here."""

    return TrashItemOut(**file_service.trash_item(ctx, item_id))
