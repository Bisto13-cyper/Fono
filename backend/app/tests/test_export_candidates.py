"""The export picker is fed by the Vault, not by an id the user has to know."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_candidates_lists_markdown_and_csv_with_their_formats(opened: dict) -> None:
    client: TestClient = opened["client"]
    client.post("/api/files", json={"name": "Trip.md", "content": "# Trip"})
    client.post("/api/files", json={"name": "Budget.csv", "content": "a,b\n1,2\n"})
    client.post("/api/files", json={"name": "Notes.txt", "content": "plain"})

    body = client.get("/api/integrations/export/candidates").json()

    names = {entry["name"]: entry for entry in body["files"]}
    assert "Trip.md" in names
    assert names["Trip.md"]["formats"] == ["markdown", "notion", "html"]
    assert names["Budget.csv"]["formats"] == ["google_sheets"]
    assert "Notes.txt" not in names
    assert body["count"] == len(body["files"])


def test_candidates_carry_what_the_picker_shows(opened: dict) -> None:
    client: TestClient = opened["client"]
    client.post("/api/files", json={"name": "Plan.md", "content": "# Plan\n\ntext"})

    files = client.get("/api/integrations/export/candidates").json()["files"]
    entry = next(item for item in files if item["name"] == "Plan.md")

    assert entry["rel_path"].endswith("Plan.md")
    assert entry["size_bytes"] > 0
    assert entry["id"]
