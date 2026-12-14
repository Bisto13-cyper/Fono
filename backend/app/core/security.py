"""Local-only guards: origin checks and safe headers.

Fono is a localhost application. State-changing requests must come from the
local app origin, so a page on another site cannot drive the local API even if
the browser attaches credentials.
"""

from __future__ import annotations

from typing import Iterable, Optional, Tuple
from urllib.parse import urlparse

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from .config import LOCAL_ORIGIN_HOSTS

STATE_CHANGING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def origin_is_local(origin: str, extra_origins: Iterable[str] = ()) -> bool:
    if not origin:
        return False
    if origin in set(extra_origins):
        return True
    parsed = urlparse(origin)
    if parsed.scheme not in ("http", "https"):
        return False
    return (parsed.hostname or "") in LOCAL_ORIGIN_HOSTS


def is_trusted_origin(
    origin: Optional[str], host: Optional[str], extra_origins: Iterable[str] = ()
) -> bool:
    """Decide whether a request may change state.

    A browser always sends ``Origin`` for cross-site requests and for
    same-origin non-GET requests in modern browsers, so a missing ``Origin``
    with a local ``Host`` is allowed for command line clients (curl, the test
    suite) and rejected when the ``Host`` is not local.
    """

    if origin:
        return origin_is_local(origin, extra_origins)
    if not host:
        return False
    hostname = host.split(":")[0]
    return hostname in LOCAL_ORIGIN_HOSTS


class OriginGuardMiddleware(BaseHTTPMiddleware):
    """Reject cross-origin state-changing requests."""

    def __init__(self, app, extra_origins: Tuple[str, ...] = ()) -> None:
        super().__init__(app)
        self.extra_origins = tuple(extra_origins)

    async def dispatch(self, request: Request, call_next) -> Response:
        if request.method in STATE_CHANGING_METHODS:
            origin = request.headers.get("origin")
            host = request.headers.get("host")
            if not is_trusted_origin(origin, host, self.extra_origins):
                return JSONResponse(
                    status_code=403,
                    content={
                        "error": {
                            "code": "untrusted_origin",
                            "message": (
                                "This request did not come from the local Fono app."
                            ),
                            "details": {"origin": origin, "host": host},
                        }
                    },
                )
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        return response
