#!/usr/bin/env python3
"""Exercise the real Fono API end to end and print the transcript.

Start the server first, then run this script against it:

    uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
    python scripts/verify_api.py --base-url http://127.0.0.1:8000 --vault /tmp/fono-verify

The script creates the Vault folder, opens it, and walks through listing,
pagination, the lazy tree, every file operation, Trash, a rescan, and a path
traversal attempt. It exits non-zero if any step returns an unexpected status.

Requires httpx (see requirements-dev.txt).
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx

STEP_RESULTS: List[Tuple[str, bool]] = []


def build_vault(root: Path) -> None:
    if root.exists():
        shutil.rmtree(root)
    files = {
        "Home/Welcome.md": "# Welcome\n\nHello from Fono.\n",
        "Home/Dashboard.html": "<h1>Dashboard</h1>\n",
        "Notes/Ideas.md": "# Ideas\n",
        "Notes/Programming.md": "# Programming\n",
        "Projects/Project Alpha/index.md": "# Project Alpha\n",
        "Projects/Project Alpha/plan.md": "# Plan\n",
        "Tables/Reading List.csv": "title,author\nDune,Herbert\n",
    }
    for rel, body in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
    (root / "Projects" / "Project Alpha" / "assets").mkdir(parents=True, exist_ok=True)
    (root / "Projects" / "Project Alpha" / "assets" / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    # Enough files to prove pagination.
    for index in range(12):
        (root / "Notes" / f"note-{index:02d}.md").write_text(f"# {index}\n", encoding="utf-8")


def show(label: str, response: httpx.Response, expect: int, keep: Optional[list] = None) -> Dict[str, Any]:
    ok = response.status_code == expect
    STEP_RESULTS.append((label, ok))
    print(f"\n$ {label}")
    print(f"  {response.request.method} {response.request.url.path}"
          + (f"?{response.request.url.query.decode()}" if response.request.url.query else ""))
    print(f"  -> {response.status_code} {'OK' if ok else f'EXPECTED {expect}'}")
    try:
        body = response.json()
    except json.JSONDecodeError:
        body = response.text
    if isinstance(body, dict) and keep:
        body = {key: body.get(key) for key in keep}
    print("  " + json.dumps(body, ensure_ascii=False)[:900])
    return response.json() if response.content else {}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--vault", default="/tmp/fono-verify")
    args = parser.parse_args()

    vault = Path(args.vault).expanduser()
    build_vault(vault)
    print(f"Vault prepared at {vault}")

    with httpx.Client(base_url=args.base_url, timeout=20.0) as client:
        show("health before any Vault", client.get("/api/health"), 200)
        show("vault not configured", client.get("/api/vault"), 404)
        show(
            "open a path that does not exist",
            client.post("/api/vault/open", json={"path": str(vault) + "-missing"}),
            404,
        )
        show(
            "open a relative path",
            client.post("/api/vault/open", json={"path": "relative/FonoVault"}),
            400,
        )
        opened = show(
            "open the Vault",
            client.post("/api/vault/open", json={"path": str(vault)}),
            200,
            keep=["vault", "scan"],
        )
        show("current Vault", client.get("/api/vault"), 200, keep=["id", "name", "root_path", "schema_version"])

        root_listing = show(
            "list the Vault root",
            client.get("/api/files"),
            200,
            keep=["folder", "items", "pagination"],
        )
        folders = {item["name"]: item["id"] for item in root_listing["items"]}
        notes_id = folders["Notes"]
        projects_id = folders["Projects"]

        show(
            "list a folder with pagination (2 per page)",
            client.get("/api/files", params={"folder_id": notes_id, "page": 1, "page_size": 2}),
            200,
            keep=["breadcrumbs", "items", "pagination"],
        )
        show(
            "second page of the same folder",
            client.get("/api/files", params={"folder_id": notes_id, "page": 2, "page_size": 2}),
            200,
            keep=["items", "pagination"],
        )
        show(
            "sort by size, descending",
            client.get("/api/files", params={"folder_id": notes_id, "sort": "size", "order": "desc"}),
            200,
            keep=["items", "sort"],
        )
        show("lazy tree: root children", client.get("/api/folders/tree"), 200, keep=["parent", "folders"])
        tree = show(
            "lazy tree: expand Projects",
            client.get("/api/folders/tree", params={"parent_id": projects_id}),
            200,
            keep=["parent", "folders"],
        )
        alpha_id = tree["folders"][0]["id"]
        show(
            "lazy tree: expand the nested folder",
            client.get("/api/folders/tree", params={"parent_id": alpha_id}),
            200,
            keep=["parent", "folders"],
        )
        show(
            "breadcrumbs come with the listing",
            client.get("/api/files", params={"folder_id": alpha_id}),
            200,
            keep=["breadcrumbs", "items"],
        )

        created_folder = show(
            "create a folder",
            client.post("/api/folders", json={"name": "Reports"}),
            201,
            keep=["id", "name", "rel_path", "kind"],
        )
        reports_id = created_folder["id"]
        created_file = show(
            "create a file inside it",
            client.post(
                "/api/files",
                json={"folder_id": reports_id, "name": "Draft.md", "content": "# Draft\n"},
            ),
            201,
            keep=["id", "name", "rel_path", "size_bytes", "is_page"],
        )
        draft_id = created_file["id"]
        show(
            "create the same name again",
            client.post("/api/files", json={"folder_id": reports_id, "name": "Draft.md"}),
            409,
            keep=["error"],
        )
        show(
            "rename it",
            client.patch(f"/api/items/{draft_id}", json={"name": "Final.md"}),
            200,
            keep=["id", "name", "rel_path"],
        )
        show(
            "move it into Notes",
            client.post(f"/api/items/{draft_id}/move", json={"destination_folder_id": notes_id}),
            200,
            keep=["id", "name", "rel_path", "parent_id"],
        )
        show(
            "copy it back into Reports",
            client.post(f"/api/items/{draft_id}/copy", json={"destination_folder_id": reports_id}),
            201,
            keep=["id", "name", "rel_path"],
        )
        show(
            "copy the whole Projects folder",
            client.post(f"/api/items/{projects_id}/copy", json={}),
            201,
            keep=["id", "name", "rel_path", "kind"],
        )
        show(
            "delete a file to Trash",
            client.delete(f"/api/items/{draft_id}"),
            200,
            keep=["id", "name", "original_rel_path", "retention_days", "expires_at"],
        )
        trash = show("list Trash", client.get("/api/trash"), 200, keep=["items", "pagination", "retention_days"])
        trash_id = trash["items"][0]["id"]
        restored = show(
            "restore from Trash",
            client.post(f"/api/trash/{trash_id}/restore"),
            200,
            keep=["id", "name", "rel_path", "restored_from_trash_id", "note"],
        )
        show(
            "permanent delete without confirmation",
            client.request("DELETE", f"/api/trash/{trash_id}", json={"confirm": False}),
            400,
            keep=["error"],
        )

        # Trash the restored item again (a restore creates a fresh id), then
        # purge it with confirmation.
        again = client.delete(f"/api/items/{restored['id']}").json()
        show(
            "permanent delete with confirmation",
            client.request("DELETE", f"/api/trash/{again['id']}", json={"confirm": True}),
            200,
            keep=["id", "name", "permanently_deleted"],
        )

        print("\n--- path safety ---")
        show(
            "create a file named ../../etc/passwd",
            client.post("/api/files", json={"name": "../../etc/passwd"}),
            400,
            keep=["error"],
        )
        show(
            "create a file named ..\\..\\windows\\win.ini",
            client.post("/api/files", json={"name": "..\\..\\windows\\win.ini"}),
            400,
            keep=["error"],
        )
        show(
            "ask for a folder id of ../../etc/passwd",
            client.get("/api/files", params={"folder_id": "../../etc/passwd"}),
            404,
            keep=["error"],
        )
        show(
            "create a file named CON.txt (Windows device name)",
            client.post("/api/files", json={"name": "CON.txt"}),
            400,
            keep=["error"],
        )
        show(
            "rename to a name with a slash",
            client.patch(f"/api/items/{reports_id}", json={"name": "../escape"}),
            400,
            keep=["error"],
        )
        outside = vault.parent / "etc"
        print(f"  outside folder exists after attempts: {outside.exists()}")

        print("\n--- index ---")
        external = vault / "Notes" / "FromTheOS.md"
        external.write_text("# written outside Fono\n", encoding="utf-8")
        show(
            "rescan after an external change",
            client.post("/api/index/rescan"),
            200,
            keep=["scan"],
        )
        external.unlink()
        show(
            "rescan after an external delete",
            client.post("/api/index/rescan"),
            200,
            keep=["scan"],
        )
        show("health at the end", client.get("/api/health"), 200)

    failed = [label for label, ok in STEP_RESULTS if not ok]
    print(f"\n{len(STEP_RESULTS) - len(failed)}/{len(STEP_RESULTS)} steps behaved as expected")
    if failed:
        print("Unexpected results:")
        for label in failed:
            print(f"  - {label}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
