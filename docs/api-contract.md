# Fono API contract - Phase 1

Status: **final for Phase 1 and Phase 2**. The endpoints and shapes below are
what `backend/app` implements today and what `frontend/src` calls. Section 7
adds the content endpoints the editors use.

- Base URL: `http://127.0.0.1:8000`
- All endpoints live under `/api`
- JSON in both directions
- Interactive docs: `GET /api/docs`; machine schema: `GET /api/openapi.json`
- The server binds to `127.0.0.1` only. A state-changing request from another
  origin is refused with `403 untrusted_origin`.

## Conventions

### Ids and paths

- Every file and folder has a stable UUID `id`. Ids never change on rename or
  move; paths do. **Clients address items by id, never by path.**
- `rel_path` is the path relative to the Vault root, `/` separated, no leading
  slash. The Vault root itself is `""`.
- The root folder is a real row in `items`, so `folder_id` is always an id. The
  string `"root"` and an omitted `folder_id` both mean the Vault root.

### Errors

Every error uses one envelope:

```json
{
  "error": {
    "code": "name_conflict",
    "message": "Human readable and safe to show in the UI.",
    "details": { "path": "Notes/Ideas.md", "suggested_name": "Ideas (copy).md" }
  }
}
```

| HTTP | `code` | When |
| --- | --- | --- |
| 400 | `vault_path_required` | Empty or missing Vault path |
| 400 | `vault_path_not_absolute` | Relative Vault path |
| 400 | `vault_path_not_directory` | The path is a file |
| 400 | `invalid_name` | Empty, reserved, too long, or contains `\ / : * ? " < > \|` |
| 400 | `unsafe_path`, `path_traversal`, `absolute_path` | A path tried to escape the Vault |
| 400 | `root_not_allowed` | Rename/move/copy/delete attempted on the Vault root |
| 400 | `invalid_destination` | Folder moved or copied into itself or a subfolder |
| 400 | `same_parent` | Move into the folder the item already lives in |
| 400 | `not_a_folder` | A file id was used where a folder is required |
| 400 | `invalid_sort`, `invalid_order`, `invalid_kind`, `invalid_page`, `invalid_page_size` | Bad listing parameters |
| 400 | `confirmation_required` | Permanent delete without `confirm: true` |
| 400 | `base_version_required` | Save without a `base_version` and without `force` |
| 400 | `not_a_file` | Content requested for a folder |
| 400 | `invalid_content` | Content was not a string |
| 400 | `empty_upload` | Uploaded file had no bytes |
| 400 | `filename_required` | Upload had no file name |
| 400 | `asset_not_found` | The referenced asset does not exist (404 in practice) |
| 409 | `content_conflict` | The file changed on disk since `base_version` |
| 413 | `content_too_large` | New content above `max_edit_bytes` |
| 413 | `file_too_large` | Upload above `max_upload_bytes` |
| 415 | `not_editable` | Content write to a non-text type |
| 415 | `unsupported_encoding` | File is not valid UTF-8 |
| 403 | `vault_path_not_writable` | Folder is not writable |
| 403 | `untrusted_origin` | State-changing request from a non-local origin |
| 404 | `vault_not_configured` | No Vault is open yet |
| 404 | `vault_path_missing` | The Vault folder does not exist |
| 404 | `item_not_found` | Unknown item id |
| 404 | `trash_item_not_found` | Unknown Trash id |
| 404 | `file_missing` | The index knows the item but the file is gone from disk |
| 404 | `trash_payload_missing` | The Trash copy is gone, so it cannot be restored |
| 409 | `vault_unavailable` | The Vault folder or its drive is not reachable |
| 409 | `name_conflict` | Target name already exists; `details.suggested_name` offers a free one |
| 409 | `already_restored` | That Trash entry was already restored |
| 422 | `validation_error` | Request body or query failed validation |
| 500 | `internal_error`, `write_failed`, `mkdir_failed`, `trash_failed` | Server side failure |

`details.suggested_name` is present on every `name_conflict`, so a client can
offer "use this name instead" without guessing.

### Pagination

Listing endpoints are page based:

```json
{
  "pagination": {
    "page": 1,
    "page_size": 50,
    "total": 137,
    "returned": 50,
    "total_pages": 3,
    "has_more": true,
    "has_previous": false
  }
}
```

