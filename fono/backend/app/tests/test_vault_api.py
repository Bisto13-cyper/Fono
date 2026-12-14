"""Vault selection and validation over the HTTP API."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[2]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))


def test_health_without_vault(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["vault_configured"] is False
    assert body["database_ok"] is True


def test_vault_is_not_configured_at_start(client: TestClient) -> None:
    response = client.get("/api/vault")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "vault_not_configured"


def test_open_missing_path_is_refused(client: TestClient, tmp_path: Path) -> None:
    response = client.post("/api/vault/open", json={"path": str(tmp_path / "nope")})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "vault_path_missing"


def test_open_relative_path_is_refused(client: TestClient) -> None:
    response = client.post("/api/vault/open", json={"path": "relative/folder"})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "vault_path_not_absolute"


def test_open_file_is_refused(client: TestClient, tmp_path: Path) -> None:
    target = tmp_path / "a-file.txt"
    target.write_text("x", encoding="utf-8")
    response = client.post("/api/vault/open", json={"path": str(target)})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "vault_path_not_directory"


@pytest.mark.skipif(
    sys.platform == "win32", reason="POSIX permissions are needed for this check"
)
def test_open_read_only_folder_is_refused(client: TestClient, tmp_path: Path) -> None:
    locked = tmp_path / "locked"
    locked.mkdir()
    os.chmod(locked, 0o500)
    try:
        response = client.post("/api/vault/open", json={"path": str(locked)})
    finally:
        os.chmod(locked, 0o700)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "vault_path_not_writable"


def test_open_empty_path_is_refused(client: TestClient) -> None:
    response = client.post("/api/vault/open", json={"path": "   "})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "vault_path_required"


def test_open_vault_creates_support_folder_and_scans(opened: dict) -> None:
    client: TestClient = opened["client"]
    root: Path = opened["root"]

    assert (root / ".fono" / "database.sqlite").exists()
    assert (root / ".fono" / "trash").is_dir()
    config = json.loads((root / ".fono" / "config.json").read_text(encoding="utf-8"))
    assert config["vault_id"] == opened["vault"]["id"]

    scan = client.post("/api/vault/open", json={"path": str(root)}).json()["scan"]
    assert scan["scanned"] >= 9
    assert scan["errors"] == []


def test_vault_is_remembered_and_reopened_with_same_id(opened: dict) -> None:
    client: TestClient = opened["client"]
    root: Path = opened["root"]

    first = client.get("/api/vault").json()
    assert first["id"] == opened["vault"]["id"]
    assert first["root_path"] == str(root.resolve())

    again = client.post("/api/vault/open", json={"path": str(root)}).json()
    assert again["vault"]["id"] == first["id"]


def test_health_reports_open_vault(opened: dict) -> None:
    client: TestClient = opened["client"]
    body = client.get("/api/health").json()
    assert body["vault_configured"] is True
    assert body["database_ok"] is True
    assert body["schema_version"] == 3


def test_close_forgets_the_vault(opened: dict) -> None:
    client: TestClient = opened["client"]
    closed = client.post("/api/vault/close")
    assert closed.status_code == 200
    assert closed.json()["closed"] is True
    assert client.get("/api/vault").status_code == 404


def test_unavailable_vault_is_reported(client: TestClient, vault_dir: Path) -> None:
    assert client.post("/api/vault/open", json={"path": str(vault_dir)}).status_code == 200
    import shutil

    shutil.rmtree(vault_dir)
    response = client.get("/api/files")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "vault_unavailable"
