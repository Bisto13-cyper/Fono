-- Migration 002: Phase 3 - pages, organization and search.
--
-- Adds the tables the specification designs for organization (pages, tags,
-- item_tags, links, favorites, recent_items) plus a separate FTS5 index.
--
-- The full-text index is deliberately its own virtual table and not a column on
-- items: metadata queries stay fast and independent, and the whole FTS table can
-- be dropped and rebuilt without touching the item index.

CREATE TABLE pages (
    item_id        TEXT PRIMARY KEY REFERENCES items(id) ON DELETE CASCADE,
    index_item_id  TEXT REFERENCES items(id) ON DELETE SET NULL,
    title          TEXT NOT NULL,
    title_source   TEXT NOT NULL DEFAULT 'derived' CHECK (title_source IN ('derived', 'manual')),
    icon           TEXT,
    cover          TEXT,
    parent_page_id TEXT REFERENCES items(id) ON DELETE SET NULL,
    is_folder_page INTEGER NOT NULL DEFAULT 0 CHECK (is_folder_page IN (0, 1)),
    updated_at     TEXT NOT NULL
);

CREATE INDEX idx_pages_parent ON pages (parent_page_id);
CREATE INDEX idx_pages_title ON pages (title COLLATE NOCASE);

CREATE TABLE tags (
    id         TEXT PRIMARY KEY,
    name       TEXT NOT NULL UNIQUE COLLATE NOCASE,
    color      TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE item_tags (
    item_id TEXT NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    tag_id  TEXT NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    source  TEXT NOT NULL DEFAULT 'frontmatter',
    PRIMARY KEY (item_id, tag_id)
);

CREATE INDEX idx_item_tags_tag ON item_tags (tag_id);

CREATE TABLE links (
    id               TEXT PRIMARY KEY,
    source_item_id   TEXT NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    target_item_id   TEXT REFERENCES items(id) ON DELETE SET NULL,
    raw_target       TEXT NOT NULL,
    kind             TEXT NOT NULL,
    created_at       TEXT NOT NULL
);

CREATE INDEX idx_links_source ON links (source_item_id);
CREATE INDEX idx_links_target ON links (target_item_id);

CREATE TABLE favorites (
    item_id    TEXT PRIMARY KEY REFERENCES items(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL
);

CREATE TABLE recent_items (
    item_id   TEXT PRIMARY KEY REFERENCES items(id) ON DELETE CASCADE,
    opened_at TEXT NOT NULL
);

CREATE INDEX idx_recent_opened ON recent_items (opened_at);

-- Full-text index. One row per item, holding everything searchable about it:
-- title, body text, tag names and the path. `item_id` is UNINDEXED so it is
-- stored but never tokenized.
CREATE VIRTUAL TABLE items_fts USING fts5(
    item_id UNINDEXED,
    title,
    body,
    tags,
    path,
    tokenize = 'unicode61 remove_diacritics 2'
);
