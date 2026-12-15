"""Part A: the integration fixes that a user would actually hit."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.services import integration_service, providers
from app.tests.conftest import find
from app.tests.test_integrations_api import FakeNotionTransport, FakeSheetsTransport


class FlakyNotionTransport(FakeNotionTransport):
    """Fails the first two calls with 429, then behaves."""

    def __init__(self):
        super().__init__()
        self.attempts = 0

    def __call__(self, method, url, headers, body):
        self.attempts += 1
        if self.attempts <= 2:
            return 429, {"Retry-After": "0"}, json.dumps({"message": "slow down"}).encode()
        return super().__call__(method, url, headers, body)


class PagedNotionTransport(FakeNotionTransport):
    """Two pages of search results behind a cursor."""

    def __init__(self):
        super().__init__()
        self.cursors = []

    def __call__(self, method, url, headers, body):
        if url.endswith("/search"):
            payload = json.loads(body.decode()) if body else {}
            self.cursors.append(payload.get("start_cursor"))
            if payload.get("start_cursor") is None:
                return (
                    200,
                    {},
                    json.dumps(
                        {
                            "results": [self._page()],
                            "has_more": True,
                            "next_cursor": "cursor-2",
                        }
                    ).encode(),
                )
            second = self._page()
            second["id"] = "9a8b7c6d-5e4f-3a2b-1c0d-9e8f7a6b5c4d"
            second["properties"] = {
                "title": {"type": "title", "title": [{"plain_text": "Second page"}]}
            }
            return 200, {}, json.dumps({"results": [second], "has_more": False}).encode()
        return super().__call__(method, url, headers, body)


class PagedDriveTransport(FakeSheetsTransport):
    def __init__(self):
        super().__init__()
        self.tokens = []

    def __call__(self, method, url, headers, body):
        if "drive/v3" in url:
            self.tokens.append("pageToken=" in url)
            if "pageToken=" in url:
                return (
                    200,
                    {},
                    json.dumps({"files": [{"id": "sheet-2", "name": "Second"}]}).encode(),
                )
            return (
                200,
                {},
                json.dumps(
                    {
                        "files": [{"id": "sheet-1", "name": "Budget"}],
                        "nextPageToken": "token-2",
                    }
                ).encode(),
            )
        return super().__call__(method, url, headers, body)


def _use(monkeypatch, provider):
    monkeypatch.setattr(
        integration_service, "build_provider", lambda settings, name, transport=None: provider
    )


# ---------------------------------------------------------------------------
# retries and pagination
# ---------------------------------------------------------------------------
def test_a_rate_limited_call_is_retried(monkeypatch) -> None:
    transport = FlakyNotionTransport()
    seen = []
    provider = providers.NotionProvider("token", transport=transport)
    provider.on_retry = lambda attempt, status, wait: seen.append((attempt, status))

    pages = provider.search_pages(page_size=5)

    assert transport.attempts >= 3
    assert seen == [(1, 429), (2, 429)]
    assert [page.title for page in pages] == ["Trip plan"]


def test_a_wrong_token_is_not_retried() -> None:
    transport = FakeNotionTransport(status_for_auth=401)
    provider = providers.NotionProvider("bad", transport=transport)
    with pytest.raises(providers.ProviderError) as caught:
        provider.search_pages()
    assert caught.value.code == "invalid_credentials"
    assert len(transport.calls) == 1  # one attempt, no waiting for nothing


def test_notion_search_follows_the_cursor() -> None:
    transport = PagedNotionTransport()
    provider = providers.NotionProvider("token", transport=transport)

    pages = provider.search_pages(page_size=5)

    assert [page.title for page in pages] == ["Trip plan", "Second page"]
    assert transport.cursors == [None, "cursor-2"]


def test_drive_list_follows_the_page_token() -> None:
    transport = PagedDriveTransport()
    provider = providers.SheetsProvider("id", "secret", "refresh", transport=transport)

    sheets = provider.list_spreadsheets(page_size=5)

    assert [sheet["name"] for sheet in sheets] == ["Budget", "Second"]
    assert transport.tokens == [False, True]


# ---------------------------------------------------------------------------
# test connection
# ---------------------------------------------------------------------------
def test_test_connection_reports_what_it_found(opened: dict, monkeypatch) -> None:
    provider = providers.NotionProvider("token", transport=FakeNotionTransport())
    _use(monkeypatch, provider)

    response = opened["client"].post("/api/integrations/notion/test")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert body["detail"]["visible_pages_sample"] >= 1
    assert "Trip plan" in body["detail"]["first_pages"]

    state = next(
        entry
        for entry in opened["client"].get("/api/integrations").json()["providers"]
        if entry["provider"] == "notion"
    )
    assert state["state"] == "connected"


def test_test_connection_reports_a_bad_token_with_an_arabic_hint(
    opened: dict, monkeypatch
) -> None:
    provider = providers.NotionProvider("bad", transport=FakeNotionProvider401())
    _use(monkeypatch, provider)

    response = opened["client"].post("/api/integrations/notion/test")
    assert response.status_code == 401
    error = response.json()["error"]
    assert error["code"] == "invalid_credentials"
    assert error["details"]["hint_ar"]


class FakeNotionProvider401(FakeNotionTransport):
    def __init__(self):
        super().__init__(status_for_auth=401)


def test_sheets_test_connection(opened: dict, monkeypatch) -> None:
    provider = providers.SheetsProvider("id", "s", "r", transport=FakeSheetsTransport())
    _use(monkeypatch, provider)

    body = opened["client"].post("/api/integrations/google_sheets/test").json()
    assert body["ok"] is True
    assert "Budget" in body["detail"]["first_spreadsheets"]


def test_an_unknown_provider_is_a_400(opened: dict) -> None:
    response = opened["client"].post("/api/integrations/dropbox/test")
    assert response.status_code == 400


# ---------------------------------------------------------------------------
# plain guidance on the errors a user hits
# ---------------------------------------------------------------------------
def test_an_already_imported_page_explains_itself_in_arabic(
    opened: dict, monkeypatch
) -> None:
    _use(monkeypatch, providers.NotionProvider("t", transport=FakeNotionTransport()))
    client: TestClient = opened["client"]
    assert client.post("/api/integrations/notion/import", json={"page_id": "2f1b3c4d-5e6f-7a8b-9c0d-1e2f3a4b5c6d"}).status_code == 200

    again = client.post("/api/integrations/notion/import", json={"page_id": "2f1b3c4d-5e6f-7a8b-9c0d-1e2f3a4b5c6d"})
    assert again.status_code == 409
    assert again.json()["error"]["details"]["hint_ar"]


def test_a_refused_replace_explains_itself_in_arabic(opened: dict, monkeypatch) -> None:
    _use(monkeypatch, providers.SheetsProvider("i", "s", "r", transport=FakeSheetsTransport()))
    client: TestClient = opened["client"]
    tables = find(client.get("/api/files").json()["items"], "Tables")
    csv_item = find(
        client.get("/api/files", params={"folder_id": tables["id"]}).json()["items"],
        "Reading List.csv",
    )

    response = client.post(
        "/api/integrations/sheets/export",
        json={
            "item_id": csv_item["id"],
            "spreadsheet_id": "sheet-1",
            "sheet": "Sheet1",
            "mode": "replace",
        },
    )
    assert response.status_code == 400
    assert response.json()["error"]["details"]["hint_ar"]


# ---------------------------------------------------------------------------
# a chosen folder, a remembered choice, and progress
# ---------------------------------------------------------------------------
def test_an_import_lands_in_the_folder_the_user_picks(opened: dict, monkeypatch) -> None:
    _use(monkeypatch, providers.NotionProvider("t", transport=FakeNotionTransport()))
    client: TestClient = opened["client"]
    projects = find(client.get("/api/files").json()["items"], "Projects")

    response = client.post(
        "/api/integrations/notion/import",
        json={"page_id": "2f1b3c4d-5e6f-7a8b-9c0d-1e2f3a4b5c6d", "folder_id": projects["id"]},
    )
    assert response.status_code == 200, response.text
    assert response.json()["item"]["rel_path"].startswith("Projects/")


def test_the_last_choice_is_remembered(opened: dict, monkeypatch) -> None:
    _use(monkeypatch, providers.NotionProvider("t", transport=FakeNotionTransport()))
    client: TestClient = opened["client"]
    client.post("/api/integrations/notion/import", json={"page_id": "2f1b3c4d-5e6f-7a8b-9c0d-1e2f3a4b5c6d"})
    choices = client.get("/api/integrations/choices").json()
    assert choices["notion"]["last_page_id"] == "2f1b3c4d-5e6f-7a8b-9c0d-1e2f3a4b5c6d"


def test_the_last_sheet_choice_is_remembered(opened: dict, monkeypatch) -> None:
    _use(monkeypatch, providers.SheetsProvider("i", "s", "r", transport=FakeSheetsTransport()))
    client: TestClient = opened["client"]
    response = client.post(
        "/api/integrations/sheets/import",
        json={"spreadsheet_id": "sheet-9", "sheet": "Sheet1"},
    )
    assert response.status_code == 200, response.text

    choices = client.get("/api/integrations/choices").json()
    assert choices["google_sheets"]["last_spreadsheet_id"] == "sheet-9"
    assert choices["google_sheets"]["last_sheet"] == "Sheet1"


def test_a_running_job_records_progress(opened: dict) -> None:
    client: TestClient = opened["client"]
    manager = client.app.state.vault_manager
    with manager.context() as ctx:
        job_id = integration_service.start_job(ctx, "notion", "import", "notion_page")
        integration_service.update_progress(ctx, job_id, 2, 5, "attachment 3/5")
        job = integration_service.get_job(ctx, job_id)
    assert job["detail"]["progress"] == {"done": 2, "total": 5, "step": "attachment 3/5"}
