# Migration strategy

Fono ships with a database that changes shape as the product grows. The rules
below keep a user's Vault safe across upgrades.

## How it works today

- Migrations are numbered `.sql` files in `backend/app/db/migrations/`
  (`001_initial.sql`, `002_…`, and so on).
- `MIGRATIONS` in `backend/app/db/migrations/__init__.py` lists them in order.
- `apply_migrations(conn)` runs every migration newer than the highest applied
  version. It is called when a Vault is opened and on every request that opens a
  Vault, so an upgraded app fixes an old Vault before serving anything.
- `schema_migrations (version, name, applied_at)` records what ran.
  `PRAGMA user_version` mirrors the highest version for a cheap check.
- Each file runs inside one transaction (`BEGIN IMMEDIATE` … `COMMIT`). A failure
  rolls back the whole file, leaving the database on the previous version.
- Statements are executed one at a time (`split_statements`), because
  `executescript` commits implicitly and would break that transaction.

## Rules for adding a migration

1. **Append, never edit.** A migration that has shipped is immutable. Fix a
   mistake with a new numbered file.
2. **One concern per file**, with a short header comment explaining why.
3. **Forward only.** No down migrations: restoring a Vault from a backup is the
   rollback path, and the index is rebuildable from the filesystem anyway.
4. **Never destroy user content.** Adding a column, backfilling it, then dropping
   the old one is three steps across two releases when data must be preserved.
5. **Keep SQLite limits in mind.** `ALTER TABLE` supports `ADD COLUMN`,
   `RENAME COLUMN`, `RENAME TO`, `DROP COLUMN` (3.35+). Anything else needs the
   table-rebuild pattern: create `…_new`, copy, drop, rename, recreate indexes.
6. **Update `docs/erd.md`** in the same change so the design and the code never
   disagree.

## History

| Version | Migration | What it added |
| --- | --- | --- |
| 1 | `001_initial.sql` | `vaults`, `items`, `trash`, `app_meta`, `scan_errors` |
| 2 | `002_pages_and_search.sql` | `pages`, `tags`, `item_tags`, `links`, `favorites`, `recent_items`, `items_fts` (FTS5) |
| 3 | `003_integrations.sql` | `integrations`, `external_mappings`, `sync_jobs`, `sync_logs` |

## Rebuild and recovery

- `items` and `trash_items` are metadata. Deleting them and calling
  `POST /api/index/rescan` rebuilds `items` from the filesystem. That is the
  recovery path if the index is ever corrupted.
- Trash payloads are ordinary files under `.fono/trash/`. If the database is
  lost, the payloads are still there and can be moved back by hand.
- Backups (Phase 5) will copy the SQLite file with the backup API or a
  checkpointed copy, never by copying a file that is mid-write.

## Version bump checklist

1. Add `002_whatever.sql` and register it in `MIGRATIONS`.
2. Write a test that opens a database at version 1, applies migrations and
   asserts the new shape.
3. Bump `VERSION` in `backend/app/core/config.py` and add a `CHANGELOG.md` line.
4. Note the change in `docs/erd.md` and the migration history table.
