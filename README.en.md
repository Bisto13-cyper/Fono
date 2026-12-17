# Fono

A local-first knowledge workspace. Your notes, tables and attachments stay as
ordinary files in one folder you choose. Fono indexes that folder and gives you
a fast, safe file manager and (from Phase 2) editors on top of it.

This package ships the English README only.

## The live Markdown editor (0.6.0)

The Markdown editor works like Notion: you type on the page itself, formatted, not
in a code box. Headings, bold, italic, strikethrough, inline code, bulleted and
numbered lists, to-dos, quotes, code blocks, tables, dividers and images render
where you type. The file on disk stays ordinary Markdown, and every save still
goes through the version check and the atomic replace.

- Shortcuts while typing: `# `, `## `, `### ` for headings, `- ` for a bullet,
  `1. ` for a numbered item, `[] ` for a to-do, `> ` for a quote, and triple
  backticks for a code block. The block converts in place, so the caret stays
  where you are and undo keeps working.
- A fixed toolbar under the editor: H1 H2 H3, bold, italic, strikethrough, code,
  link, image, bulleted list, numbered list, to-do, quote, code block, table,
  divider, undo and redo. On a phone the toolbar is fixed at the bottom and
  scrolls sideways.
- Keyboard: `Ctrl/Cmd+B`, `Ctrl/Cmd+I`, `Ctrl/Cmd+Z`, `Ctrl/Cmd+Shift+Z`,
  `Ctrl/Cmd+S`.
- Anything the editor cannot represent faithfully (raw HTML, footnotes, math)
  stays visible as its Markdown text and is written back unchanged.
- Arabic is laid out right to left per block, English left to right, and the file
  text does not change.

## Editing depth and page history (0.9.0)

- **History.** Every save keeps the text it replaces, as a plain file under
  `<Vault>/.fono/versions/<page id>/`, newest 50 per page. The **History** button
  in the page header lists them with time and size, previews one, and puts it
  back with a save. No account, no server: the history travels with the folder.
- **Find and replace.** `Ctrl/Cmd+F` opens a bar with the match count, Next,
  Replace and Replace all; `Esc` closes it.
- **Paste from the web** keeps headings, lists, tables, quotes and code as blocks
  and drops the styling.
- **Notion keys.** `Ctrl/Cmd+Alt+0-3` paragraph and headings,
  `Ctrl/Cmd+Shift+7/8/9/Q` ordered list, bullet, to-do, quote, `Ctrl/Cmd+K` link,
  `Ctrl/Cmd+E` inline code.
- **Tab** moves between table cells and adds a row from the last cell; in a list
  it indents one level and `Shift+Tab` lifts it.
- Undo survives a reload of the page.

## The look (0.9.0)

Fono opens dark, in the palette taken from its own logo, whatever the operating
system is set to. The pill in the header switches between Dark, Light and System
(follow the machine); the choice is remembered in the browser.

## Running Fono locally (0.5.0)

Requirements: Python 3.10 or newer. No Node, no build step, no CDN, no network
connection: the frontend is plain ES modules served by the same process.

