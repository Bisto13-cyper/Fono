"""Create, rename, move and copy, checked on disk and in the index."""

from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[2]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.tests.conftest import find, list_root  # noqa: E402


def test_create_file_writes_disk_and_index(opened: dict) -> None:
    client: TestClient = opened["client"]
    root: Path = opened["root"]

    response = client.post(
        "/api/files", json={"name": "New note.md", "content": "# Hello\n"}
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["rel_path"] == "New note.md"
    assert body["kind"] == "file"
    assert body["is_page"] is True
    assert (root / "New note.md").read_text(encoding="utf-8") == "# Hello\n"
    assert "New note.md" in [item["name"] for item in list_root(client)["items"]]


def test_create_file_inside_folder(opened: dict) -> None:
    client: TestClient = opened["client"]
    notes = find(list_root(client)["items"], "Notes")
    response = client.post(
        "/api/files", json={"folder_id": notes["id"], "name": "Todo.txt"}
    )
    assert response.status_code == 201
    assert response.json()["rel_path"] == "Notes/Todo.txt"
    assert (opened["root"] / "Notes" / "Todo.txt").exists()


def test_create_file_duplicate_is_conflict(opened: dict) -> None:
    client: TestClient = opened["client"]
    notes = find(list_root(client)["items"], "Notes")
    response = client.post(
        "/api/files", json={"folder_id": notes["id"], "name": "Ideas.md"}
    )
    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "name_conflict"
    assert error["details"]["suggested_name"] == "Ideas (copy).md"


def test_create_file_with_traversal_name_is_refused(opened: dict) -> None:
    client: TestClient = opened["client"]
    for name in ("../../etc/passwd", "..\\..\\win.ini", "/etc/passwd"):
        response = client.post("/api/files", json={"name": name})
        assert response.status_code == 400, name
        assert response.json()["error"]["code"] in {"invalid_name", "unsafe_path"}
    assert not (opened["root"].parent / "etc").exists()


def test_create_file_with_reserved_name_is_refused(opened: dict) -> None:
    response = opened["client"].post("/api/files", json={"name": "CON.txt"})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_name"


def test_create_folder_and_nested_folder(opened: dict) -> None:
    client: TestClient = opened["client"]
    root: Path = opened["root"]

    parent = client.post("/api/folders", json={"name": "Inbox"})
    assert parent.status_code == 201
    parent_id = parent.json()["id"]
    assert (root / "Inbox").is_dir()

    child = client.post(
        "/api/folders", json={"parent_id": parent_id, "name": "Later"}
    )
    assert child.status_code == 201
    assert child.json()["rel_path"] == "Inbox/Later"
    assert (root / "Inbox" / "Later").is_dir()

    tree = client.get("/api/folders/tree", params={"parent_id": parent_id}).json()
    assert [folder["name"] for folder in tree["folders"]] == ["Later"]


def test_rename_file_keeps_id_and_moves_disk(opened: dict) -> None:
    client: TestClient = opened["client"]
    root: Path = opened["root"]
    notes = find(list_root(client)["items"], "Notes")
    ideas = find(
        client.get("/api/files", params={"folder_id": notes["id"]}).json()["items"],
        "Ideas.md",
    )

    response = client.patch(f"/api/items/{ideas['id']}", json={"name": "Big Ideas.md"})
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == ideas["id"]
    assert body["name"] == "Big Ideas.md"
    assert body["rel_path"] == "Notes/Big Ideas.md"
    assert (root / "Notes" / "Big Ideas.md").exists()
    assert not (root / "Notes" / "Ideas.md").exists()


def test_rename_folder_updates_descendants(opened: dict) -> None:
    client: TestClient = opened["client"]
    root: Path = opened["root"]
    projects = find(list_root(client)["items"], "Projects")

    response = client.patch(f"/api/items/{projects['id']}", json={"name": "Work"})
    assert response.status_code == 200
    assert (root / "Work" / "Project Alpha" / "index.md").exists()
    assert not (root / "Projects").exists()

    listing = client.get("/api/files", params={"folder_id": projects["id"]}).json()
    assert [item["name"] for item in listing["items"]] == ["Project Alpha"]
    alpha = listing["items"][0]
    assert alpha["rel_path"] == "Work/Project Alpha"
    deep = client.get("/api/files", params={"folder_id": alpha["id"]}).json()
    assert find(deep["items"], "index.md")["rel_path"] == "Work/Project Alpha/index.md"


def test_rename_conflict_is_refused(opened: dict) -> None:
    client: TestClient = opened["client"]
    notes = find(list_root(client)["items"], "Notes")
    programming = find(
        client.get("/api/files", params={"folder_id": notes["id"]}).json()["items"],
        "Programming.md",
    )
    response = client.patch(f"/api/items/{programming['id']}", json={"name": "Ideas.md"})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "name_conflict"


def test_rename_root_is_refused(opened: dict) -> None:
    client: TestClient = opened["client"]
    body = list_root(client)
    root_id = body["folder"]["id"]
    response = client.patch(f"/api/items/{root_id}", json={"name": "Other"})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "root_not_allowed"


def test_move_file_between_folders(opened: dict) -> None:
    client: TestClient = opened["client"]
    root: Path = opened["root"]
    notes = find(list_root(client)["items"], "Notes")
    home = find(list_root(client)["items"], "Home")
    welcome = find(
        client.get("/api/files", params={"folder_id": home["id"]}).json()["items"],
        "Welcome.md",
    )

    response = client.post(
        f"/api/items/{welcome['id']}/move", json={"destination_folder_id": notes["id"]}
    )
    assert response.status_code == 200
    assert response.json()["rel_path"] == "Notes/Welcome.md"
    assert (root / "Notes" / "Welcome.md").exists()
    assert not (root / "Home" / "Welcome.md").exists()


def test_move_folder_into_itself_is_refused(opened: dict) -> None:
    client: TestClient = opened["client"]
    projects = find(list_root(client)["items"], "Projects")
    alpha = find(
        client.get("/api/files", params={"folder_id": projects["id"]}).json()["items"],
        "Project Alpha",
    )
    response = client.post(
        f"/api/items/{projects['id']}/move",
        json={"destination_folder_id": alpha["id"]},
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_destination"


def test_move_to_same_folder_is_refused(opened: dict) -> None:
    client: TestClient = opened["client"]
    notes = find(list_root(client)["items"], "Notes")
    response = client.post(
        f"/api/items/{notes['id']}/move", json={"destination_folder_id": None}
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "same_parent"


def test_move_conflict_is_refused(opened: dict) -> None:
    client: TestClient = opened["client"]
    notes = find(list_root(client)["items"], "Notes")
    home = find(list_root(client)["items"], "Home")
    ideas = find(
        client.get("/api/files", params={"folder_id": notes["id"]}).json()["items"],
        "Ideas.md",
    )
    client.post("/api/files", json={"folder_id": home["id"], "name": "Ideas.md"})
    response = client.post(
        f"/api/items/{ideas['id']}/move", json={"destination_folder_id": home["id"]}
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "name_conflict"


def test_copy_file_uses_copy_suffix(opened: dict) -> None:
    client: TestClient = opened["client"]
    root: Path = opened["root"]
    notes = find(list_root(client)["items"], "Notes")
    ideas = find(
        client.get("/api/files", params={"folder_id": notes["id"]}).json()["items"],
        "Ideas.md",
    )

    first = client.post(f"/api/items/{ideas['id']}/copy", json={})
    assert first.status_code == 201
    assert first.json()["name"] == "Ideas (copy).md"
    assert (root / "Notes" / "Ideas (copy).md").exists()

    second = client.post(f"/api/items/{ideas['id']}/copy", json={})
    assert second.status_code == 201
    assert second.json()["name"] == "Ideas (copy 2).md"

    names = [
        item["name"]
        for item in client.get("/api/files", params={"folder_id": notes["id"]}).json()[
            "items"
        ]
    ]
    assert sorted(names) == sorted(
        ["Ideas (copy).md", "Ideas (copy 2).md", "Ideas.md", "Programming.md"]
    )


def test_copy_file_to_another_folder_with_new_name(opened: dict) -> None:
    client: TestClient = opened["client"]
    home = find(list_root(client)["items"], "Home")
    notes = find(list_root(client)["items"], "Notes")
    ideas = find(
        client.get("/api/files", params={"folder_id": notes["id"]}).json()["items"],
        "Ideas.md",
    )
    response = client.post(
        f"/api/items/{ideas['id']}/copy",
        json={"destination_folder_id": home["id"], "name": "Copied.md"},
    )
    assert response.status_code == 201
    assert response.json()["rel_path"] == "Home/Copied.md"


def test_copy_folder_copies_the_whole_tree(opened: dict) -> None:
    client: TestClient = opened["client"]
    root: Path = opened["root"]
    projects = find(list_root(client)["items"], "Projects")
    alpha = find(
        client.get("/api/files", params={"folder_id": projects["id"]}).json()["items"],
        "Project Alpha",
    )

    response = client.post(f"/api/items/{alpha['id']}/copy", json={})
    assert response.status_code == 201
    copy = response.json()
    assert copy["name"] == "Project Alpha (copy)"
    assert (root / "Projects" / "Project Alpha (copy)" / "plan.md").exists()
    assert (root / "Projects" / "Project Alpha (copy)" / "assets" / "logo.png").exists()

    listing = client.get("/api/files", params={"folder_id": copy["id"]}).json()
    names = [item["name"] for item in listing["items"]]
    assert names == ["assets", "index.md", "plan.md"]


def test_copy_folder_into_itself_is_refused(opened: dict) -> None:
    client: TestClient = opened["client"]
    projects = find(list_root(client)["items"], "Projects")
    response = client.post(
        f"/api/items/{projects['id']}/copy",
        json={"destination_folder_id": projects["id"]},
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_destination"


def test_unknown_item_is_404(opened: dict) -> None:
    response = opened["client"].patch(
        "/api/items/does-not-exist", json={"name": "x.md"}
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "item_not_found"
