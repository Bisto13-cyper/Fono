"""Provider clients for Notion and Google Sheets.

Both talk HTTP with the standard library only: Fono has no build step and no
third-party HTTP client. Each client is created with credentials that came from
the local config, and each raises ``ProviderError`` with a readable code instead
of leaking an HTTP body or a token into a log line.

Every method takes an optional ``transport`` callable so the tests can drive the
whole import and export path with a fake provider and no network at all:

    transport(method, url, headers, body) -> (status, headers, bytes)
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterable, List, Optional

NOTION_VERSION = "2022-06-28"
NOTION_BASE = "https://api.notion.com/v1"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
SHEETS_BASE = "https://sheets.googleapis.com/v4/spreadsheets"
DRIVE_BASE = "https://www.googleapis.com/drive/v3/files"


class ProviderError(Exception):
    """A failure the user can act on: a code, a message, and no secret."""

    def __init__(self, code: str, message: str, *, status: int = 502, details=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.details = details or {}


def _urllib_transport(method, url, headers, body):
    request = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers or {}), exc.read()
    except urllib.error.URLError as exc:
        raise ProviderError(
            "network_unreachable",
            "Fono could not reach the provider. Check the connection and try again.",
            status=503,
            details={"reason": str(exc.reason)},
        ) from exc


def _json(body: bytes) -> Any:
    if not body:
        return {}
    try:
        return json.loads(body.decode("utf-8"))
    except ValueError:
        return {}


@dataclass
class NotionPage:
    id: str
    title: str
    url: str
    last_edited_time: Optional[str]
    parent_id: Optional[str]


class NotionProvider:
    """The parts of the Notion API Fono uses: search, blocks, create page."""

    name = "notion"

    def __init__(self, token: str, transport: Optional[Callable] = None):
        if not token:
            raise ProviderError(
                "provider_not_configured",
                "No Notion token is configured on this machine.",
                status=409,
            )
        self.token = token
        self.transport = transport or _urllib_transport

    # -- plumbing --------------------------------------------------------
    def _call(self, method: str, path: str, body: Optional[dict] = None):
        url = f"{NOTION_BASE}{path}"
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Notion-Version": NOTION_VERSION,
            "Content-Type": "application/json",
        }
        payload = json.dumps(body).encode("utf-8") if body is not None else None
        status, _headers, raw = self.transport(method, url, headers, payload)
        data = _json(raw)
        if status in (401, 403):
            raise ProviderError(
                "invalid_credentials",
                "Notion refused the token. Check the integration secret and that the "
                "page is shared with the integration.",
                status=401,
            )
        if status == 404:
            raise ProviderError(
                "not_found",
                "Notion could not find that page. Share it with the integration first.",
                status=404,
            )
        if status == 429:
            raise ProviderError(
                "rate_limited",
                "Notion is rate limiting this integration. Try again in a moment.",
                status=429,
            )
        if status >= 400:
            message = ""
            if isinstance(data, dict):
                message = str(data.get("message") or "")
            raise ProviderError(
                "provider_error",
                f"Notion returned {status}" + (f": {message}" if message else "."),
                status=502,
            )
        return data

    # -- operations ------------------------------------------------------
    def search_pages(self, query: str = "", page_size: int = 25) -> List[NotionPage]:
        body = {
            "filter": {"property": "object", "value": "page"},
            "page_size": max(1, min(page_size, 100)),
        }
        if query:
            body["query"] = query
        data = self._call("POST", "/search", body)
        pages = []
        for item in data.get("results", []) if isinstance(data, dict) else []:
            pages.append(_page_from_notion(item))
        return pages

    def get_page(self, page_id: str) -> NotionPage:
        return _page_from_notion(self._call("GET", f"/pages/{page_id}"))

    def list_blocks(self, block_id: str) -> List[dict]:
        blocks: List[dict] = []
        cursor = None
        while True:
            path = f"/blocks/{block_id}/children?page_size=100"
            if cursor:
                path += f"&start_cursor={urllib.parse.quote(cursor)}"
            data = self._call("GET", path)
            blocks.extend(data.get("results", []) if isinstance(data, dict) else [])
            if not isinstance(data, dict) or not data.get("has_more"):
                break
            cursor = data.get("next_cursor")
            if not cursor:
                break
        return blocks

    def download(self, url: str) -> bytes:
        """Fetch an attachment. Notion links are pre-signed and time limited."""

        status, _headers, raw = self.transport("GET", url, {}, None)
        if status >= 400:
            raise ProviderError(
                "attachment_failed",
                f"Could not download an attachment from Notion ({status}).",
                status=502,
            )
        return raw

    def create_page(self, parent_page_id: str, title: str, blocks: List[dict]) -> NotionPage:
        body = {
            "parent": {"page_id": parent_page_id},
            "properties": {
                "title": [{"type": "text", "text": {"content": title[:2000]}}]
            },
            "children": blocks[:100],
        }
        return _page_from_notion(self._call("POST", "/pages", body))


def _page_from_notion(item: Any) -> NotionPage:
    if not isinstance(item, dict):
        return NotionPage("", "Untitled", "", None, None)
    properties = item.get("properties") or {}
    title = ""
    for value in properties.values():
        if isinstance(value, dict) and value.get("type") == "title":
            parts = value.get("title") or []
            title = "".join(str(part.get("plain_text", "")) for part in parts)
            break
    parent = item.get("parent") or {}
    return NotionPage(
        id=str(item.get("id", "")),
        title=title or "Untitled",
        url=str(item.get("url", "")),
        last_edited_time=item.get("last_edited_time"),
        parent_id=parent.get("page_id") or parent.get("database_id"),
    )


class SheetsProvider:
    """Google Sheets through OAuth, using a refresh token the user created."""

    name = "google_sheets"

    def __init__(
        self,
        client_id: str,
        client_secret: str,
        refresh_token: str,
        transport: Optional[Callable] = None,
    ):
        if not (client_id and client_secret and refresh_token):
            raise ProviderError(
                "provider_not_configured",
                "Google Sheets is not configured on this machine.",
                status=409,
            )
        self.client_id = client_id
        self.client_secret = client_secret
        self.refresh_token = refresh_token
        self.transport = transport or _urllib_transport
        self._access_token: Optional[str] = None

    def _token(self) -> str:
        if self._access_token:
            return self._access_token
        body = urllib.parse.urlencode(
            {
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "refresh_token": self.refresh_token,
                "grant_type": "refresh_token",
            }
        ).encode("utf-8")
        status, _headers, raw = self.transport(
            "POST",
            GOOGLE_TOKEN_URL,
            {"Content-Type": "application/x-www-form-urlencoded"},
            body,
        )
        data = _json(raw)
        if status >= 400 or not isinstance(data, dict) or not data.get("access_token"):
            raise ProviderError(
                "invalid_credentials",
                "Google refused the OAuth credentials. Create the refresh token again "
                "with the same client id and secret.",
                status=401,
            )
        self._access_token = str(data["access_token"])
        return self._access_token

    def _call(self, method: str, url: str, body: Optional[dict] = None):
        headers = {
            "Authorization": f"Bearer {self._token()}",
            "Content-Type": "application/json",
        }
        payload = json.dumps(body).encode("utf-8") if body is not None else None
        status, _headers, raw = self.transport(method, url, headers, payload)
        data = _json(raw)
        if status in (401, 403):
            raise ProviderError(
                "invalid_credentials",
                "Google refused the request. Check that the Sheets API is enabled and "
                "that the token has the spreadsheets scope.",
                status=401,
            )
        if status == 404:
            raise ProviderError(
                "not_found",
                "That spreadsheet or sheet does not exist, or the account cannot see it.",
                status=404,
            )
        if status >= 400:
            message = ""
            if isinstance(data, dict):
                message = str((data.get("error") or {}).get("message") or "")
            raise ProviderError(
                "provider_error",
                f"Google returned {status}" + (f": {message}" if message else "."),
                status=502,
            )
        return data

    def list_spreadsheets(self, page_size: int = 50) -> List[Dict[str, str]]:
        query = urllib.parse.urlencode(
            {
                "q": "mimeType='application/vnd.google-apps.spreadsheet' and trashed=false",
                "pageSize": max(1, min(page_size, 100)),
                "fields": "files(id,name,modifiedTime)",
            }
        )
        data = self._call("GET", f"{DRIVE_BASE}?{query}")
        files = data.get("files", []) if isinstance(data, dict) else []
        return [
            {
                "id": str(item.get("id", "")),
                "name": str(item.get("name", "")),
                "modified_time": item.get("modifiedTime"),
            }
            for item in files
        ]

    def list_sheets(self, spreadsheet_id: str) -> List[str]:
        data = self._call(
            "GET",
            f"{SHEETS_BASE}/{urllib.parse.quote(spreadsheet_id)}?fields=sheets.properties.title",
        )
        sheets = data.get("sheets", []) if isinstance(data, dict) else []
        names = []
        for sheet in sheets:
            properties = sheet.get("properties") or {}
            if properties.get("title"):
                names.append(str(properties["title"]))
        return names

    def get_values(self, spreadsheet_id: str, sheet: str) -> List[List[str]]:
        path = urllib.parse.quote(sheet, safe="")
        data = self._call(
            "GET",
            f"{SHEETS_BASE}/{urllib.parse.quote(spreadsheet_id)}/values/{path}",
        )
        rows = data.get("values", []) if isinstance(data, dict) else []
        return [[("" if cell is None else str(cell)) for cell in row] for row in rows]

    def update_values(self, spreadsheet_id: str, sheet: str, rows: Iterable[Iterable[str]]):
        path = urllib.parse.quote(sheet, safe="")
        body = {"values": [list(row) for row in rows]}
        return self._call(
            "PUT",
            f"{SHEETS_BASE}/{urllib.parse.quote(spreadsheet_id)}/values/{path}"
            "?valueInputOption=RAW",
            body,
        )

    def append_values(self, spreadsheet_id: str, sheet: str, rows: Iterable[Iterable[str]]):
        path = urllib.parse.quote(sheet, safe="")
        body = {"values": [list(row) for row in rows]}
        return self._call(
            "POST",
            f"{SHEETS_BASE}/{urllib.parse.quote(spreadsheet_id)}/values/{path}"
            ":append?valueInputOption=RAW&insertDataOption=INSERT_ROWS",
            body,
        )

    def add_sheet(self, spreadsheet_id: str, title: str):
        return self._call(
            "POST",
            f"{SHEETS_BASE}/{urllib.parse.quote(spreadsheet_id)}:batchUpdate",
            {"requests": [{"addSheet": {"properties": {"title": title}}}]},
        )
