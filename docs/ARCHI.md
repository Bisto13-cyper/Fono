# Fono — architecture reference

Fono is a local-first notes app for one person: a Vault folder of ordinary files
(Markdown, CSV, HTML, JSON, images) that Fono indexes and edits, with a live
Markdown editor that looks like Notion and a Notion/Google Sheets bridge.

Stack: Python 3.10 + FastAPI + SQLite (FTS5) on the server; plain ES modules and
vanilla DOM in the browser. No build step, no CDN at runtime, works offline.

```bash
# run (from the project root)
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
# open http://127.0.0.1:8000

# tests
pip install -r requirements-dev.txt
pytest                                   # backend suite
node scripts/test_live_markdown.mjs      # editor round-trip suite (needs jsdom:
                                         #   npm i jsdom, or set JSDOM_PATH)
```

Data directory (database, logs, `integrations.json`) is `~/.fono` unless
`FONO_DATA_DIR` is set. The Vault is a folder the user picks; Fono stores its
bookkeeping in `<Vault>/.fono/`.

---

## 1. Directory map

| Path | What lives there | Never put here |
| --- | --- | --- |
| `backend/app/main.py` | App factory, router wiring, static mount, lifespan | Business logic |
| `backend/app/core/config.py` | `Settings`, `VERSION`, data-dir resolution, `load_settings()` | Request handling |
| `backend/app/core/paths.py` | `VaultPaths`: path safety, `absolute()`, `unique_name()`, name validation | SQL |
| `backend/app/core/errors.py` | `ApiError` and the `bad_request`/`conflict`/`not_found` helpers | Provider-specific codes |
| `backend/app/core/security.py` | Host/origin checks, local-only guard | Anything that reads a Vault |
| `backend/app/core/integration_credentials.py` | Credential lookup (env, then `integrations.json`), fingerprints, `SETUP_STEPS` | Secrets in a response |
| `backend/app/db/connection.py` | SQLite connection, WAL, foreign keys, migration runner | Query logic |
| `backend/app/db/migrations/*.sql` | Schema, one file per phase | Data migrations that need Python |
| `backend/app/db/models.py` | Row → dict helpers | Schema DDL |
| `backend/app/api/routes/*.py` | HTTP surface only: parse, call a service, return a schema | Filesystem or SQL work |
| `backend/app/services/vault_service.py` | Open/close a Vault, `VaultManager`, scan, `.fono/` layout | HTTP concerns |
| `backend/app/services/file_service.py` | Create/read/write/move/copy/delete files, version hashes, atomic replace | Markdown parsing |
| `backend/app/services/content_service.py` | Content read/write per type, attachments | Notion |
| `backend/app/services/index_service.py` | Scan, incremental index, FTS rows, rebuild | Page derivation |
| `backend/app/services/pages_service.py` | Page metadata, titles, frontmatter, backlinks, templates, graph | Raw file writes |
| `backend/app/services/organize_service.py` | `derive_items`: tags, links, page rows for a set of items | Search queries |
| `backend/app/services/search_service.py` | FTS + filters, ranking, snippets | Writing the index |
| `backend/app/services/watcher_service.py` | Poller that notices outside edits, conflict detection | UI state |
| `backend/app/services/backup_service.py` | Backup folder + manifest + checksums, validate, restore | Scheduling |
| `backend/app/services/integration_service.py` | Import/export orchestration, jobs, logs, mappings, progress | HTTP bodies |
| `backend/app/services/providers.py` | Notion and Google HTTP clients, retries, error mapping, block tree walk | Writing files |
| `backend/app/services/notion_ids.py` | The one id extractor (`normalize_id`) | Anything else |
| `backend/app/services/notion_markdown.py` | Notion block tree → Markdown, `unsupported` reporting | Network |
| `backend/app/services/settings_service.py` | Remembered choices (`settings` table) | Secrets |
| `backend/app/schemas/*.py` | Pydantic response/request models | Logic |
| `backend/app/tests/*` | pytest suites and fakes | Real Vaults (see the guard) |
| `frontend/index.html` | The shell: topbar, sidebar, content column | Logic |
| `frontend/src/app.js` | Boot, event wiring, actions, render dispatch (~1,400 lines) | Markdown parsing |
| `frontend/src/state/store.js` | `state`, `subscribe`, `setState` | DOM |
| `frontend/src/state/actions.js` | Async API actions that mutate the store | Rendering |
| `frontend/src/api/client.js` | The only place that talks to `/api`; `ApiError` with `code`/`details` | DOM |
| `frontend/src/pages/*.js` | One renderer per screen (files list is in `file-manager/`) | Global state |
| `frontend/src/file-manager/{list,tree,toolbar}.js` | File list, folder tree, selection toolbar | API calls |
| `frontend/src/components/*.js` | Dialogs, toasts, command palette, breadcrumbs, search bar, library panel, template picker | Page-specific layout |
| `frontend/src/editors/live-markdown.js` | The live editor: parse, serialize, render, shortcuts, toolbar, slash menu, find and replace, rich paste, table and list Tab | Network or storage |
| `frontend/src/editors/markdown.js` | `escapeHtml`, `safeUrl`, the older preview renderer | Live editing |
| `frontend/src/editors/{csv,csv-editor,code-editor,textarea-editor,markdown-editor}.js` | The other file-type editors | Markdown blocks |
| `frontend/assets/css/{base,layout,components,editor}.css` | Tokens (`base.css` only), shell, components, editor | Inline colours anywhere else |
| `scripts/` | Verification and measurement scripts, the round-trip suite | App code |
| `docs/` | This file, `api-contract.md`, `decisions.md`, `erd.md`, `verification.md`, `CLEANUP.md`, `file-page-mapping.md`, `migrations.md`, `wireframes.md` | Generated output |

