"""Attachment upload into a page's assets folder."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[2]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.tests.conftest import find, list_root  # noqa: E402


def _page(client: TestClient) -> dict:
    notes = find(list_root(client)["items"], "Notes")
    return find(
        client.get("/api/files", params={"folder_id": notes["id"]}).json()["items"],
        "Ideas.md",
    )


def test_upload_lands_in_assets_beside_the_page(opened: dict) -> None:
    client: TestClient = opened["client"]
    root: Path = opened["root"]
    page = _page(client)

    response = client.post(
        "/api/attachments",
        data={"page_id": page["id"]},
        files={"file": ("diagram.png", b"\x89PNG\r\n\x1a\nhello", "image/png")},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["markdown_path"] == "assets/diagram.png"
    assert body["markdown_snippet"] == "![diagram](assets/diagram.png)"
    assert body["created_assets_folder"] is True
    assert (root / "Notes" / "assets" / "diagram.png").read_bytes().startswith(b"\x89PNG")
    assert body["item"]["rel_path"] == "Notes/assets/diagram.png"


def test_upload_is_visible_in_the_listing(opened: dict) -> None:
    client: TestClient = opened["client"]
    page = _page(client)
    client.post(
        "/api/attachments",
        data={"page_id": page["id"]},
        files={"file": ("diagram.png", b"png", "image/png")},
    )
    notes = find(list_root(client)["items"], "Notes")
    assets = find(
        client.get("/api/files", params={"folder_id": notes["id"]}).json()["items"],
        "assets",
    )
    names = [
        item["name"]
        for item in client.get("/api/files", params={"folder_id": assets["id"]}).json()[
            "items"
        ]
    ]
    assert names == ["diagram.png"]


def test_second_upload_gets_a_unique_name(opened: dict) -> None:
    client: TestClient = opened["client"]
    page = _page(client)
    first = client.post(
        "/api/attachments",
        data={"page_id": page["id"]},
        files={"file": ("diagram.png", b"one", "image/png")},
    ).json()
    second = client.post(
        "/api/attachments",
        data={"page_id": page["id"]},
        files={"file": ("diagram.png", b"two", "image/png")},
    ).json()
    assert first["markdown_path"] == "assets/diagram.png"
    assert second["markdown_path"] == "assets/diagram (copy).png"
    assert second["created_assets_folder"] is False


def test_upload_can_rename(opened: dict) -> None:
    client: TestClient = opened["client"]
    page = _page(client)
    body = client.post(
        "/api/attachments",
        data={"page_id": page["id"], "name": "Cover.png"},
        files={"file": ("whatever.png", b"x", "image/png")},
    ).json()
    assert body["markdown_path"] == "assets/Cover.png"


@pytest.mark.parametrize("bad", ["../../evil.png", "..\\..\\evil.png", "a/b.png"])
def test_upload_refuses_a_traversing_name(opened: dict, bad: str) -> None:
    client: TestClient = opened["client"]
    root: Path = opened["root"]
    page = _page(client)
    response = client.post(
        "/api/attachments",
        data={"page_id": page["id"]},
        files={"file": (bad, b"x", "image/png")},
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_name"
    assert not (root.parent / "evil.png").exists()


def test_upload_to_a_folder_backed_page(opened: dict) -> None:
    client: TestClient = opened["client"]
    root: Path = opened["root"]
    projects = find(list_root(client)["items"], "Projects")
    alpha = find(
        client.get("/api/files", params={"folder_id": projects["id"]}).json()["items"],
        "Project Alpha",
    )
    response = client.post(
        "/api/attachments",
        data={"page_id": alpha["id"]},
        files={"file": ("sketch.png", b"png", "image/png")},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["markdown_path"] == "assets/sketch.png"
    assert (root / "Projects" / "Project Alpha" / "assets" / "sketch.png").exists()
    assert body["item"]["rel_path"] == "Projects/Project Alpha/assets/sketch.png"


def test_empty_upload_is_refused(opened: dict) -> None:
    client: TestClient = opened["client"]
    page = _page(client)
    response = client.post(
        "/api/attachments",
        data={"page_id": page["id"]},
        files={"file": ("empty.png", b"", "image/png")},
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "empty_upload"


def test_upload_size_limit(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path / "data", max_upload_bytes=1024, scan_on_open=True
    )
    app = create_app(settings)
    vault = tmp_path / "Vault"
    vault.mkdir()
    (vault / "page.md").write_text("# Page\n", encoding="utf-8")
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        client.post("/api/vault/open", json={"path": str(vault)})
        page = client.get("/api/files").json()["items"][0]
        response = client.post(
            "/api/attachments",
            data={"page_id": page["id"]},
            files={"file": ("big.bin", b"x" * 5000, "application/octet-stream")},
        )
        assert response.status_code == 413
        assert response.json()["error"]["code"] == "file_too_large"
        assert not (vault / "assets" / "big.bin").exists()


def test_upload_to_unknown_page_is_404(opened: dict) -> None:
    response = opened["client"].post(
        "/api/attachments",
        data={"page_id": "missing"},
        files={"file": ("x.png", b"x", "image/png")},
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "item_not_found"
