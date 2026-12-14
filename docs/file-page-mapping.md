# File and page mapping rules

Fono shows "pages" but stores ordinary files. This document fixes the mapping
between the two so the file manager, the editors and (later) links all agree.

## Core rule

The filesystem is the source of truth. A page is a **view** of a file or a
folder, never a separate object that owns content. Delete `items` and the pages
are still there; open the Vault in another program and every page is still
readable.

## Identity

- Every indexed file and folder has a UUID in `items.id`.
- Ids are created once and never change. Rename and move rewrite `name` and
  `rel_path`; the id stays the same.
- Paths are attributes, not identities. Nothing in the app may key a page,
  favourite, tag or link on a path.
- External references (Notion page ids, Sheet ids, later backlinks) store the
  UUID in the same row family, with the path only as a fallback for
  human-readable output.

## What counts as a page

| On disk | In Fono |
| --- | --- |
| `Notes/Ideas.md` | A page. `items.is_page = 1` |
| `Notes/Ideas.markdown` | A page. Same treatment |
| `Home/Dashboard.html` | A page (HTML page). `items.is_page = 1` |
| `Projects/Project Alpha/index.md` | A **folder-backed page**. `items.is_page = 1` and `items.is_folder_index = 1` |
| `Projects/Project Alpha/plan.md` | A page too, and also a child of the folder-backed page |
| `Projects/Project Alpha/assets/logo.png` | An attachment of that folder-backed page |
| `Tables/Reading List.csv` | A table (Phase 2 editor), not a page |
| `notes.txt`, `data.json` | Editable text, not a page |
| `report.pdf` | An attachment with a generic preview |

### `index.md` is the standard for a folder-backed page

Decision taken for v1 (see `docs/decisions.md`):

- The index file inside a folder-backed page is `index.md`, lower case.
- `index.markdown` is accepted as an equivalent because users type it, but
  `index.md` is what Fono creates and what the UI names.
- `README.md` is **not** treated as an index. A folder with only `README.md` is a
  folder, not a page.
- A folder has at most one index file. If both `index.md` and `index.markdown`
  exist, `index.md` wins and the other is an ordinary page inside the folder.
- A folder with no index file is still navigable; it is just a folder.

## Paths and names

- `rel_path` is stored `/` separated and unique per Vault
  (`UNIQUE (vault_id, rel_path)`).
- Names are validated before they touch the disk, so a Vault stays portable
  between Windows, macOS and Linux:
  - no `\ / : * ? " < > |`, no control characters, no trailing dot or space;
  - no Windows device names (`CON`, `PRN`, `AUX`, `NUL`, `COM1`…`LPT9`);
  - at most 255 characters;
  - surrounding whitespace is trimmed.
- The extension is part of the name. Renaming `Ideas.md` to `Ideas.txt` changes
  the type; Fono allows it and re-derives `ext`, `mime_type` and `is_page`.
- `.fono/` at the Vault root is Fono's own state and is never listed or indexed.

## Rename and move

1. Validate the new name or destination.
2. Refuse a collision, offering `details.suggested_name`.
3. Move on disk first (`os.rename`, which is atomic within one filesystem).
4. In one transaction: update the item's `name` / `rel_path` / `parent_id` and
   rewrite every descendant's `rel_path` with a prefix update.
5. If the database step fails, move the file back.

Consequences worth stating plainly:

- Relative Markdown links (`../Notes/Ideas.md`) keep working when a whole folder
  moves together, because the internal structure is unchanged.
- A link that points across a moved boundary breaks, exactly as it would in any
  plain-file editor. Phase 3 adds link rewriting through `links` rows plus a
  path-diff pass, and reports links it cannot rewrite rather than silently
  rewriting the wrong target.
- Because the id survives, a Phase 3 link table can repoint a broken link once
  the user picks the new target.

## Folder-backed pages

A folder-backed page (`Projects/Project Alpha/` with `index.md`):

- Its page title comes from the first `# Heading` of `index.md`, falling back to
  the folder name (Phase 3).
- Its children in the page tree are: subfolders that are themselves pages, and
  sibling files inside the same folder that are pages.
- `assets/` inside it is an attachment folder, not a page tree level.
- Deleting the folder to Trash moves the whole folder; restoring puts the folder
  back with its index and assets intact.

## Attachments

- Attachments are ordinary files inside the Vault, usually under an `assets/`
  folder next to the page that uses them.
- Markdown image references use relative paths
  (`![diagram](assets/diagram.png)`), so the page renders correctly outside Fono.
- Fono never deletes an attachment as a deduplication side effect. A later
  cleanup tool must show what it would remove first.
- Phase 2 adds insertion and an attachment browser with type, size and usage.

## What Phase 1 already stores

- `items.is_page` and `items.is_folder_index` are computed by the scanner on
  every scan, so the mapping above is already live in the index and visible in
  the API (`"is_page": true`, `"is_folder_index": true`).
- The UI marks `index.md` with an `index` badge in the file list.
- Nothing about pages is stored in a separate table yet; `pages` arrives in
  Phase 3 for title, icon, cover and page-level parent.

## Deliberate limits

- No content sniffing: a file called `notes.md` that holds CSV is still a
  Markdown page. Fono does not rewrite files to fit its own expectations.
- No automatic renaming of `index.md` when a folder becomes a page. The user
  decides, and the UI can offer "make this a page" in Phase 3.
- No hidden sidecar files next to user content. All Fono state stays inside
  `.fono/`.
