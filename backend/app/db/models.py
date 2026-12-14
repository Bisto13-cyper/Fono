"""Row shapes and the small amount of SQL that does not belong to a service.

Phase 1 keeps database access in thin helpers over ``sqlite3`` instead of a full
ORM: the schema is small, the queries are explicit and the behaviour is easy to
test. See docs/erd.md for the table definitions.
"""

from __future__ import annotations

import sqlite3
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Optional

VAULT_FIELDS = (
    "id",
    "root_path",
    "name",
    "schema_version",
    "created_at",
    "last_opened_at",
    "last_scan_at",
)

ITEM_FIELDS = (
    "id",
    "vault_id",
    "parent_id",
    "kind",
    "name",
    "rel_path",
    "ext",
    "mime_type",
    "size_bytes",
    "created_at",
    "modified_at",
    "mtime_ns",
    "is_page",
    "is_folder_index",
    "indexed_at",
)

TRASH_FIELDS = (
    "id",
    "vault_id",
    "original_item_id",
    "name",
    "kind",
    "original_rel_path",
    "trash_rel_path",
    "size_bytes",
    "deleted_at",
    "expires_at",
    "restored_at",
)


def new_id() -> str:
    """Stable internal identifier (UUID4, never reused, never a path)."""

    return str(uuid.uuid4())


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def iso_from_timestamp(timestamp: Optional[float]) -> Optional[str]:
    if timestamp is None:
        return None
    return datetime.fromtimestamp(timestamp, timezone.utc).isoformat(
        timespec="seconds"
    )


@dataclass
class Vault:
    id: str
    root_path: str
    name: str
    schema_version: int = 1
    created_at: str = field(default_factory=now_iso)
    last_opened_at: str = field(default_factory=now_iso)
    last_scan_at: Optional[str] = None
    settings_json: str = "{}"

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "Vault":
        return cls(
            id=row["id"],
            root_path=row["root_path"],
            name=row["name"],
            schema_version=row["schema_version"],
            created_at=row["created_at"],
            last_opened_at=row["last_opened_at"],
            last_scan_at=row["last_scan_at"],
            settings_json=row["settings_json"],
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "root_path": self.root_path,
            "name": self.name,
            "schema_version": self.schema_version,
            "created_at": self.created_at,
            "last_opened_at": self.last_opened_at,
            "last_scan_at": self.last_scan_at,
        }


@dataclass
class Item:
    id: str
    vault_id: str
    parent_id: Optional[str]
    kind: str
    name: str
    rel_path: str
    ext: Optional[str] = None
    mime_type: Optional[str] = None
    size_bytes: int = 0
    created_at: Optional[str] = None
    modified_at: Optional[str] = None
    mtime_ns: Optional[int] = None
    is_page: int = 0
    is_folder_index: int = 0
    indexed_at: str = field(default_factory=now_iso)

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "Item":
        return cls(
            id=row["id"],
            vault_id=row["vault_id"],
            parent_id=row["parent_id"],
            kind=row["kind"],
            name=row["name"],
            rel_path=row["rel_path"],
            ext=row["ext"],
            mime_type=row["mime_type"],
            size_bytes=row["size_bytes"],
            created_at=row["created_at"],
            modified_at=row["modified_at"],
            mtime_ns=row["mtime_ns"],
            is_page=row["is_page"],
            is_folder_index=row["is_folder_index"],
            indexed_at=row["indexed_at"],
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "parent_id": self.parent_id,
            "kind": self.kind,
            "name": self.name,
            "rel_path": self.rel_path,
            "ext": self.ext,
            "mime_type": self.mime_type,
            "size_bytes": self.size_bytes,
            "created_at": self.created_at,
            "modified_at": self.modified_at,
            "is_page": bool(self.is_page),
            "is_folder_index": bool(self.is_folder_index),
        }
