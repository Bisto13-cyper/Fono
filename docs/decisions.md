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

## The watcher polls instead of using OS events

The specification suggests `watchdog`. Fono polls instead: it takes a snapshot of
the Vault (path, size, mtime) every 3 seconds and indexes only the paths whose
snapshot entry changed.

Why: a poll needs no extra dependency, keeps the no-build-step install to the
Python standard library plus the packages already listed, and cannot silently
stop reporting. inotify and FSEvents both drop events on network shares,
removable media and after a laptop wakes from sleep, and the user is never told.
A poll that misses a change because the Vault was offline is covered by the same
"Rescan Vault" and "Rebuild index" buttons, which are visible in the sidebar.

The cost is up to one interval of latency (3 seconds by default,
`FONO_WATCH_INTERVAL`) and a directory walk per interval. On the 500-file test
Vault a tick costs single-digit milliseconds.

## The full-text index is its own table

`items_fts` is a separate FTS5 virtual table keyed by `item_id`, not a column on
`items`. A rebuild drops it and re-derives it without touching the item table, a
row can be updated without rewriting the item row, and the ranking weights are
declared in one query. Metadata (pages, tags, links, favourites, recent) is
stored in ordinary tables next to it, so a search never has to parse Markdown.

## A page title typed in Fono is an override, not a file edit

Renaming a page in Fono stores the new title in `pages.title` with
`title_source = 'manual'`. The file keeps its own `# heading`. Writing the title
into the file would mean Fono silently rewriting content the user did not edit,
and would fight anyone editing the same file in another editor. The panel says
"Title set in Fono" so the difference is visible, and a rebuild carries manual
titles, icons and covers across.

## Tags come from the frontmatter, and from the app

A file's YAML `tags: [a, b]` is the source of truth for that file: re-indexing it
replaces its derived tags. A tag added through `POST /api/items/{id}/tags` is
kept across re-indexing of the same file, because the app has no other place to
store it and the user asked for it explicitly. Deleting a tag row in the file
therefore does not remove a tag the user added in the app; that is deliberate and
recorded here.

## A folder's `index.md` is the folder page's content

A folder with an `index.md` becomes one page: the folder item carries the title,
tags, links and text, and the `index.md` file row stays in the index only so it
can be found by name. Without this rule a search for a word in a project page
returned both the page and its file, and the subpage list contained the page's
own content.

## Credentials live outside the Vault and are never echoed back

Fono never asks for a token in the interface and never writes one down. It reads
`FONO_NOTION_TOKEN`, `FONO_GOOGLE_CLIENT_ID`, `FONO_GOOGLE_CLIENT_SECRET` and
`FONO_GOOGLE_REFRESH_TOKEN` from the environment, or the same values from
`integrations.json` in the Fono data directory (`~/.local/share/fono` on Linux,
`~/Library/Application Support/fono` on macOS), which is outside the Vault, outside
the repository and safe to gitignore because it never existed there.

Why: a token pasted into a chat, a settings form or a database row is a token in a
log, a backup and a screenshot. The settings screen reports only four things -
whether a credential is present, where it came from, which fields are missing, and
an 8-character SHA-256 fingerprint that cannot be reversed. Nothing in the API
returns a credential, and no error message includes one.

The cost is that the user must create the credential themselves, once, following
the steps in the README. That is the trade the specification asks for.

## Import and export are separate actions with explicit replace flags

Nothing runs on a timer and nothing syncs by itself. An import refuses to touch an
existing local file (`409 local_file_exists`, `409 already_imported`), and an
export only ever creates a new Notion page. Overwriting is possible, but it takes
an explicit `replace: true`, and for a sheet also `confirm_replace: true`.

## Back up before replacing, on the local side

When an import is allowed to replace a local file, the file is copied to
`.fono/backups/<job id>/<name>` first and the job record carries the path. The
copy happens before the write, so a failed import cannot lose the old content.

On the remote side Fono does not take a copy: it saves the sheet's previous values
in the job's `detail` before a replace, which is enough to see what was replaced
and to type it back, and it refuses to replace at all without `confirm_replace`.

## Unsupported Notion blocks are reported, not approximated