---

## 2. Data model

SQLite in `<Vault>/.fono/fono.db`, WAL, foreign keys on. Schema version lives in
`PRAGMA user_version`; migrations are applied in filename order from
`backend/app/db/migrations/`. There is **no** destructive fallback: a missing
migration is an error.

### `vaults`
| Field | Type | Notes |
| --- | --- | --- |
| `id` | TEXT PK | Stable for the life of the folder |
| `root_path` | TEXT UNIQUE | Absolute path |
| `name` | TEXT | Display name |
| `schema_version` | INTEGER | Mirrors `PRAGMA user_version` |
| `settings_json` | TEXT | Vault-local preferences |
| `created_at`, `last_opened_at`, `last_scan_at` | TEXT | ISO 8601 |

### `items` — one row per file and folder
`id` PK · `vault_id` FK · `parent_id` FK (self) · `kind` (`file`/`folder`) ·
`name` · `rel_path` (unique per vault) · `ext` · `mime_type` · `size_bytes` ·
`created_at` · `modified_at` · `mtime_ns` · `is_page` · `is_folder_index` ·
`indexed_at`.
Owns: nothing else references a file except through `items.id`. Deleting an item
cascades to `pages`, `item_tags`, `links`, `favorites`, `recent_items`,
`trash_items`.

### `trash_items`
`id` PK · `vault_id` · `original_item_id` · `name` · `kind` ·
`original_rel_path` · `trash_rel_path` (unique) · `size_bytes` · `deleted_at` ·
`expires_at` · `restored_at`. Deleted files move to `<Vault>/.fono/trash/`;
retention defaults to 30 days.

