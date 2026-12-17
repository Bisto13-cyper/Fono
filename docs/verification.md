# Verification - what was actually run

Two runs are recorded: Phase 1 (sections 1-4) and Phase 2 (section 5).

Everything below was executed against the code in this repository, not written
from memory. The transcript can be reproduced with the commands shown.

## Environment

| Item | Value |
| --- | --- |
| Python | 3.10.12 |
| FastAPI | 0.115.6 |
| Uvicorn | 0.34.0 |
| Pydantic | 2.10.4 |
| SQLite | 3.37.2 |
| Platform used for this run | Linux container, Python 3.10 |

The code targets Python 3.10+ and has no platform-specific dependencies. The
POSIX-only tests (symlink escape, read-only folder) skip themselves on Windows.

## 1. Test suite

```
$ pytest
105 passed in 2.71s      # Phase 1 baseline; the current total is 136 (section 5)
```

Coverage by file:

| File | Tests | What it proves |
| --- | --- | --- |
| `test_paths.py` | 41 | Traversal, absolute and UNC paths, null bytes, reserved names, trailing dot, length limit, symlink escape and symlink-inside, atomic write leaves no temp file, missing root refused |
| `test_vault_api.py` | 11 | Health, no Vault, missing/relative/file/read-only paths refused, Vault created and scanned, same id on reopen, close, unavailable Vault |
| `test_files_api.py` | 15 | Root and nested listings, `.fono` hidden, breadcrumbs, sort by name/type/size/modified, invalid sort, page-size cap, 120-item pagination with no repeats, empty folder, lazy tree at three depths, 404s |
| `test_operations_api.py` | 18 | Create file/folder (disk + index), duplicate conflict with suggestion, traversal names, reserved names, rename file and folder with descendants, rename conflict, root protection, move, move into itself, same-parent, move conflict, copy suffixes, copy tree, copy into itself |
| `test_trash_api.py` | 11 | Trash not deletion, listing shape, folder delete removes children, restore, restore conflict, restore twice, purge needs confirmation, purge removes payload, purge-expired respects retention, root delete refused |
| `test_scan_api.py` | 6 | External add, external delete, external rename, size/mtime update, `.fono` never indexed, symlink not indexed |

## 2. Live API run

```
$ uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8199
$ python scripts/verify_api.py --base-url http://127.0.0.1:8199 --vault /tmp/fono-verify
34/34 steps behaved as expected
```

Every step and the status the API returned:

| # | Step | Status |
| --- | --- | --- |
| 1 | health before any Vault | 200 |
| 2 | vault not configured | 404 `vault_not_configured` |
| 3 | open a path that does not exist | 404 `vault_path_missing` |
| 4 | open a relative path | 400 `vault_path_not_absolute` |
| 5 | open the Vault | 200 |
| 6 | current Vault | 200 |
| 7 | list the Vault root | 200 |
| 8 | list a folder with pagination (2 per page) | 200 |
| 9 | second page of the same folder | 200 |
| 10 | sort by size, descending | 200 |
| 11 | lazy tree: root children | 200 |
| 12 | lazy tree: expand Projects | 200 |
| 13 | lazy tree: expand the nested folder | 200 |
| 14 | breadcrumbs come with the listing | 200 |
| 15 | create a folder | 201 |
| 16 | create a file inside it | 201 |
| 17 | create the same name again | 409 `name_conflict` |
| 18 | rename it | 200 |
| 19 | move it into Notes | 200 |
| 20 | copy it back into Reports | 201 |
| 21 | copy the whole Projects folder | 201 |
| 22 | delete a file to Trash | 200 |
| 23 | list Trash | 200 |
| 24 | restore from Trash | 200 |
| 25 | permanent delete without confirmation | 400 `confirmation_required` |
| 26 | permanent delete with confirmation | 200 |
| 27 | create a file named `../../etc/passwd` | 400 `invalid_name` |
| 28 | create a file named `..\..\windows\win.ini` | 400 `invalid_name` |
| 29 | ask for a folder id of `../../etc/passwd` | 404 `item_not_found` |
| 30 | create a file named `CON.txt` | 400 `invalid_name` |
| 31 | rename to a name with a slash | 400 `invalid_name` |
| 32 | rescan after an external change | 200 |
| 33 | rescan after an external delete | 200 |
| 34 | health at the end | 200 |

### Selected responses, verbatim

Open the Vault (initial scan of a prepared tree):

```json
{"vault": {"id": "220f92fe-b6d8-4f3a-9b37-f5d0b390ae39", "name": "fono-verify",
 "root_path": "/tmp/fono-verify", "schema_version": 1,
 "created_at": "2026-12-14T13:57:49+00:00", "last_opened_at": "2026-12-14T13:57:49+00:00",
 "last_scan_at": "2026-12-14T13:57:49.335337+00:00", "active": true},
 "scan": {"scanned": 26, "added": 26, "updated": 0, "removed": 0,
 "skipped_symlinks": 0, "skipped_other": 0, "errors": [], "duration_ms": 3}}
```

Pagination (2 per page inside `Notes`, which holds 14 items):

```json
{"pagination": {"page": 2, "page_size": 2, "total": 14, "returned": 2,
 "total_pages": 7, "has_more": true, "has_previous": true}}
```

Lazy tree, root children only:

```json
{"parent": {"name": "fono-verify", "rel_path": ""},
 "folders": [{"name": "Home", "rel_path": "Home", "has_children": false},
             {"name": "Notes", "rel_path": "Notes", "has_children": false},
             {"name": "Projects", "rel_path": "Projects", "has_children": true},
             {"name": "Tables", "rel_path": "Tables", "has_children": false}]}
```

Delete to Trash (30-day retention):

```json
{"id": "43aa9772-5c02-498e-bd5a-4a4a402968d2", "name": "Final.md",
 "original_rel_path": "Notes/Final.md", "retention_days": 30,
 "expires_at": "2027-01-13T13:57:49.395613+00:00"}
```

