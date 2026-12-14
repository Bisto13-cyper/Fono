"""Content reading, saving, version conflicts and serving."""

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


def _ideas(client: TestClient) -> dict:
    notes = find(list_root(client)["items"], "Notes")
    return find(
        client.get("/api/files", params={"folder_id": notes["id"]}).json()["items"],
        "Ideas.md",
    )


def test_read_markdown_content(opened: dict) -> None:
    client: TestClient = opened["client"]
    ideas = _ideas(client)

    body = client.get(f"/api/files/{ideas['id']}/content").json()
    assert body["content"] == "# Ideas\n"
    assert body["is_text"] is True
    assert body["editable"] is True
    assert body["encoding"] == "utf-8"
    assert body["line_ending"] == "lf"
    assert body["had_bom"] is False
    assert len(body["version"]) == 64
    assert body["item"]["rel_path"] == "Notes/Ideas.md"


def test_save_writes_bytes_and_bumps_version(opened: dict) -> None:
    client: TestClient = opened["client"]
    root: Path = opened["root"]
    ideas = _ideas(client)
    first = client.get(f"/api/files/{ideas['id']}/content").json()

    saved = client.put(
        f"/api/files/{ideas['id']}/content",
        json={"content": "# Ideas\n\n- one\n- two\n", "base_version": first["version"]},
    )
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["version"] != first["version"]
    assert body["size_bytes"] == len("# Ideas\n\n- one\n- two\n")
    assert (
        root / "Notes" / "Ideas.md"
    ).read_text(encoding="utf-8") == "# Ideas\n\n- one\n- two\n"

    again = client.get(f"/api/files/{ideas['id']}/content").json()
    assert again["content"] == "# Ideas\n\n- one\n- two\n"
    assert again["version"] == body["version"]


def test_save_updates_index_metadata(opened: dict) -> None:
    client: TestClient = opened["client"]
    ideas = _ideas(client)
    version = client.get(f"/api/files/{ideas['id']}/content").json()["version"]
    client.put(
        f"/api/files/{ideas['id']}/content",
        json={"content": "x" * 300, "base_version": version},
    )
    item = client.get(f"/api/files/{ideas['id']}").json()
    assert item["size_bytes"] == 300


def test_stale_version_is_refused(opened: dict) -> None:
    client: TestClient = opened["client"]
    root: Path = opened["root"]
    ideas = _ideas(client)
    version = client.get(f"/api/files/{ideas['id']}/content").json()["version"]

    # Someone else changes the file underneath the editor.
    (root / "Notes" / "Ideas.md").write_text("# Changed outside Fono\n", encoding="utf-8")

    response = client.put(
        f"/api/files/{ideas['id']}/content",
        json={"content": "# My version\n", "base_version": version},
    )
    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "content_conflict"
    assert error["details"]["your_version"] == version
    assert error["details"]["current_version"] != version
    assert (
        root / "Notes" / "Ideas.md"
    ).read_text(encoding="utf-8") == "# Changed outside Fono\n"


def test_force_overwrites_after_conflict(opened: dict) -> None:
    client: TestClient = opened["client"]
    root: Path = opened["root"]
    ideas = _ideas(client)
    version = client.get(f"/api/files/{ideas['id']}/content").json()["version"]
    (root / "Notes" / "Ideas.md").write_text("theirs\n", encoding="utf-8")

    response = client.put(
        f"/api/files/{ideas['id']}/content",
        json={"content": "mine\n", "base_version": version, "force": True},
    )
    assert response.status_code == 200
    assert (root / "Notes" / "Ideas.md").read_text(encoding="utf-8") == "mine\n"


