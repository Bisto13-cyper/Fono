"""Rebuild path: the index is disposable, the files are the truth."""

from __future__ import annotations

import time
from pathlib import Path

from fastapi.testclient import TestClient

from app.tests.conftest import find


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _bulk_vault(root: Path, count: int) -> int:
    """Write `count` markdown files, each with a unique word and a shared one."""

    words = []
    for index in range(count):
        word = f"needle{index:03d}"
        words.append(word)
        folder = root / f"Section {index // 20}"
        _write(
            folder / f"Note {index:03d}.md",
            f"---\ntags: [batch, group{index % 5}]\n---\n\n"
            f"# Note {index:03d}\n\nThis page mentions {word} and the shared word lantern.\n",
        )
    return len(words)


def _search(client: TestClient, q: str, **params) -> dict:
    response = client.get("/api/search", params={"q": q, **params})
    assert response.status_code == 200, response.text
    return response.json()


def test_index_status_counts_everything(opened: dict) -> None:
    body = opened["client"].get("/api/index/status").json()
    assert body["items"] >= 8
    assert body["fts_rows"] == body["items"]
    assert body["pages"] >= 3
    assert body["tags"] >= 0
    assert body["watcher"]["mode"] == "poll"
    assert body["schema_version"] == 3


def test_rebuild_after_a_wiped_index_matches_a_fresh_scan(opened: dict) -> None:
    client = opened["client"]
    root = opened["root"]
    _bulk_vault(root, 40)
    client.post("/api/index/rebuild")

    before = _search(client, "lantern", page_size=100)
    before_ids = sorted(hit["id"] for hit in before["results"])
    assert before["pagination"]["total"] == 40

    # Simulate a damaged index: every derived row disappears.
    import sqlite3

    from app.core.paths import VaultRoot

    conn = sqlite3.connect(VaultRoot(root).db_path)
    with conn:
        conn.execute("DELETE FROM items_fts")
        conn.execute("DELETE FROM links")
        conn.execute("DELETE FROM pages")
        conn.execute("DELETE FROM item_tags")
        conn.execute("DELETE FROM tags")
    conn.close()

    assert _search(client, "lantern")["pagination"]["total"] == 0

    rebuilt = client.post("/api/index/rebuild")
    assert rebuilt.status_code == 200, rebuilt.text
    body = rebuilt.json()
    assert body["derived"]["fts_rows"] == body["index"]["items"]

    after = _search(client, "lantern", page_size=100)
    after_ids = sorted(hit["id"] for hit in after["results"])
    assert after_ids == before_ids
    assert after["pagination"]["total"] == 40

    # And the tag filter behaves the same as before the wipe.
    tagged = _search(client, "lantern", tag="group3", page_size=100)
    assert tagged["pagination"]["total"] == 8


def test_rebuild_is_idempotent(opened: dict) -> None:
    client = opened["client"]
    _bulk_vault(opened["root"], 12)
    first = client.post("/api/index/rebuild").json()
    second = client.post("/api/index/rebuild").json()
    assert first["derived"]["fts_rows"] == second["derived"]["fts_rows"]
    assert first["derived"]["pages"] == second["derived"]["pages"]
    assert first["derived"]["links"] == second["derived"]["links"]
    assert first["derived"]["tags"] == second["derived"]["tags"]


def test_a_save_updates_the_index_without_a_rescan(opened: dict, monkeypatch) -> None:
    client = opened["client"]
    notes = find(client.get("/api/files").json()["items"], "Notes")
    ideas = find(client.get("/api/files", params={"folder_id": notes["id"]}).json()["items"], "Ideas.md")

    def explode(*args, **kwargs):
        raise AssertionError("saving must not trigger a full scan")

    monkeypatch.setattr("app.services.index_service.reconcile", explode)
    monkeypatch.setattr("app.services.index_service.index_subtree_in_transaction", explode)

    assert _search(client, "kettle")["results"] == []
    content = client.get(f"/api/files/{ideas['id']}/content").json()
    saved = client.put(
        f"/api/files/{ideas['id']}/content",
        json={"content": "# Ideas\n\nThe kettle is on.\n", "base_version": content["version"]},
    )
    assert saved.status_code == 200, saved.text

    hits = _search(client, "kettle")["results"]
    assert [hit["name"] for hit in hits] == ["Ideas.md"]


def test_deleting_a_file_removes_it_from_the_index(opened: dict) -> None:
    client = opened["client"]
    notes = find(client.get("/api/files").json()["items"], "Notes")
    ideas = find(client.get("/api/files", params={"folder_id": notes["id"]}).json()["items"], "Ideas.md")

    content = client.get(f"/api/files/{ideas['id']}/content").json()
    client.put(
        f"/api/files/{ideas['id']}/content",
        json={"content": "# Ideas\n\ntambourine\n", "base_version": content["version"]},
    )
    assert _search(client, "tambourine")["results"]

    trashed = client.delete(f"/api/items/{ideas['id']}")
    assert trashed.status_code == 200, trashed.text
    assert _search(client, "tambourine")["results"] == []


def test_renaming_a_page_keeps_it_searchable(opened: dict) -> None:
    client = opened["client"]
    notes = find(client.get("/api/files").json()["items"], "Notes")
    ideas = find(client.get("/api/files", params={"folder_id": notes["id"]}).json()["items"], "Ideas.md")

    response = client.patch(f"/api/items/{ideas['id']}", json={"name": "Sparks.md"})
    assert response.status_code == 200, response.text

    hits = _search(client, "sparks")["results"]
    assert [hit["rel_path"] for hit in hits] == ["Notes/Sparks.md"]


def test_five_hundred_files_index_and_search(opened: dict) -> None:
    """The size the plan calls for, with the timings recorded."""

    client = opened["client"]
    count = 500
    started = time.perf_counter()
    _bulk_vault(opened["root"], count)
    write_ms = int((time.perf_counter() - started) * 1000)

    started = time.perf_counter()
    rebuild = client.post("/api/index/rebuild").json()
    rebuild_ms = int((time.perf_counter() - started) * 1000)

    started = time.perf_counter()
    body = _search(client, "lantern", page_size=25)
    search_ms = int((time.perf_counter() - started) * 1000)

    assert body["pagination"]["total"] == count
    assert len(body["results"]) == 25
    assert body["results"][0]["snippet"]
    assert rebuild["index"]["fts_rows"] == rebuild["index"]["items"]
    assert rebuild_ms < 60_000, rebuild_ms
    assert search_ms < 2_000, search_ms
    print(
        f"\n500 files: wrote in {write_ms} ms, rebuild in {rebuild_ms} ms, "
        f"search in {search_ms} ms"
    )


def test_reopening_a_vault_does_not_rederive_everything(client, opened: dict) -> None:
    """The second open must find a complete index and do no derivation."""

    from app.services import organize_service

    client.post("/api/vault/close")
    calls = {"derived": 0}
    original = organize_service._derive

    def counting(*args, **kwargs):
        calls["derived"] += 1
        return original(*args, **kwargs)

    organize_service._derive = counting
    try:
        reopened = client.post("/api/vault/open", json={"path": str(opened["root"])})
    finally:
        organize_service._derive = original

    assert reopened.status_code == 200, reopened.text
    assert reopened.json()["scan"]["added"] == 0
    assert calls["derived"] == 0
