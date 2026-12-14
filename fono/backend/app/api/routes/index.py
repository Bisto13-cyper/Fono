"""Index maintenance: rescan the Vault."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from ...schemas.vault import RescanResponse, ScanSummary
from ...services.vault_service import VaultContext, VaultManager
from ..deps import get_ctx, get_manager
from .vaults import vault_out

router = APIRouter(prefix="/index", tags=["index"])


@router.post("/rescan", response_model=RescanResponse)
def rescan(
    ctx: VaultContext = Depends(get_ctx),
    manager: VaultManager = Depends(get_manager),
) -> RescanResponse:
    """Reconcile the filesystem with the index.

    Use it after files were added, renamed or deleted outside Fono.
    """

    result = manager.rescan(ctx)
    return RescanResponse(vault=vault_out(ctx), scan=ScanSummary(**result))
