"""A tiny key/value store for choices the user makes once.

Only preferences live here: the last Notion parent page, the last spreadsheet and
sheet. Never a credential - those stay in the environment or integrations.json.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from ..db.connection import transaction
from ..db.models import now_iso
from .vault_service import VaultContext


def get(ctx: VaultContext, key: str) -> Optional[str]:
    row = ctx.conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return str(row["value"]) if row else None


def set_value(ctx: VaultContext, key: str, value: Optional[str]) -> None:
    if value is None:
        with transaction(ctx.conn):
            ctx.conn.execute("DELETE FROM settings WHERE key = ?", (key,))
        return
    with transaction(ctx.conn):
        ctx.conn.execute(
            "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value, "
            "updated_at = excluded.updated_at",
            (key, str(value), now_iso()),
        )


def all_values(ctx: VaultContext) -> Dict[str, str]:
    rows = ctx.conn.execute("SELECT key, value FROM settings ORDER BY key").fetchall()
    return {str(row["key"]): str(row["value"]) for row in rows}


def remember_choice(ctx: VaultContext, provider: str, name: str, value: Optional[str]) -> None:
    set_value(ctx, f"integration.{provider}.{name}", value)


def last_choice(ctx: VaultContext, provider: str, name: str) -> Optional[str]:
    return get(ctx, f"integration.{provider}.{name}")


def last_choices(ctx: VaultContext) -> Dict[str, Any]:
    values = all_values(ctx)
    return {
        "notion": {
            "last_parent_page_id": values.get("integration.notion.last_parent_page_id"),
            "last_page_id": values.get("integration.notion.last_page_id"),
        },
        "google_sheets": {
            "last_spreadsheet_id": values.get("integration.google_sheets.last_spreadsheet_id"),
            "last_sheet": values.get("integration.google_sheets.last_sheet"),
        },
    }