`page_size` defaults to 50 and is capped at 500. A request above the cap is
rejected with `422 validation_error` instead of being silently clamped, so a
client never believes it received more rows than it did.

### Timestamps

ISO 8601 UTC strings, for example `2026-12-14T13:53:49+00:00`.

---

## 1. Health

### `GET /api/health`

No Vault required.

```json
{
  "status": "ok",
  "version": "0.1.0",
  "vault_configured": true,
  "database_ok": true,
  "schema_version": 1
}
```

---

## 2. Vault

### `GET /api/vault`

Returns the open Vault. `404 vault_not_configured` when none is open.

```json
{
  "id": "c82c0157-19c0-43a1-a78e-e87dc6d93959",
  "name": "FonoVault",
  "root_path": "/Users/moslato/FonoVault",
  "schema_version": 1,
  "created_at": "2026-12-14T13:53:49+00:00",
  "last_opened_at": "2026-12-14T13:53:49+00:00",
  "last_scan_at": "2026-12-14T13:53:49+00:00",
  "active": true
}
```

### `POST /api/vault/open`

```json
{ "path": "/Users/moslato/FonoVault" }
```

Refused when the path does not exist (`404 vault_path_missing`), is not a
directory (`400 vault_path_not_directory`), is relative
(`400 vault_path_not_absolute`), or is not writable (`403 vault_path_not_writable`).

Response `200`:

```json
{
  "vault": { "...": "as in GET /api/vault" },
  "scan": {
    "scanned": 14, "added": 14, "updated": 0, "removed": 0,
    "skipped_symlinks": 0, "skipped_other": 0,
    "errors": [], "duration_ms": 3
  }
}
```

Side effects: creates `.fono/` inside the Vault (`database.sqlite`,
`config.json`, `index/`, `cache/`, `backups/`, `logs/`, `trash/`), applies
migrations, records the Vault, remembers it as the active Vault, and reconciles
the index with the disk.

### `POST /api/vault/close`

```json
{ "closed": true, "vault_id": "c82c0157-..." }
```

Forgets the active Vault. Never touches user files.

---

## 3. Files and folders

### `GET /api/files`

| Query | Type | Default | Notes |
| --- | --- | --- | --- |
| `folder_id` | string | root | Folder to list; `root` also means the Vault root |
| `page` | int >= 1 | `1` | 1-based page |
| `page_size` | int 1..500 | `50` | Items per page |
| `sort` | enum | `name` | `name`, `type`, `size`, `modified`, `created` |
| `order` | enum | `asc` | `asc` or `desc` |
| `kind` | enum | - | `file` or `folder` |
| `folders_first` | bool | `true` | Folders before files |

Response `200`:

```json
{
  "folder": { "id": "…", "name": "Notes", "rel_path": "Notes", "kind": "folder" },
  "breadcrumbs": [
    { "id": "…", "name": "FonoVault", "rel_path": "", "kind": "folder" },
    { "id": "…", "name": "Notes", "rel_path": "Notes", "kind": "folder" }
  ],
  "items": [
    {
      "id": "…", "parent_id": "…", "kind": "file", "name": "Ideas.md",
      "rel_path": "Notes/Ideas.md", "ext": ".md", "mime_type": "text/markdown",
      "size_bytes": 8, "created_at": "…", "modified_at": "…",
      "is_page": true, "is_folder_index": false, "has_children": null
    }
  ],
  "pagination": { "...": "see Pagination" },
  "sort": { "sort": "name", "order": "asc", "folders_first": true }
}
```

`has_children` is set for folders and `null` for files. Ordering is stable: the
sort column, then name, then id.

One folder per request. The API never returns the whole Vault.

### `POST /api/files`

```json
{ "folder_id": "…", "name": "Ideas.md", "content": "# Ideas\n" }
```

`201` with an item object. Refuses an existing name (`409 name_conflict`) and an
invalid name (`400 invalid_name`). `content` defaults to an empty string.

### `GET /api/files/{item_id}`

Metadata for one file or folder, in the same item shape. Folders work too.

### `POST /api/folders`

```json
{ "parent_id": "…", "name": "Projects" }
```

`201` with an item object (`kind: "folder"`, `has_children: false`).

### `GET /api/folders/tree`

