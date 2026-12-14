"""Shared response models."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class ErrorDetail(BaseModel):
    code: str = Field(..., description="Stable machine readable error code.")
    message: str = Field(..., description="Human readable message, safe to show.")
    details: Dict[str, Any] = Field(
        default_factory=dict, description="Extra context such as the offending path."
    )


class ErrorResponse(BaseModel):
    error: ErrorDetail


class Pagination(BaseModel):
    page: int = Field(..., ge=1)
    page_size: int = Field(..., ge=1)
    total: int = Field(..., ge=0, description="Total items in this folder.")
    returned: int = Field(..., ge=0)
    total_pages: int = Field(..., ge=0)
    has_more: bool
    has_previous: bool


class SortInfo(BaseModel):
    sort: str = Field(..., description="name | type | size | modified | created")
    order: str = Field(..., description="asc | desc")
    folders_first: bool


class HealthResponse(BaseModel):
    status: str = Field(..., examples=["ok"])
    version: str
    vault_configured: bool
    database_ok: bool
    schema_version: Optional[int] = None


class ErrorList(BaseModel):
    errors: List[str] = Field(default_factory=list)
