-- Migration 001: Phase 1 schema.
--
-- Tables in scope for Phase 1: vaults, items, trash_items.
-- The rest of the model (pages, tags, links, favorites, recent_items,
-- external_mappings, integrations, sync_jobs, sync_logs, file_revisions) is
-- designed in docs/erd.md and arrives in Phase 3 and Phase 4.

CREATE TABLE vaults (
    id             TEXT PRIMARY KEY,
    root_path      TEXT NOT NULL UNIQUE,
    name           TEXT NOT NULL,
    schema_version INTEGER NOT NULL DEFAULT 1,
    settings_json  TEXT NOT NULL DEFAULT '{}',
    created_at     TEXT NOT NULL,
    last_opened_at TEXT NOT NULL,
    last_scan_at   TEXT
);

CREATE TABLE items (
    id              TEXT PRIMARY KEY,
    vault_id        TEXT NOT NULL REFERENCES vaults(id) ON DELETE CASCADE,
    parent_id       TEXT REFERENCES items(id) ON DELETE CASCADE,
    kind            TEXT NOT NULL CHECK (kind IN ('file', 'folder')),
    name            TEXT NOT NULL,
    rel_path        TEXT NOT NULL,
    ext             TEXT,
    mime_type       TEXT,
    size_bytes      INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT,
    modified_at     TEXT,
    mtime_ns        INTEGER,
    is_page         INTEGER NOT NULL DEFAULT 0 CHECK (is_page IN (0, 1)),
    is_folder_index INTEGER NOT NULL DEFAULT 0 CHECK (is_folder_index IN (0, 1)),
    indexed_at      TEXT NOT NULL,
    UNIQUE (vault_id, rel_path)
);

CREATE INDEX idx_items_parent ON items (vault_id, parent_id, kind, name);
CREATE INDEX idx_items_kind ON items (vault_id, kind);
CREATE INDEX idx_items_name ON items (vault_id, name COLLATE NOCASE);
CREATE INDEX idx_items_ext ON items (vault_id, ext);
CREATE INDEX idx_items_size ON items (vault_id, size_bytes);
CREATE INDEX idx_items_modified ON items (vault_id, modified_at);
CREATE INDEX idx_items_path ON items (vault_id, rel_path);
CREATE INDEX idx_items_parent_only ON items (parent_id);

CREATE TABLE trash_items (
    id                TEXT PRIMARY KEY,
    vault_id          TEXT NOT NULL REFERENCES vaults(id) ON DELETE CASCADE,
    original_item_id  TEXT,
    name              TEXT NOT NULL,
    kind              TEXT NOT NULL CHECK (kind IN ('file', 'folder')),
    original_rel_path TEXT NOT NULL,
    trash_rel_path    TEXT NOT NULL UNIQUE,
    size_bytes        INTEGER NOT NULL DEFAULT 0,
    deleted_at        TEXT NOT NULL,
    expires_at        TEXT,
    restored_at       TEXT
);

CREATE INDEX idx_trash_deleted ON trash_items (vault_id, deleted_at);
CREATE INDEX idx_trash_expires ON trash_items (vault_id, expires_at);
