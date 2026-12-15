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


# ---------------------------------------------------------------------------
# The guard
# ---------------------------------------------------------------------------
# A test run must never open a real Vault. Fono's Vault lives on the user's
# machine, and a fixture that pointed at it would leave test files there. This
# wraps the one function that opens a Vault and fails the run, loudly and before
# anything is written, if the path is outside the system temporary directory.
import os as _os
import tempfile as _tempfile

from app.services import vault_service as _vault_service


class RealVaultRefused(RuntimeError):
    """A test tried to open a Vault that is not temporary."""


@pytest.fixture(autouse=True)
def only_temporary_vaults(monkeypatch):
    temp_root = _os.path.realpath(_tempfile.gettempdir())
    if _os.environ.get("FONO_TEST_REAL_VAULT"):
        raise RealVaultRefused(
            "FONO_TEST_REAL_VAULT is set. Tests must never run against a real "
            "Vault; unset it and use a temporary directory."
        )

    original = _vault_service.VaultManager.open

    def guarded(self, raw_path):
        if raw_path:
            try:
                candidate = _vault_service.validate_vault_path(raw_path)
            except Exception:
                # An invalid path is the test's own business: let the real code
                # produce the error the test is checking for.
                return original(self, raw_path)
            resolved = _os.path.realpath(str(candidate))
            inside = resolved == temp_root or resolved.startswith(temp_root + _os.sep)
            if not inside:
                raise RealVaultRefused(
                    "A test tried to open a Vault outside the temporary "
                    f"directory: {resolved}. Point it at tmp_path instead."
                )
        return original(self, raw_path)

    monkeypatch.setattr(_vault_service.VaultManager, "open", guarded)
    return temp_root
