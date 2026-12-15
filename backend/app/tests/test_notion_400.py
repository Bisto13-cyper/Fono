"""The Notion 400: recorded responses from the documented failure modes.

Each body in ``RECORDED`` is the shape Notion documents on its status-codes
page, with the messages it documents for that code. The tests replay them at
the exact request the import makes, so the fix is proved without a token:

* a pasted URL used to be sent as the id, which is ``invalid_request_url`` /
  ``validation_error`` ("path.id should be a valid uuid")
* a database id used as a page id is a 400, and must say so in words
* a page whose children are not shared is a 403, and must not lose the page
* a wrong API version is ``missing_version``, a 400 we must name
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.services import integration_service, providers
from app.services.notion_ids import NotAnId, normalize_id, try_normalize

PAGE_ID = "2f1b3c4d-5e6f-7a8b-9c0d-1e2f3a4b5c6d"
PAGE_ID_BARE = "2f1b3c4d5e6f7a8b9c0d1e2f3a4b5c6d"

#: Recorded error bodies, exactly as the documentation shows them.
RECORDED = {
    "invalid_uuid": {
        "object": "error",
        "status": 400,
        "code": "validation_error",
        "message": "path.id should be a valid uuid.",
    },
    "bad_url": {
        "object": "error",
        "status": 400,
        "code": "invalid_request_url",
        "message": "Invalid request URL",
    },
    "missing_version": {
        "object": "error",
        "status": 400,
        "code": "missing_version",
        "message": (
            "Notion-Version header failed validation: Notion-Version header "
            "should be defined, instead was undefined."
        ),
    },
    "not_found": {
        "object": "error",
        "status": 404,
        "code": "object_not_found",
        "message": f"Could not find page with ID: {PAGE_ID}.",
    },
    "restricted": {
        "object": "error",
        "status": 403,
        "code": "restricted_resource",
        "message": "API token does not have access to this resource.",
    },
    "unauthorized": {
        "object": "error",
        "status": 401,
        "code": "unauthorized",
        "message": "API token is invalid.",
    },
}


def page_body(title: str = "Trip plan") -> dict:
    return {
        "object": "page",
        "id": PAGE_ID,
        "url": f"https://www.notion.so/{PAGE_ID.replace('-', '')}",
        "last_edited_time": "2026-12-15T09:00:00Z",
        "parent": {"type": "page_id", "page_id": "11111111-2222-3333-4444-555555555555"},
        "properties": {
            "title": {"type": "title", "title": [{"plain_text": title}]},
        },
    }


class RecordedNotion:
    """A transport that answers with recorded bodies and records the requests."""

    def __init__(
        self,
        *,
        page_error: str = "",
        children_error: str = "",
        search=None,
        database_ids=(),
    ):
        self.calls = []
        self.page_error = page_error
        self.children_error = children_error
        self.search = search if search is not None else {"results": [page_body()], "has_more": False}
        # Notion answers 400 for a page id asked of /databases/{id}; the fake
        # has to do the same or it hides the kind detection.
        self.database_ids = set(database_ids)

    def __call__(self, method, url, headers, body):
        self.calls.append({"method": method, "url": url, "headers": dict(headers or {})})
        if "/users/me" in url:
            return 200, {}, json.dumps({"object": "user", "name": "Fono", "type": "bot"}).encode()
        if url.endswith("/search"):
            return 200, {}, json.dumps(self.search).encode()
        if "/databases/" in url:
            if url.rsplit("/", 1)[-1] in self.database_ids:
                return 200, {}, json.dumps({"object": "database", "id": PAGE_ID}).encode()
            return (
                400,
                {},
                json.dumps(RECORDED["invalid_uuid"]).encode(),
            )
        if "/data_sources/" in url:
            return 404, {}, json.dumps(RECORDED["not_found"]).encode()
        if "/blocks/" in url and "children" in url:
            if self.children_error:
                return (
                    RECORDED[self.children_error]["status"],
                    {},
                    json.dumps(RECORDED[self.children_error]).encode(),
                )
            return (
                200,
                {},
                json.dumps(
                    {
                        "results": [
                            {
                                "id": "b1",
                                "type": "paragraph",
                                "paragraph": {"rich_text": [{"plain_text": "Two weeks in Cairo."}]},
                            }
                        ],
                        "has_more": False,
                    }
                ).encode(),
            )
        if "/pages/" in url and method == "GET":
            if self.page_error:
                return (
                    RECORDED[self.page_error]["status"],
                    {},
                    json.dumps(RECORDED[self.page_error]).encode(),
                )
            return 200, {}, json.dumps(page_body()).encode()
        return 200, {}, b"{}"


@pytest.fixture()
def recorded(monkeypatch):
    def install(transport):
        provider = providers.NotionProvider("fake-token", transport=transport)

        def build(settings, name, transport=None):
            assert name == "notion"
            return provider

        monkeypatch.setattr(integration_service, "build_provider", build)
        return transport

    return install


# ---------------------------------------------------------------------------
# the id he pastes
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "pasted",
    [
        PAGE_ID,
        PAGE_ID_BARE,
        PAGE_ID.upper(),
        f"https://www.notion.so/{PAGE_ID_BARE}",
        f"https://www.notion.so/workspace/Trip-plan-{PAGE_ID_BARE}?pvs=4",
        f"https://www.notion.so/Trip-plan-{PAGE_ID_BARE}#comment-1",
        f"  https://www.notion.so/{PAGE_ID}?v=8a7b6c5d4e3f2a1b0c9d8e7f6a5b4c3d  ",
    ],
)
def test_any_accepted_form_becomes_the_dashed_id(pasted: str) -> None:
    assert normalize_id(pasted) == PAGE_ID


def test_text_without_an_id_is_refused_before_any_request() -> None:
    with pytest.raises(NotAnId):
        normalize_id("https://www.notion.so/just-a-title")
    assert try_normalize("hello") is None


def test_a_pasted_url_imports_and_the_request_carries_the_dashed_id(
    opened: dict, recorded
) -> None:
    transport = recorded(RecordedNotion())
    client: TestClient = opened["client"]

    response = client.post(
        "/api/integrations/notion/import",
        json={"page_id": f"https://www.notion.so/Trip-plan-{PAGE_ID_BARE}?pvs=4"},
    )

    assert response.status_code == 200, response.text
    page_calls = [call for call in transport.calls if "/pages/" in call["url"]]
    assert page_calls and page_calls[0]["url"].endswith(f"/pages/{PAGE_ID}")
    assert not any("https%3A" in call["url"] for call in transport.calls)


def test_every_request_sends_the_current_version_header(opened: dict, recorded) -> None:
    transport = recorded(RecordedNotion())
    client: TestClient = opened["client"]

    assert client.post(
        "/api/integrations/notion/import", json={"page_id": PAGE_ID}
    ).status_code == 200

    assert transport.calls
    for call in transport.calls:
        assert call["headers"]["Notion-Version"] == providers.NOTION_VERSION
    assert providers.NOTION_VERSION == "2026-12-01"


def test_a_pasted_junk_is_a_plain_400_naming_the_problem(opened: dict, recorded) -> None:
    recorded(RecordedNotion())
    client: TestClient = opened["client"]

    response = client.post(
        "/api/integrations/notion/import", json={"page_id": "the page about trips"}
    )

    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "invalid_page_id"
    assert error["details"]["hint_ar"]
    assert error["details"]["looks_like_url"] is False


# ---------------------------------------------------------------------------
# the 400s Notion actually returns
# ---------------------------------------------------------------------------
def test_validation_error_keeps_status_code_message_and_request(
    opened: dict, recorded
) -> None:
    recorded(RecordedNotion(page_error="invalid_uuid"))
    client: TestClient = opened["client"]

    response = client.post("/api/integrations/notion/import", json={"page_id": PAGE_ID})

    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "notion_validation_error"
    assert error["details"]["notion_status"] == 400
    assert error["details"]["notion_code"] == "validation_error"
    assert "path.id should be a valid uuid" in error["details"]["notion_message"]
    assert error["details"]["request"].startswith("GET /pages/")
    assert error["details"]["hint_ar"]

    # The same facts reach the job log, which is what the screen reads.
    jobs = client.get("/api/integrations/jobs").json()["jobs"]
    job = jobs[0]
    assert job["status"] == "failed"
    log = client.get(f"/api/integrations/jobs/{job['id']}").json()
    failed = [entry for entry in log["logs"] if entry["level"] == "error"]
    assert failed and failed[-1]["detail"]["notion_code"] == "validation_error"
    assert failed[-1]["detail"]["notion_status"] == 400
    assert "path.id should be a valid uuid" in failed[-1]["detail"]["notion_message"]


def test_a_bad_api_version_is_named_not_swallowed(opened: dict, recorded) -> None:
    recorded(RecordedNotion(page_error="missing_version"))
    client: TestClient = opened["client"]

    response = client.post("/api/integrations/notion/import", json={"page_id": PAGE_ID})

    error = response.json()["error"]
    assert error["code"] == "notion_version"
    assert error["details"]["notion_code"] == "missing_version"
    assert "Notion-Version" in error["details"]["notion_message"]


def test_a_page_that_was_never_shared_says_so(opened: dict, recorded) -> None:
    recorded(RecordedNotion(page_error="not_found"))
    client: TestClient = opened["client"]

    response = client.post("/api/integrations/notion/import", json={"page_id": PAGE_ID})

    error = response.json()["error"]
    assert error["code"] == "not_found"
    assert error["details"]["notion_status"] == 404
    assert "Share it with the integration" in error["message"]


def test_a_database_id_is_explained_instead_of_a_bare_400(opened: dict, recorded) -> None:
    recorded(RecordedNotion(page_error="invalid_uuid", database_ids=[PAGE_ID]))
    client: TestClient = opened["client"]

    response = client.post("/api/integrations/notion/import", json={"page_id": PAGE_ID})

    error = response.json()["error"]
    assert error["code"] == "not_a_page"
    assert error["details"]["object_kind"] == "database"
    assert error["details"]["notion_status"] == 400
    assert "database" in error["message"]


def test_children_that_are_not_shared_still_import_the_page(
    opened: dict, recorded
) -> None:
    recorded(RecordedNotion(children_error="restricted"))
    client: TestClient = opened["client"]

    response = client.post("/api/integrations/notion/import", json={"page_id": PAGE_ID})

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["warnings"] == 0
    job = client.get(f"/api/integrations/jobs/{body['job_id']}").json()
    assert "title and a link" in job["summary"]
    assert job["detail"]["children_warning"]
    content = client.get(f"/api/files/{body['item']['id']}/content").json()["content"]
    assert "Trip plan" in content
    assert "notion_id" in content


def test_unauthorized_is_still_one_clear_credential_error(opened: dict, recorded) -> None:
    recorded(RecordedNotion(page_error="unauthorized"))
    client: TestClient = opened["client"]

    response = client.post("/api/integrations/notion/import", json={"page_id": PAGE_ID})

    error = response.json()["error"]
    assert error["code"] == "invalid_credentials"
    assert error["details"]["notion_status"] == 401
    assert error["details"]["hint_ar"]


# ---------------------------------------------------------------------------
# the test button is a diagnostic
# ---------------------------------------------------------------------------
def test_test_connection_names_a_page_it_can_read(opened: dict, recorded) -> None:
    recorded(RecordedNotion())
    client: TestClient = opened["client"]

    response = client.post("/api/integrations/notion/test")

    assert response.status_code == 200, response.text
    detail = response.json()["detail"]
    assert detail["pages_visible"] == 1
    assert detail["first_page_id"] == PAGE_ID
    assert detail["first_page_title"] == "Trip plan"


def test_test_connection_warns_when_nothing_is_shared(opened: dict, recorded) -> None:
    recorded(RecordedNotion(search={"results": [], "has_more": False}))
    client: TestClient = opened["client"]

    detail = client.post("/api/integrations/notion/test").json()["detail"]

    assert detail["pages_visible"] == 0
    assert detail["first_page_id"] == ""
    assert "no page is shared" in detail["warning"]
    assert detail["hint_ar"]


def test_a_500_from_notion_is_retried_then_reported(opened: dict, recorded) -> None:
    class Busy(RecordedNotion):
        def __init__(self):
            super().__init__()
            self.hits = 0

        def __call__(self, method, url, headers, body):
            if "/pages/" in url:
                self.hits += 1
                return (
                    500,
                    {},
                    json.dumps(
                        {"code": "internal_server_error", "message": "boom"}
                    ).encode(),
                )
            return super().__call__(method, url, headers, body)

    transport = recorded(Busy())
    client: TestClient = opened["client"]

    response = client.post("/api/integrations/notion/import", json={"page_id": PAGE_ID})

    assert transport.hits == 3
    error = response.json()["error"]
    assert error["details"]["notion_status"] == 500


# ---------------------------------------------------------------------------
# the link shapes his machine actually produces
# ---------------------------------------------------------------------------
ARABIC_SLUG = "%D8%AE%D8%B7%D8%A9-%D8%A7%D9%84%D8%B1%D8%AD%D9%84%D8%A9"


@pytest.mark.parametrize(
    "pasted",
    [
        f"https://app.notion.com/p/Trip-plan-{PAGE_ID_BARE}",
        f"https://app.notion.com/p/Trip-plan-{PAGE_ID_BARE}?pvs=4",
        f"https://app.notion.com/p/{PAGE_ID_BARE}",
        f"https://app.notion.com/p/{ARABIC_SLUG}-{PAGE_ID_BARE}?pvs=4",
        f"https://www.notion.so/workspace/Trip-plan-{PAGE_ID_BARE}#block-1",
        f"https://app.notion.com/p/Trip-plan-{PAGE_ID}",
    ],
)
def test_the_app_notion_com_link_shape_works(pasted: str) -> None:
    assert normalize_id(pasted) == PAGE_ID


def test_the_import_sends_the_id_not_the_link(opened: dict, recorded) -> None:
    transport = recorded(RecordedNotion())
    client: TestClient = opened["client"]
    link = f"https://app.notion.com/p/{ARABIC_SLUG}-{PAGE_ID_BARE}?pvs=4"

    response = client.post("/api/integrations/notion/import", json={"page_id": link})

    assert response.status_code == 200, response.text
    urls = [call["url"] for call in transport.calls]
    assert all("app.notion.com" not in url for url in urls)
    assert all("%D8" not in url for url in urls)
    assert any(url.endswith(f"/pages/{PAGE_ID}") for url in urls)
    assert any(
        url.endswith(f"/blocks/{PAGE_ID}/children?page_size=100") for url in urls
    )


def test_a_raw_link_never_reaches_the_api_even_from_another_caller() -> None:
    """The guard lives in the provider, not only in the import service."""

    seen = []

    def transport(method, url, headers, body):
        seen.append(url)
        return 200, {}, json.dumps(page_body()).encode()

    provider = providers.NotionProvider("fake-token", transport=transport)
    provider.get_page(f"https://app.notion.com/p/Trip-{PAGE_ID_BARE}")
    provider.list_blocks(f"https://www.notion.so/{PAGE_ID_BARE}?v=1")

    assert seen[0].endswith(f"/pages/{PAGE_ID}")
    assert seen[1].startswith(f"https://api.notion.com/v1/blocks/{PAGE_ID}/children")


def test_a_link_with_no_id_says_what_to_paste_instead() -> None:
    def transport(method, url, headers, body):  # pragma: no cover - never called
        raise AssertionError("no request should be made")

    provider = providers.NotionProvider("fake-token", transport=transport)
    with pytest.raises(providers.ProviderError) as caught:
        provider.get_page("https://app.notion.com/p/the-trip-page")

    assert caught.value.code == "invalid_page_id"
    assert caught.value.details["expected"]
    assert caught.value.details["hint_ar"]
