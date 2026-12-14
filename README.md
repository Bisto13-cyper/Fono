# Fono

A local-first knowledge workspace. Your notes, tables and attachments stay as
ordinary files in one folder you choose. Fono indexes that folder and gives you
a fast, safe file manager and (from Phase 2) editors on top of it.

The Arabic README is the primary one: [`README.md`](README.md). This file is the
English version of the same instructions.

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