Trash listing:

```json
{"items": [{"id": "cfa7d56e-8155-4d58-9cfd-88b91e6138a5", "name": "Final.md",
 "kind": "file", "original_rel_path": "Notes/Final.md", "size_bytes": 8,
 "deleted_at": "2026-12-14T13:58:03.122267+00:00",
 "expires_at": "2027-01-13T13:58:03.122281+00:00",
 "expired": false, "payload_present": true, "retention_days": 30}],
 "pagination": {"page": 1, "page_size": 50, "total": 1, "returned": 1,
 "total_pages": 1, "has_more": false, "has_previous": false},
 "retention_days": 30}
```

Traversal attempts, refused:

```json
{"error": {"code": "invalid_name",
 "message": "The character '/' is not allowed in a name.",
 "details": {"path": "/api/files"}}}
```

```json
{"error": {"code": "invalid_name",
 "message": "The character '\\\\' is not allowed in a name.",
 "details": {"path": "/api/files"}}}
```

```json
{"error": {"code": "item_not_found", "message": "That item does not exist.",
 "details": {"item_id": "../../etc/passwd"}}}
```

The script also checks the filesystem: after all five attempts,
`/tmp/etc` does not exist. Nothing was created outside the Vault.

Rescan after files changed outside Fono:

```json
{"scan": {"scanned": 35, "added": 1, "updated": 2, "removed": 0, ...}}
{"scan": {"scanned": 34, "added": 0, "updated": 1, "removed": 1, ...}}
```

## 3. Frontend

The frontend has no build step, so it was checked in two ways.

**Real browser, real server.** Headless Chrome loaded `http://127.0.0.1:8123/`
against a running server and screenshots were inspected at 1440x900 and
390x844, plus a third with the mobile drawer open. What those runs showed:

- Desktop: sidebar tree with lazy expand arrows, breadcrumbs `vault / Notes`,
  sortable table with aligned columns, toolbar with correct disabled states,
  pager with page size selector.
- Mobile: hamburger opens a drawer over a dimmed scrim, the table keeps Name and
  Modified, every row keeps its `⋮` menu, toolbar buttons wrap and stay touch
  sized.
- Folder view: two Markdown files listed as `Page`, sizes and dates formatted,
  tree row for the current folder highlighted.

**Scripted interaction against the live server** (jsdom + the real modules, 21
checks, all passing):

```
PASS  root folder listing renders 4 rows
PASS  vault chip shows the vault name
PASS  tree shows All files plus 4 folders
PASS  breadcrumb starts at the vault
PASS  pager reports one page
PASS  tree has a Notes folder
PASS  clicking a tree folder lists its files
PASS  breadcrumbs now show the vault and Notes
PASS  clicking a row selects it
PASS  toolbar enables Rename for the selection
PASS  row menu offers rename/move/copy/delete
PASS  delete asks for confirmation
PASS  confirmed delete removes the row
PASS  trash lists the deleted file
PASS  restoring empties the trash view
PASS  restored file is listed again
PASS  nested folder lists assets, index.md, plan.md
PASS  a folder with one file lists it
PASS  creating a folder adds it to the list
PASS  an empty folder shows the empty state
PASS  breadcrumb navigates to the parent folder
```

## 4. What does not work yet

Stated plainly, so nobody is surprised:

- **No search, tags, favourites, backlinks or templates.** Phase 3.
- **No file watcher.** Changes made outside Fono appear after **Rescan Vault**
  (or reopening the Vault), not instantly.
- **No browser upload for arbitrary files.** Images can be inserted from a page;
  anything else goes in with the system file manager, then **Rescan Vault**.
- **No drag and drop.** Move and copy use a folder picker dialog.
- **Single item operations only.** Multi-select and bulk actions are not built.
- **One Vault at a time.**
- **Trash retention is not enforced on a timer.** Expired entries are flagged and
  removed only by `POST /api/trash/purge-expired`.
- **No multi-user or network access.** The server binds to `127.0.0.1`.

## 5. Phase 2 verification

Run on the same day as Phase 1, against a real server, with real files.

### Test suite

```
$ pytest
136 passed in 4.70s
```

The 31 new tests are in `test_content_api.py` (22) and `test_attachments_api.py`
(9):

| Area | What it proves |
| --- | --- |
| Read | Text, version, encoding, line ending, BOM flag, size limit reason |
| Save | Bytes on disk exactly as sent, version changes, index size updated |
| Conflict | Stale `base_version` is refused with `409 content_conflict` and the disk is untouched; `force` overwrites |
| Safety | No `base_version` is refused; a folder has no content; a binary cannot be saved |
| Fidelity | CRLF + BOM preserved across a save; non-UTF-8 refused instead of mangled |
| Serving | Images inline, HTML as a download with `sandbox` CSP, asset endpoint resolves inside the page folder, `..` refused |
| CSV | A quoted field with a comma and a newline round-trips byte for byte |
| Upload | Lands in `assets/`, unique names, rename, folder-backed pages, traversing names refused, size cap, empty file refused |

### Live API transcript

