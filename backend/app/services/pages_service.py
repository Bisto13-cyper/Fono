"""Pages, tags, favorites, recent items and templates."""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..core.errors import ApiError, bad_request, not_found
from ..core.paths import PathSafetyError, validate_item_name
from ..db.connection import transaction
from ..db.models import new_id, now_iso
from . import file_service, organize_service
from .vault_service import VaultContext

TEMPLATE_DIR = "templates"
DEFAULT_TEMPLATES = {
    "meeting-notes.md": """---
tags: [meeting]
---

# {{title}}

**Date:** {{date}}
**Attendees:**

## Agenda

-

## Notes

## Decisions

## Next steps

- [ ]
""",
    "daily-note.md": """---
tags: [daily]
---

# {{title}}

## Today

- [ ]

## Notes

## Later
""",
    "project-page.md": """---
tags: [project]
---

# {{title}}

## Goal

## Plan

- [ ]

## Links

""",
}


# ---------------------------------------------------------------------------
# pages
# ---------------------------------------------------------------------------
def _page_row(ctx: VaultContext, item_id: str) -> Optional[sqlite3.Row]:
    return ctx.conn.execute(
        "SELECT * FROM pages WHERE item_id = ?", (item_id,)
    ).fetchone()


def _resolve_page_item(ctx: VaultContext, item_id: str) -> str:
    """A folder's `index.md` and the folder are one page: use the folder row."""

    row = ctx.conn.execute(
        "SELECT id, name, kind, parent_id FROM items WHERE id = ? AND vault_id = ?",
        (item_id, ctx.vault_id),
    ).fetchone()
    if row is None or row["kind"] != "file" or row["parent_id"] is None:
        return item_id
    if str(row["name"]).lower() not in {"index.md", "index.markdown"}:
        return item_id
    page = ctx.conn.execute(
        "SELECT item_id FROM pages WHERE item_id = ? AND is_folder_page = 1",
        (row["parent_id"],),
    ).fetchone()
    return str(page["item_id"]) if page else item_id


def _item_row(ctx: VaultContext, item_id: str) -> sqlite3.Row:
    return file_service.get_item_row(ctx.conn, ctx.vault_id, item_id)


def _backlinks(ctx: VaultContext, item_id: str) -> List[Dict[str, Any]]:
    rows = ctx.conn.execute(
        """
        SELECT l.raw_target, l.kind, i.id, i.name, i.rel_path, i.kind AS item_kind,
               COALESCE(p.title, i.name) AS title
          FROM links l
          JOIN items i ON i.id = l.source_item_id
          LEFT JOIN pages p ON p.item_id = i.id
         WHERE l.target_item_id = ? AND l.source_item_id <> ?
         ORDER BY i.rel_path COLLATE NOCASE
        """,
        (item_id, item_id),
    ).fetchall()
    return [
        {
            "id": row["id"],
            "title": row["title"],
            "name": row["name"],
            "rel_path": row["rel_path"],
            "kind": row["item_kind"],
            "raw_target": row["raw_target"],
            "link_kind": row["kind"],
        }
        for row in rows
    ]


def _outgoing_links(ctx: VaultContext, item_id: str) -> List[Dict[str, Any]]:
    rows = ctx.conn.execute(
        """
        SELECT l.raw_target, l.kind, l.target_item_id,
               i.name AS target_name, i.rel_path AS target_rel_path,
               COALESCE(p.title, i.name) AS target_title
          FROM links l
          LEFT JOIN items i ON i.id = l.target_item_id
          LEFT JOIN pages p ON p.item_id = l.target_item_id
         WHERE l.source_item_id = ?
         ORDER BY l.raw_target COLLATE NOCASE
        """,
        (item_id,),
    ).fetchall()
    return [
        {
            "raw_target": row["raw_target"],
            "link_kind": row["kind"],
            "resolved": row["target_item_id"] is not None,
            "target_id": row["target_item_id"],
            "target_title": row["target_title"],
            "target_rel_path": row["target_rel_path"],
        }
        for row in rows
    ]


