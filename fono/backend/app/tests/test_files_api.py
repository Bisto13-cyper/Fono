"""Listing, sorting, pagination and the lazy folder tree."""

from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[2]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.tests.conftest import find, list_root  # noqa: E402


def test_root_listing_returns_only_direct_children(opened: dict) -> None:
    body = list_root(opened["client"])
    names = [item["name"] for item in body["items"]]
    assert names == ["Home", "Notes", "Projects", "Tables"]
    assert all(item["kind"] == "folder" for item in body["items"])
    assert body["pagination"]["total"] == 4
    assert body["folder"]["rel_path"] == ""
    assert body["breadcrumbs"][0]["rel_path"] == ""


def test_dot_fono_is_never_listed(opened: dict) -> None:
    body = list_root(opened["client"])
    assert ".fono" not in [item["name"] for item in body["items"]]


def test_folder_listing_includes_breadcrumbs(opened: dict) -> None:
    client: TestClient = opened["client"]
    root_items = list_root(client)["items"]
    projects = find(root_items, "Projects")

    body = client.get("/api/files", params={"folder_id": projects["id"]}).json()
    assert [item["name"] for item in body["items"]] == ["Project Alpha"]
    crumbs = [crumb["name"] for crumb in body["breadcrumbs"]]
    assert crumbs == ["MyVault", "Projects"]


def test_nested_folder_listing(opened: dict) -> None:
    client: TestClient = opened["client"]
    projects = find(list_root(client)["items"], "Projects")
    alpha = find(
        client.get("/api/files", params={"folder_id": projects["id"]}).json()["items"],
        "Project Alpha",
    )
    body = client.get("/api/files", params={"folder_id": alpha["id"]}).json()
    names = [item["name"] for item in body["items"]]
    assert names == ["assets", "index.md", "plan.md"]
    assert [crumb["name"] for crumb in body["breadcrumbs"]] == [
        "MyVault",
        "Projects",
        "Project Alpha",
    ]
    index_item = find(body["items"], "index.md")
    assert index_item["is_page"] is True
    assert index_item["is_folder_index"] is True


def test_sort_by_name_descending(opened: dict) -> None:
    body = opened["client"].get(
        "/api/files", params={"sort": "name", "order": "desc"}
    ).json()
    assert [item["name"] for item in body["items"]] == [
        "Tables",
        "Projects",
        "Notes",
        "Home",
    ]


def test_sort_by_size_and_modified(opened: dict) -> None:
    client: TestClient = opened["client"]
    home = find(list_root(client)["items"], "Home")
    by_size = client.get(
        "/api/files",
        params={"folder_id": home["id"], "sort": "size", "order": "desc"},
    ).json()
    assert [item["name"] for item in by_size["items"]] == ["Dashboard.html", "Welcome.md"]

    by_modified = client.get(
        "/api/files", params={"folder_id": home["id"], "sort": "modified", "order": "asc"}
    ).json()
    assert by_modified["sort"]["sort"] == "modified"
    assert len(by_modified["items"]) == 2


def test_sort_by_type(opened: dict) -> None:
    client: TestClient = opened["client"]
    alpha = find(
        client.get(
            "/api/files",
            params={"folder_id": find(list_root(client)["items"], "Projects")["id"]},
        ).json()["items"],
        "Project Alpha",
    )
    body = client.get(
        "/api/files", params={"folder_id": alpha["id"], "sort": "type", "order": "asc"}
    ).json()
    assert body["items"][0]["kind"] == "folder"
    assert [item["name"] for item in body["items"][1:]] == ["index.md", "plan.md"]


def test_invalid_sort_is_rejected(opened: dict) -> None:
    response = opened["client"].get("/api/files", params={"sort": "nope"})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_sort"