Query: `parent_id` (optional; `root` allowed).

```json
{
  "parent": { "id": "…", "name": "FonoVault", "rel_path": "" },
  "folders": [
    { "id": "…", "name": "Notes", "rel_path": "Notes", "has_children": true }
  ]
}
```

Immediate child **folders** only. Here `has_children` means "has child folders",
because the tree draws folders only. The UI calls this once per expanded folder.

---

## 4. Item operations

### `PATCH /api/items/{item_id}`

```json
{ "name": "Big Ideas.md" }
```

Renames a file or a folder. The id is unchanged; for a folder every descendant
`rel_path` is rewritten in the same transaction. Conflicts return
`409 name_conflict` with `details.suggested_name`. The Vault root cannot be
renamed (`400 root_not_allowed`).

### `POST /api/items/{item_id}/move`

```json
{ "destination_folder_id": "…" }
```

Omitting `destination_folder_id` means "the folder it already lives in", which
returns `400 same_parent`; use `"root"` for the Vault root. A folder cannot move
into itself or into its own subfolder (`400 invalid_destination`).

### `POST /api/items/{item_id}/copy`

```json
{ "destination_folder_id": "…", "name": null }
```

Omitting `destination_folder_id` duplicates in place. With no name given and the
original name taken, the copy becomes `Name (copy).ext`, then
`Name (copy 2).ext`, and so on. Copying a folder copies the whole tree and
re-indexes it with new ids.

### `DELETE /api/items/{item_id}`

Moves the item to Trash. `200`:

```json
{
  "id": "trash-uuid", "name": "Ideas.md", "kind": "file",
  "original_rel_path": "Notes/Ideas.md", "size_bytes": 8,
  "deleted_at": "…", "expires_at": "…", "retention_days": 30,
  "expired": false, "payload_present": true
}
```

---

## 5. Trash

### `GET /api/trash`

Query: `page`, `page_size`.

```json
{
  "items": [
    {
      "id": "…", "name": "Ideas.md", "kind": "file",
      "original_rel_path": "Notes/Ideas.md", "size_bytes": 8,
      "deleted_at": "…", "expires_at": "…",
      "expired": false, "payload_present": true
    }
  ],
  "pagination": { "...": "see Pagination" },
  "retention_days": 30
}
```

Restored entries are excluded.

### `POST /api/trash/{trash_id}/restore`

Restores to the original path. If the original folder no longer exists the item
goes to the Vault root and `note` explains that. If the path is taken,
`409 name_conflict` with `details.suggested_name`.

```json
{
  "...": "item object",
  "restored_from_trash_id": "…",
  "note": null
}
```

### `DELETE /api/trash/{trash_id}`

Body: `{ "confirm": true }`. Without it: `400 confirmation_required`.

```json
{ "id": "…", "name": "Ideas.md", "permanently_deleted": true, "original_rel_path": "Notes/Ideas.md" }
```

### `POST /api/trash/purge-expired`

Body: `{ "confirm": true }`. Removes Trash entries past `expires_at`.

```json
{ "purged": [{ "id": "…", "name": "Old.md" }], "count": 1 }
```

Nothing is purged on a timer: retention only marks entries as expired, and this
explicit call removes them.

---

## 6. Index

### `POST /api/index/rescan`

No body. Walks the Vault and reconciles it with the index.

```json
{
  "vault": { "...": "as in GET /api/vault" },
  "scan": {
    "scanned": 14, "added": 1, "updated": 2, "removed": 0,
    "skipped_symlinks": 0, "skipped_other": 0,
    "errors": [], "duration_ms": 4
  }
}
```

Use it after files changed outside Fono. Symlinks are skipped, never followed.

---

## 7. Content (Phase 2)

Text files are read and written as UTF-8. Anything that is not valid UTF-8 is
refused rather than mangled (`415 unsupported_encoding`), and anything that is
not a text type is preview-only (`415 not_editable`).

### Versions

Every content response carries a `version`: the SHA-256 of the bytes on disk.
Sending it back as `base_version` on save is what makes overwriting impossible
by accident. A mismatch returns `409 content_conflict` with both versions and
the disk's size and timestamp, so the client can offer "reload" or "save mine".

### `GET /api/files/{item_id}/content`

