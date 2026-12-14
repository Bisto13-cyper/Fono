# Fono database design (ERD)

Database: SQLite 3, one file per Vault at `<Vault>/.fono/database.sqlite`.

Phase 1 creates three tables: `vaults`, `items`, `trash_items`. The rest of the
model from the specification is designed here and lands in Phase 3 and Phase 4;
those tables are marked as planned so nobody assumes they exist yet.

## Rules the schema follows

- `PRAGMA foreign_keys = ON` on every connection (verified in tests).
- One row per Vault in `vaults`; one row per indexed file or folder in `items`.
- Internal ids are UUID4 strings and never change. Paths are attributes, not keys.
- `rel_path` is unique per Vault, which makes path collisions impossible at the
  database level even if two requests race.
- Deletes cascade: removing a folder row removes its children rows.
- Every multi-step change runs inside `BEGIN IMMEDIATE` / `COMMIT`.
- The index is rebuildable: deleting `items` and rescanning rebuilds it from the
  filesystem. No user content lives only in SQLite.

## Phase 1 ERD

```
┌─────────────────────────────────────┐
│ vaults                              │
├─────────────────────────────────────┤
│ id             TEXT  PK (uuid)      │
│ root_path      TEXT  UNIQUE NOT NULL│
│ name           TEXT  NOT NULL       │
│ schema_version INTEGER NOT NULL     │
│ settings_json  TEXT  NOT NULL '{}'  │
│ created_at     TEXT  NOT NULL       │
│ last_opened_at TEXT  NOT NULL       │
│ last_scan_at   TEXT  NULL           │
└───────────────┬─────────────────────┘
                │ 1
                │
                │ N
┌───────────────▼─────────────────────┐          ┌──────────────────────────────┐
│ items                               │          │ trash_items                  │
├─────────────────────────────────────┤          ├──────────────────────────────┤
│ id              TEXT PK (uuid)      │          │ id                TEXT PK    │
│ vault_id        TEXT FK → vaults.id │◄────┐    │ vault_id          TEXT FK    │
│ parent_id       TEXT FK → items.id  │     │    │                   → vaults.id│
│                 NULL for root       │     │    │ original_item_id  TEXT NULL  │
│ kind            TEXT file|folder    │     └────┤   (historical, no FK)        │
│ name            TEXT NOT NULL       │          │ name              TEXT       │
│ rel_path        TEXT NOT NULL       │          │ kind              TEXT       │
│ ext             TEXT NULL           │          │ original_rel_path TEXT       │
│ mime_type       TEXT NULL           │          │ trash_rel_path    TEXT UNIQ  │
│ size_bytes      INTEGER NOT NULL 0  │          │ size_bytes        INTEGER    │
│ created_at      TEXT NULL           │          │ deleted_at        TEXT       │
│ modified_at     TEXT NULL           │          │ expires_at        TEXT NULL  │
│ mtime_ns        INTEGER NULL        │          │ restored_at       TEXT NULL  │
│ is_page         INTEGER 0|1         │          └──────────────────────────────┘
│ is_folder_index INTEGER 0|1         │
│ indexed_at      TEXT NOT NULL       │
│ UNIQUE (vault_id, rel_path)         │
└─────────────────────────────────────┘
        ▲ parent_id self reference
        └── items.id (ON DELETE CASCADE)
```

### `vaults`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | TEXT PK | UUID4, written into `.fono/config.json` so reopening keeps the id |
| `root_path` | TEXT UNIQUE | Absolute, resolved path. Unique, so a folder is one Vault |
| `name` | TEXT | Folder name, shown in the UI |
| `schema_version` | INTEGER | Highest applied migration |
| `settings_json` | TEXT | Reserved for per-Vault settings (JSON object) |
| `created_at`, `last_opened_at`, `last_scan_at` | TEXT | ISO 8601 UTC |

### `items`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | TEXT PK | UUID4. Stable across rename and move |
| `vault_id` | TEXT FK | `ON DELETE CASCADE` |
| `parent_id` | TEXT FK, NULL | `ON DELETE CASCADE`; `NULL` only for the Vault root |
| `kind` | TEXT | `file` or `folder` (`CHECK`) |
| `name` | TEXT | Single name, validated for Windows/macOS portability |
| `rel_path` | TEXT | `/` separated, `''` for the root |
| `ext` | TEXT | Lower-case with dot, `NULL` for folders |
| `mime_type` | TEXT | Best-effort guess, metadata only |
| `size_bytes` | INTEGER | `0` for folders |
| `created_at`, `modified_at` | TEXT | From the filesystem |
| `mtime_ns` | INTEGER | Precise change detection during a rescan |
| `is_page` | INTEGER | 1 for `.md`, `.markdown`, `.html`, `.htm` |
| `is_folder_index` | INTEGER | 1 for `index.md` / `index.markdown` |
| `indexed_at` | TEXT | When this row was last written |

