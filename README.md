# Fono

A local-first knowledge workspace. Your notes, tables and attachments stay as
ordinary files in one folder you choose. Fono indexes that folder and gives you
a fast, safe file manager and (from Phase 2) editors on top of it.

The Arabic README is the primary one: [`README.md`](README.md). This file is the
English version of the same instructions.

## What this release contains

Phase 0 (design) and Phase 1 (core foundation and file manager).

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
- pytest suite covering path safety and every file operation.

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

## Safety model

- Binds to `127.0.0.1` only.
- Every path is resolved against the Vault root; `..`, absolute paths and
  symlinks that leave the Vault are refused.
- Symlinks are never followed and never indexed.
- Writes go through a temp file and an atomic replace.
- Delete goes to Trash first; permanent delete needs `confirm: true`.
- State-changing requests from a non-local origin are refused.
- No user HTML or JavaScript is ever executed in the app origin.

## Next phase

Editors (Markdown with live preview, CSV grid, sandboxed HTML preview, plain
text/JSON, image viewer), autosave with conflict detection, attachment insertion,
mobile editor controls, and browser upload with conflict handling.