```
=== GET content ===
{"version":"25930e05a7c60415fd345391c29a9c525e7489f597e57c2e8ab5383adac4f7b3",
 "size_bytes":8,"is_text":true,"editable":true,"encoding":"utf-8",
 "line_ending":"lf","had_bom":false,"max_edit_bytes":5242880,"content":"# Ideas\n"}

=== PUT content (matching version) ===
{"version":"647ef5878159dcceb7f75f823e325fdf4e4e34aec6e6f84b0b1d23fdc03c827e",
 "size_bytes":21,"saved_at":"2026-12-14T15:06:29.974262+00:00","line_ending":"lf"}
bytes on disk: b'# Ideas\n\n- one\n- two\n'

=== PUT with the same (now stale) version ===
409
{"error":{"code":"content_conflict","message":"This file changed on disk since you opened it.
 Reload it, or save your version deliberately.","details":{
 "current_version":"647ef587…","your_version":"25930e05…",
 "disk_size_bytes":21,"disk_modified_at":"2026-12-14T15:06:29+00:00"}}}
bytes on disk after refusal: b'# Ideas\n\n- one\n- two\n'

=== PUT with force=true ===
200 {"version":"deb772266c5d7ef5a5070c03872408fdbf4ff9b149db655c51945f1e7c5d30b3","size_bytes":7}
bytes on disk: b'# Mine\n'

=== GET version ===
{"item_id":"b81f161d-…","version":"deb77226…","size_bytes":7,
 "modified_at":"2026-12-14T15:06:30+00:00"}

=== CSV round trip with a quoted field ===
bytes on disk: b'title,note\n"Dune, part one","line one\nline two"\n'

=== HTML raw response headers ===
x-content-type-options: nosniff
content-disposition: attachment; filename="page.html"
content-security-policy: sandbox; default-src 'none'
content-type: text/html; charset=utf-8

=== upload an attachment next to the page ===
{"item":{"name":"diagram.png","rel_path":"Notes/assets/diagram.png","size_bytes":16},
 "markdown_path":"assets/diagram.png",
 "markdown_snippet":"![diagram](assets/diagram.png)",
 "page_rel_path":"Notes/Ideas.md","bytes_written":16,"created_assets_folder":true}
on disk: diagram.png

=== upload with a traversing name ===
400 {"error":{"code":"invalid_name","message":"The character '/' is not allowed in a name."}}

=== asset endpoint traversal ===
400 {"error":{"code":"path_traversal","message":"Path traversal is not allowed: '..' segments are refused."}}

=== asset endpoint for the uploaded file ===
status=200 type=image/png size=16
```

### Real browser run (Chrome, live server)

18 scripted checks, all passing:

```
PASS  opening a file shows the editor
PASS  editor loads the file content  ["# Ideas\n"]
PASS  preview renders the heading  [<h1>Ideas</h1>]
PASS  typing shows an unsaved state  [Unsaved changes]
PASS  autosave reports the saved state  [All changes saved]
PASS  autosave wrote the exact bytes to disk  ["# Ideas\n\n- one\n- two\n\n## Details\n\nSome *"]
PASS  API version matches the saved bytes
PASS  a stale save shows the conflict banner
PASS  save state reports the conflict  [Changed on disk]
PASS  “Save mine anyway” overwrites deliberately  ["# My local edit\n"]
PASS  CSV file opens as a grid
PASS  grid shows the data rows  [1]
PASS  CSV quoted field round-trips with a comma and a newline  ["title,author\nDune,\"Dune, part one\nsecond line\"\n"]
PASS  CSV content reads back unchanged
PASS  HTML preview iframe is fully sandboxed  [""]
PASS  script in the HTML file did not run in the app origin
PASS  the script is present in the preview source, so only the sandbox stops it
PASS  no unexpected page errors during the run
```

The HTML check is the important one: the test file contains
`<script>window.__fonoPwned = true; document.title = "pwned";</script>`. After the
preview loads, `window.__fonoPwned` in the app page is still `false`, the iframe's
`sandbox` attribute is the empty string (no `allow-scripts`, no
`allow-same-origin`), and Chrome logs "Blocked script execution in
'about:srcdoc' because the document's frame is sandboxed". The script is present
in the preview source, so the sandbox, not a missing script, is what stops it.

Screenshots inspected at 1440x900 and 390x844: the Markdown editor with its save
state and toolbar, the CSV grid with a multi-line quoted cell rendered in full,
and the mobile editor. Two layout bugs were found and fixed this way: the list
toolbar stayed visible above the editor (`[hidden]` was losing to a `display:
flex` class) and a multi-line CSV cell was clipped until cells were measured
after layout.

### What still does not work

- No syntax highlighting inside the editor and no line numbers: the editor is a
  textarea. Reason and alternatives are in `docs/decisions.md`.
- The Markdown preview does not support footnotes, definition lists, math, or
  inline HTML (inline HTML is escaped and shown as text on purpose).
- A CSV's first row is treated as the header.
- Upload is one file at a time; there is no drag-and-drop into the page.
- No file watcher: changes made outside Fono are noticed by the 5 s version poll
  while a file is open, and by **Rescan Vault** otherwise.
- Very large files: text editing stops at 5 MB (`FONO_MAX_EDIT_BYTES`), uploads
  at 25 MB (`FONO_MAX_UPLOAD_BYTES`).

## 6. Phase 3 verification

Everything below was run against a real server on a Vault built for the purpose:
300 generated Markdown notes plus a folder-backed project page, an `index.md`
page, a CSV and a few fixed pages. **320 items, 320 search rows.**

### Test suite

`python -m pytest` - **190 tests, all passing, 13.4 s.**
New in this phase: `test_search_api.py` (14), `test_pages_api.py` (13),
`test_tags_and_library_api.py` (11), `test_watcher.py` (8), `test_rebuild.py` (6).

### Search

```
GET /api/search?q=meridian&page_size=3
200 match: "meridian"* total: 22  3 ms
   -2.5333  Notes/Section 0/Note 002.md  '\n# Note 002\n\nThis page talks about <mark>meridian</mark> and the shared word lan'
   -2.5333  Notes/Section 0/Note 016.md  '\n# Note 016\n\nThis page talks about <mark>meridian</mark> and the shared word lan'
   -2.5333  Notes/Section 1/Note 030.md  '\n# Note 030\n\nThis page talks about <mark>meridian</mark> and the shared word lan'
```

