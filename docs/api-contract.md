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

## Reserved for later phases

These appear in the specification but are **not** implemented in Phase 1, so the
frontend does not call them:

| Endpoint | Phase |
| --- | --- |
| `GET /api/search` | 3 (FTS5) |
| `GET /api/tags` and tag mutations | 3 |
| `/api/pages`, links, backlinks, favorites, recent | 3 |
| `/api/imports`, `/api/jobs/{id}`, `/api/integrations` | 4 |
