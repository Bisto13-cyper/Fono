"""Vault request and response models."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field

from .common import ErrorResponse


class VaultOpenRequest(BaseModel):
    path: str = Field(
        ...,
        description=(
            "Absolute path of an existing, writable folder to use as the Vault. "
            "Relative paths and paths that do not exist are refused."
        ),
        examples=["/Users/moslato/FonoVault", "C:\\Users\\Moslato\\FonoVault"],
    )

    model_config = {
        "json_schema_extra": {
            "examples": [{"path": "/Users/moslato/FonoVault"}]
        }
    }


class ScanSummary(BaseModel):
    scanned: int = 0
    added: int = 0
    updated: int = 0
    removed: int = 0
    skipped_symlinks: int = 0
    skipped_other: int = 0
    errors: list[str] = Field(default_factory=list)
    duration_ms: int = 0


class VaultOut(BaseModel):
    id: str
    name: str
    root_path: str
    schema_version: int
    created_at: str
    last_opened_at: str
    last_scan_at: Optional[str] = None
    active: bool = True


class VaultOpenResponse(BaseModel):
    vault: VaultOut
    scan: Optional[ScanSummary] = Field(
        default=None, description="Result of the initial filesystem scan."
    )


class VaultCloseResponse(BaseModel):
    closed: bool
    vault_id: Optional[str] = None


class RescanResponse(BaseModel):
    vault: VaultOut
    scan: ScanSummary


__all__ = [
    "VaultOpenRequest",
    "VaultOut",
    "VaultOpenResponse",
    "VaultCloseResponse",
    "ScanSummary",
    "RescanResponse",
    "ErrorResponse",
]