### `pages` — metadata for a page-backed item
`item_id` PK FK · `index_item_id` FK (a folder's `index.md`) · `title` ·
`title_source` (`derived`/`manual`) · `icon` · `cover` · `parent_page_id` ·
`is_folder_page` · `updated_at`.
Owns: a page is a view over an `items` row; the file is the truth.

### `tags`, `item_tags`
`tags`: `id` PK · `name` (unique, NOCASE) · `color` · `created_at`.
`item_tags`: (`item_id`, `tag_id`) PK · `source` (`frontmatter`/`app`).

### `links`
`id` PK · `source_item_id` FK · `target_item_id` FK (nullable, unresolved) ·
`raw_target` · `kind` (the link style that produced it) · `created_at`.

### `favorites`, `recent_items`
`favorites`: `item_id` PK · `created_at`.
`recent_items`: `item_id` PK · `opened_at`.

### `items_fts` — FTS5 virtual table
Columns `item_id UNINDEXED`, `title`, `body`, `tags`, `path`;
`tokenize='unicode61 remove_diacritics 2'`. Rebuildable at any time from files.

### `integrations`, `external_mappings`, `sync_jobs`, `sync_logs`
`integrations`: `provider` PK (`notion`/`google_sheets`) · `status`
(`unconfigured`/`configured`/`invalid`/`connected`) · `account_label` ·
`credential_source` · `last_checked_at` · `last_error` · timestamps.
`external_mappings`: `id` PK · `provider` · `external_type`
(`page`/`database`/`spreadsheet`/`sheet`/`file`) · `external_id` · `local_item_id`
FK · `parent_external_id` · `label` · `last_imported_at` · `last_exported_at` ·
`remote_edited_at` · `local_version`; unique on
(`provider`, `external_type`, `external_id`).
`sync_jobs`: `id` PK · `provider` · `direction` · `kind` · `status`
(`queued`/`running`/`succeeded`/`partial`/`failed`) · `local_item_id` ·
`external_id` · `summary` · `detail` (JSON, includes `progress` and the provider
error fields) · `backup_path` · `warnings` · timestamps.
`sync_logs`: `id` PK · `job_id` FK · `provider` · `level`
(`info`/`warning`/`error`) · `message` · `detail` (JSON) · `created_at`.

### `settings`
`key` PK · `value` · `updated_at`. Used for remembered choices, stored with an
`integration.` prefix: `integration.notion.last_page_id`,
`integration.notion.last_parent_page_id`, `integration.notion.last_folder_id`,
`integration.google_sheets.last_spreadsheet_id`,
`integration.google_sheets.last_sheet`. No secrets.

---

## 3. HTTP API

All routes are under `/api`. Errors are always
`{"error": {"code", "message", "details"}}` with the status in `details` where
relevant. `details.hint_ar` carries the Arabic next step when a provider failed.

### Vault and health
| Method | Path | Body | Returns |
| --- | --- | --- | --- |
| GET | `/health` | — | `{status, version, vault_configured, database_ok, schema_version}` |
| GET | `/vault` | — | `VaultOut` or 404 |
| POST | `/vault/open` | `{path}` | `{vault, index}`; 400 invalid path, 409 already open |
| POST | `/vault/close` | — | `{closed}` |

### Files and folders
| Method | Path | Body / query | Notes |
| --- | --- | --- | --- |
| GET | `/files` | `folder_id`, `page`, `page_size`, `sort`, `order` | `FileListResponse` |
| POST | `/files` | `{folder_id?, name, content?}` | 201; 409 `name_conflict` with `suggested_name` |
| GET | `/files/{id}` | — | `ItemOut` |
| POST | `/folders` | `{parent_id?, name}` | 201 |
| GET | `/folders/tree` | `parent_id` | `{parent, folders}` |
| PATCH | `/items/{id}` | `{name?}` | rename; keeps the extension |
| POST | `/items/{id}/move` | `{parent_id}` | 409 on a name clash |
| POST | `/items/{id}/copy` | `{parent_id?, name?}` | 201; copies the tree for folders |
| DELETE | `/items/{id}` | — | moves to Trash |

### Content
| Method | Path | Notes |
| --- | --- | --- |
| GET | `/files/{id}/content` | `{content, version, kind}`; `version` is a hash |
| PUT | `/files/{id}/content` | `{content, expected_version}`; 409 `version_conflict` |
| GET | `/files/{id}/version` | `{version, modified_at}` |
| GET | `/files/{id}/raw` | bytes |
| GET | `/files/{id}/asset?path=` | an asset inside the page's `assets/` |
| POST | `/attachments` | multipart `page_id` + `file` → `assets/` |

### Trash
`GET /trash` · `POST /trash/purge-expired` · `POST /trash/{id}/restore`
(409 when the path is taken) · `DELETE /trash/{id}`.

### Organization
| Method | Path | Notes |
| --- | --- | --- |
| GET | `/search` | `q`, `type`, `tag`, `in_folder`, `modified_since`, `page`; FTS + filters |
| GET | `/pages/{item_id}` | metadata, backlinks, subpages |
| PATCH | `/pages/{item_id}` | `{title?, icon?, cover?}` |
| GET | `/pages/{item_id}/backlinks` | list |
| GET | `/tags` | with counts |
| GET | `/tags/{name}/items` | list |
| POST | `/items/{id}/tags` | `{name}` |
| DELETE | `/items/{id}/tags/{tag_id}` | — |
| GET/POST/DELETE | `/favorites[/{item_id}]` | — |
| GET/POST | `/recent[/{item_id}]` | — |
| GET/POST | `/templates`, `POST /templates/{name}/use` | — |
| GET | `/index/status` · POST `/index/rebuild` | — |
| GET | `/watcher` · POST `/watcher/tick` | poller state, one poll |
| GET | `/graph/overview` | capped node/edge graph |

### Backups
`POST /backups {destination?, label?}` · `GET /backups` ·
`POST /backups/validate {path}` · `POST /backups/restore {path, destination,
confirm_overwrite_active, overwrite_destination}` ·
`POST /recovery/rebuild-database` (rebuild the index database from the files).

### Integrations
| Method | Path | Notes |
| --- | --- | --- |
| GET | `/integrations` | providers with state, fingerprint, setup steps |
| POST | `/integrations/{provider}/test` | real request; `detail.pages_visible`, `first_page_id`, … |
| GET | `/integrations/export/candidates` | files that can be exported, with formats |
| GET | `/integrations/choices` | remembered ids per provider |
| GET | `/integrations/mappings` · `/integrations/items/{id}/mappings` | — |
| GET | `/integrations/jobs` · `/integrations/jobs/{id}` · `/integrations/logs` | job list, one job with `logs`, raw log |
| GET | `/integrations/notion/pages` | search pages |
| POST | `/integrations/notion/import` | `{page_id (link or id), folder_id?, replace?}` |
| POST | `/integrations/notion/export` | `{item_id, parent_page_id}` |
| GET | `/integrations/sheets/spreadsheets` · `/sheets/{id}/tabs` | listing |
| POST | `/integrations/sheets/import` | `{spreadsheet_id, sheet, folder_id?, replace?}` |
| POST | `/integrations/sheets/export` | `{item_id, spreadsheet_id, sheet, mode}` |

---

## 4. Frontend

One page, one store, one render function.

```
index.html
 └── app.js  (boot, listeners, actions, render())
      ├── state/store.js       state, subscribe, setState  (no DOM)
      ├── api/client.js        every fetch, ApiError
      ├── renderSidebar()      tree, favourites, recent, tags, dashboard chips
      ├── renderContent()      switches on state.mode:
      │     files      → file-manager/list.js + toolbar.js
      │     search     → pages/search-view.js
      │     trash      → pages/trash-view.js
      │     graph      → pages/graph-view.js
      │     backups    → pages/backup-view.js
      │     integrations → pages/integrations-view.js
      └── editor        pages/editor-panel.js → editors/*.js
```

| Module | Responsibility |
| --- | --- |
| `state/store.js` | `state` object, `subscribe(listener)`, `setState(patch)` — synchronous, notifies every listener |
| `state/actions.js` | async wrappers that call `api` then `setState` |
| `api/client.js` | `request()` builds URLs, parses JSON, throws `ApiError(message, {status, code, details})` |
| `app.js` | Mode routing, all handlers (`handleNotionImport`, `handleTestConnection`, `handleExportMarkdown`, …), `contentKey()` cache |
| `pages/editor-panel.js` | Editor chrome: title, save state, conflict banner, mounts the right editor by extension |
| `editors/live-markdown.js` | The Markdown editor (see §5) |
| `components/dialogs.js` | `promptDialog`, `confirmDialog`, `folderPickerDialog`, `filePickerDialog` |
| `components/toast.js` | `toast`, `toastError` (shows `details.input`, `expected`, `notion_code`, `hint_ar`) |
| `components/command-palette.js` | `Ctrl/Cmd+K` |

**Where state lives:** `state.integrations.exportFiles` (picker source),
`state.integrations.status.providers[*].testResult`, `state.items` (current
folder), `state.editorOpen`. Editor-local state (undo stack, open toggles) never
enters the store.

**The render cache is a trap.** `renderContent()` skips work when
`contentKey()` is unchanged. Anything new that changes what a screen shows must
be added to `contentKey()` or the screen will look stale. (This exact bug hid the
test-connection result for a release.)

---

## 5. The editor

`frontend/src/editors/live-markdown.js`. One contenteditable surface, one
`<div class="lm-block" data-type="…">` per block.

### Block model
| `data-type` | Markdown | Extra |
| --- | --- | --- |
| `paragraph` | plain line | |
| `heading` | `#`/`##`/`###` | `data-level` 1-3, `id` anchor |
| `bullet` | `- item` | `data-level` = indent depth |
| `ordered` | `1. item` | `data-level` |
| `todo` | `- [ ]` / `- [x]` | real `<input type=checkbox>` |
| `quote` | `> line` | |
| `callout` | `> [!note] Title` + `> body` | `data-kind` note/tip/warning/danger |
| `toggle` | `<details><summary>…</summary>` … `</details>` | body is a `.lm-children` of blocks |
| `code` | fenced, language after the fence | highlighted, `data-language` |
| `math` | `$$` … `$$` | |
| `table` | `\| a \| b \|` + `\| --- \|` row | header row, `align` |
| `divider` | `---` | |
| `image` | `![alt](src "caption")` | caption from the title |
| `bookmark` | a line that is only `[title](url)` | |
| `toc` | `[toc]` | filled after the page renders |
| `footnote` | `[^1]: text` | |
| `frontmatter` | `---` … `---` at the top | collapsed chip |
| `raw` | anything else | verbatim, marked, never edited |

### Round-trip rules
1. `parseBlocks(text)` and `serializeBlocks(blocks)` are a matched pair. Every
   supported construct round-trips byte for byte; `scripts/test_live_markdown.mjs`
   (82 checks) is the proof.
2. A construct that cannot be represented is a `raw` block: the exact text stays
   visible and is written back unchanged. Never "improve" it.
3. Blank lines separate blocks; list runs and a toggle's closing tag suppress the
   separator. `serializeBlocks` ends with `.replace(/\n{3,}/g, '\n\n')`.
4. `blocksFromDom()` reads the DOM back; anything it cannot read becomes a
   paragraph, which is a silent data change. Add the case before the feature.

### A toggle, concretely
```markdown
<details>
<summary>Level one</summary>

body blocks, at any depth

</details>
```
The reader counts `<details>` depth to find the matching close, keeps the inner
lines verbatim, lifts the `<summary>` line out as the title, and parses the rest
recursively. Open/closed is view state only: `localStorage['fono.toggles.v1']` holds
a list of summary strings. It never touches the file.

### Invariants that break the editor if violated
- **Never replace a block element while it has the caret.** Convert in place:
  change `data-type`/`data-level` and re-fill. Replacing it makes Chrome send
  keystrokes to a detached node: the caret looks right and the file never changes.
- **One block, one element.** `currentBlock()` walks up from the selection to the
  nearest `.lm-block`; a wrapper that is not a block breaks typing.
- **Undo is the editor's own stack** of serialized snapshots (`snapshot()` on every
  emit). Re-rendering without `snapshot()` loses undo.