def _subpages(ctx: VaultContext, item_id: str) -> List[Dict[str, Any]]:
    rows = ctx.conn.execute(
        """
        SELECT p.item_id, p.title, p.icon, i.rel_path, i.kind, i.modified_at
          FROM pages p JOIN items i ON i.id = p.item_id
         WHERE p.parent_page_id = ?
         ORDER BY p.title COLLATE NOCASE
        """,
        (item_id,),
    ).fetchall()
    return [
        {
            "id": row["item_id"],
            "title": row["title"],
            "icon": row["icon"],
            "rel_path": row["rel_path"],
            "kind": row["kind"],
            "modified_at": row["modified_at"],
        }
        for row in rows
    ]


def _page_breadcrumbs(ctx: VaultContext, page: sqlite3.Row) -> List[Dict[str, Any]]:
    chain: List[Dict[str, Any]] = []
    current: Optional[str] = page["parent_page_id"]
    seen = set()
    while current and current not in seen:
        seen.add(current)
        row = ctx.conn.execute(
            "SELECT p.item_id, p.title, p.icon, i.rel_path FROM pages p "
            "JOIN items i ON i.id = p.item_id WHERE p.item_id = ?",
            (current,),
        ).fetchone()
        if row is None:
            break
        chain.append(
            {
                "id": row["item_id"],
                "title": row["title"],
                "icon": row["icon"],
                "rel_path": row["rel_path"],
            }
        )
        parent = ctx.conn.execute(
            "SELECT parent_page_id FROM pages WHERE item_id = ?", (current,)
        ).fetchone()
        current = parent["parent_page_id"] if parent else None
    chain.reverse()
    return chain


def get_page(ctx: VaultContext, item_id: str) -> Dict[str, Any]:
    """Everything the page panel shows for one item."""

    item_id = _resolve_page_item(ctx, item_id)
    item = _item_row(ctx, item_id)
    page = _page_row(ctx, item_id)
    if page is None and not item["is_page"] and item["kind"] == "file":
        raise not_found(
            "not_a_page",
            "That item is not a page.",
            item_id=item_id,
        )
    favorite = ctx.conn.execute(
        "SELECT created_at FROM favorites WHERE item_id = ?", (item_id,)
    ).fetchone()
    payload: Dict[str, Any] = {
        "item": file_service.item_payload(
            item,
            file_service.has_children(ctx.conn, item_id) if item["kind"] == "folder" else None,
        ),
        "page": {
            "item_id": item_id,
            "title": page["title"] if page else Path(item["name"]).stem,
            "title_source": page["title_source"] if page else "derived",
            "icon": page["icon"] if page else None,
            "cover": page["cover"] if page else None,
            "is_folder_page": bool(page["is_folder_page"]) if page else False,
            "index_item_id": page["index_item_id"] if page else None,
            "parent_page_id": page["parent_page_id"] if page else None,
            "updated_at": page["updated_at"] if page else None,
        },
        "tags": organize_service.item_tag_names(ctx.conn, item_id),
        "favorite": favorite is not None,
        "favorited_at": favorite["created_at"] if favorite else None,
        "subpages": _subpages(ctx, item_id),
        "backlinks": _backlinks(ctx, item_id),
        "outgoing_links": _outgoing_links(ctx, item_id),
        "page_breadcrumbs": _page_breadcrumbs(ctx, page) if page else [],
    }
    return payload


