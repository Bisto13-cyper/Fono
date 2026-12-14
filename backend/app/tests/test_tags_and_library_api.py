"""Tags, favorites, recent items and templates."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.tests.conftest import find


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _item(client: TestClient, folder_id: str | None, name: str) -> dict:
    params = {"folder_id": folder_id} if folder_id else {}
    return find(client.get("/api/files", params=params).json()["items"], name)


def _notes(client: TestClient) -> dict:
    return _item(client, None, "Notes")


# ---------------------------------------------------------------------------
# tags
# ---------------------------------------------------------------------------
def test_tags_come_from_frontmatter(opened: dict) -> None:
    client = opened["client"]
    _write(
        opened["root"] / "Notes" / "Tagged.md",
        "---\ntags: [research, AI]\n---\n\n# Tagged\n",
    )
    client.post("/api/index/rebuild")

    body = client.get("/api/tags").json()
    names = {tag["name"]: tag["count"] for tag in body["tags"]}
    assert names["research"] == 1
    assert names["AI"] == 1


def test_add_and_remove_a_tag(opened: dict) -> None:
    client = opened["client"]
    ideas = _item(client, _notes(client)["id"], "Ideas.md")

    added = client.post(f"/api/items/{ideas['id']}/tags", json={"name": "#someday"})
    assert added.status_code == 200, added.text
    assert added.json()["tags"] == ["someday"]

    listed = client.get("/api/tags").json()["tags"]
    tag = next(entry for entry in listed if entry["name"] == "someday")
    assert tag["count"] == 1

    removed = client.delete(f"/api/items/{ideas['id']}/tags/{tag['id']}")
    assert removed.status_code == 200, removed.text
    assert removed.json()["tags"] == []


def test_tag_items_endpoint_lists_the_members(opened: dict) -> None:
    client = opened["client"]
    notes = _notes(client)
    ideas = _item(client, notes["id"], "Ideas.md")
    programming = _item(client, notes["id"], "Programming.md")
    client.post(f"/api/items/{ideas['id']}/tags", json={"name": "keep"})
    client.post(f"/api/items/{programming['id']}/tags", json={"name": "keep"})

    body = client.get("/api/tags/keep/items").json()
    assert body["tag"]["name"] == "keep"
    assert body["pagination"]["total"] == 2
    assert {entry["name"] for entry in body["items"]} == {"Ideas.md", "Programming.md"}


def test_empty_tag_name_is_refused(opened: dict) -> None:
    client = opened["client"]
    ideas = _item(client, _notes(client)["id"], "Ideas.md")
    response = client.post(f"/api/items/{ideas['id']}/tags", json={"name": "  "})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_tag"


def test_a_manual_tag_survives_a_rederive_of_the_file(opened: dict) -> None:
    client = opened["client"]
    notes = _notes(client)
    ideas = _item(client, notes["id"], "Ideas.md")
    client.post(f"/api/items/{ideas['id']}/tags", json={"name": "keep"})

    # Saving the file re-derives it from the frontmatter, which has no tags.
    content = client.get(f"/api/files/{ideas['id']}/content").json()
    saved = client.put(
        f"/api/files/{ideas['id']}/content",
        json={"content": "# Ideas\n\nEdited.\n", "base_version": content["version"]},
    )
    assert saved.status_code == 200, saved.text

    tags = client.get(f"/api/pages/{ideas['id']}").json()["tags"]
    assert "keep" in tags


# ---------------------------------------------------------------------------
# favorites
# ---------------------------------------------------------------------------
def test_favorite_round_trip(opened: dict) -> None:
    client = opened["client"]
    ideas = _item(client, _notes(client)["id"], "Ideas.md")

    added = client.post(f"/api/favorites/{ideas['id']}")
    assert added.status_code == 200, added.text
    assert added.json() == {"item_id": ideas["id"], "favorite": True}

    listed = client.get("/api/favorites").json()["items"]
    assert [entry["name"] for entry in listed] == ["Ideas.md"]

    page = client.get(f"/api/pages/{ideas['id']}").json()
    assert page["favorite"] is True
    assert page["favorited_at"]

    removed = client.delete(f"/api/favorites/{ideas['id']}")
    assert removed.json()["favorite"] is False
    assert client.get("/api/favorites").json()["items"] == []


def test_favoriting_twice_is_harmless(opened: dict) -> None:
    client = opened["client"]
    ideas = _item(client, _notes(client)["id"], "Ideas.md")
    client.post(f"/api/favorites/{ideas['id']}")
    client.post(f"/api/favorites/{ideas['id']}")
    assert len(client.get("/api/favorites").json()["items"]) == 1


# ---------------------------------------------------------------------------
# recent
# ---------------------------------------------------------------------------
def test_recent_items_are_ordered_by_opening(opened: dict) -> None:
    client = opened["client"]
    notes = _notes(client)
    ideas = _item(client, notes["id"], "Ideas.md")
    programming = _item(client, notes["id"], "Programming.md")

    client.post(f"/api/recent/{ideas['id']}")
    client.post(f"/api/recent/{programming['id']}")
    client.post(f"/api/recent/{ideas['id']}")

    listed = client.get("/api/recent").json()["items"]
    assert [entry["name"] for entry in listed] == ["Ideas.md", "Programming.md"]
    assert listed[0]["opened_at"]


# ---------------------------------------------------------------------------
# templates
# ---------------------------------------------------------------------------
def test_default_templates_exist(opened: dict) -> None:
    body = opened["client"].get("/api/templates").json()
    names = [template["name"] for template in body["templates"]]
    assert "meeting-notes" in names
    assert "daily-note" in names
    assert (opened["root"] / ".fono" / "templates" / "meeting-notes.md").exists()


def test_create_and_use_a_template(opened: dict) -> None:
    client = opened["client"]
    notes = _notes(client)

    created = client.post(
        "/api/templates",
        json={"name": "book-note", "body": "# {{title}}\n\nStarted {{date}}.\n"},
    )
    assert created.status_code == 201, created.text
    assert "book-note" in [entry["name"] for entry in created.json()["templates"]]

    used = client.post(
        "/api/templates/book-note/use",
        json={"file_name": "Dune.md", "folder_id": notes["id"]},
    )
    assert used.status_code == 201, used.text
    body = used.json()
    assert body["item"]["name"] == "Dune.md"

    content = client.get(f"/api/files/{body['item']['id']}/content").json()["content"]
    assert content.startswith("# Dune")
    assert "{{date}}" not in content
    assert "Started 20" in content


def test_using_a_missing_template_is_a_404(opened: dict) -> None:
    response = opened["client"].post(
        "/api/templates/nope.md/use", json={"file_name": "X.md"}
    )
    assert response.status_code == 404