A block Fono cannot convert is not turned into a guess. The job is marked
`partial`, the block types are counted and listed, the file's frontmatter records
`notion_unsupported: [...]`, and the page keeps a `notion_id` so it can be found
again. The specification asks for an honest conversion; a silent approximation
would be worse than a visible gap.

## Google Sheets uses a refresh token the user creates

The specification says "connect through Google OAuth". Fono does not run its own
OAuth redirect flow: a local app with no public callback URL cannot register one
without a hosted redirect, and Fono must work offline. The user creates a Desktop
OAuth client and a refresh token once, in their own Google account, and Fono
exchanges the refresh token for a short-lived access token on demand. The access
token is held in memory for one request cycle and never written down.

## A backup is a folder, not an archive

`create_backup` writes a directory: `manifest.json`, `database.sqlite` and a
`vault/` copy. A zip would be smaller, but a folder can be inspected, a partial
copy is visible instead of hidden inside an archive, and a restore is a plain
copy that cannot fail on an archive format. The database is copied with
`sqlite3.Connection.backup`, which is transactionally consistent while the server
is running; copying the file directly can capture a half-written page.

## A restored database keeps its vault identity

`restore_backup` rewrites `vaults.root_path` in the copied database to the restore
destination. Without that, opening the restored folder would create a new vault
row, rescan into new item ids, and lose every manual page title, tag added in the
app, favourite and mapping. With it, a restore is a move, not a new Vault.

## Opening a Vault derives only what is missing

Opening used to rebuild every derived table every time: 10.7 seconds on a
3,000-file Vault, and 15.9 seconds when the index was already complete. It now
fills in the items that have no search row and leaves the rest alone. The check
itself was the first bug found: joining `items` to `items_fts` on `item_id`
(a column FTS5 stores as UNINDEXED) scanned the whole virtual table per item, so
"derive nothing" took 15.8 seconds. Two linear reads and a set difference fixed it.

The cost is that a derived table which is *wrong* rather than missing is not
repaired on open. That is what "Rebuild index" is for, and it is in the sidebar.

## The graph is capped and laid out deterministically

The server returns at most `limit` nodes (default 300), chosen by link degree, plus
the focused page and its neighbours, and says what it left out. The client draws a
ring layout by degree rather than a physics simulation: a simulation over hundreds
of nodes is slow, jitters while it settles, and never looks the same twice. A ring
is instant, stable and shows hubs by position.

## `Ctrl/Cmd+K` opens the command palette

It used to focus the search box. The palette includes search as one of its
commands and adds the actions a keyboard user wants, so the shortcut now opens the
palette. The search box is still there for typing a query directly.

## The live editor converts a block in place, never by replacing it

A contenteditable block is one `<div class="lm-block" data-type="…">`. When a
shortcut fires, the element keeps its identity and only `data-type` (and
`data-level`) change. List markers, quote bars and heading sizes come from CSS,
so no text node moves.

Replacing the element was tried first and failed in Chrome: after the swap, the
browser kept delivering keystrokes to the detached node. The caret looked right
and the file never changed. Converting in place removes that whole class of bug,
and it is why the round-trip suite checks the DOM shape as well as the text.

## Arabic direction is decided per block, and never touches the file

A block whose letters are mostly Arabic gets `dir="rtl"`; a block with more Latin
letters stays left to right. The Markdown text is identical either way, so a file
written on a phone in Cairo and opened on a laptop in Berlin is byte-identical.
Code, tables and images never get a direction.

## A construct the editor cannot represent stays visible as its Markdown

Raw HTML, footnotes, math and directives are rendered as a raw block with their
exact text, marked with a left border. The serializer writes that text back
unchanged. Losing them would be worse than showing the source, and the user can
still edit the text by hand.

## Provider errors carry an Arabic next step

Every `ProviderError` carries `details.hint_ar`, one Egyptian-Arabic sentence
that says what to do next ("التوكن مرفوض. اعمل واحد جديد من نفس الصفحة..."). It is
attached in one place, `_with_retries`/the error constructors, so a new error
path cannot ship without one. The screen shows it under the failure, right to
left, in the user's own language.

## The integrations screen re-renders when a test finishes