def update_page(
    ctx: VaultContext,
    item_id: str,
    title: Optional[str] = None,
    icon: Optional[str] = None,
    cover: Optional[str] = None,
    clear_icon: bool = False,
    clear_cover: bool = False,
) -> Dict[str, Any]:
    item_id = _resolve_page_item(ctx, item_id)
    """Set a page's title, icon or cover.

    The title is an override: it is stored in `pages` and never rewritten into the
    file, so the file keeps its own heading and stays readable elsewhere.
    """

    item = _item_row(ctx, item_id)
    if item["kind"] == "file" and not item["is_page"]:
        raise bad_request("not_a_page", "That item is not a page.", item_id=item_id)

    with transaction(ctx.conn):
        row = _page_row(ctx, item_id)
        if row is None:
            # A folder can become a page the moment it is given metadata.
            organize_service._derive(ctx.conn, ctx.root, ctx.vault_id, [item_id])
            row = _page_row(ctx, item_id)
        if row is None:
            raise bad_request(
                "not_a_page",
                "A folder becomes a page when it contains index.md, or when it is given metadata.",
                item_id=item_id,
            )
        if title is not None:
            clean = title.strip()
            if not clean:
                raise bad_request("invalid_title", "A page title cannot be empty.")
            ctx.conn.execute(
                "UPDATE pages SET title = ?, title_source = 'manual', updated_at = ? "
                "WHERE item_id = ?",
                (clean[:200], now_iso(), item_id),
            )
        if icon is not None or clear_icon:
            ctx.conn.execute(
                "UPDATE pages SET icon = ?, updated_at = ? WHERE item_id = ?",
                (None if clear_icon else (icon or "")[:16] or None, now_iso(), item_id),
            )
        if cover is not None or clear_cover:
            ctx.conn.execute(
                "UPDATE pages SET cover = ?, updated_at = ? WHERE item_id = ?",
                (None if clear_cover else (cover or "")[:500] or None, now_iso(), item_id),
            )
    return get_page(ctx, item_id)


# ---------------------------------------------------------------------------
# tags
# ---------------------------------------------------------------------------
def list_tags(ctx: VaultContext) -> Dict[str, Any]:
    rows = ctx.conn.execute(
        """
        SELECT t.id, t.name, t.color, COUNT(it.item_id) AS count
          FROM tags t
          LEFT JOIN item_tags it ON it.tag_id = t.id
         GROUP BY t.id
         ORDER BY t.name COLLATE NOCASE
        """
    ).fetchall()
    return {
        "tags": [
            {"id": row["id"], "name": row["name"], "color": row["color"], "count": int(row["count"])}
            for row in rows
        ]
    }


def add_tag(ctx: VaultContext, item_id: str, name: str) -> Dict[str, Any]:
    clean = name.strip().lstrip("#").strip()
    if not clean:
        raise bad_request("invalid_tag", "A tag needs a name.")
    if len(clean) > 60:
        raise bad_request("invalid_tag", "Tags are limited to 60 characters.")
    _item_row(ctx, item_id)
    with transaction(ctx.conn):
        organize_service.set_item_tags(ctx.conn, item_id, [clean], source="manual")
    return {"item_id": item_id, "tags": organize_service.item_tag_names(ctx.conn, item_id)}


def remove_tag(ctx: VaultContext, item_id: str, tag_id: str) -> Dict[str, Any]:
    _item_row(ctx, item_id)
    with transaction(ctx.conn):
        ctx.conn.execute(
            "DELETE FROM item_tags WHERE item_id = ? AND tag_id = ?", (item_id, tag_id)
        )
        ctx.conn.execute("DELETE FROM tags WHERE id NOT IN (SELECT tag_id FROM item_tags)")
    return {"item_id": item_id, "tags": organize_service.item_tag_names(ctx.conn, item_id)}


def items_with_tag(ctx: VaultContext, name: str, page: int = 1, page_size: int = 50) -> Dict[str, Any]:
    row = ctx.conn.execute(
        "SELECT id, name FROM tags WHERE name = ? COLLATE NOCASE", (name,)
    ).fetchone()
    if row is None:
        return {
            "tag": {"name": name, "id": None},
            "items": [],
            "pagination": {
                "page": page,
                "page_size": page_size,
                "total": 0,
                "returned": 0,
                "total_pages": 0,
                "has_more": False,
                "has_previous": page > 1,
            },
        }
    total = ctx.conn.execute(
        "SELECT COUNT(*) AS c FROM item_tags WHERE tag_id = ?", (row["id"],)
    ).fetchone()["c"]
    offset = (page - 1) * page_size
    items = ctx.conn.execute(
        """
        SELECT i.* FROM item_tags it JOIN items i ON i.id = it.item_id
         WHERE it.tag_id = ?
         ORDER BY i.rel_path COLLATE NOCASE
         LIMIT ? OFFSET ?
        """,
        (row["id"], page_size, offset),
    ).fetchall()
    return {
        "tag": {"name": row["name"], "id": row["id"]},
        "items": [
            file_service.item_payload(item, None if item["kind"] == "file" else False)
            for item in items
        ],
        "pagination": {
            "page": page,
            "page_size": page_size,
            "total": int(total),
            "returned": len(items),
            "total_pages": (int(total) + page_size - 1) // page_size if total else 0,
            "has_more": offset + len(items) < int(total),
            "has_previous": page > 1,
        },
    }


