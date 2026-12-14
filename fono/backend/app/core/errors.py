"""Application error types shared by the service layer and the API layer."""

from __future__ import annotations

from typing import Any, Dict, Optional


class ApiError(Exception):
    """An error that maps directly onto an API error response.

    The API layer renders this as ``{"error": {"code", "message", "details"}}``
    with the given HTTP status code.
    """

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or {}

    def to_payload(self) -> Dict[str, Any]:
        return {
            "error": {
                "code": self.code,
                "message": self.message,
                "details": self.details,
            }
        }


def not_found(code: str, message: str, **details: Any) -> ApiError:
    return ApiError(404, code, message, details)


def conflict(code: str, message: str, **details: Any) -> ApiError:
    return ApiError(409, code, message, details)


def bad_request(code: str, message: str, **details: Any) -> ApiError:
    return ApiError(400, code, message, details)