def test_save_requires_a_base_version(opened: dict) -> None:
    client: TestClient = opened["client"]
    ideas = _ideas(client)
    response = client.put(
        f"/api/files/{ideas['id']}/content", json={"content": "no version\n"}
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "base_version_required"


def test_version_endpoint_notices_external_change(opened: dict) -> None:
    client: TestClient = opened["client"]
    root: Path = opened["root"]
    ideas = _ideas(client)
    before = client.get(f"/api/files/{ideas['id']}/version").json()

    (root / "Notes" / "Ideas.md").write_text("# Touched\n", encoding="utf-8")
    after = client.get(f"/api/files/{ideas['id']}/version").json()
    assert after["version"] != before["version"]
    assert after["size_bytes"] == len("# Touched\n")


def test_crlf_and_bom_are_preserved(opened: dict) -> None:
    client: TestClient = opened["client"]
    root: Path = opened["root"]
    target = root / "Notes" / "Windows.md"
    target.write_bytes(b"\xef\xbb\xbf# One\r\n\r\nTwo\r\n")
    client.post("/api/index/rescan")

    notes = find(list_root(client)["items"], "Notes")
    windows = find(
        client.get("/api/files", params={"folder_id": notes["id"]}).json()["items"],
        "Windows.md",
    )
    body = client.get(f"/api/files/{windows['id']}/content").json()
    assert body["line_ending"] == "crlf"
    assert body["had_bom"] is True
    assert body["content"] == "# One\n\nTwo\n"

    saved = client.put(
        f"/api/files/{windows['id']}/content",
        json={"content": "# One\n\nTwo\n\nThree\n", "base_version": body["version"]},
    )
    assert saved.status_code == 200
    raw = target.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    assert b"\r\n" in raw
    assert raw.decode("utf-8-sig") == "# One\r\n\r\nTwo\r\n\r\nThree\r\n"


def test_non_utf8_file_is_refused(opened: dict) -> None:
    client: TestClient = opened["client"]
    root: Path = opened["root"]
    target = root / "Notes" / "Legacy.md"
    target.write_bytes(b"# Caf\xe9\n")
    client.post("/api/index/rescan")

    notes = find(list_root(client)["items"], "Notes")
    legacy = find(
        client.get("/api/files", params={"folder_id": notes["id"]}).json()["items"],
        "Legacy.md",
    )
    response = client.get(f"/api/files/{legacy['id']}/content")
    assert response.status_code == 415
    assert response.json()["error"]["code"] == "unsupported_encoding"
    assert target.read_bytes() == b"# Caf\xe9\n"


def test_binary_file_has_no_content_and_cannot_be_saved(opened: dict) -> None:
    client: TestClient = opened["client"]
    projects = find(list_root(client)["items"], "Projects")
    alpha = find(
        client.get("/api/files", params={"folder_id": projects["id"]}).json()["items"],
        "Project Alpha",
    )
    assets = find(
        client.get("/api/files", params={"folder_id": alpha["id"]}).json()["items"],
        "assets",
    )
    logo = find(
        client.get("/api/files", params={"folder_id": assets["id"]}).json()["items"],
        "logo.png",
    )

    body = client.get(f"/api/files/{logo['id']}/content").json()
    assert body["is_text"] is False
    assert body["editable"] is False
    assert body.get("content") is None
    assert "previewed" in body["reason"]

    response = client.put(
        f"/api/files/{logo['id']}/content", json={"content": "x", "force": True}
    )
    assert response.status_code == 415
    assert response.json()["error"]["code"] == "not_editable"


def test_folder_has_no_content(opened: dict) -> None:
    client: TestClient = opened["client"]
    notes = find(list_root(client)["items"], "Notes")
    response = client.get(f"/api/files/{notes['id']}/content")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "not_a_file"


def test_raw_image_is_inline_and_html_is_a_download(opened: dict) -> None:
    client: TestClient = opened["client"]
    root: Path = opened["root"]
    home = find(list_root(client)["items"], "Home")
    dashboard = find(
        client.get("/api/files", params={"folder_id": home["id"]}).json()["items"],
        "Dashboard.html",
    )

    html = client.get(f"/api/files/{dashboard['id']}/raw")
    assert html.status_code == 200
    assert html.headers["content-disposition"].startswith("attachment")
    assert "sandbox" in html.headers["content-security-policy"]
    assert html.headers["x-content-type-options"] == "nosniff"

    (root / "Home" / "shot.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    client.post("/api/index/rescan")
    shot = find(
        client.get("/api/files", params={"folder_id": home["id"]}).json()["items"],
        "shot.png",
    )
    image = client.get(f"/api/files/{shot['id']}/raw")
    assert image.headers["content-type"] == "image/png"
    assert image.headers["content-disposition"].startswith("inline")
    assert image.content.startswith(b"\x89PNG")


def test_asset_endpoint_resolves_inside_the_page_folder(opened: dict) -> None:
    client: TestClient = opened["client"]
    projects = find(list_root(client)["items"], "Projects")
    alpha = find(
        client.get("/api/files", params={"folder_id": projects["id"]}).json()["items"],
        "Project Alpha",
    )
    page = find(
        client.get("/api/files", params={"folder_id": alpha["id"]}).json()["items"],
        "index.md",
    )

    response = client.get(
        f"/api/files/{page['id']}/asset", params={"path": "assets/logo.png"}
    )
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"


@pytest.mark.parametrize("bad", ["../../etc/passwd", "../../../etc/passwd", "/etc/passwd"])
def test_asset_endpoint_refuses_traversal(opened: dict, bad: str) -> None:
    client: TestClient = opened["client"]
    projects = find(list_root(client)["items"], "Projects")
    alpha = find(
        client.get("/api/files", params={"folder_id": projects["id"]}).json()["items"],
        "Project Alpha",
    )
    page = find(
        client.get("/api/files", params={"folder_id": alpha["id"]}).json()["items"],
        "index.md",
    )
    response = client.get(f"/api/files/{page['id']}/asset", params={"path": bad})
    assert response.status_code == 400
    assert response.json()["error"]["code"] in {"path_traversal", "absolute_path"}


def test_asset_endpoint_404_for_missing_file(opened: dict) -> None:
    client: TestClient = opened["client"]
    ideas = _ideas(client)
    response = client.get(
        f"/api/files/{ideas['id']}/asset", params={"path": "assets/nope.png"}
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "asset_not_found"


def test_csv_round_trip_keeps_quoted_fields(opened: dict) -> None:
    client: TestClient = opened["client"]
    root: Path = opened["root"]
    tables = find(list_root(client)["items"], "Tables")
    csv_item = find(
        client.get("/api/files", params={"folder_id": tables["id"]}).json()["items"],
        "Reading List.csv",
    )
    text = 'title,note\n"Dune, part one","line one\nline two"\n'
    version = client.get(f"/api/files/{csv_item['id']}/content").json()["version"]

    saved = client.put(
        f"/api/files/{csv_item['id']}/content",
        json={"content": text, "base_version": version},
    )
    assert saved.status_code == 200
    assert (root / "Tables" / "Reading List.csv").read_text(encoding="utf-8") == text
    assert client.get(f"/api/files/{csv_item['id']}/content").json()["content"] == text


def test_save_leaves_no_temp_files(opened: dict) -> None:
    client: TestClient = opened["client"]
    root: Path = opened["root"]
    ideas = _ideas(client)
    version = client.get(f"/api/files/{ideas['id']}/content").json()["version"]
    client.put(
        f"/api/files/{ideas['id']}/content",
        json={"content": "clean\n", "base_version": version},
    )
    leftovers = list((root / ".fono" / "cache" / "tmp").glob("*"))
    assert leftovers == []


def test_edit_size_limit(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path / "data",
        max_edit_bytes=1024,
        max_upload_bytes=2048,
        scan_on_open=True,
    )
    app = create_app(settings)
    vault = tmp_path / "Vault"
    vault.mkdir()
    (vault / "big.md").write_text("a" * 4000, encoding="utf-8")
    (vault / "small.md").write_text("ok\n", encoding="utf-8")

    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        assert client.post("/api/vault/open", json={"path": str(vault)}).status_code == 200
        items = {item["name"]: item for item in client.get("/api/files").json()["items"]}

        big = client.get(f"/api/files/{items['big.md']['id']}/content").json()
        assert big["editable"] is False
        assert "larger than" in big["reason"]

        small = client.get(f"/api/files/{items['small.md']['id']}/content").json()
        assert small["editable"] is True
        response = client.put(
            f"/api/files/{items['small.md']['id']}/content",
            json={"content": "b" * 4000, "base_version": small["version"]},
        )
        assert response.status_code == 413
        assert response.json()["error"]["code"] == "content_too_large"