```json
{
  "item": { "...": "item object" },
  "version": "647ef5878159dcceb7f75f823e325fdf4e4e34aec6e6f84b0b1d23fdc03c827e",
  "size_bytes": 21,
  "modified_at": "2026-12-14T15:06:29+00:00",
  "is_text": true,
  "editable": true,
  "encoding": "utf-8",
  "line_ending": "lf",
  "had_bom": false,
  "max_edit_bytes": 5242880,
  "reason": null,
  "content": "# Ideas\n\n- one\n- two\n",
  "saved_at": null
}
```

- `content` is `null` for non-text files, and omitted when the file is larger
  than `max_edit_bytes` (`editable: false`, with `reason` set).
- `content` is always LF-normalized. `line_ending` says how the file is stored
  (`lf` or `crlf`) and the writer restores it on save.
- `had_bom` says whether the file starts with a UTF-8 BOM; it is preserved.

### `PUT /api/files/{item_id}/content`

```json
{
  "content": "# Ideas\n\n- one\n- two\n",
  "base_version": "25930e05…",
  "force": false,
  "line_ending": null,
  "had_bom": null
}
```

| Field | Notes |
| --- | --- |
| `content` | Full new text. Required. |
| `base_version` | Version you last read. Required unless `force` is true. |
| `force` | `true` writes even if the version does not match. Explicit only. |
| `line_ending` | `lf` or `crlf`. Omit to keep the file's current style. |
| `had_bom` | Omit to keep the file's current BOM state. |

Returns the same shape as `GET`, plus `saved_at`. The write goes through a temp
file in `.fono/cache/tmp/` and an atomic `os.replace`, then the index row's
size, mtime and modified date are updated in the same request.

Refusals:

| Status | Code | When |
| --- | --- | --- |
| 400 | `base_version_required` | No `base_version` and no `force` |
| 409 | `content_conflict` | The file changed since `base_version` |
| 413 | `content_too_large` | New content is above `max_edit_bytes` |
| 415 | `not_editable` | Not a text type |
| 415 | `unsupported_encoding` | Not valid UTF-8 (on read) |
| 400 | `not_a_file` | The id is a folder |
| 404 | `file_missing` | The file is gone from disk |

### `GET /api/files/{item_id}/version`

```json
{
  "item_id": "b81f161d-…",
  "version": "deb772266c5d7ef5a5070c03872408fdbf4ff9b149db655c51945f1e7c5d30b3",
  "size_bytes": 7,
  "modified_at": "2026-12-14T15:06:30+00:00"
}
```

Cheap poll for "did this change on disk while I was editing?". The editor calls
it every 5 seconds.

### `GET /api/files/{item_id}/raw`

Serves the bytes. Images (`png`, `jpeg`, `gif`, `webp`, `bmp`, `avif`) are
`inline`; SVG is `inline` with a sandboxing CSP; everything else is delivered as
`Content-Disposition: attachment` with `Content-Security-Policy: sandbox;
default-src 'none'` and `X-Content-Type-Options: nosniff`, so a user's HTML can
never execute in the app's origin even if opened directly.

### `GET /api/files/{item_id}/asset?path=assets/logo.png`

Serves a file referenced by a page, resolved relative to that page's folder
inside the Vault. `..` segments and absolute paths are refused
(`400 path_traversal` / `400 absolute_path`); a missing asset is
`404 asset_not_found`. This is what makes `![x](assets/logo.png)` work in the
preview without exposing the filesystem.

### `POST /api/attachments` (multipart)

| Field | Notes |
| --- | --- |
| `page_id` | Page the attachment belongs to (a file id, or a folder for a folder-backed page) |
| `file` | The file to copy in. Capped by `max_upload_bytes` (default 25 MB) |
| `name` | Optional name to store it under |

The destination is fixed: `assets/<name>` beside the page (inside the folder for
a folder-backed page), created if missing, unique-named if taken.

```json
{
  "item": { "...": "item object for Notes/assets/diagram.png" },
  "markdown_path": "assets/diagram.png",
  "markdown_snippet": "![diagram](assets/diagram.png)",
  "page_rel_path": "Notes/Ideas.md",
  "bytes_written": 16,
  "created_assets_folder": true
}
```