# ---------------------------------------------------------------------------
# favorites and recent
# ---------------------------------------------------------------------------
def add_favorite(ctx: VaultContext, item_id: str) -> Dict[str, Any]:
    _item_row(ctx, item_id)
    with transaction(ctx.conn):
        ctx.conn.execute(
            "INSERT OR IGNORE INTO favorites (item_id, created_at) VALUES (?, ?)",
            (item_id, now_iso()),
        )
    return {"item_id": item_id, "favorite": True}


def remove_favorite(ctx: VaultContext, item_id: str) -> Dict[str, Any]:
    with transaction(ctx.conn):
        ctx.conn.execute("DELETE FROM favorites WHERE item_id = ?", (item_id,))
    return {"item_id": item_id, "favorite": False}


def list_favorites(ctx: VaultContext, limit: int = 100) -> Dict[str, Any]:
    rows = ctx.conn.execute(
        """
        SELECT i.*, f.created_at AS favorited_at FROM favorites f
          JOIN items i ON i.id = f.item_id
         ORDER BY f.created_at DESC
         LIMIT ?
        """,
        (limit,),
    ).fetchall()
    return {
        "items": [
            {**file_service.item_payload(row, None), "favorited_at": row["favorited_at"]}
            for row in rows
        ]
    }


def touch_recent(ctx: VaultContext, item_id: str) -> None:
    with transaction(ctx.conn):
        ctx.conn.execute(
            "INSERT INTO recent_items (item_id, opened_at) VALUES (?, ?) "
            "ON CONFLICT(item_id) DO UPDATE SET opened_at = excluded.opened_at",
            (item_id, now_iso()),
        )


def list_recent(ctx: VaultContext, limit: int = 30) -> Dict[str, Any]:
    rows = ctx.conn.execute(
        """
        SELECT i.*, r.opened_at FROM recent_items r
          JOIN items i ON i.id = r.item_id
         ORDER BY r.opened_at DESC
         LIMIT ?
        """,
        (limit,),
    ).fetchall()
    return {
        "items": [
            {**file_service.item_payload(row, None), "opened_at": row["opened_at"]}
            for row in rows
        ]
    }


# ---------------------------------------------------------------------------
# templates
# ---------------------------------------------------------------------------
def _template_dir(ctx: VaultContext) -> Path:
    path = ctx.root.fono_dir / TEMPLATE_DIR
    path.mkdir(parents=True, exist_ok=True)
    return path


def ensure_default_templates(ctx: VaultContext) -> int:
    """Write the starter templates once, so the feature is discoverable."""

    directory = _template_dir(ctx)
    if any(directory.glob("*.md")):
        return 0
    created = 0
    for name, body in DEFAULT_TEMPLATES.items():
        target = directory / name
        if not target.exists():
            target.write_text(body, encoding="utf-8")
            created += 1
    return created


def list_templates(ctx: VaultContext) -> Dict[str, Any]:
    directory = _template_dir(ctx)
    templates = []
    for path in sorted(directory.glob("*.md")):
        try:
            body = path.read_text(encoding="utf-8")
        except OSError:
            continue
        first_heading = re.search(r"^#\s+(.+)$", body, re.MULTILINE)
        heading = first_heading.group(1).strip() if first_heading else ""
        # A heading of "{{title}}" is a placeholder, not a name to show.
        label = heading if heading and "{{" not in heading else path.stem.replace("-", " ").title()
        templates.append(
            {
                "name": path.stem,
                "file_name": path.name,
                "title": label,
                "preview": body[:400],
                "size_bytes": path.stat().st_size,
            }
        )
    return {"templates": templates}


def create_template(ctx: VaultContext, name: str, body: str) -> Dict[str, Any]:
    clean = validate_item_name(name if name.endswith(".md") else f"{name}.md")
    directory = _template_dir(ctx)
    (directory / clean).write_text(body, encoding="utf-8")
    return list_templates(ctx)


