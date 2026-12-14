#!/usr/bin/env python3
"""Exercise the Phase 2 content endpoints and print the transcript.

Start the server first, then:

    uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
    python scripts/verify_content.py --base-url http://127.0.0.1:8000 --vault /tmp/fono-content

Covers: read, save, stale-version conflict, forced save, version polling, a CSV
quoted-field round trip, raw serving headers, attachment upload and the traversal
refusals. Exits non-zero if any step returns an unexpected status.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

import httpx

RESULTS: List[Tuple[str, bool]] = []


def build_vault(root: Path) -> None:
    if root.exists():
        shutil.rmtree(root)
    (root / "Notes").mkdir(parents=True)
    (root / "Tables").mkdir(parents=True)
    (root / "Web").mkdir(parents=True)
    (root / "Notes" / "Ideas.md").write_text("# Ideas\n", encoding="utf-8")
    (root / "Tables" / "List.csv").write_text('title,note\nDune,"a, b"\n', encoding="utf-8")
    (root / "Web" / "page.html").write_text(
        "<!doctype html><html><body><h1>Hi</h1>"
        "<script>window.__pwned = 1;</script></body></html>\n",
        encoding="utf-8",
    )
    (root / "Web" / "pic.png").write_bytes(b"\x89PNG\r\n\x1a\n")


def show(label: str, response: httpx.Response, expect: int, keep: Any = None) -> Any:
    ok = response.status_code == expect
    RESULTS.append((label, ok))
    print(f"\n$ {label}")
    print(f"  {response.request.method} {response.request.url.path}")
    print(f"  -> {response.status_code} {'OK' if ok else f'EXPECTED {expect}'}")
    try:
        body: Any = response.json()
    except Exception:
        body = f"<{len(response.content)} bytes>"
    if isinstance(body, dict) and keep:
        body = {key: body.get(key) for key in keep}
    print("  " + json.dumps(body, ensure_ascii=False)[:600])
    return response.json() if response.content and "json" in response.headers.get("content-type", "") else {}


def find_id(client: httpx.Client, folder_id: str | None, name: str) -> str:
    params = {"folder_id": folder_id} if folder_id else {}
    items = client.get("/api/files", params=params).json()["items"]
    for item in items:
        if item["name"] == name:
            return item["id"]
    raise SystemExit(f"{name} not found")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--vault", default="/tmp/fono-content")
    args = parser.parse_args()

    vault = Path(args.vault).expanduser()
    build_vault(vault)
    print(f"Vault prepared at {vault}")

    with httpx.Client(base_url=args.base_url, timeout=20.0) as client:
        show("open the Vault", client.post("/api/vault/open", json={"path": str(vault)}), 200, keep=["scan"])

        notes = find_id(client, None, "Notes")
        ideas = find_id(client, notes, "Ideas.md")
        tables = find_id(client, None, "Tables")
        csv_id = find_id(client, tables, "List.csv")
        web = find_id(client, None, "Web")
        page = find_id(client, web, "page.html")

        first = show(
            "read the Markdown file",
            client.get(f"/api/files/{ideas}/content"),
            200,
            keep=["version", "size_bytes", "is_text", "editable", "line_ending", "had_bom", "content"],
        )

        saved = show(
            "save it with the matching version",
            client.put(
                f"/api/files/{ideas}/content",
                json={"content": "# Ideas\n\n- one\n- two\n", "base_version": first["version"]},
            ),
            200,
            keep=["version", "size_bytes", "line_ending"],
        )
        print(f"  bytes on disk: {vault.joinpath('Notes/Ideas.md').read_bytes()!r}")

        show(
            "save again with the now stale version",
            client.put(
                f"/api/files/{ideas}/content",
                json={"content": "# overwritten?\n", "base_version": first["version"]},
            ),
            409,
            keep=["error"],
        )
        print(f"  bytes on disk after refusal: {vault.joinpath('Notes/Ideas.md').read_bytes()!r}")

        show(
            "save with force=true",
            client.put(
                f"/api/files/{ideas}/content",
                json={"content": "# Mine\n", "force": True},
            ),
            200,
            keep=["version", "size_bytes"],
        )
        print(f"  bytes on disk: {vault.joinpath('Notes/Ideas.md').read_bytes()!r}")

        show("poll the version", client.get(f"/api/files/{ideas}/version"), 200)

        csv_first = client.get(f"/api/files/{csv_id}/content").json()
        show(
            "save a CSV with a quoted field holding a comma and a newline",
            client.put(
                f"/api/files/{csv_id}/content",
                json={
                    "content": 'title,note\n"Dune, part one","line one\nline two"\n',
                    "base_version": csv_first["version"],
                },
            ),
            200,
            keep=["size_bytes"],
        )
        print(f"  bytes on disk: {vault.joinpath('Tables/List.csv').read_bytes()!r}")

        raw = client.get(f"/api/files/{page}/raw")
        print("\n$ raw headers for an HTML file")
        print(f"  -> {raw.status_code}")
        for header in ("content-type", "content-disposition", "content-security-policy", "x-content-type-options"):
            print(f"  {header}: {raw.headers.get(header)}")
        RESULTS.append(("raw HTML is a sandboxed download", raw.headers.get("content-disposition", "").startswith("attachment")))

        upload = show(
            "upload an attachment next to the page",
            client.post(
                "/api/attachments",
                data={"page_id": ideas},
                files={"file": ("diagram.png", b"fake-image-bytes", "image/png")},
            ),
            201,
            keep=["markdown_path", "markdown_snippet", "created_assets_folder"],
        )
        print(f"  assets folder: {sorted(p.name for p in vault.joinpath('Notes/assets').iterdir())}")

        show(
            "upload with a traversing name",
            client.post(
                "/api/attachments",
                data={"page_id": ideas},
                files={"file": ("../../evil.png", b"x", "image/png")},
            ),
            400,
            keep=["error"],
        )
        show(
            "asset endpoint with a traversing path",
            client.get(f"/api/files/{ideas}/asset", params={"path": "../../etc/passwd"}),
            400,
            keep=["error"],
        )
        asset = client.get(f"/api/files/{ideas}/asset", params={"path": upload["markdown_path"]})
        print("\n$ asset endpoint for the uploaded file")
        print(f"  -> {asset.status_code} {asset.headers.get('content-type')} {len(asset.content)} bytes")
        RESULTS.append(("asset endpoint serves the upload", asset.status_code == 200))

    failed = [label for label, ok in RESULTS if not ok]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} steps behaved as expected")
    for label in failed:
        print(f"  - {label}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