Refusals: `400 invalid_name` (traversing or reserved name), `400 empty_upload`,
`413 file_too_large`, `404 item_not_found`.

---

## 8. Search

`GET /api/search?q=…`

Full-text search over the SQLite FTS5 index. It never walks the Vault: the
watcher and the save path keep the index current, so a search is a single query.

| Query parameter | Meaning |
| --- | --- |
| `q` | Words to look for. `"a phrase"` stays a phrase; every other word is a prefix. Required. |
| `folder_id` | Limit to a folder and everything under it. |
| `type` | File extension, `md` or `.md`. |
| `kind` | `file` or `folder`. |
| `tag` | Only items carrying this tag. |
| `modified_since`, `modified_until` | ISO date or timestamp bounds. |
| `sort` | `relevance` (default), `modified`, `name`. |
| `page`, `page_size` | Pagination, same shape as the file list. |

What is indexed per item: the page title, the body text (Markdown source, HTML
with tags stripped, CSV cell values), the tag names, and the path.

The query is not handed to FTS5 raw. Every word is quoted and joined with `AND`,
so `AND`, `OR`, `NEAR`, `*` and `(` typed into the search box are searched for
rather than obeyed. `match` in the response is the expression actually run.

```json
{
  "query": "sourdough",
  "match": "\"sourdough\"*",
  "results": [
    {
      "id": "…", "kind": "file", "name": "Sourdough.md", "title": "Sourdough",
      "rel_path": "Notes/Sourdough.md", "ext": ".md", "is_page": true,
      "score": -3.21,
      "snippet": "\n# <mark>Sourdough</mark>\n\nA <mark>sourdough</mark> starter needs flour…",
      "title_snippet": "<mark>Sourdough</mark>"
    }
  ],
  "pagination": { "page": 1, "page_size": 25, "total": 3, "total_pages": 1, "has_more": false },
  "filters": { "folder_id": null, "kind": null, "ext": null, "tag": null, "sort": "relevance" },
  "took_ms": 1,
  "indexed_rows": 15
}
```

`score` is bm25 with weights title 9, tags 6, path 3, body 1; **lower is a
better match** and the results are already ordered that way. `snippet` and
`title_snippet` carry `<mark>` around the match and are HTML-escaped by FTS5.

## 9. Pages

`GET /api/pages/{item_id}` returns everything the page panel shows: the item, the
page row (title, `title_source`, icon, cover, folder-page flags), its tags, the
favourite state, subpages, backlinks, outgoing links and the page breadcrumbs.

```json
{
  "item": { "id": "…", "name": "Ideas.md", "rel_path": "Notes/Ideas.md", "kind": "file" },
  "page": {
    "item_id": "…", "title": "Ideas", "title_source": "derived",
    "icon": null, "cover": null, "is_folder_page": false,
    "index_item_id": null, "parent_page_id": "…", "updated_at": "…"
  },
  "tags": ["ideas"],
  "favorite": false,
  "favorited_at": null,
  "subpages": [{ "id": "…", "title": "Plan", "rel_path": "…", "kind": "file" }],
  "backlinks": [{ "id": "…", "title": "Hub", "rel_path": "Notes/Hub.md", "raw_target": "Ideas.md", "link_kind": "markdown" }],
  "outgoing_links": [{ "raw_target": "Gardening", "link_kind": "wiki", "resolved": true, "target_id": "…" }],
  "page_breadcrumbs": [{ "id": "…", "title": "Project Alpha", "rel_path": "Projects/Project Alpha" }]
}
```

`PATCH /api/pages/{item_id}` sets `title`, `icon`, `cover`, or clears the last
two with `clear_icon` / `clear_cover`. An empty title is `400 invalid_title`.

A title typed here is **an override stored in the database**; the file keeps its
own heading and is never rewritten. `title_source` says `derived` or `manual`.
A non-page file (a CSV, an image) answers `404 not_a_page`.

`GET /api/pages/{item_id}/backlinks` returns just the backlink list.

## 10. Tags, favourites, recent items, templates

