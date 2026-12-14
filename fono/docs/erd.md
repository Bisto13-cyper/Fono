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

## Phase 3 ERD (schema version 2)

Metadata and full-text search live in separate tables. The item table stays the
one list of files and folders; everything below is derived from it and from the
files, and can be thrown away and rebuilt.

```
items 1---1 pages          page metadata: title, title_source, icon, cover,
                           parent_page_id, is_folder_page, index_item_id
items 1---n links          source_item_id -> target_item_id (nullable), raw_target, kind
items n---n tags           through item_tags
items 1---1 favorites      created_at
items 1---1 recent_items   opened_at
items 1---1 items_fts      FTS5 virtual table: title, body, tags, path
```

- `pages.title_source` is `derived` (from the file's heading) or `manual` (typed
  in Fono). A manual title is never written into the file.
- `links.target_item_id` is `NULL` when the target does not exist yet, so a
  dangling link is visible instead of silently dropped.
- `items_fts` is a separate FTS5 table rather than a column on `items`, so the
  full-text index can be dropped and rebuilt without touching the item table.
- `recent_items` and `favorites` are one row per item (`PRIMARY KEY item_id`), so
  opening a page twice keeps one row with the newer timestamp.

## Phase 4 ERD (schema version 3)

```
integrations       one row per provider: status, credential_source,
                   last_checked_at, last_error  (no credential, ever)
external_mappings  provider + external_type + external_id  <->  local_item_id
                   UNIQUE (provider, external_type, external_id)
sync_jobs          one row per import or export: direction, kind, status,
                   summary, detail (JSON), backup_path, warnings, timings
sync_logs          job_id, level, message, detail  (readable history and errors)
```

- `external_mappings.local_item_id` is `ON DELETE SET NULL`, so deleting a local
  file leaves the record that it once came from Notion, without a dangling id.
- `sync_jobs.detail` is JSON on purpose: an import's unsupported blocks and a
  replaced sheet's previous values are different shapes, and both are evidence a
  user may want to read later.
- `sync_logs` rows cascade with their job.
- No credential column exists anywhere: see `docs/decisions.md`.

## Phase 5: no schema change

Backups, recovery, the graph and the interface changes in 0.5.0 need no new
table. A backup is a folder on disk, the graph is a query over `links` and
`items`, and the recovery path rebuilds the existing schema from the files.

## Migration history

| Version | File | Contents |
| --- | --- | --- |
| 1 | `001_initial.sql` | `vaults`, `items`, `trash_items`, indexes |