Indexes: `(vault_id, parent_id, kind, name)`, `(vault_id, kind)`,
`(vault_id, name COLLATE NOCASE)`, `(vault_id, ext)`, `(vault_id, size_bytes)`,
`(vault_id, modified_at)`, `(vault_id, rel_path)`, `(parent_id)`.

The first index covers the listing query (children of a folder, sorted by name);
the rest cover each sort column so a large folder never sorts in memory.

### `trash_items`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | TEXT PK | Also the folder name inside `.fono/trash/` |
| `vault_id` | TEXT FK | `ON DELETE CASCADE` |
| `original_item_id` | TEXT | Historical id, deliberately **not** a foreign key: the item row is deleted when trashed |
| `name` | TEXT | Original name |
| `kind` | TEXT | `file` or `folder` |
| `original_rel_path` | TEXT | Where restore should put it back |
| `trash_rel_path` | TEXT UNIQUE | `.fono/trash/<id>/<name>` |
| `size_bytes` | INTEGER | File size, or the sum of the folder's indexed children |
| `deleted_at` | TEXT | ISO 8601 |
| `expires_at` | TEXT | `deleted_at + retention days` (default 30) |
| `restored_at` | TEXT NULL | Set on restore; restored rows stay as an audit trail |

Indexes: `(vault_id, deleted_at)`, `(vault_id, expires_at)`.

Trash payloads live on disk under `.fono/trash/<trash id>/`, so a restore is a
move, not a copy. If a payload is missing, the API says so
(`trash_payload_missing`) instead of failing silently.

## Planned tables (not in Phase 1)

Designed now so the Phase 1 schema does not have to be reshaped later.

| Table | Phase | Purpose | Key columns |
| --- | --- | --- | --- |
| `pages` | 3 | Page metadata for a file or folder-backed page | `item_id FK`, `title`, `icon`, `cover`, `parent_page_id` |
| `tags` | 3 | Tag definitions | `id`, `name UNIQUE`, `color` |
| `item_tags` | 3 | Many-to-many item/tag | `item_id`, `tag_id`, PK on both |
| `links` | 3 | Internal links between items | `source_item_id`, `target_item_id`, `raw_target` |
| `favorites` | 3 | Favourited items | `item_id PK`, `created_at` |
| `recent_items` | 3 | Recently opened items | `item_id PK`, `opened_at` |
| `items_fts` | 3 | FTS5 virtual table over content | `item_id UNINDEXED`, `title`, `body` |
| `file_revisions` | 2 | Optional revision metadata | `item_id`, `backup_path`, `created_at` |
| `integrations` | 4 | Provider connection metadata | `provider`, `account_label`, `created_at` |
| `external_mappings` | 4 | Local id ↔ Notion/Sheets id | `item_id`, `provider`, `external_id` |
| `sync_jobs` | 4 | Import/export job state | `id`, `provider`, `kind`, `state`, `progress` |
| `sync_logs` | 4 | Operation history and errors | `job_id`, `level`, `message`, `created_at` |

Relationships to add later: `pages.item_id → items.id`, `links.* →
items.id`, `item_tags → items.id` and `tags.id`, `external_mappings.item_id →
items.id`. All `ON DELETE CASCADE` except `external_mappings`, which uses
`ON DELETE SET NULL` so a remote record is never orphaned silently.

## Phase 2: no schema change

The editors needed content versions and an attachments rule, and neither added a
table or a column:

- a file's **version** is the SHA-256 of its bytes, computed from the filesystem
  on read and checked on write, so it can never drift from the file;
- **attachments** are ordinary `items` rows under `assets/` beside their page,
  found by path, with no sidecar table;
- a successful content save updates the existing `items` row's `size_bytes`,
  `mtime_ns` and `modified_at`.

Schema version stays at **1**. If a later phase needs to keep the version of a
file that is not on disk (for example an unsaved draft), that is the point to add
a column, not before.

## Migration history

| Version | File | Contents |
| --- | --- | --- |
| 1 | `001_initial.sql` | `vaults`, `items`, `trash_items`, indexes |
