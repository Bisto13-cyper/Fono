"""FastAPI dependencies."""

from __future__ import annotations

from typing import Iterator

from fastapi import Depends, Request

from ..core.config import Settings
from ..services.vault_service import VaultContext, VaultManager


def get_manager(request: Request) -> VaultManager:
    return request.app.state.vault_manager


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_ctx(
    manager: VaultManager = Depends(get_manager),
) -> Iterator[VaultContext]:
    """Open the active Vault for one request and close it afterwards."""

    with manager.context() as ctx:
        yield ctx