- **Direction never changes the text.** `dir="auto"` on text blocks and table
  cells; no `dir` on code or dividers.
- **Nothing is saved from the editor.** `onChange(markdown)` hands text to the
  editor panel, which goes through the version check and atomic replace.

---

## 6. Notion integration

### The id extractor — `services/notion_ids.py`
`normalize_id(value)` → dashed lowercase uuid, from: a bare 32-hex id, a dashed
uuid, `notion.so/<workspace>/<slug>-<id>`, `app.notion.com/p/<slug>-<id>`, with
`?pvs=`, `?v=` or `#block-…` trailing. The path id wins over a query id. No id →
`NotAnId`, which the import turns into `400 invalid_page_id` naming the input.
`providers._notion_id()` calls it again for **every** path it builds, so a URL
cannot reach the API as a segment.

### The tree walk
`NotionProvider.list_blocks_tree(block_id, max_depth=4, budget=4000)` walks
`/blocks/{id}/children`, recursing into any block with `has_children`. Notion
returns one level per call, which is why a toggle used to arrive without its body.

### Block mapping — `services/notion_markdown.py`
| Notion | Fono |
| --- | --- |
| `paragraph`, `heading_1..4` | paragraph / heading (4+ is raw) |
| `bulleted_list_item`, `numbered_list_item`, `to_do` | list item at its depth; children indented 2 spaces |
| `quote` | `> …` |
| `callout` | `> [!kind] emoji title`; colour → kind (red→danger, yellow→warning, green→tip, rest→note) |
| `toggle` | `<details>` with its body; nested to any depth |
| heading with children (heading toggle) | heading + `<details><summary>### title</summary>` |
| `code` | fenced with the language |
| `divider`, `equation`, `table_of_contents` | `---`, `$$…$$`, `[toc]` |
| `table` + `table_row` | `\| a \| b \|` with a header and alignment row |
| `image` (file) | downloaded into `assets/`, `![caption](assets/…)` |
| `image` (external) | `![caption](url)` |
| `video`, `audio`, `file`, `pdf`, `embed` | link card |
| `bookmark`, `link_preview` | link card |
| `child_page`, `child_database` | link card / one line naming the database |
| `column_list`, `column`, `synced_block` | children in reading order |
| `breadcrumb`, `template` | dropped silently |
| anything else | `unsupported[]` with type and id |

