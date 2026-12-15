"""Backup, validation, restore and database recovery."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.tests.conftest import find


def _notes_item(client: TestClient, name: str) -> dict:
    notes = find(client.get("/api/files").json()["items"], "Notes")
    return find(client.get("/api/files", params={"folder_id": notes["id"]}).json()["items"], name)


def test_backup_holds_files_and_a_consistent_database(opened: dict, tmp_path: Path) -> None:
    client: TestClient = opened["client"]
    destination = tmp_path / "backup-1"

    response = client.post("/api/backups", json={"destination": str(destination)})
    assert response.status_code == 201, response.text
    body = response.json()

    assert (destination / "manifest.json").exists()
    assert (destination / "database.sqlite").exists()
    assert (destination / "vault" / "Notes" / "Ideas.md").exists()
    assert not (destination / "vault" / ".fono").exists()

    manifest = json.loads((destination / "manifest.json").read_text())
    assert manifest["files"] == body["manifest"]["files"]
    assert manifest["database"]["sha256"]
    assert manifest["schema_version"] == 4


def test_a_fresh_backup_validates(opened: dict, tmp_path: Path) -> None:
    client: TestClient = opened["client"]
    destination = tmp_path / "backup-2"
    client.post("/api/backups", json={"destination": str(destination)})

    report = client.post("/api/backups/validate", json={"path": str(destination)}).json()
    assert report["valid"] is True
    assert report["problems"] == []


def test_a_tampered_backup_is_refused(opened: dict, tmp_path: Path) -> None:
    client: TestClient = opened["client"]
    destination = tmp_path / "backup-3"
    client.post("/api/backups", json={"destination": str(destination)})

    database = destination / "database.sqlite"
    database.write_bytes(database.read_bytes()[:200])

    report = client.post("/api/backups/validate", json={"path": str(destination)}).json()
    assert report["valid"] is False
    assert any(
        "checksum" in problem or "read" in problem or "integrity" in problem
        for problem in report["problems"]
    )

    restore = client.post(
        "/api/backups/restore",
        json={"path": str(destination), "destination": str(tmp_path / "nope")},
    )
    assert restore.status_code == 400
    assert restore.json()["error"]["code"] == "backup_invalid"
    assert not (tmp_path / "nope").exists()


def test_restore_into_a_fresh_location_reopens_with_metadata(
    client: TestClient, opened: dict, tmp_path: Path
) -> None:
    ideas = _notes_item(client, "Ideas.md")
    patched = client.patch(f"/api/pages/{ideas['id']}", json={"title": "Idea garden"})
    assert patched.status_code == 200, patched.text

    backup = tmp_path / "backup-4"
    assert client.post("/api/backups", json={"destination": str(backup)}).status_code == 201

    restored = tmp_path / "restored-vault"
    response = client.post(
        "/api/backups/restore",
        json={"path": str(backup), "destination": str(restored)},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["files_restored"] >= 5
    assert body["database_restored"]
    assert (restored / "Notes" / "Ideas.md").read_text(encoding="utf-8").strip() == "# Ideas"

    # Open the restored folder as a Vault: the content and the manual title are there.
    opened_again = client.post("/api/vault/open", json={"path": str(restored)})
    assert opened_again.status_code == 200, opened_again.text

    hits = client.get("/api/search", params={"q": "ideas"}).json()["results"]
    assert hits, hits
    page = client.get(f"/api/pages/{hits[0]['id']}").json()
    assert page["page"]["title"] == "Idea garden"
    assert page["page"]["title_source"] == "manual"


def test_restoring_over_the_active_vault_needs_confirmation(
    client: TestClient, opened: dict, tmp_path: Path
) -> None:
    backup = tmp_path / "backup-5"
    client.post("/api/backups", json={"destination": str(backup)})

    refused = client.post(
        "/api/backups/restore",
        json={"path": str(backup), "destination": str(opened["root"])},
    )
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "restore_over_active_vault"

    confirmed = client.post(
        "/api/backups/restore",
        json={
            "path": str(backup),
            "destination": str(opened["root"]),
            "confirm_overwrite_active": True,
            "overwrite_destination": True,
        },
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["restored_over_active_vault"] is True


def test_restore_into_a_full_folder_needs_confirmation(
    client: TestClient, opened: dict, tmp_path: Path
) -> None:
    backup = tmp_path / "backup-6"
    client.post("/api/backups", json={"destination": str(backup)})
    busy = tmp_path / "busy"
    busy.mkdir()
    (busy / "something.txt").write_text("keep me", encoding="utf-8")

    refused = client.post(
        "/api/backups/restore", json={"path": str(backup), "destination": str(busy)}
    )
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "destination_not_empty"
    assert (busy / "something.txt").read_text(encoding="utf-8") == "keep me"


def test_backup_into_a_full_folder_is_refused(opened: dict, tmp_path: Path) -> None:
    client: TestClient = opened["client"]
    busy = tmp_path / "not-empty"
    busy.mkdir()
    (busy / "x.txt").write_text("x", encoding="utf-8")

    response = client.post("/api/backups", json={"destination": str(busy)})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "destination_not_empty"


def test_the_backup_list_shows_what_fono_made(opened: dict) -> None:
    client: TestClient = opened["client"]
    assert client.post("/api/backups", json={}).status_code == 201

    body = client.get("/api/backups").json()
    assert body["backups"]
    assert body["backups"][0]["valid"] is True
    assert body["backups"][0]["manifest"]["label"] == "manual"


def test_deleting_the_database_still_produces_a_working_index(
    client: TestClient, opened: dict
) -> None:
    """The filesystem is the source of truth: a lost database is not lost data."""

    root: Path = opened["root"]
    database = root / ".fono" / "database.sqlite"
    assert database.exists()
    database.unlink()

    response = client.post("/api/recovery/rebuild-database")
    assert response.status_code == 200, response.text

    reopened = client.post("/api/vault/open", json={"path": str(root)})
    assert reopened.status_code == 200, reopened.text
    scan = reopened.json()["scan"]
    assert scan["scanned"] >= 5

    hits = client.get("/api/search", params={"q": "programming"}).json()["results"]
    assert [hit["name"] for hit in hits] == ["Programming.md"]
    status = client.get("/api/index/status").json()
    assert status["items"] == status["fts_rows"]


def test_rebuild_database_moves_a_damaged_one_aside(opened: dict) -> None:
    client: TestClient = opened["client"]
    database = opened["root"] / ".fono" / "database.sqlite"
    database.write_bytes(b"this is not a database")

    response = client.post("/api/recovery/rebuild-database")
    assert response.status_code == 200, response.text
    assert response.json()["moved_aside"]

    reopened = client.post("/api/vault/open", json={"path": str(opened["root"])})
    assert reopened.status_code == 200, reopened.text
    assert client.get("/api/search", params={"q": "ideas"}).json()["results"]