def test_page_size_above_maximum_is_rejected(opened: dict) -> None:
    response = opened["client"].get("/api/files", params={"page_size": 5000})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_pagination_over_many_files(opened: dict) -> None:
    client: TestClient = opened["client"]
    root: Path = opened["root"]
    bulk = root / "Bulk"
    bulk.mkdir()
    for index in range(120):
        (bulk / f"note-{index:03d}.md").write_text(f"# {index}\n", encoding="utf-8")

    rescan = client.post("/api/index/rescan")
    assert rescan.status_code == 200
    assert rescan.json()["scan"]["added"] >= 121

    bulk_item = find(list_root(client)["items"], "Bulk")
    first = client.get("/api/files", params={"folder_id": bulk_item["id"]}).json()
    assert first["pagination"]["total"] == 120
    assert first["pagination"]["page_size"] == 50
    assert first["pagination"]["returned"] == 50
    assert first["pagination"]["has_more"] is True
    assert first["pagination"]["total_pages"] == 3
    assert first["items"][0]["name"] == "note-000.md"

    last = client.get(
        "/api/files", params={"folder_id": bulk_item["id"], "page": 3}
    ).json()
    assert last["pagination"]["returned"] == 20
    assert last["pagination"]["has_more"] is False
    assert last["items"][-1]["name"] == "note-119.md"

    # No page repeats an item from another page.
    seen = set()
    for page in (1, 2, 3):
        body = client.get(
            "/api/files", params={"folder_id": bulk_item["id"], "page": page}
        ).json()
        ids = {item["id"] for item in body["items"]}
        assert seen.isdisjoint(ids)
        seen |= ids
    assert len(seen) == 120


def test_empty_folder_state(opened: dict) -> None:
    client: TestClient = opened["client"]
    root_items = list_root(client)["items"]
    tables = find(root_items, "Tables")
    created = client.post(
        "/api/folders", json={"parent_id": tables["id"], "name": "Empty"}
    ).json()
    body = client.get("/api/files", params={"folder_id": created["id"]}).json()
    assert body["items"] == []
    assert body["pagination"]["total"] == 0
    assert body["pagination"]["has_more"] is False


def test_tree_returns_only_child_folders(opened: dict) -> None:
    client: TestClient = opened["client"]
    body = client.get("/api/folders/tree").json()
    names = [folder["name"] for folder in body["folders"]]
    assert names == ["Home", "Notes", "Projects", "Tables"]
    # has_children counts child folders, because the tree only shows folders.
    assert {folder["name"]: folder["has_children"] for folder in body["folders"]} == {
        "Home": False,
        "Notes": False,
        "Projects": True,
        "Tables": False,
    }
    assert body["parent"]["rel_path"] == ""


def test_tree_is_lazy_one_level_per_request(opened: dict) -> None:
    client: TestClient = opened["client"]
    projects = find(
        client.get("/api/folders/tree").json()["folders"], "Projects"
    )
    body = client.get("/api/folders/tree", params={"parent_id": projects["id"]}).json()
    assert [folder["name"] for folder in body["folders"]] == ["Project Alpha"]
    alpha = body["folders"][0]
    assert alpha["has_children"] is True

    deeper = client.get("/api/folders/tree", params={"parent_id": alpha["id"]}).json()
    assert [folder["name"] for folder in deeper["folders"]] == ["assets"]
    # assets holds a file but no folder, so the tree shows no expand arrow.
    assert deeper["folders"][0]["has_children"] is False


def test_tree_of_a_leaf_folder_is_empty(opened: dict) -> None:
    client: TestClient = opened["client"]
    home = find(client.get("/api/folders/tree").json()["folders"], "Home")
    body = client.get("/api/folders/tree", params={"parent_id": home["id"]}).json()
    assert body["folders"] == []


def test_unknown_folder_is_404(opened: dict) -> None:
    response = opened["client"].get("/api/files", params={"folder_id": "missing"})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "item_not_found"


def test_file_metadata_endpoint(opened: dict) -> None:
    client: TestClient = opened["client"]
    notes = find(list_root(client)["items"], "Notes")
    ideas = find(
        client.get("/api/files", params={"folder_id": notes["id"]}).json()["items"],
        "Ideas.md",
    )
    body = client.get(f"/api/files/{ideas['id']}").json()
    assert body["rel_path"] == "Notes/Ideas.md"
    assert body["ext"] == ".md"
    assert body["mime_type"] == "text/markdown"
    assert body["is_page"] is True
    assert body["size_bytes"] > 0
    assert body["has_children"] is None