```bash
# once
python3 -m venv .venv
. .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# every time
python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

Then open http://127.0.0.1:8000 and choose a folder to open as your Vault.

On Windows PowerShell the same two commands work as written; in CMD run
`.venv\Scripts\activate.bat` instead of the `. .venv/bin/activate` line.

- The server binds to 127.0.0.1 only. It is not reachable from another machine.
- Data lives in `~/.local/share/fono` on Linux, `~/Library/Application Support/fono`
  on macOS and `%APPDATA%\fono` on Windows. Set `FONO_DATA_DIR` to move it.
- Your files stay where they are. Fono keeps `.fono/` inside the Vault for the
  index, templates, backups and trash.
- Settings that matter: `FONO_DATA_DIR`, `FONO_WATCH` (0 turns the watcher off),
  `FONO_WATCH_INTERVAL` (seconds), and the integration credentials from the
  previous section.
- Tests: `pip install -r requirements-dev.txt` then `python -m pytest` from the
  `backend` folder (218 tests).

### Backup, restore and recovery

**Backup & restore** in the sidebar makes a backup (inside `.fono/backups` or in a
folder you choose), validates one, and restores one into a folder you choose. A
backup holds a manifest with checksums, a consistent copy of the database, and a
copy of every file. Restoring over the open Vault needs an explicit confirmation.

If the database itself is damaged or deleted, the files are still the truth:
`POST /api/recovery/rebuild-database` moves the old database aside and builds a
fresh one, then reopening the Vault rescans every file.

### Keyboard

`Ctrl+K` (or `Cmd+K` on a Mac) opens the command palette: every action, every view
and every page. Arrow keys move, Enter runs, Escape closes.


## Integrations (0.4.0)

Notion and Google Sheets are optional. Fono never asks for a token in the app:
you create the credential yourself, once, and Fono only reports whether it found
one.

### Notion

1. Open https://www.notion.so/my-integrations and create a new **Internal**
   integration.
2. Copy its **Internal Integration Secret**.
3. In Notion, open the page you want to import, choose **… → Connections** and add
   your integration. Without this, Notion answers 404 for that page.
4. Put the secret in an environment variable `FONO_NOTION_TOKEN`, or create
   `integrations.json` in the Fono data directory with
   `{"notion": {"token": "…"}}`.
5. Restart Fono and open **Integrations**: it should say *Configured*.

Data directory: `~/.local/share/fono` on Linux, `~/Library/Application Support/fono`
on macOS, `%APPDATA%\fono` on Windows.

### Google Sheets

1. Open https://console.cloud.google.com/ and create (or pick) a project.
2. Enable the **Google Sheets API** and the **Google Drive API**.
3. Configure the OAuth consent screen (External, Testing) and add your own account
   as a test user.
4. Create **OAuth client credentials → Desktop app**, then copy the client id and
   client secret.
5. Create a refresh token once, with the scopes
   `https://www.googleapis.com/auth/spreadsheets` and
   `https://www.googleapis.com/auth/drive.readonly`.
6. Put the three values in `FONO_GOOGLE_CLIENT_ID`,
   `FONO_GOOGLE_CLIENT_SECRET` and `FONO_GOOGLE_REFRESH_TOKEN`, or under `"google"`
   in `integrations.json`.
7. Restart Fono and check **Integrations**.

`integrations.json` lives outside the Vault and outside this repository, so it is
never committed. Never put a token in a file inside the Vault.

### The credential steps are on the screen

The Integrations screen now shows numbered steps per provider with exact links
(the Notion integrations page, the consent screen, the credentials page, the OAuth
Playground), a copy button for each credential name, and a **Test connection**
button that says what it actually found: the first pages or spreadsheets it can
see, or why the credential was refused with a plain Arabic next step under it.
The last page or sheet you used is remembered and prefilled next time, and an
import asks which folder to put the file in.

### What the buttons do

**Import** brings a Notion page in as Markdown, with its images copied into
`assets/`, and reports any block it could not convert. **Export** always creates a
new Notion page. A sheet import writes a CSV; a CSV export appends to a sheet, or
replaces it only after you confirm, and the old values are kept in the job record.
Replacing a local file always keeps a backup in `.fono/backups/`.


## Pages, tags, links and search (0.3.0)

- **Search everything** from the box in the top bar (`Ctrl/Cmd+K`): titles,
  Markdown and text content, CSV cells, tags and paths. Results show the matched
  words in place with a snippet and the file path.
- **Filters**: this folder, file type, last 7/30/365 days, and tags.
- **Pages** have a title, an optional icon and cover, and appear in a sidebar
  panel with their tags, subpages, backlinks and links out. A folder with an
  `index.md` is one page.
- **Tags** come from a file's `tags: [a, b]` frontmatter and can be added in the
  app.
- **Favourites** and **Recent** sit in the sidebar.
- **Templates** live in `.fono/templates`; use **From template** in the toolbar.
- **The index looks after itself**: a background poller picks up files changed
  outside Fono every few seconds. **Rebuild index** in the sidebar throws the
  index away and rebuilds it from the files if anything looks wrong.


