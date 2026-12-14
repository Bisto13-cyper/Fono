"""Health check."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from ...core.config import VERSION
from ...core.errors import ApiError
from ...schemas.common import HealthResponse
from ...services.vault_service import VaultManager
from ..deps import get_manager

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health(manager: VaultManager = Depends(get_manager)) -> HealthResponse:
    active = manager.active()
    database_ok = True
    schema_version = None
    if active:
        try:
            with manager.context() as ctx:
                schema_version = ctx.vault.schema_version
        except ApiError:
            database_ok = False
    return HealthResponse(
        status="ok",
        version=VERSION,
        vault_configured=active is not None,
        database_ok=database_ok,
        schema_version=schema_version,
    )
