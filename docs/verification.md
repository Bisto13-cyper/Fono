# Verification - what was actually run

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
105 passed in 2.71s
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

- **No file content.** There is no read or write of file bodies: clicking a file
  selects it and shows a message that opening arrives in the next phase. The
  editors are Phase 2.
- **No search, tags, favourites, backlinks or templates.** Phase 3.
- **No file watcher.** Changes made outside Fono appear after **Rescan Vault**
  (or reopening the Vault), not instantly.
- **No browser upload.** Add files with the system file manager, then rescan.
- **No drag and drop.** Move and copy use a folder picker dialog.
- **Single item operations only.** Multi-select and bulk actions are not built.
- **One Vault at a time.**
- **Trash retention is not enforced on a timer.** Expired entries are flagged and
  removed only by `POST /api/trash/purge-expired`.
- **No multi-user or network access.** The server binds to `127.0.0.1`.