Deliberately unsupported (no faithful representation): side-by-side columns, an
inline database's rows, media players, synced-block identity.

### Errors
Every failure carries `notion_status`, `notion_code`, `notion_message`, `request`
and `hint_ar` into the API error, the job row and the job log. Codes map through
`NOTION_CODES`; an unknown code falls back on the HTTP status. A page whose blocks
are not shared imports its title and link with a `children_warning` instead of
failing.

---

## 7. Rules a future change must respect

Each of these has a reason recorded in `docs/decisions.md`.

| Rule | Why |
| --- | --- |
| One active Vault at a time; opening another closes the first | One database, one index, no cross-vault bugs |
| `index.md` is a folder's page | Predictable, survives outside Fono |
| No browser upload of a whole Vault in v1 | Memory, and a half-written Vault |
| Trash keeps 30 days by default | Undo without unbounded growth |
| Content versions are hashes, not counters | Two writers cannot agree on a counter |
| Attachments live in `assets/` beside the page | The page stays portable |
| Text is normalized in the editor, preserved on disk | Never rewrite a file you did not change |
| A CSV's first row is its header | Matches every spreadsheet |
| The watcher polls | OS events miss network drives |
| FTS is its own table | Metadata stays fast, index rebuilds cheaply |
| A page title typed in Fono is an override, not a file edit | The file is the user's |
| Tags come from frontmatter and from the app | Both are legitimate sources |
| Credentials live outside the Vault, never echoed | A Vault gets copied and shared |
| Import and export are separate actions with explicit replace flags | Never overwrite silently |
| Back up before replacing, on the local side | Reversible |
| Unsupported Notion blocks are reported, not approximated | A wrong page is worse than a gap |
| A backup is a folder with a manifest and checksums | Inspectable, restorable without Fono |
| Opening a Vault derives only what is missing | Fast open; no needless writes |
| The graph is capped and deterministic | Bounded work, stable screenshots |
| Convert blocks in place in the editor | Chrome keeps the caret only on a live node |
| Arabic direction is per block and never touches the file | One file, two scripts |
| An unrepresentable construct stays visible as its Markdown | Losing text is worse than showing it |
| Provider errors carry an Arabic next step and the raw message | The user must be able to act |
| The integrations screen re-renders when a test finishes | The cache key must include what changed |
| A Notion id is extracted once and normalized in the provider | A URL in a path is a 400 before anything is read |
| A page whose blocks are blocked still imports | A title and a link beat a failure |
| A toggle is a `<details>` block with block children | Notion's own export shape |
| One palette, owned in `base.css` | Consistency and contrast |
| Export says what it will do before it does it | Nobody should be surprised by a file |
| A name collision becomes "Page 2", never a hash | A folder should look hand-made |
| Tests only open Vaults under the temp directory | The user's Vault is not a scratch pad |

