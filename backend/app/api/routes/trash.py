"""Trash: list, restore, permanent delete."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from ...schemas.items import RestoreResponse
from ...schemas.trash import (
    PurgeExpiredRequest,
    PurgeExpiredResponse,
    PurgeResponse,
    TrashDeleteRequest,
    TrashListResponse,
)
from ...services import file_service
from ...services.vault_service import VaultContext
from ..deps import get_ctx

router = APIRouter(prefix="/trash", tags=["trash"])


@router.get("", response_model=TrashListResponse)
def list_trash(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=500),
    ctx: VaultContext = Depends(get_ctx),
) -> TrashListResponse:
    """List Trash entries, newest first."""

    return TrashListResponse(
        **file_service.list_trash(ctx, page=page, page_size=page_size)
    )


@router.post("/purge-expired", response_model=PurgeExpiredResponse)
def purge_expired(
    payload: PurgeExpiredRequest, ctx: VaultContext = Depends(get_ctx)
) -> PurgeExpiredResponse:
    """Permanently delete Trash entries past their retention date.

    Requires ``confirm: true``. Fono never purges on a timer by itself.
    """

    return PurgeExpiredResponse(**file_service.purge_expired(ctx, payload.confirm))


@router.post("/{trash_id}/restore", response_model=RestoreResponse)
def restore_trash(trash_id: str, ctx: VaultContext = Depends(get_ctx)) -> RestoreResponse:
    """Restore a Trash entry to its original path."""

    return RestoreResponse(**file_service.restore_trash(ctx, trash_id))


@router.delete("/{trash_id}", response_model=PurgeResponse)
def purge_trash(
    trash_id: str,
    payload: TrashDeleteRequest,
    ctx: VaultContext = Depends(get_ctx),
) -> PurgeResponse:
    """Permanently delete one Trash entry. Requires ``confirm: true``."""

    return PurgeResponse(**file_service.purge_trash(ctx, trash_id, payload.confirm))
