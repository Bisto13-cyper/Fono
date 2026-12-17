# Changelog

All notable changes to Fono are recorded here. This project follows
[Semantic Versioning](https://semver.org/) loosely: the version moves when a
phase lands, not on every commit.

## [0.9.0] - 2026-12-17

Two things this time. The editor got the depth that makes it usable for real
writing instead of demo text: find and replace, paste that keeps structure, the
Notion keys, lists and tables that behave, undo that survives a reload. And one
new idea that only a local editor can offer: every save keeps the text it
replaced, as a plain file inside the Vault, so a page has a history with no
account, no server and no upload.

### Added

- **Version history.** `write_content` copies the bytes it is about to replace
  into `<Vault>/.fono/versions/<item_id>/<UTCstamp>-<sha8><ext>` before the
  atomic replace, keeps the newest 50 per page, and swallows a write error so a
  read-only Vault still saves. Two routes read it back: `GET
  /api/files/{item_id}/versions` and `GET /api/files/{item_id}/versions/{name}`.
  The editor header has a **History** button: it lists the kept versions with
  time and size, previews one, and puts it back with a save.
- **Find and replace in the page.** `Ctrl/Cmd+F` opens a bar with the match
  count, Next, Replace and Replace all. `Esc` closes it.
- **Paste keeps structure.** The clipboard's `text/html` is read when it holds
  headings, lists, tables, quotes or code, so a pasted section arrives as blocks
  rather than one paragraph of joined lines. Styling is dropped.
- **Notion keyboard shortcuts.** `Ctrl/Cmd+Alt+0-3` for paragraph and headings,
  `Ctrl/Cmd+Shift+7/8/9/Q` for ordered list, bullet, to-do and quote,
  `Ctrl/Cmd+K` for a link, `Ctrl/Cmd+E` for inline code.
- **Tab inside a table** moves to the next cell and adds a row from the last
  cell; **Tab in a list** indents one level and `Shift+Tab` lifts it.
- **Undo survives a reload.** The undo stack is mirrored into `sessionStorage`
  per page and restored when the page reopens.

- **The theme is a choice, and it ships dark.** Until now the app took whatever
  the operating system reported, so a browser in light mode got a white app. The
  palette is his: the logo's indigo pulled darker. Dark is now the shipped
  default regardless of the system, and a small **Dark / Light / System** pill in
  the header switches it; the choice is kept in `localStorage['fono.theme']` and
  applied by an inline script before the first paint, so there is no flash of the
  wrong theme.

### Fixed

- Tab in a table appended a row on every press when the caret was in a cell,
  because the code looked at `document.activeElement`, which is the editing
  surface and never the cell. It now follows the selection into the cell.

## [0.8.0] - 2026-12-15

His imported page still looked wrong: toggles reported as unsupported, the
frontmatter printed at the top, Arabic punctuation on the wrong side. This
release fixes the import, the direction model and the frontmatter, and takes the
block set and the editing surface much closer to Notion.

### Fixed

- **Toggles import.** The converter now walks the block tree (`list_blocks_tree`,
  which asks for the children of every block that has them, up to four levels and
  4,000 blocks), so a toggle arrives with its body, and a toggle inside a toggle
  keeps its own. `notion_unsupported` no longer lists anything the editor can
  render: paragraph, headings 1-4, all three list kinds, to-do, quote, callout,
  toggle, code, divider, equation, table with header, image, video, audio, file,
  pdf, embed, bookmark, link preview, child page, child database, table of
  contents, columns and synced blocks all convert.
- **The frontmatter is a chip.** It renders as `Page details · notion_id,
  notion_url, notion_edited`, collapsed, one click from editable. The page opens
  on its content.
- **Direction is decided by the browser, per block.** Every text block, toggle
  summary, table cell and the page title carry `dir="auto"`, so `أفكار:` puts its
  colon on the right and an English sentence inside an Arabic page keeps its own
  order. Code and dividers get no direction at all.
- **Nested lists** keep their depth: two spaces per level, rendered with an
  indent, saved back with the same indent.
- **The phone layout.** At 400 px the editor fits the screen, tables scroll inside
  their block, the toolbar is fixed and reachable, and the wordmark no longer
  touches the logo.

### Added

- A slash menu: `/` in an empty block lists Text, Heading 1-3, Bulleted list,
  Numbered list, To-do, Quote, Callout, Code, Toggle, Table, Divider, Math and
  Table of contents, filtered as you type, arrow keys and Enter to choose.
- A block handle that appears beside the block under the pointer and moves it up
  one place.
- Callout colours from Notion map to the four callout kinds (red to danger,
  yellow to warning, green to tip, the rest to note), and the emoji is kept.

## [0.7.1] - 2026-12-15

The cleanup release: nothing of the user's was touched, but our own test runs
left pages behind in the demo Vault, and the screenshots made it look like his.
No schema change.

### Fixed

- A name collision now produces `Page 2`, then `Page 3`, for files, folders and
  imported pages. It used to produce `Page (copy)` and, in our test drivers, a
  random eight-character suffix, which is what made a folder look like junk.
- Our browser drivers rebuild the demo Vault from `build-vault3.py` before every
  run, use plain page names, and refuse to run against any path outside `/tmp`.
- `backend/app/tests/conftest.py` gained a guard: it wraps the one function that
  opens a Vault and raises `RealVaultRefused` if the path is outside the system
  temporary directory, so a test that pointed at a real Vault fails before
  writing anything. `FONO_TEST_REAL_VAULT` in the environment fails the run too.

### Removed

- Ten pages from the demo Vault (`/tmp/domtest/vault3`) that our own tests had
  created: the `Everything page`, `Live test`, `Raw test`, `Toolbar test` and
  `Rich page` files, with and without a suffix. The folder was archived first.
  The full list is in `docs/CLEANUP.md`. The user's own Vault was never opened by
  any test or script, and the package contains no Vault.

## [0.7.0] - 2026-12-15

Five changes he asked for: clearer export, colours from his logo, the logo and
a lit wordmark, no Arabic README in the package, and much richer Markdown for
the Notion pages he imports. No schema change.

### Added - Markdown that matches his pages

- Toggles: `<details>`/`<summary>` blocks render as real, clickable toggles,
  **nested to any depth** (three levels are tested), each body holding full
  blocks of its own. A toggle remembers whether it was open, per page, in
  `localStorage`.
- Callouts: `> [!note] Title` and the warning/caution/danger/error kinds, with
  their own colours.
- A table of contents block: `[toc]`, filled from the headings on the page.
- Math: `$$ … $$` blocks, shown in a math face. Inline `$x$` stays literal.
- Footnotes: `[^1]: text` definitions render as asides with their label.
- Bookmarks: a line that is only a link renders as a link card with its host.
- Images with captions: `![alt](src "caption")` shows the caption under the
  image, and the caption is written back in the title position.
- Code blocks with a language are syntax highlighted (js, ts, py, json, sql,
  css, sh, html, md) with four tones from the palette. The highlighting is
  decoration: the text the editor reads back is exactly what was typed.
- Headings carry anchor ids, and tables keep their column alignment
  (`:---`, `:---:`, `---:`) through a save.
- Round-trip suite is now 75 checks, including three levels of nested toggles
  and every construct above.

### Added - export

- An Export panel on the Integrations screen with one row per destination:
  Markdown file, Google Sheets, Notion page. Each row states in plain words what
  goes in and what stays out before anything runs, and the result line names the
  saved path, its size and its line count.
- `GET /api/integrations/export/candidates`: the files that can leave the Vault,
  with the formats each one supports, so the screen offers a picker instead of
  asking for an internal id.
- A file picker dialog for export: names and paths, one click, no ids typed.

### Changed - brand

- The palette is built from his logo: the deep indigo of the artwork and the
  bright indigo of its edges, pulled darker. `frontend/assets/css/base.css` is
  the only place that owns the tokens, in both the light and dark schemes.
  Contrast is checked on every surface (text 17.2:1 and 16.6:1, muted 6.9:1 and
  8.5:1, accent 12.1:1 and 5.4:1).
- His artwork is the header mark (`assets/icons/logo.png`, cropped tight with
  the black background removed) and the favicon (`assets/icons/favicon.svg`,
  built from the same crop).
- The wordmark is a blue gradient with one bright pass and a soft glow, larger
  and brighter than anything else on the bar.

### Removed

- `README.md` (the Arabic one) is no longer in the package. The English
  `README.en.md` is the only readme shipped.

## [0.6.1] - 2026-12-15

Fixes the Notion import failing with `Notion returned 400: Invalid request URL`.
No schema change.

### Fixed

- **The cause.** The import sent whatever was typed straight into the request
  path. A pasted page link became `/v1/pages/https%3A%2F%2Fapp.notion.com%2F...`
  and Notion rejected it with 400 `invalid_request_url` before reading the page.
  `backend/app/services/notion_ids.py` now extracts the 32-character id from
  every shape a Notion link comes in (`app.notion.com/p/<slug>-<id>`,
  `notion.so/<workspace>/<slug>-<id>`, a bare id with or without dashes, a
  trailing `?pvs=` or `#block`), and the provider normalizes every id before it
  builds a path, so no caller can reintroduce the bug.
- A link with no id in it is refused with 400 `invalid_page_id`, which names the
  input and the expected form, instead of a request that fails at Notion.
- A database or data-source id used as a page id now says so
  (`400 not_a_page`) instead of a bare 400; the id is checked against
  `/databases/{id}` and `/data_sources/{id}` before giving up.
- `Notion-Version` is now `2026-12-01`, the version Notion documents today, and
  a `missing_version` or `invalid_beta` answer is reported as `notion_version`
  rather than as a generic provider error.
- Every Notion failure now carries `notion_status`, `notion_code`,
  `notion_message` and the failing `request` through to the job row and the job
  log, and the toast shows the bad input, the expected form, Notion's own words
  and the Arabic next step. The body is never swallowed.
- A page whose blocks are not shared (403 `restricted_resource`) no longer fails
  the import: the page is imported with its title and link, the job is marked
  with the reason, and the log says which request was refused.
- Block children are read to the end: `next_cursor` is followed up to 200 pages,
  so a page with more than 100 blocks imports whole.

### Added

- The test-connection button is a diagnostic: it reports `pages_visible`, the
  first page's `first_page_id` and `first_page_title`, and warns with an Arabic
  hint when the token works but nothing is shared with the integration.
- `backend/app/tests/test_notion_400.py`: 29 tests replaying the documented
  error bodies (validation_error, invalid_request_url, missing_version,
  object_not_found, restricted_resource, unauthorized) at the exact requests the
  import makes, plus one test per link shape, including an Arabic slug and a
  query string.

## [0.6.0] - 2026-12-15

Phase 6: the integrations polish pass and a Notion-style live Markdown editor.
One schema change (a `settings` table for remembered choices), schema version 4.

### Added - live Markdown editor

- The Markdown editor is now a live editing surface: headings, bold, italic,
  strikethrough, inline code, bulleted and numbered lists, to-dos, quotes, code
  blocks, tables, dividers, images and links render in place while editing. The
  file on disk stays ordinary Markdown.
- Typing shortcuts: `# `, `## `, `### `, `- `, `1. `, `[] `, `> ` and triple
  backticks. The block converts in place, so the caret stays where the user is
  typing and undo still works.
- A fixed toolbar at the bottom of the editor with H1 H2 H3, bold, italic,
  strikethrough, inline code, link, image, bulleted list, numbered list, to-do,
  quote, code block, table, divider, undo and redo. On a phone it becomes a
  fixed bar that scrolls sideways.
- Keyboard shortcuts: `Ctrl/Cmd+B`, `Ctrl/Cmd+I`, `Ctrl/Cmd+Z`, `Ctrl/Cmd+Shift+Z`
  (and `Ctrl+Y`), `Ctrl/Cmd+S`.
- A construct the editor cannot represent faithfully (raw HTML, footnotes, math,
  directives) keeps its exact Markdown text visible and is written back
  unchanged.
- Arabic content is laid out right to left per block; a mostly-Latin line stays
  left to right. The file text is never changed by the direction.
- `scripts/test_live_markdown.mjs`: 51 round-trip checks that a file survives
  open, edit one character, and save unchanged everywhere else.

### Added - integrations

- `POST /api/integrations/{provider}/test` and `GET /api/integrations/choices`.
- A `settings` table (migration `004_settings.sql`) remembers the last Notion
  page, Notion parent page, spreadsheet and sheet per Vault.
- Imports and exports remember the last choice and prefill the prompt with it.
- Imports ask for the destination folder instead of always writing to the root.
- Import jobs report progress (`detail.progress`, polled by the screen).
- Every provider error carries an Arabic next step (`details.hint_ar`), shown
  under the failure on the integrations screen.

### Fixed

- Notion search stopped at the first 100 results; it now follows `next_cursor`
  (up to 5 pages). Google Drive listings follow `nextPageToken`.
- A 429 or a 5xx from Notion or Google failed the whole operation; requests are
  now retried up to three times, honouring `Retry-After`.
- The test-connection result never appeared on screen: the content renderer
  skipped re-rendering because its cache key ignored per-provider test state.
- Provider cards pushed their buttons off-screen when the other card's step list
  was open; the buttons now sit above the steps and cards no longer stretch.

## [0.5.0] - 2026-12-14

Phase 5: backup and restore, recovery, a large-library performance pass, and the
last interface pieces. No schema change.

### Added - backup and restore

- `POST /api/backups`, `GET /api/backups`, `POST /api/backups/validate`,
  `POST /api/backups/restore`: a backup is a folder with a manifest and checksums,
  a consistent SQLite snapshot taken while the server runs, and a copy of every
  file. Validation checks the manifest, the database checksum, `integrity_check`
  and the file count before anything is written.
- A restore refuses to touch the open Vault (`409 restore_over_active_vault`) and
  refuses a non-empty destination without an explicit overwrite. The restored
  database is pointed at its new root, so manual page titles, tags, favourites and
  mappings survive.
- `POST /api/recovery/rebuild-database`: moves a damaged database aside, creates a
  fresh one and lets the files rebuild the index. It works with no Vault open.

### Changed - performance

- Opening a Vault derives only the items with no search row instead of rebuilding
  every derived table: **15,969 ms -> 256 ms** on a 3,000-file Vault.
- The "what is missing" check no longer joins against the FTS5 table on its
  UNINDEXED `item_id`, which cost 15.8 s to return nothing.
- `csv_to_text` summed the whole cell list on every character; it now keeps a
  running total. Rebuild of a Vault with a 2,000-row CSV: 22.2 s -> 19.1 s.
- A full rebuild runs the tag orphan sweep once per batch instead of once per item,
  and caches tag ids and folder-page lookups across the batch.

### Added - interface

- Command palette on `Ctrl/Cmd+K`: actions, views and pages from the search index,
  arrow keys, Enter to run, Escape to close.
- Graph view: a capped, deterministic link graph with the most connected pages,
  a note saying what was left out, and click-through to a page.
- Backup and restore screen: make a backup (here or in a folder), validate one,
  restore one, and see the backups this Vault already has.
- Dashboard section toggles in the sidebar, remembered between visits.
- CSV grid: per-column show/hide chips and a status line reporting hidden columns
  and filtered rows. A hidden column is a view setting; the file is untouched.
- The page panel is no longer requested for files that cannot have one, which
  removes a 404 from the browser console.

### Documentation

- `README.md` (Egyptian Arabic) and `README.en.md` now document running Fono
  locally: requirements, the commands, the data directory, offline behaviour and
  how to check it works.

## [0.4.0] - 2026-12-14

Phase 4: optional Notion and Google Sheets integration, with the local app
untouched when nothing is configured.

### Added - schema version 3

- `integrations`, `external_mappings`, `sync_jobs`, `sync_logs`. No credential
  column exists anywhere.

### Added - credentials

- Credentials come from the environment or from `integrations.json` in the Fono
  data directory: `FONO_NOTION_TOKEN`, `FONO_GOOGLE_CLIENT_ID`,
  `FONO_GOOGLE_CLIENT_SECRET`, `FONO_GOOGLE_REFRESH_TOKEN`.
- `GET /api/integrations` reports, per provider: configured or not, the source,
  the missing fields, a non-reversible fingerprint, the recorded state and the
  exact setup steps. A credential is never returned, logged or put in an error.
- Every integration endpoint answers `409 provider_not_configured` with those
  steps when a credential is missing, and `401 invalid_credentials` when the
  provider refuses it (recorded on the provider row).

### Added - Notion

- Browse pages, import a page as Markdown with its attachments copied into
  `assets/`, and export a local Markdown page as a new Notion page.
- Block conversion for headings, paragraphs, lists, to-dos, quotes, callouts,
  code, dividers, images and bookmarks. Every other block is reported in
  `unsupported_blocks`, counted as a warning, recorded in the page frontmatter
  and marks the job `partial`.
- `notion_id`, `notion_url` and `notion_edited` are written into the imported
  page's frontmatter.

### Added - Google Sheets

- Browse spreadsheets and tabs, import a sheet into a local CSV, append a CSV to
  a sheet, or replace a sheet after an explicit confirmation that keeps the
  previous values in the job record.
- Refresh-token OAuth: the access token is exchanged per run and kept in memory.

### Added - history and safety

- Every import and export is a job with log lines: `GET /api/integrations/jobs`,
  `/jobs/{id}`, `/logs`, `/mappings`.
- A local file is copied to `.fono/backups/<job id>/` before any replacement.
- An existing local file or an already imported page is refused unless the caller
  asks to replace it; an export only ever creates a new remote page.

### Added - interface

- An Integrations screen: provider state, missing fields, setup steps, separate
  import and export buttons (disabled until configured) and recent jobs.
- The local app, including search and the editor, keeps working with no
  credentials at all.

## [0.3.0] - 2026-12-14

Phase 3: pages, tags, links, search and a watcher. The Vault now has an index
that is kept up to date by the app and by a poller, and can be rebuilt from the
files at any time.

### Added - schema version 2

- `pages`: title, `title_source` (`derived`/`manual`), icon, cover,
  `parent_page_id`, `is_folder_page`, `index_item_id`.
- `tags` and `item_tags`: a tag has an id, a name and an optional colour.
- `links`: `source_item_id` -> `target_item_id` (nullable), `raw_target`, `kind`.
- `favorites` and `recent_items`: one row per item.
- `items_fts`: FTS5 over title, body, tags and path, kept separate from `items`.

### Added - search

- `GET /api/search` with FTS5 bm25 ranking (title 9, tags 6, path 3, body 1),
  `<mark>` snippets, pagination, and filters for folder, kind, type, tag and
  modified date. The query is rebuilt from quoted tokens, so FTS syntax typed
  into the box is searched for, not executed.

### Added - pages, tags, links

- `GET/PATCH /api/pages/{id}`: metadata, tags, favourite, subpages, backlinks,
  outgoing links, page breadcrumbs.
- Internal links resolve through relative Markdown paths, `[[wiki links]]` and
  `item:<uuid>` ids; an unresolved link is kept and reported as unresolved.
- `GET /api/tags`, `POST /api/items/{id}/tags`, `DELETE /api/items/{id}/tags/{tag_id}`,
  `GET /api/tags/{name}/items`.
- `GET /api/favorites`, `POST/DELETE /api/favorites/{id}`, `GET /api/recent`,
  `POST /api/recent/{id}`.
- `GET /api/templates`, `POST /api/templates`, `POST /api/templates/{name}/use`
  with three starter templates in `.fono/templates`.

### Added - index and watcher

- A 3-second poller (`FONO_WATCH`, `FONO_WATCH_INTERVAL`) that indexes external
  additions, edits and deletions, plus `GET /api/watcher` and
  `POST /api/watcher/tick`.
- `POST /api/index/rebuild` and `GET /api/index/status`. A rebuild reproduces a
  fresh scan and carries manual page metadata across.
- Saves, uploads, renames, moves, copies, restores and deletes now update the
  search index in the same request; a search never triggers a rescan.

### Added - interface

- A global search bar with snippets, filters and pagination; `Ctrl/Cmd+K` focuses
  it.
- Sidebar sections for favourites, recent items and tags; clicking a tag filters
  the current search.
- A page panel beside the editor: title override, icon, cover, tags, page
  breadcrumbs, subpages, backlinks and links out.
- "From template" in the toolbar, "Rebuild index" in the sidebar and a live
  index/watcher status line.
- The Markdown preview opens internal links in Fono and hides YAML frontmatter.
- At most three toasts on screen at once.

### Fixed

- A folder without an `index.md` had no search row at all, so its name could not
  be found.
- A `[[wiki link]]` resolved only if the target page happened to be derived
  first; resolution now matches the item table instead of the page order.
- The file-list pager no longer shows under search results.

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
