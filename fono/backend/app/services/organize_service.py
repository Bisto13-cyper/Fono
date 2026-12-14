"""Derived organization data: pages, tags, links and the search index.

Everything here is **derived from the filesystem**. The rows in `pages`, `tags`,
`item_tags`, `links` and `items_fts` are a projection of what the files say, so
they can be thrown away and rebuilt. Nothing here is the only copy of anything.

Two entry points:

* :func:`derive_items` - refresh the derived rows for a set of items (used after a
  save, an upload, or a watcher tick);
* :func:`rebuild_derived` - refresh everything (used by rescan and rebuild).

Both run inside the caller's transaction.
"""

from __future__ import annotations

import json
import re
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from ..db.models import new_id, now_iso
from ..db.connection import transaction
from .index_service import detect_ext
from ..core.paths import VaultRoot
from .vault_service import VaultContext

#: How much of a file is read for search. Bodies are truncated, never required.
MAX_BODY_BYTES = 200_000

#: Files above this are indexed by name and path only.
MAX_INDEX_FILE_BYTES = 4_000_000

BODY_EXTENSIONS = {
    ".md", ".markdown", ".txt", ".html", ".htm", ".csv", ".tsv", ".json",
    ".yaml", ".yml", ".xml", ".log", ".ini", ".toml", ".css", ".js", ".sql",
    ".py", ".sh", ".bat", ".ps1", ".svg",
}

TAG_LINE = re.compile(r"^tags?\s*:\s*(.+)$", re.IGNORECASE)
FRONTMATTER_BOUNDARY = re.compile(r"^---\s*$")
HEADING = re.compile(r"^#{1,3}\s+(.+?)\s*$", re.MULTILINE)
MD_LINK = re.compile(r"(?<!!)\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
WIKI_LINK = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|[^\]]*)?\]\]")
HTML_TAG = re.compile(r"<[^>]+>")
ITEM_LINK = re.compile(r"^item:([0-9a-fA-F-]{36})$")


# ---------------------------------------------------------------------------
# parsing helpers
# ---------------------------------------------------------------------------
def split_frontmatter(text: str) -> Tuple[Dict[str, Any], str]:
    """Split a simple YAML frontmatter block from the body.

    Only the small subset Fono itself writes is understood: ``key: value`` and
    ``key:`` followed by ``- item`` lines. A file with real YAML is left alone -
    its frontmatter is simply part of the body.
    """

    lines = text.splitlines()
    if not lines or not FRONTMATTER_BOUNDARY.match(lines[0]):
        return {}, text
    end = None
    for index in range(1, min(len(lines), 200)):
        if FRONTMATTER_BOUNDARY.match(lines[index]):
            end = index
            break
    if end is None:
        return {}, text

    data: Dict[str, Any] = {}
    key: Optional[str] = None
    for raw in lines[1:end]:
        line = raw.rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        list_item = re.match(r"^\s*-\s+(.*)$", line)
        if list_item and key:
            value = list_item.group(1).strip().strip("\"'")
            if isinstance(data.get(key), list):
                data[key].append(value)
            else:
                data[key] = [value]
            continue
        pair = re.match(r"^([A-Za-z0-9_-]+)\s*:\s*(.*)$", line)
        if not pair:
            key = None
            continue
        key = pair.group(1).lower()
        value = pair.group(2).strip()
        if value.startswith("[") and value.endswith("]"):
            data[key] = [item.strip().strip("\"'") for item in value[1:-1].split(",") if item.strip()]
        elif value == "":
            data[key] = []
        else:
            data[key] = value.strip("\"'")
    return data, "\n".join(lines[end + 1 :])


def extract_title(body: str, fallback: str) -> str:
    match = HEADING.search(body)
    if match:
        title = match.group(1).strip()
        if title:
            return title[:200]
    return fallback


def extract_tags(frontmatter: Dict[str, Any]) -> List[str]:
    raw = frontmatter.get("tags") or frontmatter.get("tag") or []
    if isinstance(raw, str):
        raw = [part for part in re.split(r"[,\s]+", raw) if part]
    tags: List[str] = []
    for value in raw:
        clean = str(value).strip().lstrip("#").strip()
        if clean and len(clean) <= 60 and clean not in tags:
            tags.append(clean)
    return tags


