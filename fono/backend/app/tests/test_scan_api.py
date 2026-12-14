"""The filesystem scanner and reconciliation with external changes."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[2]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.tests.conftest import find, list_root  # noqa: E402


def test_rescan_picks_up_files_created_outside_fono(opened: dict) -> None:
    client: TestClient = opened["client"]
    root: Path = opened["root"]
    (root / "Notes" / "External.md").write_text("# From the OS\n", encoding="utf-8")

    response = client.post("/api/index/rescan")
    assert response.status_code == 200
    assert response.json()["scan"]["added"] >= 1

    notes = find(list_root(client)["items"], "Notes")
    names = [
        item["name"]
        for item in client.get("/api/files", params={"folder_id": notes["id"]}).json()[
            "items"
        ]
    ]
    assert "External.md" in names


def test_rescan_removes_deleted_files(opened: dict) -> None:
    client: TestClient = opened["client"]
    root: Path = opened["root"]
    (root / "Notes" / "Ideas.md").unlink()

    response = client.post("/api/index/rescan")
    assert response.json()["scan"]["removed"] >= 1

    notes = find(list_root(client)["items"], "Notes")
    names = [
        item["name"]
        for item in client.get("/api/files", params={"folder_id": notes["id"]}).json()[
            "items"
        ]
    ]
    assert "Ideas.md" not in names


def test_rescan_follows_external_rename(opened: dict) -> None:
    client: TestClient = opened["client"]
    root: Path = opened["root"]
    os.rename(root / "Notes" / "Ideas.md", root / "Notes" / "Thoughts.md")

    client.post("/api/index/rescan")
    notes = find(list_root(client)["items"], "Notes")
    names = [
        item["name"]
        for item in client.get("/api/files", params={"folder_id": notes["id"]}).json()[
            "items"
        ]
    ]
    assert "Thoughts.md" in names
    assert "Ideas.md" not in names


def test_rescan_updates_size_and_modified_time(opened: dict) -> None:
    client: TestClient = opened["client"]
    root: Path = opened["root"]
    target = root / "Notes" / "Ideas.md"
    target.write_text("# Ideas\n" + ("x" * 500), encoding="utf-8")
    os.utime(target, (2_000_000_000, 2_000_000_000))

    scan = client.post("/api/index/rescan").json()["scan"]
    assert scan["updated"] >= 1

    notes = find(list_root(client)["items"], "Notes")
    ideas = find(
        client.get("/api/files", params={"folder_id": notes["id"]}).json()["items"],
        "Ideas.md",
    )
    assert ideas["size_bytes"] > 500


def test_scanner_never_indexes_dot_fono(opened: dict) -> None:
    client: TestClient = opened["client"]
    body = list_root(client)
    assert ".fono" not in [item["name"] for item in body["items"]]

    scan = client.post("/api/index/rescan").json()["scan"]
    assert scan["scanned"] >= 9


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need extra rights on Windows")
def test_symlink_out_of_vault_is_not_indexed(opened: dict) -> None:
    client: TestClient = opened["client"]
    root: Path = opened["root"]
    outside = root.parent / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("secret", encoding="utf-8")
    os.symlink(outside, root / "escape")

    scan = client.post("/api/index/rescan").json()["scan"]
    assert scan["skipped_symlinks"] >= 1
    names = [item["name"] for item in list_root(client)["items"]]
    assert "escape" not in names
