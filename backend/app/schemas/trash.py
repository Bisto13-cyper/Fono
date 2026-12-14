"""Trash request and response models."""

from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field

from .common import Pagination


class TrashItemOut(BaseModel):
    id: str
    name: str
    kind: str
    original_rel_path: str
    size_bytes: int
    deleted_at: str
    expires_at: Optional[str] = None
    expired: bool = False
    payload_present: bool = True
    retention_days: Optional[int] = Field(
        None, description="Days this entry is kept before it counts as expired."
    )


class TrashListResponse(BaseModel):
    items: List[TrashItemOut]
    pagination: Pagination
    retention_days: int = Field(
        ..., description="Days a Trash entry is kept before it counts as expired."
    )


class TrashDeleteRequest(BaseModel):
    confirm: bool = Field(
        False,
        description="Must be true. Permanent delete is never implicit.",
    )


class PurgeExpiredRequest(BaseModel):
    confirm: bool = Field(False, description="Must be true.")


class PurgeResponse(BaseModel):
    id: str
    name: str
    permanently_deleted: bool
    original_rel_path: str


class PurgeExpiredResponse(BaseModel):
    purged: List[dict]
    count: int