- Prefix: `q=merid` -> `"merid"*`, 22 hits, 3 ms.
- Phrase: `q="shared word"` -> `"shared word"`, 300 hits, 5 ms.
- FTS syntax typed by a user: `q=AND OR ( ) *` -> `"AND"* AND "OR"*`, 22 hits, 3 ms,
  no error. The query is rebuilt from quoted tokens, so it cannot be injected.
- CSV cell values: `q=herbert&type=csv` -> `Tables/Books.csv`.
- A word that exists nowhere returns `total: 0` with an empty list, not an error.

### Filters

```
q=lantern                      -> 300 hits
q=lantern&tag=group3           ->  60 hits
```

### Links and backlinks

```
outgoing: [('Alpha%20000.md', False), ('Projects Alpha', True)]
backlinks on the target: ['Index.md']
target page: {"title": "Projects Alpha", "title_source": "derived",
              "is_folder_page": true, "index_item_id": "…"}
```

The first link is reported as unresolved because a URL-encoded file name is not
a path Fono resolves; it is kept and shown as unresolved rather than dropped.

### Saving updates the index without a rescan

```
before: 0 hits for "zeppelin"
PUT /api/files/{id}/content  200  save 7 ms
after:  1 hit  ['Notes']  search 2 ms
```

The folder page is the hit because `Notes/Index.md` is that folder's page and
the page carries the text.

### The watcher notices changes made outside Fono

```
file created outside the app -> watcher picked it up: ['Notes/Outside.md']
file deleted outside the app -> hits after deletion: 0
```

Both were picked up by the 3 second poller with no request to the app. The test
suite also proves the same path through `POST /api/watcher/tick` and through the
interval alone (`test_the_poller_picks_changes_up_on_its_own`).

### A rebuild reproduces the index

```
POST /api/index/rebuild
200 {"items": 320, "pages": 302, "links": 1, "tags": 6, "fts_rows": 320,
     "manual_metadata_restored": 1, "duration_ms": 77}   168 ms
same result set: True (200 ids compared, page_size=200)
```

A manual page title survives the rebuild:

```
PATCH /api/pages/{id} {"title": "Index page"}
200 {"title": "Index page", "title_source": "manual", "is_folder_page": true, …}
after rebuild: "Index page" manual
```

### Timings on this Vault (320 items)

| Action | Time |
| --- | --- |
| Open the Vault and index 319 files | 110 ms (scan itself 11 ms) |
| Search | 2-5 ms |
| Save and re-index one page | 7 ms |
| Full rebuild (reconcile + every derived table) | 168 ms |
| Watcher poll of 319 files | single-digit ms |

### Interface

`node phase3-ui.mjs` drives the real app in real Chrome: **18 of 18 checks**.
Search with `<mark>` snippets and a count, the tag filter narrowing the same
query, the page panel (title, frontmatter tag, backlinks, subpages, links out),
following a `[[wiki link]]` from the preview, starring a page (it appears in
Favourites), the Recent list filling as pages are opened, a title override
showing as "Title set in Fono", creating a page from a template, the rebuild
button reporting counts, and no console errors. Screenshots:
`shot3-search.png`, `shot3-page-panel.png`, `shot3-mobile.png` (390x844).

The Phase 1 and Phase 2 browser scripts were re-run as a regression: 21/21 and
18/18 still pass.

### What does not work yet

- Search has no fuzzy matching, stemming or ranking by recency. A typo returns
  nothing.
- No `OR` search, no field-specific syntax (`tag:` typed into the box is searched
  for as a word, not interpreted). The filters are the way to narrow.
- Links inside a CSV or an HTML file are not extracted; only Markdown links and
  `[[wiki links]]` are.
- A URL-encoded relative link (`Alpha%20000.md`) is not resolved.
- Renaming a file does not rewrite links that point at it, so a rename can leave
  backlinks pointing at a name that no longer exists.
- The watcher polls every 3 seconds, so an external change can take up to that
  long to appear. A very large Vault makes each poll more expensive.
- Templates are plain text substitution only: no prompts, no per-template
  folders, no date formats other than `YYYY-MM-DD` and `HH:MM`.
- The page cover is a stored path; Fono shows it in the panel but does not render
  a cover banner in the editor yet.

## 7. Phase 4 verification

Everything here ran with **no credentials and no network**: a fake transport that
speaks the same HTTP shapes as Notion and Google drives the whole import and export
path, and the CSV paths run against real files in a real Vault.

### Test suite

`python -m pytest` - **206 tests, all passing, 17.8 s.**
New in this phase: `test_integrations_api.py` (16 tests).

### Credential states

```
GET /api/integrations
200 {"providers": [
  {"provider": "notion", "configured": false, "missing": ["token"], "state": "unconfigured",
   "setup_steps": [5 steps]},
  {"provider": "google_sheets", "configured": false,
   "missing": ["client_id", "client_secret", "refresh_token"], "state": "unconfigured",
   "setup_steps": [7 steps]}]}
```

With `FONO_NOTION_TOKEN` set the same call answers `configured: true`,
`source: "environment"`, `fingerprint: "…"` (8 characters), and the token value
appears nowhere in the response - the test asserts the response keys exactly.

`POST /api/integrations/notion/import` with no credential: `409
provider_not_configured` plus the steps. With a token the provider refuses: `401
invalid_credentials`, and the provider row records `state: invalid` with the
readable message.

### Notion import through the fake provider

```
POST /api/integrations/notion/import {"page_id": "page-1"}
200 item: Trip-plan.md
    file starts with: notion_id: page-1 / notion_url / notion_edited
    body: "# Trip plan", "Two weeks in Cairo.", "- Pack light"
    image block copied into assets/, reference rewritten to assets/…
    unsupported_blocks: [{"type": "table"}, {"type": "child_database"}]
    warnings: 2
job: status "partial", direction "import", detail.external_id "page-1",
     detail.converted_blocks 4, log line "2 block(s) could not be converted: table, child_database"
mapping: provider notion, external_type page, external_id page-1, local_item_id …
search "cairo": the imported page is the only hit, straight away
```