---

## 8. Tests

`pytest` runs `backend/app/tests`. Fixtures in `conftest.py`: `settings` (temp data
dir), `client` (TestClient on 127.0.0.1), `vault_dir` (a small Vault under
`tmp_path`), `opened` (the client with that Vault open). An autouse guard wraps
`VaultManager.open` and raises `RealVaultRefused` for any path outside the system
temp directory.

| Test file | Pins |
| --- | --- |
| `test_vault_api.py` | open/close, path validation, refused relative and empty paths |
| `test_paths.py` | path safety, `unique_name` numbering, name rules |
| `test_files_api.py` | create/list/read, `name_conflict` with `suggested_name` |
| `test_content_api.py` | version hashes, `version_conflict`, atomic replace |
| `test_attachments_api.py` | `assets/` upload, copy naming |
| `test_operations_api.py` | rename, move, copy (file and folder tree) |
| `test_trash_api.py` | delete, restore, restore-into-taken-path |
| `test_scan_api.py`, `test_rebuild.py` | scan and full rebuild |
| `test_search_api.py` | FTS, filters, ranking, snippets |
| `test_tags_and_library_api.py` | tags, favourites, recent, templates |
| `test_pages_api.py` | page metadata, titles, backlinks, folder pages |
| `test_watcher.py` | outside edits, conflicts, poller ticks |
| `test_backup_api.py` | backup, validate, restore, recovery |
| `test_integrations_api.py` | Notion/Sheets import-export end to end with fakes |
| `test_integrations_fixes.py` | retries, pagination, hints, choices, progress |
| `test_notion_400.py` | recorded Notion errors, every link shape, id guard |
| `test_notion_parity.py` | his page shape: nested toggles, callout, table, Arabic |
| `test_export_candidates.py` | the export picker source |
| `scripts/test_live_markdown.mjs` | 82 round-trip and DOM checks for the editor |

---

## 9. Known gaps

- **Editor**: no free drag-and-drop (the handle moves one step); no Notion
  block-level shortcuts (`Ctrl+Alt+1` etc.); columns render in reading order; an
  inline database is a line, not a table; no media players.
- **Import**: Notion's `<aside>` callouts and HTML-table exports arrive as raw
  blocks; a page over 4,000 blocks or deeper than four levels is truncated (and
  says so in the job).
- **Integrations**: the happy path against a live Notion workspace and a live
  Google Sheet is unproven without the user's credentials; the failure paths are
  tested against real HTTP.
- **Search**: no fuzzy matching, no ranking tuning per user.
- **Sync**: import and export are manual; there is no watcher for remote changes.
- **Packaging**: no installer; run from source.