## What this release contains

Phase 0 (design), Phase 1 (core foundation and file manager) and Phase 2 (the editors).

- FastAPI backend, Python, pinned dependencies, laid out per the specification.
- Vault selection and validation: an existing, writable folder; remembered
  between runs; refused otherwise.
- SQLite with foreign keys on, a versioned migration, and the tables this phase
  needs: `vaults`, `items`, `trash_items`.
- Initial filesystem scanner: metadata only, never file bodies.
- File and folder listing with page based pagination, sortable by name, type,
  size and modified date.
- Lazy folder tree: one request per expanded folder.
- Create file, create folder, rename, move, copy, delete to Trash, restore,
  permanent delete behind an explicit confirmation.
- Path safety on every request, with atomic writes.
- Vanilla JS/CSS frontend, responsive from the start, with clear loading, empty
  and error states.
- Markdown editor with live preview and Edit / Split / Preview modes.
- Autosave with a visible save state, external-change polling, and a conflict
  flow (reload, or overwrite deliberately).
- CSV table editor: add, rename, reorder and delete rows and columns, sort,
  filter, import and export, with quoted fields, commas and newlines intact.
- HTML code editor with a preview in a sandboxed iframe (no scripts, no
  same-origin), JSON and plain text editors, image preview.
- Insert an image into a Markdown page: it is copied to `assets/` beside the page
  and linked with a relative path.
- Every save carries a content version (SHA-256), so a file changed underneath is
  refused instead of overwritten.
- pytest suite covering path safety, every file operation, content versions and
  uploads.

## Requirements

Python 3.10+ and a modern browser. Nothing else.

## Run it

Windows (PowerShell):

```powershell
cd C:\Users\<you>\fono
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

macOS:

```bash
cd ~/fono
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000>, create a folder first (Fono refuses a path that
does not exist), and paste its absolute path.

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

## Documentation

| File | Contents |
| --- | --- |
| [`docs/api-contract.md`](docs/api-contract.md) | Every endpoint, request and response shape, error codes |
| [`docs/erd.md`](docs/erd.md) | Database tables, indexes, planned tables |
| [`docs/migrations.md`](docs/migrations.md) | Migration strategy and rules |
| [`docs/file-page-mapping.md`](docs/file-page-mapping.md) | How files map to pages |
| [`docs/wireframes.md`](docs/wireframes.md) | Desktop and mobile layout notes |
| [`docs/decisions.md`](docs/decisions.md) | The v1 decisions and why |
| [`docs/verification.md`](docs/verification.md) | The live run: requests, responses, test output |

Interactive API docs while the server runs: <http://127.0.0.1:8000/api/docs>

Two runnable transcripts, both needing a server on 127.0.0.1:

```bash
python scripts/verify_api.py --base-url http://127.0.0.1:8000 --vault /tmp/fono-verify
python scripts/verify_content.py --base-url http://127.0.0.1:8000 --vault /tmp/fono-content
```

## Safety model

- Binds to `127.0.0.1` only.
- Every path is resolved against the Vault root; `..`, absolute paths and
  symlinks that leave the Vault are refused.
- Symlinks are never followed and never indexed.
- Writes go through a temp file and an atomic replace.
- Delete goes to Trash first; permanent delete needs `confirm: true`.
- State-changing requests from a non-local origin are refused.
- No user HTML or JavaScript is ever executed in the app origin.

## Editors

Open any file from the list (double click, or the row menu). Markdown gets
Edit / Split / Preview, formatting buttons for touch, autosave, and a conflict
banner when the file changes on disk. CSV opens as a table; HTML opens as code
beside a sandboxed preview; JSON validates as you type; images preview.
`Ctrl/Cmd+S` saves immediately.

## Next phase

Phase 3: page metadata and folder-backed pages, subpages, tags, favourites,
recent items, templates, internal links and backlinks, global search with FTS5,
and a file watcher.
