"""Search over the FTS5 index.

The index is written by the indexing path (reconcile, save, upload, watcher) and
read here. A search never touches the filesystem: it is one FTS query joined to
`items` for metadata, so it stays fast no matter how large the Vault is.
"""

from __future__ import annotations

import re
import sqlite3
import time
from typing import Any, Dict, List, Optional

from ..core.errors import bad_request
from ..db.models import now_iso
from .vault_service import VaultContext

#: Words FTS5 treats specially are stripped before the query is built, so a
#: search box can never be used to inject FTS syntax.
TOKEN = re.compile(r"[\w\u0600-\u06FF\u0750-\u077F]+", re.UNICODE)
PHRASE = re.compile(r'"([^"]{1,120})"')

SORTS = {"relevance": "score", "modified": "modified", "name": "name"}


def build_match(query: str) -> str:
    """Turn a user query into a safe FTS5 MATCH expression.

    ``"exact phrase"`` stays a phrase; every other token becomes a prefix term
    joined with AND, which is what people expect from a search box.
    """

    phrases = PHRASE.findall(query)
    remainder = PHRASE.sub(" ", query)
    tokens = TOKEN.findall(remainder)

    parts: List[str] = []
    for phrase in phrases:
        clean = " ".join(TOKEN.findall(phrase))
        if clean:
            parts.append(f'"{clean}"')
    for token in tokens:
        # Every token is quoted, so FTS5 keywords (AND, OR, NOT, NEAR) and
        # column filters typed into the search box are searched for, not obeyed.
        parts.append(f'"{token}"*' if len(token) > 1 else f'"{token}"')
    if not parts:
        raise bad_request("empty_query", "Type something to search for.")
    return " AND ".join(parts)