def html_to_text(html: str) -> str:
    text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", html)
    text = HTML_TAG.sub(" ", text)
    text = re.sub(r"&nbsp;?", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def csv_to_text(text: str, limit: int = 20_000) -> str:
    """Every cell value, so a search for a cell finds the table."""

    cells: List[str] = []
    field = ""
    in_quotes = False
    total = 0
    for char in text[:200_000]:
        if in_quotes:
            if char == '"':
                in_quotes = False
            else:
                field += char
        elif char == '"':
            in_quotes = True
        elif char in ",\t\r\n":
            if field.strip():
                value = field.strip()
                cells.append(value)
                total += len(value) + 1
            field = ""
        else:
            field += char
        # The running total is what keeps this linear: summing the list on every
        # character was quadratic and dominated a large CSV's index time.
        if total > limit:
            break
    if field.strip():
        cells.append(field.strip())
    return " ".join(cells)[:limit]


def extract_links(body: str) -> List[Tuple[str, str]]:
    """Return (target, kind) pairs for Markdown and wiki links."""

    found: List[Tuple[str, str]] = []
    for target in MD_LINK.findall(body):
        clean = target.strip()
        if not clean or clean.startswith(("#", "http://", "https://", "mailto:", "/")):
            continue
        found.append((clean, "markdown"))
    for target in WIKI_LINK.findall(body):
        clean = target.strip()
        if clean:
            found.append((clean, "wiki"))
    return found


def body_text(path: Path, name: str, size: int) -> Tuple[str, Optional[str]]:
    """Read a file's searchable text. Returns (text, frontmatter-free body)."""

    ext = detect_ext(name) or ""
    if ext not in BODY_EXTENSIONS or size > MAX_INDEX_FILE_BYTES:
        return "", None
    try:
        raw = path.read_bytes()[:MAX_BODY_BYTES]
    except OSError:
        return "", None
    text = raw.decode("utf-8", errors="replace")
    if text.startswith("\ufeff"):
        text = text[1:]
    if ext in {".md", ".markdown", ".txt"}:
        return text, text
    if ext in {".html", ".htm"}:
        return html_to_text(text), None
    if ext in {".csv", ".tsv"}:
        return csv_to_text(text), None
    if ext == ".json":
        try:
            return json.dumps(json.loads(text), ensure_ascii=False), None
        except (json.JSONDecodeError, ValueError):
            return text, None
    return text, None


# ---------------------------------------------------------------------------
# writes
# ---------------------------------------------------------------------------
def _tag_id(conn: sqlite3.Connection, name: str) -> str:
    row = conn.execute(
        "SELECT id FROM tags WHERE name = ? COLLATE NOCASE", (name,)
    ).fetchone()
    if row:
        return str(row["id"])
    tag_id = new_id()
    conn.execute(
        "INSERT INTO tags (id, name, color, created_at) VALUES (?, ?, NULL, ?)",
        (tag_id, name, now_iso()),
    )
    return tag_id


def set_item_tags(
    conn: sqlite3.Connection,
    item_id: str,
    names: Sequence[str],
    source: str = "frontmatter",
    *,
    cache: Optional[Dict[str, str]] = None,
    cleanup: bool = True,
) -> None:
    """Replace the tags for one item that came from one source.

    `cleanup=False` skips the orphan sweep: it is a full scan of the tag table and
    a batch derive runs it once at the end instead of once per item.
    """

    conn.execute("DELETE FROM item_tags WHERE item_id = ? AND source = ?", (item_id, source))
    for name in names:
        if cache is not None and name in cache:
            tag_id = cache[name]
        else:
            tag_id = _tag_id(conn, name)
            if cache is not None:
                cache[name] = tag_id
        conn.execute(
            "INSERT OR IGNORE INTO item_tags (item_id, tag_id, source) VALUES (?, ?, ?)",
            (item_id, tag_id, source),
        )
    if cleanup:
        # Drop tags nothing points at any more.
        conn.execute("DELETE FROM tags WHERE id NOT IN (SELECT tag_id FROM item_tags)")


def item_tag_names(conn: sqlite3.Connection, item_id: str) -> List[str]:
    rows = conn.execute(
        "SELECT t.name FROM item_tags it JOIN tags t ON t.id = it.tag_id "
        "WHERE it.item_id = ? ORDER BY t.name COLLATE NOCASE",
        (item_id,),
    ).fetchall()
    return [str(row["name"]) for row in rows]


def _nearest_folder_page(
    conn: sqlite3.Connection,
    vault_id: str,
    folder_rel: str,
    cache: Optional[Dict[str, Optional[str]]] = None,
) -> Optional[str]:
    """Walk up from a folder until a folder-backed page is found."""

    if cache is not None and folder_rel in cache:
        return cache[folder_rel]
    found = _nearest_folder_page_uncached(conn, vault_id, folder_rel)
    if cache is not None:
        cache[folder_rel] = found
    return found


def _nearest_folder_page_uncached(
    conn: sqlite3.Connection, vault_id: str, folder_rel: str
) -> Optional[str]:
    current = folder_rel
    while True:
        if current == "":
            return None
        row = conn.execute(
            "SELECT p.item_id FROM pages p JOIN items i ON i.id = p.item_id "
            "WHERE i.vault_id = ? AND i.rel_path = ? AND p.is_folder_page = 1",
            (vault_id, current),
        ).fetchone()
        if row:
            return str(row["item_id"])
        if "/" not in current:
            return None
        current = current.rsplit("/", 1)[0]


def _write_fts(
    conn: sqlite3.Connection,
    item_id: str,
    title: str,
    body: str,
    tags: str,
    path: str,
) -> None:
    conn.execute("DELETE FROM items_fts WHERE item_id = ?", (item_id,))
    conn.execute(
        "INSERT INTO items_fts (item_id, title, body, tags, path) VALUES (?, ?, ?, ?, ?)",
        (item_id, title, body, tags, path),
    )


def derive_items(
    conn: sqlite3.Connection,
    ctx: VaultContext,
    item_ids: Iterable[str],
    *,
    in_transaction: bool = False,
) -> int:
    """Refresh pages, tags, links and FTS rows for the given items."""

    ids = [item_id for item_id in dict.fromkeys(item_ids) if item_id]
    if not ids:
        return 0
    if in_transaction:
        return _derive(conn, ctx.root, ctx.vault_id, ids)
    with transaction(conn):
        return _derive(conn, ctx.root, ctx.vault_id, ids)


def _derive(
    conn: sqlite3.Connection, root: VaultRoot, vault_id: str, ids: List[str]
) -> int:
    """Refresh the derived rows for a list of item ids (caller owns the txn)."""
    # Folders first: a folder page must exist before its files look for a parent.
    rows: List[sqlite3.Row] = []
    for item_id in ids:
        row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        if row is not None:
            rows.append(row)
    rows.sort(key=lambda row: (row["kind"] != "folder", row["rel_path"].count("/")))

    cache: Dict[str, Any] = {"tags": {}, "folders": {}}
    derived = 0
    for row in rows:
        derived += _derive_one(conn, root, vault_id, row, cache=cache)
    if cache["tags"]:
        conn.execute("DELETE FROM tags WHERE id NOT IN (SELECT tag_id FROM item_tags)")
    return derived


def _derive_one(
    conn: sqlite3.Connection,
    root: VaultRoot,
    vault_id: str,
    row: sqlite3.Row,
    cache: Optional[Dict[str, Any]] = None,
) -> int:
    item_id = str(row["id"])
    rel_path = str(row["rel_path"])
    name = str(row["name"])
    kind = str(row["kind"])
    ext = (row["ext"] or "").lower()
    path = root.absolute(rel_path)
    touched = 0

    # A stale page row for something that is no longer a page goes away.
    conn.execute("DELETE FROM links WHERE source_item_id = ?", (item_id,))

    if kind == "folder":
        index_row = conn.execute(
            # Case-insensitive: macOS and Windows treat Index.md and index.md
            # as the same name, so the folder page rule has to as well.
            "SELECT * FROM items WHERE vault_id = ? AND parent_id = ? "
            "AND lower(name) IN ('index.md', 'index.markdown') ORDER BY name LIMIT 1",
            (vault_id, item_id),
        ).fetchone()
        if index_row is None:
            # No page, but the folder's own name still has to be findable.
            conn.execute("DELETE FROM pages WHERE item_id = ?", (item_id,))
            _write_fts(conn, item_id, name, "", "", rel_path)
            set_item_tags(conn, item_id, [], cache=cache["tags"], cleanup=False)
            return 1
        text, _ = body_text(
            root.absolute(str(index_row["rel_path"])),
            str(index_row["name"]),
            int(index_row["size_bytes"]),
        )
        frontmatter, body = split_frontmatter(text)
        title = str(frontmatter.get("title") or "").strip() or extract_title(body or text, name)
        _upsert_page(
            conn,
            item_id=item_id,
            index_item_id=str(index_row["id"]),
            title=title,
            is_folder_page=True,
            icon=frontmatter.get("icon"),
            cover=frontmatter.get("cover"),
            folder_rel=rel_path,
            vault_id=vault_id,
            cache=cache,
        )
        # This folder is now a page: any cached "no page here" answer for it or
        # its descendants is stale.
        folders = cache["folders"]
        for key in [
            key for key in folders if key == rel_path or key.startswith(rel_path + "/")
        ]:
            folders.pop(key, None)
        set_item_tags(
            conn,
            item_id,
            extract_tags(frontmatter),
            cache=cache["tags"],
            cleanup=False,
        )
        _write_fts(conn, item_id, title, body or text, " ".join(extract_tags(frontmatter)), rel_path)
        touched += 1
        return touched

    # A file
    text, body = body_text(path, name, int(row["size_bytes"]))
    frontmatter: Dict[str, Any] = {}
    links: List[Tuple[str, str]] = []
    if ext in {".md", ".markdown"}:
        frontmatter, body = split_frontmatter(text)
        links = extract_links(body or "")
    is_page = bool(row["is_page"])
    tags = extract_tags(frontmatter)
    # An `index.md` is the content of the folder's own page, so the folder item
    # carries its title, tags and text. This row only stays findable by name.
    is_folder_index = name.lower() in {"index.md", "index.markdown"}

    if is_page and not is_folder_index:
        title = str(frontmatter.get("title") or "").strip() or extract_title(body or text, Path(name).stem)
        folder_rel = rel_path.rsplit("/", 1)[0] if "/" in rel_path else ""
        _upsert_page(
            conn,
            item_id=item_id,
            index_item_id=None,
            title=title,
            is_folder_page=False,
            icon=frontmatter.get("icon"),
            cover=frontmatter.get("cover"),
            folder_rel=folder_rel,
            vault_id=vault_id,
            cache=cache,
        )
        _write_fts(conn, item_id, title, body or text, " ".join(tags), rel_path)
    elif is_folder_index:
        conn.execute("DELETE FROM pages WHERE item_id = ?", (item_id,))
        _write_fts(conn, item_id, name, "", " ".join(tags), rel_path)
    else:
        conn.execute("DELETE FROM pages WHERE item_id = ?", (item_id,))
        _write_fts(conn, item_id, name, text, " ".join(tags), rel_path)
    touched += 1

    set_item_tags(conn, item_id, tags, cache=cache["tags"], cleanup=False)
    for target, link_kind in links:
        resolved = _resolve_link(conn, vault_id, rel_path, target)
        conn.execute(
            "INSERT INTO links (id, source_item_id, target_item_id, raw_target, kind, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (new_id(), item_id, resolved, target, link_kind, now_iso()),
        )
        touched += 1
    return touched


def _upsert_page(
    conn: sqlite3.Connection,
    *,
    item_id: str,
    index_item_id: Optional[str],
    title: str,
    is_folder_page: bool,
    icon: Any,
    cover: Any,
    folder_rel: str,
    vault_id: str,
    cache: Optional[Dict[str, Any]] = None,
) -> None:
    parent = _nearest_folder_page(
        conn, vault_id, folder_rel, cache["folders"] if cache else None
    )
    if parent == item_id:  # a folder page is not its own child
        parent = None
    existing = conn.execute(
        "SELECT title, title_source, icon, cover FROM pages WHERE item_id = ?", (item_id,)
    ).fetchone()
    # A title the user typed is an override and survives a re-index; a derived
    # title follows the file. Icons and covers only ever come from the user.
    manual_title = None
    explicit_icon = None
    explicit_cover = None
    if existing:
        if existing["title_source"] == "manual":
            manual_title = existing["title"]
        explicit_icon = existing["icon"]
        explicit_cover = existing["cover"]
    conn.execute(
        """
        INSERT INTO pages (item_id, index_item_id, title, title_source, icon, cover,
                           parent_page_id, is_folder_page, updated_at)
        VALUES (?, ?, ?, 'derived', ?, ?, ?, ?, ?)
        ON CONFLICT(item_id) DO UPDATE SET
            index_item_id = excluded.index_item_id,
            title = excluded.title,
            icon = excluded.icon,
            cover = excluded.cover,
            parent_page_id = excluded.parent_page_id,
            is_folder_page = excluded.is_folder_page,
            updated_at = excluded.updated_at
        """,
        (
            item_id,
            index_item_id,
            (manual_title or title)[:200],
            icon if icon is not None else explicit_icon,
            cover if cover is not None else explicit_cover,
            parent,
            1 if is_folder_page else 0,
            now_iso(),
        ),
    )


def _resolve_link(
    conn: sqlite3.Connection, vault_id: str, source_rel: str, target: str
) -> Optional[str]:
    item_match = ITEM_LINK.match(target)
    if item_match:
        row = conn.execute(
            "SELECT id FROM items WHERE vault_id = ? AND id = ?",
            (vault_id, item_match.group(1)),
        ).fetchone()
        return str(row["id"]) if row else None

    base = source_rel.rsplit("/", 1)[0] if "/" in source_rel else ""
    candidate = target
    if target.startswith("./"):
        candidate = target[2:]
    resolved_rel = f"{base}/{candidate}" if base else candidate
    normalised: List[str] = []
    for segment in resolved_rel.replace("\\", "/").split("/"):
        if segment in ("", "."):
            continue
        if segment == "..":
            if normalised:
                normalised.pop()
            continue
        normalised.append(segment)
    rel = "/".join(normalised)
    row = conn.execute(
        "SELECT id FROM items WHERE vault_id = ? AND rel_path = ?", (vault_id, rel)
    ).fetchone()
    if row:
        return str(row["id"])
    # Fall back to a name match, which is how `[[wiki links]]` are written.
    # Matching the item table (not the pages table) keeps this independent of
    # the order pages happen to be derived in.
    row = conn.execute(
        """
        SELECT i.id FROM items i
          LEFT JOIN pages p ON p.item_id = i.id
         WHERE i.vault_id = ?
           AND (
                lower(i.name) = lower(?)
             OR lower(i.name) = lower(?) || '.md'
             OR lower(i.name) = lower(?) || '.markdown'
             OR lower(p.title) = lower(?)
           )
         ORDER BY (i.kind = 'folder') DESC, length(i.rel_path)
         LIMIT 1
        """,
        (vault_id, target, target, target, target),
    ).fetchone()
    return str(row["id"]) if row else None


def remove_derived(conn: sqlite3.Connection, item_ids: Sequence[str]) -> None:
    for item_id in item_ids:
        conn.execute("DELETE FROM pages WHERE item_id = ?", (item_id,))
        conn.execute("DELETE FROM items_fts WHERE item_id = ?", (item_id,))
        conn.execute("DELETE FROM item_tags WHERE item_id = ?", (item_id,))
        conn.execute("DELETE FROM links WHERE source_item_id = ?", (item_id,))
        conn.execute("UPDATE links SET target_item_id = NULL WHERE target_item_id = ?", (item_id,))


def cleanup_orphans(conn: sqlite3.Connection) -> Dict[str, int]:
    """Drop derived rows whose item is gone (FTS has no foreign key)."""

    fts = conn.execute(
        "DELETE FROM items_fts WHERE item_id NOT IN (SELECT id FROM items)"
    ).rowcount
    links = conn.execute(
        "DELETE FROM links WHERE source_item_id NOT IN (SELECT id FROM items)"
    ).rowcount
    tags = conn.execute(
        "DELETE FROM tags WHERE id NOT IN (SELECT tag_id FROM item_tags)"
    ).rowcount
    return {"fts": int(fts), "links": int(links), "tags": int(tags)}


def ensure_derived(ctx: VaultContext) -> Dict[str, Any]:
    """Derive only the items that have no search row yet.

    Opening a Vault used to rebuild every derived table, which cost ten seconds on
    a few thousand files. It now fills in what is missing and leaves the rest
    alone; "Rebuild index" is the explicit full rebuild.
    """

    started = time.perf_counter()
    # Two linear reads instead of a join: `items_fts.item_id` is UNINDEXED, so a
    # join against it is a full scan of the virtual table per item.
    indexed = {row[0] for row in ctx.conn.execute("SELECT item_id FROM items_fts")}
    rows = ctx.conn.execute(
        "SELECT id FROM items WHERE vault_id = ?", (ctx.vault_id,)
    ).fetchall()
    ids = [str(row["id"]) for row in rows if str(row["id"]) not in indexed]
    if ids:
        with transaction(ctx.conn):
            _derive(ctx.conn, ctx.root, ctx.vault_id, ids)
    return {
        "derived": len(ids),
        "duration_ms": int((time.perf_counter() - started) * 1000),
    }


def rebuild_derived(ctx: VaultContext) -> Dict[str, Any]:
    """Recompute every derived table from the items table and the files."""

    started = time.perf_counter()
    conn = ctx.conn
    with transaction(conn):
        # Metadata the user typed (a title override, an icon, a cover) exists
        # only in the database, so it is carried across the rebuild by hand.
        manual = conn.execute(
            "SELECT item_id, title, title_source, icon, cover FROM pages "
            "WHERE title_source = 'manual' OR icon IS NOT NULL OR cover IS NOT NULL"
        ).fetchall()
        conn.execute("DELETE FROM items_fts")
        conn.execute("DELETE FROM links")
        conn.execute("DELETE FROM pages")
        conn.execute("DELETE FROM item_tags")
        conn.execute("DELETE FROM tags")
        rows = conn.execute(
            "SELECT id FROM items WHERE vault_id = ? ORDER BY rel_path", (ctx.vault_id,)
        ).fetchall()
        ids = [str(row["id"]) for row in rows]
        # Two passes: all pages and FTS rows first, then links resolve against a
        # complete item table.
        _derive(conn, ctx.root, ctx.vault_id, ids)
        restored = 0
        for row in manual:
            exists = conn.execute(
                "SELECT 1 FROM items WHERE id = ?", (row["item_id"],)
            ).fetchone()
            if exists is None:
                continue
            conn.execute(
                "UPDATE pages SET title = ?, title_source = ?, icon = ?, cover = ? "
                "WHERE item_id = ?",
                (
                    row["title"],
                    row["title_source"],
                    row["icon"],
                    row["cover"],
                    row["item_id"],
                ),
            )
            restored += 1
        fts_rows = conn.execute("SELECT COUNT(*) AS c FROM items_fts").fetchone()["c"]
        link_rows = conn.execute("SELECT COUNT(*) AS c FROM links").fetchone()["c"]
        page_rows = conn.execute("SELECT COUNT(*) AS c FROM pages").fetchone()["c"]
        tag_rows = conn.execute("SELECT COUNT(*) AS c FROM tags").fetchone()["c"]
    return {
        "items": len(ids),
        "pages": int(page_rows),
        "links": int(link_rows),
        "tags": int(tag_rows),
        "fts_rows": int(fts_rows),
        "manual_metadata_restored": restored,
        "duration_ms": int((time.perf_counter() - started) * 1000),
    }
