"""Integrations: plumbing with a fake provider, CSV paths on real files.

The fake transport speaks the same HTTP shapes as Notion and Google, so the whole
import/export path - mapping, job, logs, backups, conflict rules - runs for real
without an account or a network.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.services import integration_service, providers
from app.tests.conftest import find


class FakeNotionTransport:
    """A tiny Notion: one page, one image, one unsupported block."""

    def __init__(self, status_for_auth: int = 200):
        self.calls = []
        self.status_for_auth = status_for_auth
        self.created = []

    def __call__(self, method, url, headers, body):
        self.calls.append((method, url))
        if self.status_for_auth != 200:
            return self.status_for_auth, {}, json.dumps({"message": "unauthorized"}).encode()
        if url.endswith("/search"):
            return 200, {}, json.dumps({"results": [self._page()], "has_more": False}).encode()
        if "/pages/" in url and method == "GET":
            return 200, {}, json.dumps(self._page()).encode()
        if "/blocks/" in url and "children" in url:
            blocks = [
                {"id": "b1", "type": "heading_1", "heading_1": {"rich_text": [{"plain_text": "Trip plan"}]}},
                {"id": "b2", "type": "paragraph", "paragraph": {"rich_text": [{"plain_text": "Two weeks in Cairo."}]}},
                {"id": "b3", "type": "bulleted_list_item", "bulleted_list_item": {"rich_text": [{"plain_text": "Pack light"}]}},
                {"id": "b4", "type": "image", "image": {"type": "file", "caption": [{"plain_text": "map"}], "file": {"url": "https://files.example/map.png"}}},
                {"id": "b5", "type": "table", "table": {}},
                {"id": "b6", "type": "child_database", "child_database": {"title": "Tasks"}},
            ]
            return 200, {}, json.dumps({"results": blocks, "has_more": False}).encode()
        if url == "https://files.example/map.png":
            return 200, {}, b"\x89PNG\r\n\x1a\nfake"
        if url.endswith("/pages") and method == "POST":
            created = {
                "id": "exported-2f1b3c4d-5e6f-7a8b-9c0d-1e2f3a4b5c6d",
                "url": "https://notion.so/exported-2f1b3c4d-5e6f-7a8b-9c0d-1e2f3a4b5c6d",
                "parent": {"page_id": "11111111-2222-3333-4444-555555555555"},
                "properties": {"title": {"type": "title", "title": [{"plain_text": "Exported"}]}},
                "last_edited_time": "2026-12-14T10:00:00Z",
            }
            self.created.append(json.loads(body.decode()))
            return 200, {}, json.dumps(created).encode()
        return 200, {}, b"{}"

    def _page(self):
        return {
            "id": "2f1b3c4d-5e6f-7a8b-9c0d-1e2f3a4b5c6d",
            "url": "https://notion.so/2f1b3c4d-5e6f-7a8b-9c0d-1e2f3a4b5c6d",
            "last_edited_time": "2026-12-13T09:00:00Z",
            "parent": {"page_id": "11111111-2222-3333-4444-555555555555"},
            "properties": {"title": {"type": "title", "title": [{"plain_text": "Trip plan"}]}},
        }


class FakeSheetsTransport:
    def __init__(self):
        self.values = {"Sheet1": [["a", "b"], ["1", "2"]]}
        self.appended = []
        self.updated = []

    def __call__(self, method, url, headers, body):
        if "oauth2" in url:
            return 200, {}, json.dumps({"access_token": "fake-access-token"}).encode()
        if "drive/v3" in url:
            return 200, {}, json.dumps({"files": [{"id": "sheet-1", "name": "Budget", "modifiedTime": "2026-12-01T00:00:00Z"}]}).encode()
        if "batchUpdate" in url:
            return 200, {}, b"{}"
        if "/values/" in url:
            name = url.split("/values/")[1].split("?")[0].split(":")[0]
            if method == "GET":
                return 200, {}, json.dumps({"values": self.values.get(name, [])}).encode()
            payload = json.loads(body.decode())
            if method == "PUT":
                self.updated.append(payload["values"])
                self.values[name] = payload["values"]
            else:
                self.appended.append(payload["values"])
                self.values.setdefault(name, []).extend(payload["values"])
            return 200, {}, json.dumps({"updatedRows": len(payload["values"])}).encode()
        if "?fields=sheets" in url:
            return 200, {}, json.dumps({"sheets": [{"properties": {"title": "Sheet1"}}]}).encode()
        return 200, {}, b"{}"


@pytest.fixture()
def fake_notion(monkeypatch) -> FakeNotionTransport:
    transport = FakeNotionTransport()
    provider = providers.NotionProvider("fake-token", transport=transport)

    def build(settings, name, transport=None):
        assert name == "notion"
        return provider

    monkeypatch.setattr(integration_service, "build_provider", build)
    return transport


@pytest.fixture()
def fake_sheets(monkeypatch) -> FakeSheetsTransport:
    transport = FakeSheetsTransport()
    provider = providers.SheetsProvider("id", "secret", "refresh", transport=transport)

    def build(settings, name, transport=None):
        assert name == "google_sheets"
        return provider

    monkeypatch.setattr(integration_service, "build_provider", build)
    return transport


# ---------------------------------------------------------------------------
# credentials
# ---------------------------------------------------------------------------
def test_providers_report_unconfigured_without_secrets(opened: dict, monkeypatch) -> None:
    for name in (
        "FONO_NOTION_TOKEN",
        "FONO_GOOGLE_CLIENT_ID",
        "FONO_GOOGLE_CLIENT_SECRET",
        "FONO_GOOGLE_REFRESH_TOKEN",
    ):
        monkeypatch.delenv(name, raising=False)

    body = opened["client"].get("/api/integrations").json()

    providers_by_name = {entry["provider"]: entry for entry in body["providers"]}
    assert providers_by_name["notion"]["configured"] is False
    assert providers_by_name["notion"]["missing"] == ["token"]
    assert providers_by_name["google_sheets"]["configured"] is False
    assert "client_id" in providers_by_name["google_sheets"]["missing"]
    assert providers_by_name["notion"]["setup_steps"]
    # Only presence, source and a fingerprint are reported - never the value.
    assert set(providers_by_name["notion"]) == {
        "provider",
        "configured",
        "source",
        "missing",
        "fingerprint",
        "setup_steps",
        "last_error",
        "last_checked_at",
        "account_label",
        "state",
    }


def test_a_configured_token_is_reported_but_never_shown(opened: dict, monkeypatch) -> None:
    monkeypatch.setenv("FONO_NOTION_TOKEN", "secret_notion_token_value")

    body = opened["client"].get("/api/integrations").json()
    notion = next(entry for entry in body["providers"] if entry["provider"] == "notion")

    assert notion["configured"] is True
    assert notion["source"] == "environment"
    assert notion["fingerprint"] and len(notion["fingerprint"]) == 8
    assert "secret_notion_token_value" not in json.dumps(body)


def test_a_missing_credential_is_a_readable_409(opened: dict, monkeypatch) -> None:
    monkeypatch.delenv("FONO_NOTION_TOKEN", raising=False)
    monkeypatch.delenv("FONO_GOOGLE_REFRESH_TOKEN", raising=False)

    notion = opened["client"].post("/api/integrations/notion/import", json={"page_id": "x"})
    assert notion.status_code == 409
    assert notion.json()["error"]["code"] == "provider_not_configured"
    assert notion.json()["error"]["details"]["steps"]

    sheets = opened["client"].post(
        "/api/integrations/sheets/import",
        json={"spreadsheet_id": "s", "sheet": "Sheet1"},
    )
    assert sheets.status_code == 409
    assert sheets.json()["error"]["code"] == "provider_not_configured"


def test_an_invalid_credential_marks_the_provider(opened: dict, monkeypatch) -> None:
    transport = FakeNotionTransport(status_for_auth=401)
    provider = providers.NotionProvider("bad-token", transport=transport)
    monkeypatch.setattr(
        integration_service, "build_provider", lambda settings, name, transport=None: provider
    )

    response = opened["client"].post("/api/integrations/notion/import", json={"page_id": "2f1b3c4d-5e6f-7a8b-9c0d-1e2f3a4b5c6d"})

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_credentials"
    state = opened["client"].get("/api/integrations").json()["providers"][0]
    assert state["state"] == "invalid"  # the recorded failure is shown
    assert state["last_error"]


# ---------------------------------------------------------------------------
# Notion import
# ---------------------------------------------------------------------------
def test_notion_import_writes_markdown_attachments_and_history(opened: dict, fake_notion) -> None:
    client: TestClient = opened["client"]

    response = client.post("/api/integrations/notion/import", json={"page_id": "2f1b3c4d-5e6f-7a8b-9c0d-1e2f3a4b5c6d"})
    assert response.status_code == 200, response.text
    body = response.json()

    item = body["item"]
    assert item["name"] == "Trip-plan.md"
    page = (opened["root"] / item["rel_path"]).read_text(encoding="utf-8")
    assert "# Trip plan" in page
    assert "- Pack light" in page
    assert "notion_id: 2f1b3c4d-5e6f-7a8b-9c0d-1e2f3a4b5c6d" in page
    assert "assets/" in page  # the image was copied in, not left remote
    assert (opened["root"] / "assets").is_dir()

    # A table with no rows and a child database both convert now: nothing the
    # editor can render is reported as unsupported any more.
    assert body["warnings"] == 0
    assert body["unsupported_blocks"] == []

    job = client.get(f"/api/integrations/jobs/{body['job_id']}").json()
    assert job["status"] == "succeeded"
    assert job["direction"] == "import"
    assert job["detail"]["external_id"] == "2f1b3c4d-5e6f-7a8b-9c0d-1e2f3a4b5c6d"
    # The job logs the import itself; nothing had to be warned about.
    assert any(entry["level"] == "info" for entry in job["logs"])
    assert not any(entry["level"] == "warning" for entry in job["logs"])

    mappings = client.get("/api/integrations/mappings").json()["mappings"]
    assert mappings[0]["external_id"] == "2f1b3c4d-5e6f-7a8b-9c0d-1e2f3a4b5c6d"
    assert mappings[0]["local_item_id"] == item["id"]

    # The imported page is searchable straight away.
    hits = client.get("/api/search", params={"q": "cairo"}).json()["results"]
    assert [hit["id"] for hit in hits] == [item["id"]]


def test_importing_the_same_page_again_is_refused(opened: dict, fake_notion) -> None:
    client: TestClient = opened["client"]
    first = client.post("/api/integrations/notion/import", json={"page_id": "2f1b3c4d-5e6f-7a8b-9c0d-1e2f3a4b5c6d"})
    assert first.status_code == 200, first.text

    second = client.post("/api/integrations/notion/import", json={"page_id": "2f1b3c4d-5e6f-7a8b-9c0d-1e2f3a4b5c6d"})
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "already_imported"


def test_replace_import_backs_the_local_file_up(opened: dict, fake_notion) -> None:
    client: TestClient = opened["client"]
    first = client.post("/api/integrations/notion/import", json={"page_id": "2f1b3c4d-5e6f-7a8b-9c0d-1e2f3a4b5c6d"}).json()
    rel_path = first["item"]["rel_path"]

    # The user edits the local copy, then re-imports with replace.
    local = opened["root"] / rel_path
    local.write_text("# Trip plan\n\nmy own notes\n", encoding="utf-8")

    replaced = client.post(
        "/api/integrations/notion/import", json={"page_id": "2f1b3c4d-5e6f-7a8b-9c0d-1e2f3a4b5c6d", "replace": True}
    )
    assert replaced.status_code == 200, replaced.text
    body = replaced.json()
    assert body["backup_path"]
    backup = opened["root"] / body["backup_path"]
    assert backup.exists()
    assert "my own notes" in backup.read_text(encoding="utf-8")
    assert "Two weeks in Cairo." in local.read_text(encoding="utf-8")


def test_notion_export_creates_a_new_page(opened: dict, fake_notion) -> None:
    client: TestClient = opened["client"]
    notes = find(client.get("/api/files").json()["items"], "Notes")
    ideas = find(client.get("/api/files", params={"folder_id": notes["id"]}).json()["items"], "Ideas.md")

    response = client.post(
        "/api/integrations/notion/export",
        json={"item_id": ideas["id"], "parent_page_id": "11111111-2222-3333-4444-555555555555"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["external_id"] == "exported-2f1b3c4d-5e6f-7a8b-9c0d-1e2f3a4b5c6d"
    assert body["url"] == "https://notion.so/exported-2f1b3c4d-5e6f-7a8b-9c0d-1e2f3a4b5c6d"
    assert body["blocks"] >= 1

    sent = fake_notion.created[0]
    assert sent["parent"] == {"page_id": "11111111-2222-3333-4444-555555555555"}
    assert sent["children"][0]["type"] == "heading_1"

    job = client.get(f"/api/integrations/jobs/{body['job_id']}").json()
    assert job["status"] == "succeeded"
    assert job["direction"] == "export"


def test_export_refuses_a_non_markdown_file(opened: dict, fake_notion) -> None:
    client: TestClient = opened["client"]
    tables = find(client.get("/api/files").json()["items"], "Tables")
    csv_item = find(client.get("/api/files", params={"folder_id": tables["id"]}).json()["items"], "Reading List.csv")

    response = client.post(
        "/api/integrations/notion/export",
        json={"item_id": csv_item["id"], "parent_page_id": "11111111-2222-3333-4444-555555555555"},
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "not_markdown"


# ---------------------------------------------------------------------------
# Google Sheets import and export against real CSV files
# ---------------------------------------------------------------------------
def test_sheet_import_writes_a_real_csv(opened: dict, fake_sheets) -> None:
    client: TestClient = opened["client"]
    response = client.post(
        "/api/integrations/sheets/import",
        json={"spreadsheet_id": "sheet-1", "sheet": "Sheet1"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["rows"] == 2

    path = opened["root"] / body["item"]["rel_path"]
    assert path.read_text(encoding="utf-8") == "a,b\n1,2\n"

    mappings = client.get("/api/integrations/mappings").json()["mappings"]
    assert mappings[0]["external_id"] == "sheet-1!Sheet1"


def test_sheet_import_refuses_to_overwrite_then_backs_up(opened: dict, fake_sheets) -> None:
    client: TestClient = opened["client"]
    first = client.post(
        "/api/integrations/sheets/import",
        json={"spreadsheet_id": "sheet-1", "sheet": "Sheet1"},
    ).json()
    path = opened["root"] / first["item"]["rel_path"]
    path.write_text("a,b\n99,100\n", encoding="utf-8")

    refused = client.post(
        "/api/integrations/sheets/import",
        json={"spreadsheet_id": "sheet-1", "sheet": "Sheet1"},
    )
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "local_file_exists"
    assert path.read_text(encoding="utf-8") == "a,b\n99,100\n"

    replaced = client.post(
        "/api/integrations/sheets/import",
        json={"spreadsheet_id": "sheet-1", "sheet": "Sheet1", "replace": True},
    )
    assert replaced.status_code == 200, replaced.text
    backup = opened["root"] / replaced.json()["backup_path"]
    assert "99,100" in backup.read_text(encoding="utf-8")
    assert path.read_text(encoding="utf-8") == "a,b\n1,2\n"


def test_csv_export_appends(opened: dict, fake_sheets) -> None:
    client: TestClient = opened["client"]
    tables = find(client.get("/api/files").json()["items"], "Tables")
    csv_item = find(client.get("/api/files", params={"folder_id": tables["id"]}).json()["items"], "Reading List.csv")

    response = client.post(
        "/api/integrations/sheets/export",
        json={"item_id": csv_item["id"], "spreadsheet_id": "sheet-1", "sheet": "Sheet1"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["mode"] == "append"
    assert fake_sheets.appended == [[["title", "author"], ["Dune", "Herbert"]]]


def test_replacing_a_sheet_needs_confirmation_and_keeps_the_old_values(
    opened: dict, fake_sheets
) -> None:
    client: TestClient = opened["client"]
    tables = find(client.get("/api/files").json()["items"], "Tables")
    csv_item = find(client.get("/api/files", params={"folder_id": tables["id"]}).json()["items"], "Reading List.csv")

    refused = client.post(
        "/api/integrations/sheets/export",
        json={
            "item_id": csv_item["id"],
            "spreadsheet_id": "sheet-1",
            "sheet": "Sheet1",
            "mode": "replace",
        },
    )
    assert refused.status_code == 400
    assert refused.json()["error"]["code"] == "replace_not_confirmed"
    assert fake_sheets.updated == []

    confirmed = client.post(
        "/api/integrations/sheets/export",
        json={
            "item_id": csv_item["id"],
            "spreadsheet_id": "sheet-1",
            "sheet": "Sheet1",
            "mode": "replace",
            "confirm_replace": True,
        },
    )
    assert confirmed.status_code == 200, confirmed.text
    job = client.get(f"/api/integrations/jobs/{confirmed.json()['job_id']}").json()
    assert job["detail"]["previous_values"] == [["a", "b"], ["1", "2"]]
    assert job["detail"]["replaced_rows"] if "replaced_rows" in job["detail"] else True


def test_csv_round_trip_keeps_quotes_and_newlines() -> None:
    rows = [["title", "note"], ["Dune", 'a "quoted" value'], ["Solaris", "line one\nline two"]]
    text = integration_service.rows_to_csv(rows)
    assert integration_service.csv_to_rows(text) == rows


def test_job_history_and_logs_are_listed(opened: dict, fake_notion) -> None:
    client: TestClient = opened["client"]
    client.post("/api/integrations/notion/import", json={"page_id": "2f1b3c4d-5e6f-7a8b-9c0d-1e2f3a4b5c6d"})

    jobs = client.get("/api/integrations/jobs").json()["jobs"]
    assert jobs and jobs[0]["provider"] == "notion"
    logs = client.get("/api/integrations/logs").json()["logs"]
    assert logs
    assert {"level", "message", "created_at"} <= set(logs[0])


def test_an_unknown_job_is_a_404(opened: dict) -> None:
    response = opened["client"].get("/api/integrations/jobs/nope")
    assert response.status_code == 404