def search(
    ctx: VaultContext,
    query: str,
    *,
    folder_id: Optional[str] = None,
    kind: Optional[str] = None,
    ext: Optional[str] = None,
    tag: Optional[str] = None,
    modified_since: Optional[str] = None,
    modified_until: Optional[str] = None,
    sort: str = "relevance",
    page: int = 1,
    page_size: Optional[int] = None,
    include_body_snippet: bool = True,
) -> Dict[str, Any]:
    started = time.perf_counter()
    if sort not in SORTS:
        raise bad_request("invalid_sort", f"Sort must be one of: {', '.join(SORTS)}.")
    if kind is not None and kind not in ("file", "folder"):
        raise bad_request("invalid_kind", "Kind must be 'file' or 'folder'.")

    size = page_size or ctx.settings.default_page_size
    if size < 1 or size > ctx.settings.max_page_size:
        raise bad_request(
            "invalid_page_size",
            f"Page size must be between 1 and {ctx.settings.max_page_size}.",
        )
    if page < 1:
        raise bad_request("invalid_page", "Page must be 1 or greater.", page=page)

    match = build_match(query)

    where = ["items_fts MATCH ?", "i.vault_id = ?"]
    params: List[Any] = [match, ctx.vault_id]

    if folder_id:
        folder = ctx.conn.execute(
            "SELECT rel_path FROM items WHERE id = ? AND vault_id = ?",
            (folder_id, ctx.vault_id),
        ).fetchone()
        if folder is None:
            raise bad_request("folder_not_found", "That folder does not exist.", folder_id=folder_id)
        prefix = str(folder["rel_path"])
        if prefix:
            where.append("(i.rel_path = ? OR i.rel_path LIKE ?)")
            params.extend([prefix, prefix + "/%"])
    if kind:
        where.append("i.kind = ?")
        params.append(kind)
    if ext:
        where.append("i.ext = ?")
        params.append(ext if ext.startswith(".") else f".{ext}")
    if tag:
        where.append(
            "i.id IN (SELECT it.item_id FROM item_tags it JOIN tags t ON t.id = it.tag_id "
            "WHERE t.name = ? COLLATE NOCASE)"
        )
        params.append(tag)
    if modified_since:
        where.append("COALESCE(i.modified_at, '') >= ?")
        params.append(modified_since)
    if modified_until:
        where.append("COALESCE(i.modified_at, '') <= ?")
        params.append(modified_until)

    where_sql = " AND ".join(where)

    total = ctx.conn.execute(
        f"SELECT COUNT(*) AS c FROM items_fts JOIN items i ON i.id = items_fts.item_id WHERE {where_sql}",
        params,
    ).fetchone()["c"]

    # bm25 weights follow the column order: item_id, title, body, tags, path.
    # Title and tags matter most; the id is never a signal.
    order_sql = {
        "relevance": "score ASC",
        "modified": "COALESCE(i.modified_at, '') DESC, score ASC",
        "name": "i.name COLLATE NOCASE ASC",
    }[sort]

    offset = (page - 1) * size
    rows = ctx.conn.execute(
        f"""
        SELECT i.id, i.parent_id, i.kind, i.name, i.rel_path, i.ext, i.mime_type,
               i.size_bytes, i.modified_at, i.is_page, i.is_folder_index,
               bm25(items_fts, 0.0, 9.0, 1.0, 6.0, 3.0) AS score,
               snippet(items_fts, 2, '<mark>', '</mark>', '…', 18) AS body_snippet,
               snippet(items_fts, 1, '<mark>', '</mark>', '…', 12) AS title_snippet,
               (SELECT p.title FROM pages p WHERE p.item_id = i.id) AS page_title,
               (SELECT COUNT(*) FROM pages p WHERE p.item_id = i.id) AS has_page
          FROM items_fts
          JOIN items i ON i.id = items_fts.item_id
         WHERE {where_sql}
         ORDER BY {order_sql}
         LIMIT ? OFFSET ?
        """,
        [*params, size, offset],
    ).fetchall()

    results = []
    for row in rows:
        snippet = row["body_snippet"] or ""
        if not include_body_snippet:
            snippet = ""
        if not snippet.strip("… "):
            snippet = ""
        results.append(
            {
                "id": row["id"],
                "kind": row["kind"],
                "name": row["name"],
                "title": row["page_title"] or row["name"],
                "rel_path": row["rel_path"],
                "ext": row["ext"],
                "mime_type": row["mime_type"],
                "size_bytes": row["size_bytes"],
                "modified_at": row["modified_at"],
                "is_page": bool(row["is_page"]) or bool(row["has_page"]),
                "is_folder_index": bool(row["is_folder_index"]),
                "score": round(float(row["score"]), 4),
                "snippet": snippet,
                "title_snippet": row["title_snippet"] or "",
            }
        )

    took_ms = int((time.perf_counter() - started) * 1000)
    return {
        "query": query,
        "match": match,
        "results": results,
        "pagination": {
            "page": page,
            "page_size": size,
            "total": int(total),
            "returned": len(results),
            "total_pages": (int(total) + size - 1) // size if total else 0,
            "has_more": offset + len(results) < int(total),
            "has_previous": page > 1,
        },
        "filters": {
            "folder_id": folder_id,
            "kind": kind,
            "ext": ext,
            "tag": tag,
            "modified_since": modified_since,
            "modified_until": modified_until,
            "sort": sort,
        },
        "took_ms": took_ms,
        "indexed_rows": int(
            ctx.conn.execute("SELECT COUNT(*) AS c FROM items_fts").fetchone()["c"]
        ),
    }


def index_stats(ctx: VaultContext) -> Dict[str, Any]:
    conn = ctx.conn
    fts_rows = conn.execute("SELECT COUNT(*) AS c FROM items_fts").fetchone()["c"]
    items = conn.execute(
        "SELECT COUNT(*) AS c FROM items WHERE vault_id = ?", (ctx.vault_id,)
    ).fetchone()["c"]
    pages = conn.execute("SELECT COUNT(*) AS c FROM pages").fetchone()["c"]
    links = conn.execute("SELECT COUNT(*) AS c FROM links").fetchone()["c"]
    tags = conn.execute("SELECT COUNT(*) AS c FROM tags").fetchone()["c"]
    return {
        "items": int(items),
        "fts_rows": int(fts_rows),
        "pages": int(pages),
        "links": int(links),
        "tags": int(tags),
        "last_scan_at": ctx.vault.last_scan_at,
        "generated_at": now_iso(),
    }
