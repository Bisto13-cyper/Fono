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
