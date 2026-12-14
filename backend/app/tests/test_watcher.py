"""The watcher: changes made outside Fono, and the conflict they can cause."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Iterator

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


@pytest.fixture()
def watched(tmp_path: Path) -> Iterator[dict]:
    """A Vault opened by a server whose watcher is on."""

    settings = Settings(
        data_dir=tmp_path / "fono-data",
        trash_retention_days=30,
        scan_on_open=True,
        watch_enabled=True,
        watch_interval_seconds=1.0,
    )
    app = create_app(settings)
    root = tmp_path / "WatchedVault"
    root.mkdir()
    (root / "Notes").mkdir()
    (root / "Notes" / "Seed.md").write_text("# Seed\n\nwatcher seed text\n", encoding="utf-8")

    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        opened = client.post("/api/vault/open", json={"path": str(root)})
        assert opened.status_code == 200, opened.text
        try:
            yield {"client": client, "root": root, "app": app, "settings": settings}
        finally:
            app.state.vault_manager.close()


def _tick(client: TestClient) -> dict:
    response = client.post("/api/watcher/tick")
    assert response.status_code == 200, response.text
    return response.json()


def _search(client: TestClient, q: str) -> list:
    response = client.get("/api/search", params={"q": q})
    assert response.status_code == 200, response.text
    return response.json()["results"]


def test_watcher_is_running_after_open(watched: dict) -> None:
    body = watched["client"].get("/api/watcher").json()
    assert body["running"] is True
    assert body["mode"] == "poll"
    assert body["interval_seconds"] == 1.0
    assert body["files_watched"] >= 1
    assert body["files_watched"] >= 2


def test_new_file_outside_the_app_is_indexed(watched: dict) -> None:
    root: Path = watched["root"]
    client: TestClient = watched["client"]
    assert _search(client, "banjo") == []

    (root / "Notes" / "Outside.md").write_text(
        "# Outside\n\nThe banjo arrived on Tuesday.\n", encoding="utf-8"
    )
    tick = _tick(client)

    assert tick["changes"]["added"] >= 1, tick
    hits = _search(client, "banjo")
    assert [hit["name"] for hit in hits] == ["Outside.md"]
    assert "banjo" in hits[0]["snippet"].lower()

    notes = next(
        item for item in client.get("/api/files").json()["items"] if item["name"] == "Notes"
    )
    inside = client.get("/api/files", params={"folder_id": notes["id"]}).json()
    assert "Outside.md" in [item["name"] for item in inside["items"]]


def test_edited_file_outside_the_app_is_reindexed(watched: dict) -> None:
    root: Path = watched["root"]
    client: TestClient = watched["client"]
    target = root / "Notes" / "Seed.md"
    assert _search(client, "accordion") == []

    target.write_text("# Seed\n\nAn accordion in the hallway.\n", encoding="utf-8")
    tick = _tick(client)

    assert tick["changes"]["changed"] >= 1, tick
    assert [hit["name"] for hit in _search(client, "accordion")] == ["Seed.md"]
    assert _search(client, "watcher") == []


def test_deleted_file_outside_the_app_leaves_the_index(watched: dict) -> None:
    root: Path = watched["root"]
    client: TestClient = watched["client"]
    doomed = root / "Notes" / "Doomed.md"
    doomed.write_text("# Doomed\n\nxylophone\n", encoding="utf-8")
    _tick(client)
    assert _search(client, "xylophone")

    doomed.unlink()
    tick = _tick(client)

    assert tick["changes"]["removed"] >= 1, tick
    assert _search(client, "xylophone") == []
    notes = next(
        item for item in client.get("/api/files").json()["items"] if item["name"] == "Notes"
    )
    inside = client.get("/api/files", params={"folder_id": notes["id"]}).json()
    assert "Doomed.md" not in [item["name"] for item in inside["items"]]


def test_a_quiet_tick_reports_nothing(watched: dict) -> None:
    client: TestClient = watched["client"]
    _tick(client)
    second = _tick(client)
    changes = second["changes"]
    assert (changes["added"], changes["changed"], changes["removed"]) == (0, 0, 0), second


def test_editing_while_open_is_reported_as_a_conflict(watched: dict) -> None:
    """The file changes on disk while the editor holds an older version."""

    root: Path = watched["root"]
    client: TestClient = watched["client"]
    target = root / "Notes" / "Seed.md"

    notes = next(
        item for item in client.get("/api/files").json()["items"] if item["name"] == "Notes"
    )
    listing = client.get("/api/files", params={"folder_id": notes["id"]}).json()
    item = next(entry for entry in listing["items"] if entry["name"] == "Seed.md")
    opened = client.get(f"/api/files/{item['id']}/content").json()
    base_version = opened["version"]

    # Somebody else writes the file: the watcher sees it.
    time.sleep(0.01)
    target.write_text("# Seed\n\nChanged elsewhere.\n", encoding="utf-8")
    _tick(client)

    response = client.put(
        f"/api/files/{item['id']}/content",
        json={"content": "# Seed\n\nMy editor text.\n", "base_version": base_version},
    )
    assert response.status_code == 409, response.text
    body = response.json()
    assert body["error"]["code"] == "content_conflict"

    forced = client.put(
        f"/api/files/{item['id']}/content",
        json={
            "content": "# Seed\n\nMy editor text.\n",
            "base_version": base_version,
            "force": True,
        },
    )
    assert forced.status_code == 200, forced.text
    assert [hit["name"] for hit in _search(client, "editor")] == ["Seed.md"]


def test_the_poller_picks_changes_up_on_its_own(watched: dict) -> None:
    """Without calling the tick endpoint, the interval alone must catch it."""

    root: Path = watched["root"]
    client: TestClient = watched["client"]
    (root / "Notes" / "Poller.md").write_text(
        "# Poller\n\nmarimba on the porch\n", encoding="utf-8"
    )

    deadline = time.time() + 8
    hits: list = []
    while time.time() < deadline:
        hits = _search(client, "marimba")
        if hits:
            break
        time.sleep(0.25)

    assert [hit["name"] for hit in hits] == ["Poller.md"]
    status = client.get("/api/watcher").json()
    assert status["changes_applied"] >= 1


def test_new_folder_outside_the_app_becomes_a_page(watched: dict) -> None:
    root: Path = watched["root"]
    client: TestClient = watched["client"]
    folder = root / "Garden"
    folder.mkdir()
    (folder / "index.md").write_text("# Garden\n\nbeetroot and chard\n", encoding="utf-8")

    _tick(client)

    hits = _search(client, "beetroot")
    # One hit: the folder is the page and carries the text; `index.md` is the
    # file it lives in and stays findable by its name.
    assert [hit["rel_path"] for hit in hits] == ["Garden"]
    assert hits[0]["is_page"] is True

    page = client.get(f"/api/pages/{hits[0]['id']}").json()
    assert page["page"]["is_folder_page"] is True
    assert page["page"]["title"] == "Garden"
    assert page["page"]["index_item_id"]

    by_name = _search(client, "index.md")
    assert [hit["rel_path"] for hit in by_name] == ["Garden/index.md"]
