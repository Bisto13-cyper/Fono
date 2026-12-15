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
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterable, List, Optional

from .notion_ids import NotAnId, normalize_id

#: The version Notion documents today. Every request sends it, because a
#: missing or retired version is a 400 (missing_version), not a warning.
NOTION_VERSION = "2026-12-01"
NOTION_BASE = "https://api.notion.com/v1"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
SHEETS_BASE = "https://sheets.googleapis.com/v4/spreadsheets"
DRIVE_BASE = "https://www.googleapis.com/drive/v3/files"


#: What to do next, in Egyptian Arabic, for the failures a user can hit.
#: The interface shows this under the English message; it never replaces it,
#: because the logs stay in one language.
HINTS_AR = {
    "provider_not_configured": "المفتاح مش متسجل على الجهاز. اتبع خطوات الإعداد وابدأ من جديد.",
    "invalid_credentials": "التوكن مرفوض. اعمل واحد جديد من نفس الصفحة وتأكد إنك ضفته صح.",
    "not_found": "الصفحة أو الملف مش متاح للـ integration. افتحه في Notion وضيف الـ integration من Connections.",
    "rate_limited": "الخدمة رافضة الطلبات الكتير دلوقتي. استنى شوية وجرب تاني.",
    "network_unreachable": "مفيش اتصال بالخدمة. اتأكد من الإنترنت وجرب تاني.",
    "permission_denied": "الحساب مش مسموح له بالحاجة دي. راجع صلاحيات الـ integration أو الـ scopes.",
    "attachment_failed": "الصورة أو الملف مش عارف ينزل. جرّب تاني، ولو كررت هيتسجل كـ لينك.",
    "empty_sheet": "الشيت فاضي. اختار شيت فيه بيانات.",
    "already_imported": "الصفحة دي مستوردة قبل كده. لو عايز تحدّثها اختار الاستبدال، وفونو بياخد نسخة احتياطية.",
    "local_file_exists": "فيه ملف بنفس الاسم. لو عايز تستبدله اختار الاستبدال، وفونو بياخد نسخة احتياطية.",
    "replace_not_confirmed": "الاستبدال محتاج تأكيد. لو متأكد فعّل الخيار وجرب تاني.",
    "provider_error": "الخدمة ردت بخطأ. جرّب تاني، ولو كرر راجع الإعدادات.",
    "not_a_page": "اللينك ده لقاعدة بيانات مش صفحة. افتح الصفحة اللي جواها وانسخ لينك الصفحة نفسه.",
    "notion_bad_url": "اللينك اللي اتلصق مش صح. الصق لينك الصفحة من Notion أو الـ id بتاعها بس.",
    "notion_validation_error": "Notion رفض الطلب لأن فيه حقل مش مطابق. الرسالة تحت بتقول أنهي حقل.",
    "notion_bad_request": "Notion مش فاهم الطلب ده. حدّث فونو وجرب تاني.",
    "notion_version": "نسخة واجهة Notion مش مدعومة. حدّث فونو وجرب تاني.",
    "children_unavailable": "الصفحة متشاركة بس محتواها الداخلي مش متشارك. الاستيراد جاب العنوان واللينك بس.",
    "invalid_page_id": "مفيش id للصفحة في الكلام اللي اتلصق. الصق لينك الصفحة من Notion.",
}

#: Statuses worth retrying: the provider is busy, not wrong.
#: How Notion's documented error codes map onto Fono's own codes. Keeping the
#: mapping in one table means a new endpoint cannot invent a new silence.
NOTION_CODES = {
    "unauthorized": ("invalid_credentials", 401),
    "invalid_grant": ("invalid_credentials", 401),
    "restricted_resource": ("permission_denied", 403),
    "object_not_found": ("not_found", 404),
    "validation_error": ("notion_validation_error", 400),
    "invalid_request_url": ("notion_bad_url", 400),
    "invalid_request": ("notion_bad_request", 400),
    "invalid_json": ("notion_bad_request", 400),
    "missing_version": ("notion_version", 400),
    "invalid_beta": ("notion_version", 400),
    "conflict_error": ("provider_error", 409),
    "rate_limited": ("rate_limited", 429),
}

