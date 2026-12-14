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

## 5. CSV grid (decided in Phase 2)

Decided: no third-party grid. See "Which CSV grid" below.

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

## Editor library: a textarea instead of CodeMirror 6

**Decision.** The editors are built on a real `<textarea>` (`frontend/src/editors/textarea-editor.js`)
with deliberate keyboard behaviour, plus a local Markdown renderer and a local
CSV parser. CodeMirror 6 is **not** vendored.

**Why.** CodeMirror 6 is published as many ES modules that expect a bundler
(`@codemirror/state`, `@codemirror/view`, `@codemirror/lang-markdown`,
`@lezer/*`, `style-mod`, `w3c-keyname`…). Fono has two promises that rule that
out: no build step, and fully offline. Vendoring a working CM6 bundle by hand
means either committing a pre-bundled blob built elsewhere (unreviewable, and
hard to update safely) or adding a bundler and a `node_modules` step to every
install. Neither is worth it for Phase 2.

What the textarea editor does provide:

- Tab indents, Shift+Tab outdents (selection-aware), so a code block is usable;
- Enter continues list markers, and on an empty item it ends the list;
- Ctrl/Cmd+B and +I wrap the selection; Ctrl/Cmd+S saves;
- native undo/redo, native spellcheck, native IME and mobile keyboard support;
- formatting buttons for bold, italic, heading, list, checklist, quote, link and
  image insertion, because a phone has no `**` key.

What is lost, and may be revisited: syntax highlighting inside the editor, line
numbers, and multi-cursor editing. If highlighting becomes important, the honest
route is a small tokenizer for the five supported formats, not a bundler.

**Also recorded:** `marked` is not vendored either. `frontend/src/editors/markdown.js`
is a ~230-line renderer that escapes everything it does not explicitly support,
so raw HTML in a page is displayed as text instead of running. `Tabulator` is
replaced by a small grid built on the same DOM code as the rest of the app.

## Content versions are hashes, not row numbers

**Decision.** A file's version is the SHA-256 of its bytes, computed on read and
checked on write. No schema column holds it.

**Why.** The filesystem is the source of truth, so a version that lives in
SQLite would drift the moment anything changed the file outside Fono. Hashing the
bytes means the check is always against what is actually on disk, and it needs no
migration. A 5 MB file hashes in about 10 ms, which is invisible next to the
write itself.

**Behaviour.** `PUT` without a matching `base_version` returns
`409 content_conflict` and leaves the disk untouched. `force: true` is the only
way to overwrite, and the UI only offers it after showing the conflict.

## Attachments live in `assets/` beside the page

**Decision.** An inserted image goes to `assets/<name>` next to the page (inside
the folder for a folder-backed page), and the Markdown link Fono writes is
`assets/<name>`.

**Why.** The link has to keep working in any other editor, and a fixed relative
location is the only thing that survives a move of the whole folder. It also
means no sidecar metadata: the path is the convention.

**Details.** The folder is created on first use, a taken name becomes
`name (copy).png`, and a traversing or reserved name is refused before anything
is written. Uploads are capped by `FONO_MAX_UPLOAD_BYTES` (default 25 MB).

## Text is normalized in the editor, preserved on disk

**Decision.** The API returns text with LF endings; `line_ending` records how the
file is stored, and a save re-applies it. A UTF-8 BOM is detected and preserved.

**Why.** A textarea reports LF regardless, so mixing CRLF into the browser would
have produced a phantom diff on every save. Doing the conversion on the server
keeps the bytes on disk exactly as the user's other tools expect.

## A CSV's first row is its header

**Decision.** The table editor treats row 0 as the header.

**Why.** A spreadsheet needs column names, and every CSV Fono is likely to meet
(an export from Sheets, Excel, or a Notion table) has one. The convention is
stated in the UI (`1 row(s) · 2 column(s)`) so nobody is surprised by which row
became the header, and a file without a header row keeps its first row as data
once the user renames the columns.

## Which CSV grid (the open question from Phase 1)

**Decision.** No third-party grid. `frontend/src/editors/csv-editor.js` renders a
table of `<textarea>` cells with a per-column and per-row menu, a filter box, and
Import/Export.

**Why.** The same no-build-step and offline constraints apply, and a textarea cell
is the only control that lets a quoted field containing a newline be read *and*
edited without being flattened. Wide tables scroll horizontally on a phone rather
than turning into cards, which keeps one code path.