| Endpoint | Purpose |
| --- | --- |
| `GET /api/tags` | Every tag with its item count. |
| `GET /api/tags/{name}/items` | Items carrying one tag, paginated. |
| `POST /api/items/{id}/tags` | Attach a tag. Body `{"name": "someday"}`. A leading `#` is stripped. |
| `DELETE /api/items/{id}/tags/{tag_id}` | Detach a tag by tag id. |
| `GET /api/favorites` | Favourited items, newest first. |
| `POST /api/favorites/{id}` | Favourite an item. Idempotent. |
| `DELETE /api/favorites/{id}` | Un-favourite. Idempotent. |
| `GET /api/recent?limit=30` | Recently opened items, newest first. |
| `POST /api/recent/{id}` | Record that an item was opened. |
| `GET /api/templates` | Templates in `.fono/templates`, with `name`, `file_name`, `title`, `preview`. |
| `POST /api/templates` | Create a template. Body `{"name": "book-note", "body": "…"}`. |
| `POST /api/templates/{name}/use` | Create a page from it. Body `{"file_name": "Dune.md", "folder_id": null}`. `{{title}}`, `{{date}}` and `{{time}}` are substituted. |

Tags come from a file's YAML frontmatter (`tags: [a, b]`) and from this API. A
tag added through the API survives a re-index of the file; frontmatter tags are
replaced by what the file says.

## 11. Index maintenance and the watcher

| Endpoint | Purpose |
| --- | --- |
| `GET /api/index/status` | Item, search-row, page, link and tag counts, the last scan time, the schema version and the watcher status. |
| `POST /api/index/rebuild` | Reconcile the item table against the files, then rebuild every derived table from scratch. Manual page titles, icons and covers are carried across. |
| `GET /api/watcher` | Is the watcher running, its interval, ticks, changes applied, files watched, last tick, last change, last error. |
| `POST /api/watcher/tick` | Poll once, now, instead of waiting for the next interval. |
| `POST /api/index/rescan` | (Phase 1) Reconcile the item table against the files. Now also refreshes the derived tables. |

The watcher is a poller: it takes a snapshot of the Vault every
`FONO_WATCH_INTERVAL` seconds (default 3) and indexes only the paths whose size or
mtime changed. `FONO_WATCH=0` turns it off. See `docs/decisions.md`.

## 12. Integrations

Integrations are optional and off until a credential exists on the machine. With
no credential every endpoint below answers `409 provider_not_configured` with the
exact steps to fix it, and every local feature keeps working.

### Credentials

Fono reads credentials from the environment, then from `integrations.json` in the
Fono data directory (not the Vault, not the repository):

| Provider | Environment | File key |
| --- | --- | --- |
| Notion | `FONO_NOTION_TOKEN` | `notion.token` |
| Google | `FONO_GOOGLE_CLIENT_ID` | `google.client_id` |
| Google | `FONO_GOOGLE_CLIENT_SECRET` | `google.client_secret` |
| Google | `FONO_GOOGLE_REFRESH_TOKEN` | `google.refresh_token` |

A credential is never stored in the database, written to a log line, put in an
error message or returned by the API.

### `GET /api/integrations`

```json
{
  "providers": [
    {
      "provider": "notion",
      "configured": false,
      "source": null,
      "missing": ["token"],
      "fingerprint": null,
      "setup_steps": ["Open https://www.notion.so/my-integrations …"],
      "state": "unconfigured",
      "last_error": null,
      "last_checked_at": null,
      "account_label": null
    },
    { "provider": "google_sheets", "missing": ["client_id", "client_secret", "refresh_token"], … }
  ]
}
```

`state` is `unconfigured`, `configured`, `connected` or `invalid` (the provider
refused the credential). `fingerprint` is a short SHA-256 tag so two credentials
can be told apart; it cannot be turned back into the secret.

### Notion

| Endpoint | Purpose |
| --- | --- |
| `GET /api/integrations/notion/pages?query=` | Pages the integration can see; `imported` marks the ones already local. |
| `POST /api/integrations/notion/import` | `{"page_id", "folder_id"?, "replace"?}`. Writes `<title>.md`, copies attachments into `assets/`, records the mapping, job and logs. |
| `POST /api/integrations/notion/export` | `{"item_id", "parent_page_id"}`. Creates a **new** Notion page; never edits an existing one. |

A page that was already imported is refused with `409 already_imported`.
`replace: true` overwrites the local file **after** copying it to
`.fono/backups/<job id>/`.

