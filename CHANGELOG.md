# Changelog

All notable changes to Fono are recorded here. This project follows
[Semantic Versioning](https://semver.org/) loosely: the version moves when a
phase lands, not on every commit.

## [0.2.0] - 2026-12-14

Phase 2: the editors. Content now opens, renders, edits and saves, with a version
check on every write.

### Added - content API

- `GET /api/files/{id}/content` returns the text, a SHA-256 `version`, the
  detected line ending and BOM state, and whether the file is editable.
- `PUT /api/files/{id}/content` saves with a `base_version` check. A mismatch is
  `409 content_conflict` and nothing on disk changes. `force: true` overwrites
  deliberately.
- `GET /api/files/{id}/version` for cheap external-change polling.
- `GET /api/files/{id}/raw` serves bytes: images inline, everything else as a
  download with `Content-Security-Policy: sandbox` and `nosniff`, so user HTML
  can never run in the app origin.
- `GET /api/files/{id}/asset?path=…` resolves a page's relative assets inside the
  Vault only.
- `POST /api/attachments` copies an upload into `assets/` beside the page and
  returns the exact Markdown snippet to insert.
- Every write goes through the existing temp-file and atomic-replace path; the
  index row's size, mtime and modified date are updated in the same request.
- Text is read as UTF-8 only. A file that is not valid UTF-8 is refused
  (`415 unsupported_encoding`) instead of being silently mangled. CRLF files and
  UTF-8 BOMs are preserved across a save.

### Added - editors

- Markdown: editor, live preview, and Edit / Split / Preview modes. The preview
  renders headings, lists, checklists, tables, links, images, fenced code,
  quotes, rules, bold, italic, strike and inline code, and escapes everything
  else, so raw HTML in a page is shown as text.
- Formatting buttons for bold, italic, heading, list, checklist, quote, link and
  image, because a phone keyboard has no Markdown characters.
- Autosave 1.2 s after typing stops, with a visible save state: *Unsaved
  changes*, *Saving…*, *All changes saved*, *Save failed*, *Changed on disk*.
- External-change detection: the editor polls the version every 5 s and reloads
  quietly when the buffer is clean, or shows the conflict banner when it is not.
- Conflict flow: **Reload from disk** or **Save mine anyway**, plus a discard
  confirmation when leaving a dirty editor.
- CSV: table editor with add/rename/reorder/delete rows and columns, sort per
  column, filter rows, import a CSV file, export a copy. Quoted fields containing
  commas and newlines round-trip byte for byte.
- HTML: code editor with a preview in a `sandbox=""` iframe (no scripts, no
  same-origin), so page JavaScript cannot run and cannot reach the app.
- JSON: editor with live validity feedback and a Format button.
- Plain text: editor for any other text type.
- Images: preview at full width with size and type.
- Insert image: uploads next to the page and inserts `![name](assets/name)` at
  the cursor.
- Mobile: Edit/Preview toggle, wrapping toolbar, 16 px editor text so iOS does
  not zoom, and the drawer closes on navigation.
- `Ctrl/Cmd+S` saves, `Tab` indents, `Shift+Tab` outdents, `Enter` continues a
  list, `Escape` leaves the editor, and a dirty editor warns before the tab
  closes.

### Changed

- Opening a file now opens the editor instead of showing a "next phase" message.
- Navigating away from a dirty editor asks before discarding.
- `[hidden]` now wins over layout classes, which fixes a stale toolbar showing
  above the editor.
- The file list refreshes after a save so size and modified date stay true.

### Added - tests and proof

- 31 new pytest tests (136 total): content read/save, version conflict and force,
  CRLF and BOM preservation, non-UTF-8 refusal, size limits, raw headers, asset
  traversal, CSV round trip, upload naming and traversal, upload limits.
- 18 scripted checks in real Chrome against a live server: Markdown edit, preview,
  autosave, conflict banner and resolution, CSV quoted-field round trip, HTML
  sandbox, and no unexpected page errors.
- `docs/verification.md` records both runs with the actual responses.

### Known limits in this version

- The editor is a textarea, not CodeMirror 6: no in-editor syntax highlighting
  and no line numbers. Recorded with its reason in `docs/decisions.md`.
- The preview is a local renderer: no footnotes, definition lists, math, or inline
  HTML.
- A CSV's first row is the header by convention.
- No file watcher: external changes are noticed by the 5 s version poll while a
  file is open, and by **Rescan Vault** otherwise.
- No search, tags, backlinks or templates yet (Phase 3).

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

## [0.3.0] - planned

Phase 3 - pages and organization:

- Page metadata (title, icon, cover) and folder-backed pages.
- Subpages, breadcrumbs through the page tree.
- Tags, favorites, recent items, templates.
- Internal links, backlinks, and link repair after a rename.
- Global search with SQLite FTS5, filtered and paginated.
- A file watcher and index reconciliation for external changes.