Importing the same page again: `409 already_imported`. With `replace: true`:
`200`, `backup_path: .fono/backups/<job>/Trip-plan.md`, the backup still contains
the user's own edit, and the local file carries the new Notion text.

### Notion export

```
POST /api/integrations/notion/export {"item_id": "…", "parent_page_id": "parent-page"}
200 {"external_id": "exported-page-1", "url": "https://notion.so/exported-page-1", "blocks": 1}
sent: {"parent": {"page_id": "parent-page"}, "children": [{"type": "heading_1", …}]}
job: status "succeeded", direction "export"
```

A CSV is refused with `400 not_markdown`.

### Google Sheets against real CSV files

```
POST /api/integrations/sheets/import {"spreadsheet_id": "sheet-1", "sheet": "Sheet1"}
200 rows: 2   ->  the file on disk is exactly "a,b\n1,2\n"
mapping: external_id "sheet-1!Sheet1"

importing again: 409 local_file_exists, the local file is untouched
with replace: true: 200, backup contains "99,100", the file is "a,b\n1,2\n" again

POST /api/integrations/sheets/export (append)
200 mode "append", the provider received [["title","author"],["Dune","Herbert"]]

POST /api/integrations/sheets/export mode "replace" without confirm_replace
400 replace_not_confirmed, and the provider was not called
with confirm_replace: true
200, job detail.previous_values == [["a","b"],["1","2"]]
```

`rows_to_csv`/`csv_to_rows` round-trip a value containing quotes and a newline
unchanged.

### Interface

`node phase4-ui.mjs` in real Chrome: **10 of 10 checks.** Both providers listed and
marked "Not configured", the missing fields named, 5 and 7 setup steps available,
every import/export button disabled until configured, no token-shaped string
anywhere on the screen, local browsing and search still working with no
credentials, the screen fitting a 390x844 phone, and no console errors.
Screenshot: `shot4-integrations.png`, `shot4-mobile.png`.

### What could only be written, not exercised

- **A real Notion workspace.** Every Notion call was answered by the fake
  transport. The request shapes follow the official API (`/v1/search`,
  `/v1/blocks/{id}/children`, `POST /v1/pages`, `Notion-Version: 2022-06-28`), but
  no live token was used, so the live behaviour of pagination, rate limits, block
  payload differences and pre-signed attachment URLs is unverified.
- **A real Google account.** The OAuth token exchange, Drive listing, values read
  and write, and `batchUpdate` addSheet were exercised only through the fake
  transport. Scopes, quota errors and a real refresh token were not tested.
- **A real OAuth client.** Fono does not run a browser OAuth flow: the refresh
  token has to be created by the user once (steps in the README). That flow is
  documented, not automated.
- Notion databases, tables, toggles, child pages and synced blocks are reported as
  unsupported, not converted.
- No two-way sync, no conflict comparison beyond the replace flags, and no
  scheduled sync: all three are listed as later work in the specification.

## 8. Phase 5 verification

### The large Vault

`scripts/measure_phase5.py` builds a Vault of **3,000 Markdown files in folders up
to six levels deep**, one folder holding **320 files**, and a **2,000-row CSV**:
**7,836 indexed items**. It starts a real uvicorn process, measures, and prints
JSON. Medians of five runs unless stated.

| Measurement | Before | After |
| --- | --- | --- |
| Cold open, first ever index (7,836 items) | 10,749 ms | **9,176 ms** |
| Of which the filesystem scan | 316 ms | 317 ms |
| Warm open, index already complete | **15,969 ms** | **256 ms** |
| Search "lantern" (3,000 hits) | 17.7 ms | 17.6 ms |
| Search "meridian" (150 hits) | 5.4 ms | 5.5 ms |
| Folder listing, 320-item folder, page 1 | 3.3 ms | 3.4 ms |
| Folder listing, deep page (page 6) | 3.7 ms | 3.8 ms |
| Full rebuild index (median of 3) | 22,237 ms | **19,143 ms** |
| Of which the derived tables | 10,984 ms | **9,391 ms** |
| Memory after open (RSS) | 80.7 MB | 80.9 MB |
| Memory after the work (RSS) | 105.4 MB | 100.4 MB |
| Backup of the whole Vault | 582 ms | 585 ms |

### What the numbers showed, and what was changed

1. **Warm open was slower than a cold open** (15.9 s against 10.7 s). Opening
   rebuilt every derived table. It now derives only items with no search row.
2. **The "what is missing" check was itself the bug.** It joined `items` to
   `items_fts` on `item_id`, which FTS5 stores as UNINDEXED, so every item scanned
   the whole virtual table: 15,812 ms to derive zero rows. Two linear reads and a
   Python set difference replaced it.
3. **`csv_to_text` was quadratic.** It summed the cell list on every character of
   the file (37.7 million calls for one 2,000-row CSV). It now keeps a running
   total. A profile of `rebuild_derived` showed it taking 9.2 s of a 19.4 s rebuild.
4. **Per-item overhead in a batch.** The tag orphan sweep ran once per item (a full
   scan of the tag table each time); tag ids and folder-page lookups are now cached
   across the batch, and the sweep runs once.

What is left: a first index of 3,000 files still takes about 9 s, and that is now
dominated by writing 7,836 FTS5 rows (about 1.2 ms each) and parsing each file.
Splitting that work across threads, or indexing lazily as files are opened, would
change the architecture and the guarantee that a search sees everything.

### Backup, restore and recovery, run for real

