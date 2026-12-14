# Design decisions taken for v1

The specification left five questions open (section 18). Four are decided here;
the fifth (CSV grid) belongs to Phase 2. Each decision states what it means in
the code, so the docs and the build cannot drift apart.

## 1. One active Vault in v1

**Decision.** Fono opens one Vault at a time. There is no Vault switcher list and
no side-by-side Vaults.

**Why.** One active Vault keeps the mental model simple ("my library is this
folder"), keeps one SQLite file authoritative, and avoids cross-Vault path and
link questions before they need answers.

**In the code.**

- `~/.fono/config.json` holds `active_vault_id` and `active_vault_path`. Every
  request reads it and opens that Vault's database.
- `vaults` still has a unique `root_path`, so the same folder reopened keeps the
  same `id`; the table can hold more than one row later without a migration.
- `POST /api/vault/open` switches the active Vault. `POST /api/vault/close`
  forgets it (the UI shows the folder chooser again).
- A second Vault is never deleted or modified when switching; each keeps its own
  `.fono/`.

**Later.** A Vault list becomes a UI concern plus an "open recent Vault" entry;
the schema already supports it.

## 2. `index.md` is the standard for a folder-backed page

**Decision.** A folder becomes a page when it contains `index.md` (lower case).
`index.markdown` is accepted as an equivalent; `README.md` is not.

**Why.** `index.md` is the convention users already know from static site tools
and from the specification's own example layout. It reads correctly in a plain
file browser and in GitHub, so the Vault stays useful outside Fono.

**In the code.** The scanner sets `items.is_folder_index = 1` for
`index.md` / `index.markdown`, and `items.is_page = 1` for `.md`, `.markdown`,
`.html`, `.htm`. Full rules are in `docs/file-page-mapping.md`.

## 3. No browser upload in v1

**Decision.** Phase 1 has no upload or drag-and-drop import from the browser.

**Why.** Upload needs multipart handling, size limits, streamed writes, conflict
policy and progress UI, and it is the least safe part of a local file manager to
get wrong quickly. Files can already be dropped into the Vault folder with the
operating system's own file manager, which keeps the filesystem the source of
truth and avoids a second write path.

**In the code.** `POST /api/files` creates an empty (or initial-content) file;
there is no `multipart/form-data` endpoint. `python-multipart` is not a
dependency. The empty state in the UI says to add files with the system file
manager, then press **Rescan Vault**.

**Later.** Phase 2 adds upload with a size cap, streamed temp-file writes,
atomic replace, and a conflict prompt when the name exists.

## 4. Trash retention defaults to 30 days

**Decision.** A deleted item is kept for 30 days. Retention marks entries as
expired; nothing is removed automatically.

**Why.** 30 days covers "I deleted that last week" without letting a Vault grow
forever. Keeping the removal explicit means Fono never destroys a file while the
user is not looking, which matters more than saving disk space.

**In the code.**

- `trash_items.expires_at = deleted_at + FONO_TRASH_RETENTION_DAYS` (default 30).
- `GET /api/trash` reports `expired` per entry and `retention_days` overall.
- `POST /api/trash/purge-expired` requires `{"confirm": true}` and is the only
  way expired entries are removed. Permanent single-item delete is
  `DELETE /api/trash/{id}` with the same confirmation.
- Restored rows keep `restored_at` as an audit trail and are hidden from the list.

**Later.** Phase 5 adds automatic sweeping with a visible, configurable policy
and a backup before the first sweep.

## 5. CSV grid (open, Phase 2)

Not decided yet. The candidates in the specification are Tabulator and an
equivalent lightweight grid. The decision is deferred to Phase 2 together with
mobile behaviour for wide tables (horizontal scroll versus compact row cards),
because it depends on how the CSV editor and the file list share components.

## Related decisions made while building Phase 1

These were not open questions in the specification, but they shape the build and
are worth recording.

- **Page-based pagination, not cursor pagination.** Folder listings are stable
  enough that page numbers are useful ("page 2 of 3") and much simpler to reason
  about; `page`, `page_size`, `total`, `has_more` are all returned.
- **The Vault root is a real `items` row** with `rel_path = ''`. Listing, the
  tree and breadcrumbs then use one code path instead of a special case.
- **Symlinks are never followed and never indexed.** A link pointing outside the
  Vault is the most likely way to leak or destroy something outside it.
- **A refused page size is an error, not a clamp.** A client that asks for 5000
  rows learns it did not get them.
- **Omitting a destination means "stay here".** `move` without
  `destination_folder_id` cannot silently move a file to the Vault root.
- **Names are trimmed, not silently rewritten.** Leading and trailing spaces are
  removed; a trailing dot is refused rather than changed.