The content renderer skips a re-render when its cache key is unchanged. The key
now includes each provider's state, testing flag and test result, and the
progress counters. Without that, pressing "Test connection" updated the store
and left the old card on screen.

## A Notion id is extracted once, and normalized in the provider

The import takes a page link or an id, and `services/notion_ids.py` turns either
into the dashed 32-character uuid. The provider then normalizes again inside
every path it builds. Two layers is deliberate: the first gives a clear message
about what was pasted, the second makes it impossible for a new caller to
interpolate a URL into an endpoint path. That bug shipped once as
`400 Invalid request URL`, and it failed before Notion read anything, so no
amount of token or sharing advice could have fixed it.

`app.notion.com/p/<slug>-<id>` is a first-class shape, next to `notion.so`, the
bare id and the dashed uuid. A trailing `?pvs=`, `?v=` or `#block-…` is ignored,
and a database view id in the query string never wins over the id in the path.

## A page whose blocks are blocked is still worth importing

When `GET /blocks/{id}/children` answers 400, 403 or 404, the page itself was
readable, so the import writes the title and the link, marks the job with the
reason, and logs the refused request. Losing the whole import because the body
is not shared would be worse than an empty page that says what happened.

## Every provider error keeps the provider's own words

`ProviderError.details` carries `notion_status`, `notion_code`,
`notion_message` and the `request` that failed, and the job row, the job log and
the toast all show them next to the Arabic next step. A message like
"Notion returned 400" tells the user nothing and told us nothing either; the
body is what named the bad field.

## A toggle is a `<details>` block, and its body is blocks

Notion's own export writes toggles as `<details><summary>…</summary>`, so that is
what Fono reads and writes. The body is parsed as blocks recursively, which is
what makes a toggle inside a toggle work: the reader counts `<details>` depth to
find the matching close, keeps the inner lines verbatim, and parses them again.
Nothing is flattened, so three levels survive a save unchanged.

Whether a toggle is open is a view state, not file state: it lives in
`localStorage` keyed by the summary text, and the Markdown never changes.

## One palette, owned in one file

`base.css` holds every colour token for both schemes, and nothing else defines a
colour. The values come from the logo's own indigo, darkened so a whole screen of
it reads as a tool. Contrast was computed for each pair before shipping: text on
background 17.2:1 (light) and 16.6:1 (dark), muted text 6.9:1 and 8.5:1, accent
on surface 12.1:1 and 5.4:1.

## Export says what it will do before it does it

Each export row names the destination, what goes in, what stays out, and the
result line names the saved path and size. The file is chosen from a picker fed
by the Vault, because asking for a "local CSV item id" asked the user to know an
internal identifier.


## History is files on disk inside the Vault

A page's earlier text is kept as ordinary files under `.fono/versions/<item_id>/`,
named `<UTCstamp>-<sha8>.md`. No database table, no index, no sidecar format.
Three reasons: the history travels with the Vault when it is copied or synced, it
can be read with `ls` and `cat` when Fono is not running, and a corrupted index
cannot lose it. The cost is that a Vault with 50 versions of a large page is
larger on disk; the cap keeps that bounded, and `.fono` is already excluded from
search, the file tree and the graph.

A read-only Vault must still save, so a failed snapshot is swallowed rather than
turning a save into an error. The page keeps working; it just has no new history.

## Dark is the shipped default, and the theme is his to switch

The palette was always his: the logo's indigo, darkened. What was left to the
operating system was which of the two schemes a browser got, and that meant a
light-mode browser produced a white Fono, which is not what he asked for.

So the app now ships dark. `index.html` runs a six-line script before the
stylesheets paint: it reads `localStorage['fono.theme']`, resolves `auto`
through `prefers-color-scheme`, and sets `data-theme` on the root. `base.css`
keys the dark tokens on `:root[data-theme="dark"]` instead of a media query, so
there is exactly one palette definition per scheme and no flash of the wrong
one. The header pill cycles Dark, Light, System; System follows the machine and
keeps following it if the machine changes while the app is open.

This overrides the operating system on purpose. The cost is that someone who
wants light everywhere has to click once; the benefit is that Fono always opens
the way it was designed, and the click is right there in the header rather than
buried in a settings screen that does not exist yet.