```
POST /api/backups {"destination": "/tmp/backup-1"}
201 {"path": "/tmp/backup-1", "files_copied": 9,
     "manifest": {"files": 9, "bytes": 681, "schema_version": 3,
                  "database": {"present": true, "sha256": "…"}}}

POST /api/backups/validate {"path": "/tmp/backup-1"}
200 {"valid": true, "problems": [], "warnings": []}

# a truncated database
POST /api/backups/validate -> {"valid": false, "problems": ["The database checksum does not match the manifest."]}
POST /api/backups/restore  -> 400 backup_invalid, and the destination is not created

# restore into a fresh location, then open it
POST /api/backups/restore {"path": "/tmp/backup-4", "destination": "/tmp/restored-vault"}
200 {"files_restored": 9, "database_restored": "…/.fono/database.sqlite"}
POST /api/vault/open {"path": "/tmp/restored-vault"} -> 200
GET  /api/search?q=ideas -> the page, with page.title "Idea garden" and
                            title_source "manual" (the title set before the backup)

# the active Vault is protected
POST /api/backups/restore {"path": …, "destination": "<the open Vault>"}
409 restore_over_active_vault
with confirm_overwrite_active: true -> 200, "restored_over_active_vault": true

# a non-empty destination is protected
POST /api/backups/restore {"path": …, "destination": "<folder with files>"}
409 destination_not_empty, and the existing file is unchanged

# the database is not the data
rm .fono/database.sqlite
POST /api/recovery/rebuild-database -> 200
POST /api/vault/open -> 200, scan.scanned 14
GET  /api/search?q=programming -> Programming.md
GET  /api/index/status -> items 14, fts_rows 14
```

A damaged database (`echo 'not a database' > .fono/database.sqlite`) is moved
aside as `database.broken-<timestamp>.sqlite` and the Vault reopens with a working
index.

### Interface

`node phase5-ui.mjs` in real Chrome: **14 of 14 checks.** `Ctrl+K` opens the
command palette with 11 commands, typing filters them, arrow keys move the
selection, Enter runs the selected command and opens the graph; the graph draws
nodes and edges and states what it capped; typing a page name finds pages through
the search index; the backup screen opens, "Back up now" writes a backup that
appears in the list; a dashboard chip hides a section; the CSV grid lists its
columns and a hidden column reduces the rendered cells without touching the file;
the graph fits a 390x844 phone; no console errors. Screenshots:
`shot5-graph.png`, `shot5-backup.png`, `shot5-csv.png`, `shot5-mobile-graph.png`.

The Phase 3 and Phase 4 browser scripts were re-run against this build: 18/18 and
10/10.

### What does not work yet

- A first index of a few thousand files is still ~9 s, and the whole Vault is
  indexed before the first search returns.
- Backups are manual only: there is no automatic backup schedule and no retention
  policy yet, and a backup copies the whole Vault rather than only what changed.
- Restore replaces files; it does not merge, and it does not delete files in the
  destination that the backup did not contain (it says so in the response).
- The graph has no zoom, pan, drag or filtering by folder or tag, and beyond the
  cap the omitted nodes are simply absent.
- Dashboard customization is section visibility only: no reordering, no saved
  layouts per device, and no custom widgets.
- The CSV grid hides columns as a view setting; it does not remember the choice
  between files or sessions, and it has no frozen header row on a very wide table.
- The command palette searches pages, not file contents beyond the title and
  snippet the search index returns, and it has no recent-command memory.

## 9. Phase 6 verification

Every number below comes from a run on this machine, on 2026-12-15.

### 9.1 The live Markdown editor, round trip

`node scripts/test_live_markdown.mjs` (jsdom is a test dependency only):

```
51/51 round-trip checks passed
```

The checks cover: headings at three levels, paragraphs, bulleted and numbered
lists, to-dos, quotes, fenced code with and without a language, tables with
alignment, dividers, images with alt text, links, bold, italic, strikethrough and
inline code, YAML frontmatter, blank-line handling, nested and indented content,
and the constructs the editor does not edit (raw HTML, footnotes, math,
directives) which keep their exact text. Five of the 51 are new this phase and
cover Arabic: an Arabic paragraph gets `dir="rtl"`, an English paragraph and a
mostly-English mixed line stay left to right, an Arabic heading keeps its level
and its direction, and the Arabic file round-trips byte for byte.

### 9.2 The live editor in real Chrome

`node /tmp/domtest/run6b.mjs /tmp/domtest/phase6-ui.mjs`:

```
26/26 live editor checks passed
```

What the driver actually did, with the bytes that came back:

| Check | Evidence |
| --- | --- |
| The page opens formatted, not as source | a heading block and a paragraph block exist in the surface |
| Typing saves the Markdown we expect | typed " Edited." into a paragraph, file became `# Title\n\nBody text. Edited.` |
| `# `, `## `, `### `, `- `, `1. `, `[] `, `> ` | each converted the block in place and saved `# item`, `## item`, `### item`, `- item`, `1. item`, `- [ ] item`, `> item` |
| The caret stays in the converted block | after `## ` and typing, the last block is a heading at level 2 whose text is `After the shortcut` |
| Undo across a formatting change | `Ctrl+B` produced `<strong>`, `Ctrl+Z` removed it |
| An unsupported construct keeps its text | `<div class="note">raw html</div>` is visible, marked as raw, and still in the file after a save |
| The toolbar works by click | pressing the bulleted-list button on `Plain line.` saved `- Plain line.` |
| The toolbar is at the bottom | `position: sticky`, last child of the editor, and `position: fixed` with height 53px at 390x844 |
| No console errors | zero page errors |

Screenshots: `shot6-live-rich.png` (1440x900) and `shot6-live-mobile-rich.png`
(390x844), both taken from the running app.

### 9.3 The integrations screen in real Chrome

`node /tmp/domtest/phase6-integrations.mjs` starts Fono with a deliberately wrong
`FONO_NOTION_TOKEN`, so the test button makes a real request to
`api.notion.com`:

```
16/16 integration checks passed
```

