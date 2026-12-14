"""Vault endpoints: read the current Vault, open one, close one."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from ...schemas.vault import (
    ScanSummary,
    VaultCloseResponse,
    VaultOpenRequest,
    VaultOpenResponse,
    VaultOut,
)
from ...services.vault_service import VaultContext, VaultManager
from ..deps import get_ctx, get_manager

router = APIRouter(prefix="/vault", tags=["vault"])


def vault_out(ctx: VaultContext) -> VaultOut:
    vault = ctx.vault
    return VaultOut(
        id=vault.id,
        name=vault.name,
        root_path=vault.root_path,
        schema_version=vault.schema_version,
        created_at=vault.created_at,
        last_opened_at=vault.last_opened_at,
        last_scan_at=vault.last_scan_at,
        active=True,
    )


@router.get("", response_model=VaultOut)
def get_vault(ctx: VaultContext = Depends(get_ctx)) -> VaultOut:
    """Return the currently open Vault."""

    return vault_out(ctx)


@router.post("/open", response_model=VaultOpenResponse)
def open_vault(
    payload: VaultOpenRequest, manager: VaultManager = Depends(get_manager)
) -> VaultOpenResponse:
    """Open a folder as the Vault.

    Refused when the path does not exist, is not a directory, or is not
    writable.
    """

    ctx = manager.open(payload.path)
    try:
        response = VaultOpenResponse(
            vault=vault_out(ctx),
            scan=ScanSummary(**ctx.last_scan) if ctx.last_scan else None,
        )
    finally:
        ctx.conn.close()
    return response


@router.post("/close", response_model=VaultCloseResponse)
def close_vault(manager: VaultManager = Depends(get_manager)) -> VaultCloseResponse:
    """Forget the active Vault. The user's files are never touched."""

    active = manager.active()
    manager.close()
    return VaultCloseResponse(closed=True, vault_id=active["id"] if active else None)