def apply_template(
    ctx: VaultContext,
    template_name: str,
    file_name: str,
    folder_id: Optional[str] = None,
) -> Dict[str, Any]:
    directory = _template_dir(ctx)
    safe = Path(template_name).name
    if not safe.endswith(".md"):
        safe = f"{safe}.md"
    source = directory / safe
    if not source.exists():
        raise not_found("template_not_found", "That template does not exist.", name=template_name)
    try:
        body = source.read_text(encoding="utf-8")
    except OSError as exc:  # pragma: no cover - defensive
        raise ApiError(500, "template_read_failed", "Could not read the template.") from exc

    title = Path(file_name).stem
    now = datetime.now(timezone.utc)
    rendered = (
        body.replace("{{title}}", title)
        .replace("{{date}}", now.strftime("%Y-%m-%d"))
        .replace("{{time}}", now.strftime("%H:%M"))
    )
    item = file_service.create_file(ctx, folder_id, file_name, rendered)
    return {"item": item, "template": safe, "content": rendered}


def graph(ctx: VaultContext, limit: int = 300, focus_id: Optional[str] = None) -> Dict[str, Any]:
    """A capped view of the link graph.

    A few thousand nodes cannot be drawn at once: the browser stops responding and
    the picture says nothing. The server caps what it returns, prefers the most
    connected pages, and always includes the focused page and its neighbours so
    the view stays useful. `truncated` says what was left out and why.
    """

    total_nodes = ctx.conn.execute(
        "SELECT COUNT(*) AS c FROM items WHERE vault_id = ?", (ctx.vault_id,)
    ).fetchone()["c"]
    edges = ctx.conn.execute(
        "SELECT source_item_id, target_item_id FROM links "
        "WHERE target_item_id IS NOT NULL"
    ).fetchall()

    degree: Dict[str, int] = {}
    for edge in edges:
        for key in (edge["source_item_id"], edge["target_item_id"]):
            degree[str(key)] = degree.get(str(key), 0) + 1

    selected: List[str] = []
    if focus_id:
        selected.append(focus_id)
        for edge in edges:
            if edge["source_item_id"] == focus_id and edge["target_item_id"]:
                selected.append(str(edge["target_item_id"]))
            elif edge["target_item_id"] == focus_id:
                selected.append(str(edge["source_item_id"]))
    for item_id, _count in sorted(degree.items(), key=lambda pair: pair[1], reverse=True):
        if len(selected) >= limit:
            break
        if item_id not in selected:
            selected.append(item_id)
    selected = selected[:limit]

    if not selected:
        return {
            "nodes": [],
            "edges": [],
            "total_nodes": int(total_nodes),
            "total_edges": len(edges),
            "returned_nodes": 0,
            "limit": limit,
            "truncated": False,
            "note": "No internal links yet.",
        }

    placeholders = ",".join("?" for _ in selected)
    rows = ctx.conn.execute(
        f"SELECT i.id, i.name, i.rel_path, i.kind, "
        f"COALESCE(p.title, i.name) AS title "
        f"FROM items i LEFT JOIN pages p ON p.item_id = i.id "
        f"WHERE i.id IN ({placeholders})",
        selected,
    ).fetchall()
    node_ids = {str(row["id"]) for row in rows}
    nodes = [
        {
            "id": row["id"],
            "title": row["title"],
            "name": row["name"],
            "rel_path": row["rel_path"],
            "kind": row["kind"],
            "degree": degree.get(str(row["id"]), 0),
        }
        for row in rows
    ]
    kept_edges = [
        {
            "source": edge["source_item_id"],
            "target": edge["target_item_id"],
        }
        for edge in edges
        if str(edge["source_item_id"]) in node_ids and str(edge["target_item_id"]) in node_ids
    ]
    return {
        "nodes": nodes,
        "edges": kept_edges,
        "total_nodes": int(total_nodes),
        "total_edges": len(edges),
        "returned_nodes": len(nodes),
        "limit": limit,
        "truncated": len(nodes) < int(total_nodes) or len(kept_edges) < len(edges),
        "note": (
            f"Showing {len(nodes)} of {int(total_nodes)} items: the most linked pages "
            f"and their connections."
            if len(nodes) < int(total_nodes)
            else "Showing every item."
        ),
    }