| Check | Evidence |
| --- | --- |
| The credential is reported as configured, from the environment | `{"configured":true,"source":"environment","fingerprint":"58ac6242"}` |
| The secret is never returned | the token string does not appear anywhere in `GET /api/integrations` |
| Twelve numbered steps, ten exact links | Notion: `/my-integrations`, the page URL; Google: console root, Sheets API, Drive API, consent screen, credentials, both scopes, OAuth Playground |
| One copy button per credential name | `Copy FONO_NOTION_TOKEN`, `Copy FONO_GOOGLE_CLIENT_ID`, `Copy FONO_GOOGLE_CLIENT_SECRET`, `Copy FONO_GOOGLE_REFRESH_TOKEN` |
| A wrong token fails plainly | `Connection failed: Notion refused the token. Check the integration secret and that the page is shared with the integration.` |
| The Arabic next step is there and right to left | `التوكن مرفوض. اعمل واحد جديد من نفس الصفحة وتأكد إنك ضفته صح.` with `dir="rtl" lang="ar"` |
| The card state follows the test | `Credential refused` |
| The screen re-renders after the test | this is the bug that was fixed; before the fix the card kept showing the old state |
| No sideways scroll at 390x844 | `scrollWidth 437 = innerWidth 437` |
| Choices endpoint | `{"notion":{"last_page_id":null,...},"google_sheets":{"last_spreadsheet_id":null,...}}` |

Screenshots: `shot6-integrations.png` (1440x900) and
`shot6-integrations-mobile.png` (390x844).

### 9.4 What this phase could not verify

A successful Notion or Google connection, and a real import or export against a
live workspace, need the user's own credentials. The code path is exercised end
to end (real HTTP, real 401, real error mapping, real screen), but the happy path
against a real Notion page or a real Google Sheet has not run. Unit tests use a
fake transport for those.

## 10. Phase 6.1 verification: the Notion 400

The user reported `Notion returned 400: Invalid request URL` on every import,
four times on 2026-12-15. The panel he photographed is the proof of the shape:
four failed rows, all `notion · import · failed`, all with that one message.

### 10.1 What the message means

`invalid_request_url` is the code Notion returns when the path itself is not a
resource. The import was sending the pasted link as the path segment, so the
request went to `/v1/pages/https%3A%2F%2Fapp.notion.com%2Fp%2F...`. Notion
rejected it before looking at the token, the page or its sharing, which is why
no credential or sharing advice changed anything.

### 10.2 The fix, and the evidence

`backend/app/tests/test_notion_400.py`, 29 tests, all recorded bodies from
Notion's status-code documentation replayed at the exact requests the import
makes:

| Test | What it proves |
| --- | --- |
| seven parametrised link shapes | `notion.so`, `app.notion.com/p/`, `/<workspace>/`, bare 32-hex, dashed, `?pvs=`, `?v=`, `#block-` all become `2f1b3c4d-5e6f-7a8b-9c0d-1e2f3a4b5c6d` |
| the app.notion.com shapes | six more, including an Arabic slug (`%D8%AE%D8%B7%D8%A9-...`) and a query string |
| the import sends the id not the link | no request URL contains `app.notion.com` or `%D8`, and the calls are `/pages/<id>` and `/blocks/<id>/children?page_size=100` |
| a raw link never reaches the API | calling the provider directly with a link still produces an id path |
| a link with no id | `400 invalid_page_id`, no request made, with `expected` and `hint_ar` |
| validation_error | `notion_status 400`, `notion_code validation_error`, `path.id should be a valid uuid.` in `notion_message`, `request` starts `GET /pages/`, and the same three facts are in the job log |
| missing_version | reported as `notion_version`, message names `Notion-Version` |
| object_not_found | `not_found`, 404, "Share it with the integration first." |
| database id | `not_a_page` with `object_kind: database` |
| restricted children | the import succeeds, the file has the title and the link, the job records `children_warning` |
| unauthorized | `invalid_credentials`, `notion_status 401`, Arabic hint |
| a 500 | retried three times, then reported with `notion_status 500` |
| the test button | `pages_visible`, `first_page_id`, `first_page_title`; zero pages gives a warning and an Arabic hint |

The whole suite: `261 passed in 24.63s`.

### 10.3 The same fix over the real network

With a deliberately wrong token, importing a pasted
`https://app.notion.com/p/<arabic-slug>-2f1b3c4d5e6f7a8b9c0d1e2f3a4b5c6d?pvs=4`
made a real request to api.notion.com. Notion answered 401, and the response
body, the job row and the job log all carried the same facts:

```
"request": "GET /pages/2f1b3c4d-5e6f-7a8b-9c0d-1e2f3a4b5c6d",
"notion_status": 401,
"notion_code": "unauthorized",
"notion_message": "API token is invalid.",
"notion_version": "2026-12-01",
"notion_request_id": "9e618971-71bb-40a3-93ab-8ad4f9ff546c"
```

Two things are proved by that: the path Notion received was the uuid and not the
link, and `Notion-Version: 2026-12-01` was accepted (a rejected version answers
`missing_version` or `invalid_beta` before the token is checked).

### 10.4 What is still unproven

The fix is proved against recorded responses, not against his workspace: a real
import of one of his pages has not run, because the token lives on his machine.
The next import he tries is the confirmation, and the job row now carries
`notion_status`, `notion_code`, `notion_message` and the failing `request` if it
still fails.

## 11. Phase 0.7 verification

### 11.1 Markdown, round trip

`node scripts/test_live_markdown.mjs`: **75/75**. New this phase: three levels of
nested toggles round-trip unchanged and parse into the right tree; callouts (with
and without a body), `[toc]`, `$$` math, footnote definitions, a bookmark, an
image with a caption, a table with all three alignments, and code with and
without a language all round-trip unchanged.

### 11.2 The same page in the running app

A fixture page using every construct was created through the API, opened in real
Chrome, all toggles opened, and read back:

```
shape {"toggles":3,"callouts":1,"toc":7,"codeTokens":2,"math":"e = mc^2",
       "bookmark":true,"caption":"The route we took","footnote":"[^1]"}
round-trip identical: true
```

