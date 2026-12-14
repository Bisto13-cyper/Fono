"""Trash: delete, list, restore and permanent delete."""

from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[2]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.tests.conftest import find, list_root  # noqa: E402


def _trash_a_note(client: TestClient) -> tuple[dict, Path]:
    root = Path(client.get("/api/vault").json()["root_path"])
    notes = find(list_root(client)["items"], "Notes")
    ideas = find(
        client.get("/api/files", params={"folder_id": notes["id"]}).json()["items"],
        "Ideas.md",
    )
    response = client.delete(f"/api/items/{ideas['id']}")
    assert response.status_code == 200, response.text
    return response.json(), root


def test_delete_moves_to_trash_not_away(opened: dict) -> None:
    client: TestClient = opened["client"]
    entry, root = _trash_a_note(client)
    assert entry["original_rel_path"] == "Notes/Ideas.md"
    assert entry["kind"] == "file"
    assert entry["retention_days"] == 30
    assert not (root / "Notes" / "Ideas.md").exists()
    assert (root / ".fono" / "trash" / entry["id"]).is_dir()

    notes = find(list_root(client)["items"], "Notes")
    names = [
        item["name"]
        for item in client.get("/api/files", params={"folder_id": notes["id"]}).json()[
            "items"
        ]
    ]
    assert names == ["Programming.md"]


def test_trash_listing_shows_entry(opened: dict) -> None:
    client: TestClient = opened["client"]
    entry, _ = _trash_a_note(client)
    body = client.get("/api/trash").json()
    assert body["pagination"]["total"] == 1
    assert body["items"][0]["id"] == entry["id"]
    assert body["items"][0]["payload_present"] is True
    assert body["items"][0]["expired"] is False
    assert body["retention_days"] == 30


def test_delete_folder_removes_children_from_index(opened: dict) -> None:
    client: TestClient = opened["client"]
    root: Path = opened["root"]
    projects = find(list_root(client)["items"], "Projects")
    response = client.delete(f"/api/items/{projects['id']}")
    assert response.status_code == 200
    entry = response.json()
    assert entry["kind"] == "folder"
    assert not (root / "Projects").exists()
    assert "Projects" not in [item["name"] for item in list_root(client)["items"]]
    assert (
        root / ".fono" / "trash" / entry["id"] / "Projects" / "Project Alpha" / "plan.md"
    ).exists()


def test_restore_puts_the_file_back(opened: dict) -> None:
    client: TestClient = opened["client"]
    entry, root = _trash_a_note(client)

    response = client.post(f"/api/trash/{entry['id']}/restore")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["rel_path"] == "Notes/Ideas.md"
    assert (root / "Notes" / "Ideas.md").exists()
    assert body["note"] is None

    notes = find(list_root(client)["items"], "Notes")
    names = [
        item["name"]
        for item in client.get("/api/files", params={"folder_id": notes["id"]}).json()[
            "items"
        ]
    ]
    assert "Ideas.md" in names
    assert client.get("/api/trash").json()["items"] == []


def test_restore_refuses_when_path_is_taken(opened: dict) -> None:
    client: TestClient = opened["client"]
    entry, _ = _trash_a_note(client)
    notes = find(list_root(client)["items"], "Notes")
    client.post("/api/files", json={"folder_id": notes["id"], "name": "Ideas.md"})

    response = client.post(f"/api/trash/{entry['id']}/restore")
    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "name_conflict"
    assert error["details"]["suggested_name"] == "Ideas (copy).md"


def test_restore_unknown_entry_is_404(opened: dict) -> None:
    response = opened["client"].post("/api/trash/nope/restore")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "trash_item_not_found"


def test_restore_twice_is_refused(opened: dict) -> None:
    client: TestClient = opened["client"]
    entry, _ = _trash_a_note(client)
    assert client.post(f"/api/trash/{entry['id']}/restore").status_code == 200
    again = client.post(f"/api/trash/{entry['id']}/restore")
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "already_restored"


def test_purge_requires_confirmation(opened: dict) -> None:
    client: TestClient = opened["client"]
    entry, root = _trash_a_note(client)
    response = client.request(
        "DELETE", f"/api/trash/{entry['id']}", json={"confirm": False}
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "confirmation_required"
    assert (root / ".fono" / "trash" / entry["id"]).exists()


def test_purge_with_confirmation_removes_everything(opened: dict) -> None:
    client: TestClient = opened["client"]
    entry, root = _trash_a_note(client)
    response = client.request(
        "DELETE", f"/api/trash/{entry['id']}", json={"confirm": True}
    )
    assert response.status_code == 200
    assert response.json()["permanently_deleted"] is True
    assert not (root / ".fono" / "trash" / entry["id"]).exists()
    assert client.get("/api/trash").json()["items"] == []


def test_purge_expired_needs_confirmation_and_respects_retention(opened: dict) -> None:
    client: TestClient = opened["client"]
    entry, _ = _trash_a_note(client)

    refused = client.post("/api/trash/purge-expired", json={"confirm": False})
    assert refused.status_code == 400
    assert refused.json()["error"]["code"] == "confirmation_required"

    empty = client.post("/api/trash/purge-expired", json={"confirm": True})
    assert empty.status_code == 200
    assert empty.json()["count"] == 0
    assert client.get("/api/trash").json()["pagination"]["total"] == 1


def test_delete_root_is_refused(opened: dict) -> None:
    client: TestClient = opened["client"]
    root_id = list_root(client)["folder"]["id"]
    response = client.delete(f"/api/items/{root_id}")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "root_not_allowed"
