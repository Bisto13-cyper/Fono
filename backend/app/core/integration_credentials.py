"""Where integration credentials come from, and how their presence is reported.

Two sources, checked in this order:

1. environment variables (``FONO_NOTION_TOKEN``, ``FONO_GOOGLE_CLIENT_ID``,
   ``FONO_GOOGLE_CLIENT_SECRET``, ``FONO_GOOGLE_REFRESH_TOKEN``);
2. a JSON file in the Fono data directory, ``integrations.json``, which is
   outside the Vault and outside the repository.

The file is created by the user, never by Fono, and Fono never writes a secret
anywhere: no secret is stored in the database, in a log line, in an error
message or in an API response. ``describe()`` returns only whether a credential
is present, where it came from, and a short fingerprint that cannot be reversed
into the secret.

Fono is fully usable with no credentials at all: every integration endpoint
answers ``409 provider_not_configured`` with the exact steps to fix it, and every
local feature keeps working.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional

from ..core.config import Settings

NOTION_TOKEN = "FONO_NOTION_TOKEN"
GOOGLE_CLIENT_ID = "FONO_GOOGLE_CLIENT_ID"
GOOGLE_CLIENT_SECRET = "FONO_GOOGLE_CLIENT_SECRET"
GOOGLE_REFRESH_TOKEN = "FONO_GOOGLE_REFRESH_TOKEN"

CONFIG_FILENAME = "integrations.json"

NOTION_FIELDS = ("token",)
GOOGLE_FIELDS = ("client_id", "client_secret", "refresh_token")


@dataclass(frozen=True)
class CredentialStatus:
    """What may be said about a credential. Never the credential itself."""

    provider: str
    configured: bool
    source: Optional[str]
    missing: tuple
    fingerprint: Optional[str]

    def to_dict(self) -> Dict[str, object]:
        return {
            "provider": self.provider,
            "configured": self.configured,
            "source": self.source,
            "missing": list(self.missing),
            "fingerprint": self.fingerprint,
        }


def config_path(settings: Settings) -> Path:
    return Path(settings.data_dir) / CONFIG_FILENAME


def _read_file(settings: Settings) -> Dict[str, str]:
    path = config_path(settings)
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    flat: Dict[str, str] = {}
    for provider in ("notion", "google"):
        block = raw.get(provider)
        if isinstance(block, dict):
            for key, value in block.items():
                if isinstance(value, str) and value.strip():
                    flat[f"{provider}.{key}"] = value.strip()
    return flat


def _fingerprint(value: str) -> str:
    """A short, one-way tag so a user can tell two tokens apart."""

    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:8]


def _lookup(settings: Settings, env_name: str, file_key: str) -> tuple:
    env_value = os.environ.get(env_name, "").strip()
    if env_value:
        return env_value, "environment"
    file_value = _read_file(settings).get(file_key, "").strip()
    if file_value:
        return file_value, "file"
    return None, None


def notion_credentials(settings: Settings) -> Dict[str, str]:
    token, source = _lookup(settings, NOTION_TOKEN, "notion.token")
    if not token:
        return {}
    return {"token": token, "source": source}


def google_credentials(settings: Settings) -> Dict[str, str]:
    values = {}
    sources = set()
    for env_name, file_key, field in (
        (GOOGLE_CLIENT_ID, "google.client_id", "client_id"),
        (GOOGLE_CLIENT_SECRET, "google.client_secret", "client_secret"),
        (GOOGLE_REFRESH_TOKEN, "google.refresh_token", "refresh_token"),
    ):
        value, source = _lookup(settings, env_name, file_key)
        if value:
            values[field] = value
            sources.add(source)
    if len(values) != 3:
        return {}
    values["source"] = "environment" if sources == {"environment"} else "file"
    return values


def notion_status(settings: Settings) -> CredentialStatus:
    credentials = notion_credentials(settings)
    if not credentials:
        return CredentialStatus("notion", False, None, ("token",), None)
    return CredentialStatus(
        "notion", True, credentials["source"], (), _fingerprint(credentials["token"])
    )


def google_status(settings: Settings) -> CredentialStatus:
    credentials = google_credentials(settings)
    if not credentials:
        missing = tuple(
            field
            for field in GOOGLE_FIELDS
            if field not in google_credentials(settings)
        )
        return CredentialStatus("google_sheets", False, None, missing, None)
    return CredentialStatus(
        "google_sheets",
        True,
        credentials["source"],
        (),
        _fingerprint(credentials["client_id"]),
    )


def all_statuses(settings: Settings) -> list:
    return [notion_status(settings).to_dict(), google_status(settings).to_dict()]


SETUP_STEPS = {
    "notion": [
        "Open https://www.notion.so/my-integrations and create a new integration "
        "of type Internal.",
        "Copy its Internal Integration Secret. It starts with 'ntn_' or 'secret_', "
        "and it is shown once.",
        "Open the page you want to import in https://www.notion.so/ , choose the "
        "three dots > Connections, and add your integration. Without that, Notion "
        "answers 404 for the page.",
        "Put the secret in FONO_NOTION_TOKEN, or in integrations.json in the Fono "
        "data directory as {\"notion\": {\"token\": \"...\"}}.",
        "Restart Fono, then press Test connection below. It should say which pages "
        "it can see.",
    ],
    "google_sheets": [
        "Open https://console.cloud.google.com/ and create (or pick) a project.",
        "Enable the Sheets API at "
        "https://console.cloud.google.com/apis/library/sheets.googleapis.com and "
        "the Drive API at "
        "https://console.cloud.google.com/apis/library/drive.googleapis.com .",
        "Fill the OAuth consent screen at "
        "https://console.cloud.google.com/apis/credentials/consent : choose "
        "External, then Testing, and add your own Google account as a test user.",
        "Create credentials of type OAuth client ID, application type Desktop app, "
        "at https://console.cloud.google.com/apis/credentials , then copy the "
        "client id and the client secret.",
        "Get a refresh token once for the scopes "
        "https://www.googleapis.com/auth/spreadsheets and "
        "https://www.googleapis.com/auth/drive.readonly . The OAuth Playground at "
        "https://developers.google.com/oauthplayground does it: gear icon, tick "
        "Use your own OAuth credentials, paste the client id and secret, then "
        "authorise and copy the refresh token.",
        "Put the three values in FONO_GOOGLE_CLIENT_ID, "
        "FONO_GOOGLE_CLIENT_SECRET and FONO_GOOGLE_REFRESH_TOKEN, or in "
        "integrations.json under \"google\".",
        "Restart Fono, then press Test connection below. It should name a "
        "spreadsheet it can see.",
    ],
}