RETRY_STATUSES = {429, 500, 502, 503, 504}
MAX_ATTEMPTS = 3


class ProviderError(Exception):
    """A failure the user can act on: a code, a message, and no secret."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        status: int = 502,
        details=None,
        hint_ar: Optional[str] = None,
    ):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        payload = dict(details or {})
        hint = hint_ar or HINTS_AR.get(code)
        if hint and "hint_ar" not in payload:
            payload["hint_ar"] = hint
        self.details = payload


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


def _with_retries(transport, method, url, headers, payload, *, on_retry=None):
    """Call the transport, retrying a busy provider instead of failing at once.

    Retries only on 429 and 5xx: a wrong token or a missing page must not be
    retried, because the answer will not change and the user waits for nothing.
    """

    delay = 0.5
    last = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        status, response_headers, raw = transport(method, url, headers, payload)
        if status not in RETRY_STATUSES or attempt == MAX_ATTEMPTS:
            return status, response_headers, raw
        last = status
        retry_after = None
        for key, value in (response_headers or {}).items():
            if str(key).lower() == "retry-after":
                try:
                    retry_after = float(str(value))
                except ValueError:
                    retry_after = None
        wait = min(retry_after if retry_after is not None else delay, 5.0)
        if on_retry:
            on_retry(attempt, status, wait)
        time.sleep(wait)
        delay *= 2
    return 200, {}, b"{}"  # pragma: no cover - the loop always returns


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


def _notion_id(value: str) -> str:
    """The id Notion accepts, or a clear error.

    Every Notion path goes through here, so a pasted link can never reach the
    API as a path segment. ``Invalid request URL`` was exactly that bug.
    """

    try:
        return normalize_id(value)
    except NotAnId as error:
        raise ProviderError(
            "invalid_page_id",
            "That is not a Notion page id or link. Paste the page link from "
            "Notion, or the 32 characters from it.",
            status=400,
            details={
                "input": (value or "")[:200],
                "expected": "a Notion link or a 32-character page id",
            },
        ) from error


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
        status, _headers, raw = _with_retries(
            self.transport,
            method,
            url,
            headers,
            payload,
            on_retry=getattr(self, "on_retry", None),
        )
        data = _json(raw)
        if status >= 400:
            raise self._error(status, method, path, data)
        return data

    def _error(self, status: int, method: str, path: str, data) -> ProviderError:
        """Turn a Notion error body into an error the user can act on.

        The status, the Notion code, the Notion message and the request that
        failed are all kept in ``details``, so the job log and the screen can
        show exactly what Notion objected to. The body is never swallowed.
        """

        notion_code = ""
        notion_message = ""
        if isinstance(data, dict):
            notion_code = str(data.get("code") or "")
            notion_message = str(data.get("message") or "")
        details = {
            "provider": "notion",
            "notion_status": status,
            "notion_code": notion_code,
            "notion_message": notion_message,
            "request": f"{method} {path}",
            "notion_version": NOTION_VERSION,
        }
        if isinstance(data, dict) and data.get("request_id"):
            details["notion_request_id"] = str(data["request_id"])

        # A body without a code still has a status, and the status is enough to
        # pick the right sentence. Notion does send bare bodies from proxies.
        by_status = {
            401: ("invalid_credentials", 401),
            403: ("permission_denied", 403),
            404: ("not_found", 404),
            429: ("rate_limited", 429),
        }
        code, ours = NOTION_CODES.get(
            notion_code,
            by_status.get(status, ("provider_error", 502 if status >= 500 else 400)),
        )
        # The message keeps Notion's own words, because they name the field.
        if notion_message:
            message = f"Notion {status} {notion_code or 'error'}: {notion_message}"
        else:
            message = f"Notion returned {status} for {method} {path}."
        if code == "invalid_credentials":
            message = (
                "Notion refused the token. Check the integration secret and that the "
                "page is shared with the integration."
            )
        elif code == "not_found":
            message = (
                "Notion could not find that page. Share it with the integration first."
            )
        elif code == "rate_limited":
            message = "Notion is rate limiting this integration. Try again in a moment."
        return ProviderError(code, message, status=ours, details=details)

    # -- operations ------------------------------------------------------
    def search_pages(
        self, query: str = "", page_size: int = 25, max_pages: int = 5
    ) -> List[NotionPage]:
        """Search, following Notion's cursor.

        Notion returns at most 100 results per call and a `next_cursor` when
        there are more. Stopping at the first page silently hid every page after
        the hundredth, which is exactly the case where browsing matters.
        """

        body = {
            "filter": {"property": "object", "value": "page"},
            "page_size": max(1, min(page_size, 100)),
        }
        if query:
            body["query"] = query
        pages: List[NotionPage] = []
        cursor = None
        for _ in range(max(1, max_pages)):
            if cursor:
                body["start_cursor"] = cursor
            data = self._call("POST", "/search", body)
            if not isinstance(data, dict):
                break
            for item in data.get("results", []):
                pages.append(_page_from_notion(item))
            if not data.get("has_more"):
                break
            cursor = data.get("next_cursor")
            if not cursor:
                break
        return pages

    def test_connection(self) -> Dict[str, Any]:
        """Prove the token works, and say what it can see."""

        me = self._call("GET", "/users/me")
        owner = {}
        if isinstance(me, dict):
            owner = me.get("bot", {}).get("owner", {}) if isinstance(me.get("bot"), dict) else {}
        workspace = ""
        if isinstance(owner, dict):
            workspace = str(
                (owner.get("workspace") or {}).get("name", "")
                if isinstance(owner.get("workspace"), dict)
                else ""
            )
        pages = self.search_pages(page_size=100, max_pages=1)
        first = pages[0] if pages else None
        detail = {
            "name": str(me.get("name", "")) if isinstance(me, dict) else "",
            "type": str(me.get("type", "")) if isinstance(me, dict) else "",
            "workspace": workspace,
            "pages_visible": len(pages),
            "visible_pages_sample": len(pages),
            "first_pages": [page.title for page in pages[:5]],
            "first_page_id": first.id if first else "",
            "first_page_title": first.title if first else "",
        }
        if not pages:
            # Nothing shared is the most common reason an import fails later,
            # so say it here, before the user tries one.
            detail["warning"] = (
                "The token works, but no page is shared with this integration yet. "
                "Open a page in Notion, choose ... > Connections, and add it."
            )
            detail["hint_ar"] = HINTS_AR["not_found"]
        return {"ok": True, "detail": detail}

    def get_page(self, page_id: str) -> NotionPage:
        return _page_from_notion(self._call("GET", f"/pages/{_notion_id(page_id)}"))

    def object_kind(self, object_id: str) -> str:
        """What kind of Notion object this id is: page, database, data_source.

        Notion answers 400 or 404 when a database id is used in a page URL, and
        the message does not say the id was a database. Asking the two other
        endpoints turns that into a sentence the user can act on.
        """

        safe_id = _notion_id(object_id)
        for path, kind in (
            (f"/databases/{safe_id}", "database"),
            (f"/data_sources/{safe_id}", "data_source"),
        ):
            try:
                data = self._call("GET", path)
            except ProviderError as error:
                if error.details.get("notion_status") in (400, 404):
                    continue
                raise
            if isinstance(data, dict) and data.get("object") == kind:
                return kind
        return "unknown"

    def resolve_page(self, page_id: str) -> NotionPage:
        """Fetch the page, or explain that the id belongs to something else."""

        try:
            return self.get_page(page_id)
        except ProviderError as error:
            if error.details.get("notion_status") not in (400, 404):
                raise
            kind = self.object_kind(page_id)
            if kind in ("database", "data_source"):
                details = dict(error.details)
                details.update(
                    {
                        "object_kind": kind,
                        "object_id": page_id,
                        "hint_ar": HINTS_AR["not_a_page"],
                    }
                )
                raise ProviderError(
                    "not_a_page",
                    f"That id is a Notion {kind.replace('_', ' ')}, not a page. "
                    "Open a page inside it and copy that page's link instead.",
                    status=400,
                    details=details,
                ) from error
            raise

    def list_blocks(self, block_id: str, *, max_pages: int = 200) -> List[dict]:
        """Every child block, following ``next_cursor``.

        A page with more than 100 blocks used to be truncated at the first
        response; the cursor is what makes a long page import whole.
        """

        blocks: List[dict] = []
        cursor = None
        safe_id = _notion_id(block_id)
        for _ in range(max(1, max_pages)):
            path = f"/blocks/{safe_id}/children?page_size=100"
            if cursor:
                path += f"&start_cursor={urllib.parse.quote(cursor)}"
            data = self._call("GET", path)
            if not isinstance(data, dict):
                break
            blocks.extend(data.get("results", []))
            if not data.get("has_more"):
                break
            cursor = data.get("next_cursor")
            if not cursor:
                break
        return blocks

    def list_blocks_tree(
        self, block_id: str, *, max_depth: int = 4, budget: int = 4000
    ) -> List[dict]:
        """Every block under a page, with its own children attached.

        Notion returns one level per call and flags `has_children`. A toggle
        holding a toggle holding a list only arrives whole if each level is
        asked for, which is why the import used to see a toggle and no body.
        """

        spent = {"blocks": 0}

        def walk(parent_id: str, depth: int) -> List[dict]:
            if depth > max_depth or spent["blocks"] >= budget:
                return []
            blocks = self.list_blocks(parent_id)
            for block in blocks:
                if spent["blocks"] >= budget:
                    break
                spent["blocks"] += 1
                if block.get("has_children"):
                    block["children"] = walk(str(block.get("id", "")), depth + 1)
            return blocks

        return walk(block_id, 0)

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
            "parent": {"page_id": _notion_id(parent_page_id)},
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
        parent_id=(
            parent.get("page_id")
            or parent.get("database_id")
            or parent.get("data_source_id")
        ),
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
        status, _headers, raw = _with_retries(
            self.transport,
            method,
            url,
            headers,
            payload,
            on_retry=getattr(self, "on_retry", None),
        )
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

    def list_spreadsheets(
        self, page_size: int = 50, max_pages: int = 5
    ) -> List[Dict[str, str]]:
        """List spreadsheets, following Drive's `nextPageToken`.

        Drive returns 100 files at most per page; without the token a user with
        more than a hundred spreadsheets could not reach the rest.
        """

        found: List[Dict[str, str]] = []
        token = None
        for _ in range(max(1, max_pages)):
            params = {
                "q": "mimeType='application/vnd.google-apps.spreadsheet' and trashed=false",
                "pageSize": max(1, min(page_size, 100)),
                "fields": "nextPageToken,files(id,name,modifiedTime)",
            }
            if token:
                params["pageToken"] = token
            data = self._call("GET", f"{DRIVE_BASE}?{urllib.parse.urlencode(params)}")
            if not isinstance(data, dict):
                break
            for item in data.get("files", []):
                found.append(
                    {
                        "id": str(item.get("id", "")),
                        "name": str(item.get("name", "")),
                        "modified_time": item.get("modifiedTime"),
                    }
                )
            token = data.get("nextPageToken")
            if not token:
                break
        return found

    def test_connection(self) -> Dict[str, Any]:
        """Exchange the refresh token and read one spreadsheet name."""

        sheets = self.list_spreadsheets(page_size=5, max_pages=1)
        return {
            "ok": True,
            "detail": {
                "spreadsheets_visible_sample": len(sheets),
                "first_spreadsheets": [item["name"] for item in sheets[:5]],
            },
        }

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
