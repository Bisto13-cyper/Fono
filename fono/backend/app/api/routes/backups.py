"""Backup, validate, restore and database recovery."""

from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, Body, Depends

from ...core.errors import bad_request

from ...services import backup_service
from ...services.vault_service import VaultContext, VaultManager
from ..deps import get_ctx, get_manager

router = APIRouter(prefix="/backups", tags=["backups"])
recovery_router = APIRouter(prefix="/recovery", tags=["backups"])


@router.get("")
def list_backups(ctx: VaultContext = Depends(get_ctx)) -> Dict[str, Any]:
    """Backups Fono made for this Vault, newest first."""

    return backup_service.list_backups(ctx)


@router.post("", status_code=201)
def create_backup(
    destination: Optional[str] = Body(None, embed=True),
    label: str = Body("manual", embed=True),
    ctx: VaultContext = Depends(get_ctx),
) -> Dict[str, Any]:
    """Copy the Vault and a consistent database snapshot into a backup folder."""

    return backup_service.create_backup(ctx, destination=destination, label=label)


@router.post("/validate")
def validate_backup(
    path: str = Body(..., embed=True), ctx: VaultContext = Depends(get_ctx)
) -> Dict[str, Any]:
    """Check a backup before restoring it. Nothing is written."""

    return backup_service.validate_backup(path)


@router.post("/restore")
def restore_backup(
    path: str = Body(..., embed=True),
    destination: str = Body(..., embed=True),
    confirm_overwrite_active: bool = Body(False, embed=True),
    overwrite_destination: bool = Body(False, embed=True),
    ctx: VaultContext = Depends(get_ctx),
) -> Dict[str, Any]:
    """Restore a validated backup into a folder the user chooses.

    Restoring over the Vault that is currently open is refused unless
    `confirm_overwrite_active` is true.
    """

    return backup_service.restore_backup(
        ctx,
        path,
        destination,
        confirm_overwrite_active=confirm_overwrite_active,
        overwrite_destination=overwrite_destination,
    )


@recovery_router.post("/rebuild-database")
def rebuild_database(
    path: Optional[str] = Body(None, embed=True),
    manager: VaultManager = Depends(get_manager),
) -> Dict[str, Any]:
    """Recreate the database from the files when it is missing or damaged.

    It deliberately does not need an open Vault: this is the endpoint you call
    when the database is the thing that is broken. With no `path` it uses the
    Vault Fono last had open.
    """

    root = path
    if not root:
        active = manager.config.active_vault()
        if not active:
            raise bad_request(
                "no_active_vault",
                "No Vault is open and no path was given.",
            )
        root = active["root_path"]
    return backup_service.rebuild_database(root)
