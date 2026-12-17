"""Version history: the previous text is kept on disk before it is replaced."""

from __future__ import annotations

from fastapi.testclient import TestClient


def _make(client: TestClient, name: str = "History.md", content: str = "# One\n") -> dict:
    return client.post("/api/files", json={"name": name, "content": content}).json()


def test_each_save_keeps_the_text_it_replaced(opened: dict) -> None:
    client: TestClient = opened["client"]
    item = _make(client)
    version = client.get(f"/api/files/{item['id']}/version").json()["version"]

    first = client.put(
        f"/api/files/{item['id']}/content",
        json={"content": "# Two\n", "base_version": version},
    )
    assert first.status_code == 200, first.text

    versions = client.get(f"/api/files/{item['id']}/versions").json()["versions"]
    assert len(versions) == 1
    body = client.get(f"/api/files/{item['id']}/versions/{versions[0]['name']}").json()
    assert body["content"] == "# One\n"


def test_the_history_is_a_folder_of_plain_files(opened: dict) -> None:
    client: TestClient = opened["client"]
    item = _make(client, "Disk.md", "# First\n")
    version = client.get(f"/api/files/{item['id']}/version").json()["version"]
    client.put(
        f"/api/files/{item['id']}/content",
        json={"content": "# Second\n", "base_version": version},
    )

    folder = opened["root"] / ".fono" / "versions" / item["id"]
    files = list(folder.iterdir())
    assert len(files) == 1
    assert files[0].read_text(encoding="utf-8") == "# First\n"


def test_a_version_name_cannot_escape_its_folder(opened: dict) -> None:
    client: TestClient = opened["client"]
    item = _make(client)

    # A forward slash changes the route, so that attempt never reaches the
    # service. A backslash stays inside one path segment and is refused there.
    assert client.get(f"/api/files/{item['id']}/versions/..%2F..%2Fconfig.json").status_code in (400, 404)
    response = client.get(f"/api/files/{item['id']}/versions/..%5C..%5Cconfig.json")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_version"