`round-trip identical: true` means the file on disk after open and save is byte
for byte the fixture that was written: 900 B before and after.

Screenshots: `shot7-rich-dark.png` (nested toggles open, dark), `shot7-rich-light.png`,
`shot7-rich-mobile.png`, `shot7-header-dark.png`, `shot7-header-light.png`,
`shot7-export.png`.

### 11.3 Export

The panel renders three destinations, each with "Goes in", "Stays out" and a
note: 8 fact rows. `GET /api/integrations/export/candidates` is covered by two
tests: it lists `.md`, `.csv` and `.html` with the formats each supports, and
leaves `.txt` out.

### 11.4 Suite

`pytest`: **263 passed in 25.08s**.

### 11.5 Not verified

His real Notion backup zip was not available here, so the import was proved
against the shapes Notion's export writes (`<details>`, `<summary>`, tables,
fences) rather than against his own pages. A page whose export uses `<aside>`
callouts still arrives as a raw block, visible and unchanged, not as a styled
callout.

## 12. Phase 0.8 verification: his page, imported

### 12.1 The import, on his page shape

`backend/app/tests/test_notion_parity.py` replays the page from his screenshot: an
Arabic title, a toggle holding a toggle holding a toggle, a callout, a table with
a header, a Python code block, a table of contents, an equation, and a paragraph
that mixes Arabic and English. Through the real import path (fake transport, real
service):

- `unsupported_blocks == []` and `warnings == 0`
- three `<details>` blocks with matching closes, the deepest body inside the
  innermost summary
- `> [!danger] ⚠️ لا تنسَ النسخ الاحتياطي`
- ```` ```python ```` with the code intact
- `| المكان | Cost |` with an alignment row
- `$$` … `$$` and `[toc]`

### 12.2 The same file in real Chrome

The Markdown the import produced was written to a page and opened at 1440x900 and
at 400x860: **14/14 checks**.

| Check | Evidence |
| --- | --- |
| frontmatter collapsed | `details.open === false`, 30 px tall |
| chip text | `Page details · notion_id, notion_url, notion_edited` |
| Arabic heading | `dir="auto"`, colon on the right in the screenshot |
| page title | `dir="auto"` |
| toggles | 3, nested three deep |
| callout | `data-kind="danger"` |
| table cells | `dir="auto"` each |
| toolbar at 1440 | on screen |
| 400 wide | `scrollWidth 400 = innerWidth 400`, editor 376 wide, toolbar 49 px at the bottom |

Screenshots: `shot8-arabic-desktop.png`, `shot8-arabic-phone.png`.

### 12.3 Suite

`pytest`: 270 passed. Round-trip suite: **82/82**, now covering nested lists at
three depths, the frontmatter chip, `dir="auto"` on text blocks and table cells,
and no direction on code.

### 12.4 What is still not Notion

- Columns are written in reading order: Markdown has no side-by-side layout.
- An inline database arrives as one line naming it, not as a table of its rows.
- Embeds, videos and PDFs become link cards; there is no player.
- Drag is one step at a time (a handle that moves a block up), not free dragging
  with a drop indicator.
- Notion's keyboard map is partly there: Enter, Backspace at the start of a block,
  Ctrl/Cmd+B/I/Z/S, the slash menu. Notion's own block-level shortcuts (Ctrl+Alt+1
  for a heading, for example) are not wired.


## 13. Phase 0.9 verification: history, find, paste, keys

### 13.1 Backend

`backend/app/tests/test_versions_api.py`, four tests through the real routes and
a temporary Vault: each save keeps the text it replaced; the history is plain
files under `.fono/versions`; a backslash in the version name is `400
invalid_version`; a version that does not exist is `404`.

Full suite: **273 passed in 26.60s**.

### 13.2 The editor, in real Chrome

`/tmp/domtest/shot9.mjs` starts the real server on a temporary Vault, opens a
page and drives Chrome: **10/10 checks**.

- `Ctrl+F` opens the find bar and counts the match (`1`).
- Replace swaps the word in the page.
- `Ctrl+Alt+2` turns the block into a heading 2 (`data-type=heading`,
  `data-level=2`).
- Tab indents a list item (`data-level=1`).
- Three Tabs inside a table land on the last cell and add exactly one row
  (`tr` count 2 → 3).
- A pasted `<h2>` becomes a heading block and a pasted `<ul>` becomes list items
  (`alpha`, `beta`).
- The History panel lists the kept version, the preview shows the earlier
  Markdown, and Restore writes it back to the file (read back through the API).

### 13.3 Round trip

`scripts/test_live_markdown.mjs`: **82/82** checks, unchanged by this phase.

### 13.4 What I looked at

`shot9-editor.png` (1440x900): headings, an indented bullet, the pasted heading
and list, the toolbar and the page panel. `shot9-history.png`: the History panel
with two versions, sizes and the preview with Restore. Both inspected; the
version rows first printed `1 KB` for a 93-byte page, which is now `93 B`.

### 13.5 The theme, with no media emulation

`/tmp/domtest/theme.mjs`, 9/9 checks, on a browser that reports nothing:

- a plain page load gives `data-theme="dark"`, `--bg: #070a16`,
  `body` background `rgb(7, 10, 22)`, header `rgb(12, 17, 36)`
- the header pill reads `Dark`
- one click gives `rgb(244, 246, 251)` and the pill reads `Light`
- System with the browser reporting dark gives dark; reporting light gives light
- the choice survives a reload (`localStorage['fono.theme'] === 'dark'`)
- the same at 400x860

The live editor suite from Phase 6 was re-run after the change: **26/26**.

`shot9-dark-desktop.png` and `shot9-dark-phone.png` are that state, inspected:
dark header, dark page, dark sidebar, and the pill visible next to the Vault
chip at both widths.