Block conversion covers headings, paragraphs, bulleted and numbered lists,
to-dos, quotes, callouts, fenced code, dividers, images, bookmarks. Anything else
(children pages, tables, toggles, columns, embeds, files, equations…) is listed in
`unsupported_blocks`, counted in `warnings`, written into the file's frontmatter
as `notion_unsupported: [...]`, and the job is marked `partial`. The conversion is
not claimed to be lossless.

### Google Sheets

| Endpoint | Purpose |
| --- | --- |
| `GET /api/integrations/sheets/spreadsheets` | Spreadsheets the account can see. |
| `GET /api/integrations/sheets/{id}/tabs` | Sheet (tab) names. |
| `POST /api/integrations/sheets/import` | `{"spreadsheet_id", "sheet", "folder_id"?, "file_name"?, "replace"?}` → a local CSV. |
| `POST /api/integrations/sheets/export` | `{"item_id", "spreadsheet_id", "sheet", "mode", "confirm_replace"?, "create_sheet"?}`. |

`mode: "append"` adds rows below what is there. `mode: "replace"` overwrites the
sheet and is refused with `400 replace_not_confirmed` unless `confirm_replace` is
true; the sheet's previous values are saved in the job record first. Importing
over an existing CSV is refused with `409 local_file_exists` unless `replace`.

### History

| Endpoint | Purpose |
| --- | --- |
| `GET /api/integrations/jobs?limit=&provider=` | Import and export history, newest first. |
| `GET /api/integrations/jobs/{id}` | One job with its log lines. |
| `GET /api/integrations/logs?limit=&level=` | Recent log lines across jobs. |
| `GET /api/integrations/mappings?provider=` | Local item id ↔ Notion/Google resource. |
| `GET /api/integrations/items/{id}/mappings` | The mappings for one item. |

A job carries `status` (`queued`, `running`, `succeeded`, `partial`, `failed`),
`summary`, `warnings`, `backup_path` and a `detail` object with the ids, counts,
attachment names, unsupported blocks and, for a replaced sheet, the previous
values.

## 13. Backup, restore and recovery

### `POST /api/backups`

`{"destination": "/abs/empty/folder", "label": "manual"}`. With no destination
Fono writes into `.fono/backups/<label>-<timestamp>/`. A destination that already
has something in it is refused with `409 destination_not_empty`.

A backup folder holds:

```
manifest.json     format, created_at, label, app version, vault name, schema
                  version, file count, total bytes, database sha256, duration
database.sqlite   a snapshot taken with SQLite's own backup API, safe while the
                  server is running
vault/            every file and folder of the Vault, without .fono
```

### `POST /api/backups/validate`

`{"path": "…"}`. Reads only. Checks the manifest, the database checksum, SQLite's
`PRAGMA integrity_check`, that the items table exists, and that the file count
matches the manifest. Answers `{"valid": bool, "problems": [...], "warnings": [...],
"manifest": {...}}`.

### `POST /api/backups/restore`

`{"path", "destination", "confirm_overwrite_active"?, "overwrite_destination"?}`.

- The backup is validated first; an invalid one is `400 backup_invalid` and
  nothing is written.
- Restoring into the Vault that is open is `409 restore_over_active_vault` unless
  `confirm_overwrite_active` is true.
- A destination that already has files is `409 destination_not_empty` unless
  `overwrite_destination` is true; nothing is deleted either way.
- The restored database has its `vaults.root_path` rewritten to the destination,
  so opening that folder finds the same vault, the same items and the same manual
  page titles.

### `GET /api/backups`

The backups Fono made for this Vault, newest first, with each manifest.

### `POST /api/recovery/rebuild-database`

`{"path": "…"}` or nothing (the last open Vault). Moves a damaged database aside
as `database.broken-<timestamp>.sqlite`, creates a new one, applies the
migrations, and tells you to reopen the Vault so the files are rescanned. It does
not need an open Vault: it is the endpoint you call when the database is the
problem.

## 14. Graph

`GET /api/graph/overview?limit=300&focus_id=…`

Returns `nodes` (id, title, name, rel_path, kind, degree), `edges` (source,
target), `total_nodes`, `total_edges`, `returned_nodes`, `limit`, `truncated` and
a readable `note`. The server caps the result, preferring the most connected pages
and always including the focused page and its neighbours, because a few thousand
nodes cannot be drawn usefully at once.

