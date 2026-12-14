"""Page metadata, subpages, breadcrumbs, backlinks and outgoing links."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.tests.conftest import find


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _item(client: TestClient, folder_id: str | None, name: str) -> dict:
    params = {"folder_id": folder_id} if folder_id else {}
    response = client.get("/api/files", params=params)
    assert response.status_code == 200, response.text
    return find(response.json()["items"], name)


def _page(client: TestClient, item_id: str) -> dict:
    response = client.get(f"/api/pages/{item_id}")
    assert response.status_code == 200, response.text
    return response.json()


def test_page_title_comes_from_the_file(opened: dict) -> None:
    client = opened["client"]
    notes = _item(client, None, "Notes")
    ideas = _item(client, notes["id"], "Ideas.md")

    body = _page(client, ideas["id"])

    assert body["page"]["title"] == "Ideas"
    assert body["page"]["title_source"] == "derived"
    assert body["page"]["is_folder_page"] is False
    assert body["item"]["name"] == "Ideas.md"


def test_title_override_does_not_touch_the_file(opened: dict) -> None:
    client = opened["client"]
    notes = _item(client, None, "Notes")
    ideas = _item(client, notes["id"], "Ideas.md")
    original = (opened["root"] / "Notes" / "Ideas.md").read_text(encoding="utf-8")

    response = client.patch(f"/api/pages/{ideas['id']}", json={"title": "Idea garden"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["page"]["title"] == "Idea garden"
    assert body["page"]["title_source"] == "manual"

    assert (opened["root"] / "Notes" / "Ideas.md").read_text(encoding="utf-8") == original

    # A rescan keeps the override: it lives in the database, not the file.
    client.post("/api/index/rebuild")
    assert _page(client, ideas["id"])["page"]["title"] == "Idea garden"


def test_icon_and_cover_can_be_set_and_cleared(opened: dict) -> None:
    client = opened["client"]
    notes = _item(client, None, "Notes")
    ideas = _item(client, notes["id"], "Ideas.md")

    set_body = client.patch(
        f"/api/pages/{ideas['id']}",
        json={"icon": "🌱", "cover": "assets/cover.png"},
    ).json()
    assert set_body["page"]["icon"] == "🌱"
    assert set_body["page"]["cover"] == "assets/cover.png"

    cleared = client.patch(
        f"/api/pages/{ideas['id']}", json={"clear_icon": True, "clear_cover": True}
    ).json()
    assert cleared["page"]["icon"] is None
    assert cleared["page"]["cover"] is None


def test_empty_title_is_refused(opened: dict) -> None:
    client = opened["client"]
    notes = _item(client, None, "Notes")
    ideas = _item(client, notes["id"], "Ideas.md")

    response = client.patch(f"/api/pages/{ideas['id']}", json={"title": "   "})
    assert response.status_code == 400, response.text
    assert response.json()["error"]["code"] == "invalid_title"


def test_unknown_page_is_a_404(opened: dict) -> None:
    response = opened["client"].get("/api/pages/does-not-exist")
    assert response.status_code == 404


def test_folder_with_index_md_is_one_page(opened: dict) -> None:
    client = opened["client"]
    projects = _item(client, None, "Projects")
    alpha = _item(client, projects["id"], "Project Alpha")

    body = _page(client, alpha["id"])

    assert body["page"]["is_folder_page"] is True
    assert body["page"]["title"] == "Project Alpha"
    assert body["page"]["index_item_id"]

    children = [entry["title"] for entry in body["subpages"]]
    assert "Plan" in children
    # index.md is the page's own content, not a subpage of itself.
    assert "index" not in [title.lower() for title in children]


def test_subpages_and_breadcrumbs(opened: dict) -> None:
    client = opened["client"]
    root = opened["root"]
    _write(root / "Projects" / "Project Alpha" / "Docs" / "index.md", "# Docs\n\ninner\n")
    _write(root / "Projects" / "Project Alpha" / "Docs" / "Spec.md", "# Spec\n")
    client.post("/api/index/rebuild")

    projects = _item(client, None, "Projects")
    alpha = _item(client, projects["id"], "Project Alpha")
    docs = _item(client, alpha["id"], "Docs")
    spec = _item(client, docs["id"], "Spec.md")

    alpha_body = _page(client, alpha["id"])
    assert "Docs" in [entry["title"] for entry in alpha_body["subpages"]]

    spec_body = _page(client, spec["id"])
    trail = [crumb["title"] for crumb in spec_body["page_breadcrumbs"]]
    assert trail == ["Project Alpha", "Docs"], trail


def test_backlinks_and_outgoing_links(opened: dict) -> None:
    client = opened["client"]
    root = opened["root"]
    _write(root / "Notes" / "Hub.md", "# Hub\n\nSee [Ideas](Ideas.md) and [[Programming]].\n")
    _write(root / "Notes" / "Ideas.md", "# Ideas\n\nNothing links out.\n")
    client.post("/api/index/rebuild")

    notes = _item(client, None, "Notes")
    ideas = _item(client, notes["id"], "Ideas.md")
    hub = _item(client, notes["id"], "Hub.md")

    ideas_body = _page(client, ideas["id"])
    assert [link["title"] for link in ideas_body["backlinks"]] == ["Hub"]
    assert ideas_body["backlinks"][0]["raw_target"] == "Ideas.md"
    assert ideas_body["backlinks"][0]["link_kind"] == "markdown"

    hub_body = _page(client, hub["id"])
    targets = {link["raw_target"]: link for link in hub_body["outgoing_links"]}
    assert set(targets) == {"Ideas.md", "Programming"}
    assert targets["Ideas.md"]["resolved"] is True
    assert targets["Ideas.md"]["target_id"] == ideas["id"]
    assert targets["Programming"]["resolved"] is True
    assert targets["Programming"]["link_kind"] == "wiki"


def test_unresolved_link_is_reported_not_dropped(opened: dict) -> None:
    client = opened["client"]
    root = opened["root"]
    _write(root / "Notes" / "Dangling.md", "# Dangling\n\nSee [Missing](Nowhere.md).\n")
    client.post("/api/index/rebuild")

    notes = _item(client, None, "Notes")
    dangling = _item(client, notes["id"], "Dangling.md")

    body = _page(client, dangling["id"])
    assert len(body["outgoing_links"]) == 1
    assert body["outgoing_links"][0]["resolved"] is False
    assert body["outgoing_links"][0]["target_id"] is None


def test_backlinks_endpoint_matches_the_page(opened: dict) -> None:
    client = opened["client"]
    root = opened["root"]
    _write(root / "Notes" / "Source.md", "# Source\n\n[Ideas](Ideas.md)\n")
    client.post("/api/index/rebuild")

    notes = _item(client, None, "Notes")
    ideas = _item(client, notes["id"], "Ideas.md")

    response = client.get(f"/api/pages/{ideas['id']}/backlinks")
    assert response.status_code == 200, response.text
    assert [link["title"] for link in response.json()] == ["Source"]


def test_a_non_page_file_is_refused_as_a_page(opened: dict) -> None:
    client = opened["client"]
    tables = _item(client, None, "Tables")
    csv = _item(client, tables["id"], "Reading List.csv")

    response = client.get(f"/api/pages/{csv['id']}")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_a_page"


def test_saving_a_folder_index_updates_the_folder_page(opened: dict) -> None:
    """The folder page carries its index.md text, so a save must refresh it."""

    client = opened["client"]
    projects = _item(client, None, "Projects")
    alpha = _item(client, projects["id"], "Project Alpha")
    index_item = _item(client, alpha["id"], "index.md")

    content = client.get(f"/api/files/{index_item['id']}/content").json()
    saved = client.put(
        f"/api/files/{index_item['id']}/content",
        json={"content": "# Project Alpha\n\nA new trellis plan.\n", "base_version": content["version"]},
    )
    assert saved.status_code == 200, saved.text

    hits = client.get("/api/search", params={"q": "trellis"}).json()["results"]
    assert [hit["id"] for hit in hits] == [alpha["id"]], hits
    assert hits[0]["is_page"] is True


def test_the_index_file_addresses_its_folder_page(opened: dict) -> None:
    client = opened["client"]
    projects = _item(client, None, "Projects")
    alpha = _item(client, projects["id"], "Project Alpha")
    index_item = _item(client, alpha["id"], "index.md")

    body = client.get(f"/api/pages/{index_item['id']}")
    assert body.status_code == 200, body.text
    assert body.json()["page"]["item_id"] == alpha["id"]
    assert body.json()["page"]["is_folder_page"] is True

    patched = client.patch(f"/api/pages/{index_item['id']}", json={"title": "Alpha build"})
    assert patched.status_code == 200, patched.text
    assert patched.json()["page"]["title"] == "Alpha build"


def test_a_capitalised_index_md_is_still_the_folder_page(opened: dict) -> None:
    """macOS and Windows treat Index.md and index.md as one name."""

    client = opened["client"]
    root = opened["root"]
    (root / "Areas").mkdir()
    (root / "Areas" / "Index.md").write_text("# Areas\n\nA windbreak of poplars.\n", encoding="utf-8")
    client.post("/api/index/rebuild")

    hits = client.get("/api/search", params={"q": "windbreak"}).json()["results"]
    assert [hit["rel_path"] for hit in hits] == ["Areas"], hits
    assert hits[0]["is_page"] is True


def test_graph_is_capped_and_keeps_the_most_connected(opened: dict) -> None:
    client = opened["client"]
    root = opened["root"]
    (root / "Notes" / "Hub.md").write_text(
        "# Hub\n\n[Ideas](Ideas.md), [Programming](Programming.md)\n", encoding="utf-8"
    )
    client.post("/api/index/rebuild")

    body = client.get("/api/graph/overview", params={"limit": 10}).json()
    assert body["returned_nodes"] <= 10
    assert body["limit"] == 10
    titles = {node["title"] for node in body["nodes"]}
    assert "Hub" in titles and "Ideas" in titles
    hub = next(node for node in body["nodes"] if node["title"] == "Hub")
    assert hub["degree"] >= 2
    assert body["edges"]
    assert body["total_nodes"] >= body["returned_nodes"]
    assert isinstance(body["note"], str) and body["note"]
