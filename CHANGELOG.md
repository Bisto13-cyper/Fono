# Changelog

All notable changes to Fono are recorded here. This project follows
[Semantic Versioning](https://semver.org/) loosely: the version moves when a
phase lands, not on every commit.

## [0.1.0] - 2026-12-14

First delivery: Phase 0 (design) and Phase 1 (core foundation and file manager).

### Added - Phase 0 documents

- `docs/api-contract.md` - every endpoint in scope with full request and
  response shapes, error codes, pagination and reserved endpoints for later
  phases.
- `docs/erd.md` - the Phase 1 ERD (`vaults`, `items`, `trash_items`), all
  indexes, and the tables planned for Phases 2-4.
- `docs/migrations.md` - numbered SQL migrations, one transaction per file,
  append-only rules, rebuild path.
- `docs/file-page-mapping.md` - stable UUIDs, what counts as a page, `index.md`
  for folder-backed pages, rename/move behaviour, attachments.
- `docs/wireframes.md` - desktop and mobile layout notes, all UI states,
  accessibility and interaction rules.
- `docs/decisions.md` - the four v1 decisions (one active Vault, `index.md`,
  no browser upload, 30-day Trash) plus the smaller calls made while building.

### Added - Phase 1 backend

- FastAPI application (`backend/app/main.py`) bound to `127.0.0.1`, serving the
  frontend from the same origin, with a local-origin guard on every
  state-changing request.
- Vault selection and validation: refuses a path that does not exist, is not a
  directory, or is not writable (write probe, not just a permission bit).
  Remembers the active Vault in `~/.fono/config.json` and keeps a
  `.fono/config.json` inside the Vault with its stable id.
- SQLite with `foreign_keys = ON`, WAL journal, `BEGIN IMMEDIATE` transactions,
  and a versioned migration (`001_initial`) recorded in `schema_migrations`.
- Tables `vaults`, `items`, `trash_items` with the indexes the listing queries
  need.
- Initial filesystem scanner: walks the Vault, records metadata only (name,
  path, kind, size, timestamps, MIME guess), skips `.fono`, never follows or
  indexes symlinks.
- Reconciliation (`POST /api/index/rescan`) that adds, updates and removes rows
  to match the disk, including renames done outside Fono.
- Listing with page based pagination (`page`, `page_size`, `total`, `has_more`),
  sorting by name, type, size, modified or created, folders first, stable order.
- Lazy folder tree (`GET /api/folders/tree`) returning immediate child folders
  with `has_children`.
- File operations: create file, create folder, rename (folder renames rewrite
  descendant paths), move, copy (files and whole folder trees, `Name (copy)`
  naming), delete to Trash, restore, permanent delete behind `confirm: true`.
- Trash with `expires_at`, `payload_present`, explicit purge of expired entries.
- Path safety: `..` rejected outright, absolute paths and Windows drive paths
  rejected, symlinks resolving outside the Vault rejected, portable name
  validation (reserved device names, invalid characters, trailing dot or space),
  atomic writes through a temp file.
- Consistent error envelope with stable codes and `details.suggested_name` on
  conflicts.

### Added - Phase 1 frontend

- Vanilla JS modules (no build step): API client, store, folder tree, file list,
  toolbar, dialogs, toasts, states, shell.
- Responsive layout: sidebar with lazy tree, breadcrumbs, sortable list,
  pagination controls, per-row action menu that never depends on hover.
- Mobile drawer with scrim, touch-sized controls, and Type/Size columns dropped
  to fit a phone.
- Clear loading (skeleton), empty, error and busy states; dark mode via
  `prefers-color-scheme`; reduced-motion respected.
- Remembers the last folder, sort order and page size in `localStorage`.

### Added - tests and proof

- 105 pytest tests: path safety, Vault validation, listing and pagination,
  sorting, lazy tree, every file operation, Trash restore and purge, scanner
  reconciliation, and API error handling.
- `scripts/verify_api.py` - a runnable transcript of the real endpoints,
  including a refused `../../etc/passwd` traversal attempt.
- `docs/verification.md` - the recorded live run.

### Known limits in this version

- No file content endpoints yet: opening and editing arrive in Phase 2.
- No search, tags, favourites, backlinks or templates (Phase 3).
- No Notion or Google Sheets integration (Phase 4).
- No browser upload; add files with the system file manager and press
  **Rescan Vault**.
- No file watcher: external changes are picked up by **Rescan Vault** or by
  reopening the Vault.
- One active Vault at a time.

## [0.2.0] - planned

Phase 2 - editors:

- Markdown editor with live preview and editor/preview/split modes.
- CSV table editor with import/export and quoted-field handling.
- HTML editor with a sandboxed preview (scripts disabled by default).
- Plain text and JSON editors.
- Image viewer and attachment insertion with predictable relative paths.
- Autosave with visible save state, plus external-change and conflict detection
  before overwrite.
- Mobile editor controls and menus.
- Browser upload with size limits, streamed writes and conflict prompts.