## 14b. Page versions

`GET /api/files/{item_id}/versions`

Lists the versions kept for a page, newest first. Each entry is
`{name, saved_at, size_bytes}`; `saved_at` is parsed from the file name
(`YYYYmmddTHHMMSS` in UTC) so the list needs no index or database. The history
lives on disk at `<Vault>/.fono/versions/<item_id>/`, capped at the newest 50 per
page.

`GET /api/files/{item_id}/versions/{name}`

Returns `{name, saved_at, size_bytes, content}` for one kept version. A `name`
containing `/`, `\` or starting with `.` is refused with `400
invalid_version` before any path is built; a missing version is `404`.

## Reserved for later phases

These appear in the specification but are **not** implemented in Phase 1, so the
frontend does not call them:

| Endpoint | Phase |
| --- | --- |
| `GET /api/search` | 3 (FTS5) |
| `GET /api/tags` and tag mutations | 3 |
| `/api/pages`, links, backlinks, favorites, recent | 3 |
| `/api/imports`, `/api/jobs/{id}`, `/api/integrations` | 4 |

## 15. Integrations: test and remembered choices

Both endpoints are local-only and never return a secret.

`POST /api/integrations/{provider}/test`

| Provider | What it does |
| --- | --- |
| `notion` | `GET /v1/users/me`, then a one-page search. Reports how many pages it can see and names the first few. |
| `google_sheets` | Exchanges the refresh token for an access token, then lists one spreadsheet. Reports the first names it can see. |

```json
{ "provider": "notion", "ok": true,
  "detail": { "pages_visible": 3, "first_pages": ["Trip plan", "Notes", "Inbox"] } }
```

A failure is the normal provider error shape with a plain next step:

```json
{ "error": { "code": "invalid_credentials",
  "message": "Notion refused the token. Check the integration secret and that the page is shared with the integration.",
  "details": { "hint_ar": "التوكن مرفوض. اعمل واحد جديد من نفس الصفحة وتأكد إنك ضفته صح." } } }
```

`GET /api/integrations/choices`

```json
{ "notion": { "last_page_id": "…", "last_parent_page_id": "…" },
  "google_sheets": { "last_spreadsheet_id": "…", "last_sheet": "Sheet1" } }
```

Values are `null` until an import or export has run in this Vault. They are
stored in the `settings` table, keyed per Vault, and are only used to prefill the
prompt; the user can always type a different id.

Every provider error also carries `details.hint_ar`: one plain Arabic sentence
saying what to do next.

### The page id

`POST /api/integrations/notion/import` accepts a page link or a page id. The
server extracts the id, so all of these are the same page:

```
2f1b3c4d5e6f7a8b9c0d1e2f3a4b5c6d
2f1b3c4d-5e6f-7a8b-9c0d-1e2f3a4b5c6d
https://app.notion.com/p/Trip-plan-2f1b3c4d5e6f7a8b9c0d1e2f3a4b5c6d
https://app.notion.com/p/%D8%AE%D8%B7%D8%A9-...-2f1b3c4d5e6f7a8b9c0d1e2f3a4b5c6d?pvs=4
https://www.notion.so/workspace/Trip-plan-2f1b3c4d5e6f7a8b9c0d1e2f3a4b5c6d#block-1
```

Text with no id in it is refused before any request is made:

```json
{ "error": { "code": "invalid_page_id",
  "message": "That is not a Notion page id or link. Paste the page link from Notion, or the 32 characters from it.",
  "details": { "input": "https://app.notion.com/p/the-trip-page",
               "expected": "a Notion link or a 32-character page id",
               "hint_ar": "مفيش id للصفحة في الكلام اللي اتلصق. الصق لينك الصفحة من Notion." } } }
```

A database id is named as one:

```json
{ "error": { "code": "not_a_page",
  "message": "That id is a Notion database, not a page. Open a page inside it and copy that page's link instead.",
  "details": { "object_kind": "database", "notion_status": 400,
               "notion_code": "validation_error",
               "notion_message": "path.id should be a valid uuid.",
               "request": "GET /pages/2f1b3c4d-..." } } }
```

Every Notion failure carries `notion_status`, `notion_code`, `notion_message`
and `request`, in the API error and in the job row and job log.

