"""Test fixtures: an isolated data directory and a real Vault folder."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Iterator

import pytest
from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[2]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402


@pytest.fixture()
def settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path / "fono-data",
        default_page_size=50,
        max_page_size=500,
        trash_retention_days=30,
        scan_on_open=True,
        # Tests drive the watcher explicitly through /api/watcher/tick.
        watch_enabled=False,
    )


@pytest.fixture()
def client(settings: Settings) -> Iterator[TestClient]:
    app = create_app(settings)
    # A local Host header, exactly like the real browser hitting 127.0.0.1.
    with TestClient(app, base_url="http://127.0.0.1:8000") as test_client:
        yield test_client


def _write(path: Path, text: str = "x") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture()
def vault_dir(tmp_path: Path) -> Path:
    """A small Vault that looks like the layout in the specification."""

    root = tmp_path / "MyVault"
    root.mkdir()
    _write(root / "Home" / "Welcome.md", "# Welcome\n")
    _write(root / "Home" / "Dashboard.html", "<h1>Dash</h1>\n")
    _write(root / "Notes" / "Programming.md", "# Programming\n")
    _write(root / "Notes" / "Ideas.md", "# Ideas\n")
    _write(root / "Projects" / "Project Alpha" / "index.md", "# Project Alpha\n")
    _write(root / "Projects" / "Project Alpha" / "plan.md", "# Plan\n")
    (root / "Projects" / "Project Alpha" / "assets").mkdir(parents=True, exist_ok=True)
    (root / "Projects" / "Project Alpha" / "assets" / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    _write(root / "Tables" / "Reading List.csv", "title,author\nDune,Herbert\n")
    return root


@pytest.fixture()
def opened(client: TestClient, vault_dir: Path) -> dict:
    response = client.post("/api/vault/open", json={"path": str(vault_dir)})
    assert response.status_code == 200, response.text
    return {"client": client, "root": vault_dir, "vault": response.json()["vault"]}


def list_root(client: TestClient) -> dict:
    response = client.get("/api/files")
    assert response.status_code == 200, response.text
    return response.json()


def find(items: list, name: str) -> dict:
    for item in items:
        if item["name"] == name:
            return item
    raise AssertionError(f"{name!r} not in {[item['name'] for item in items]}")
