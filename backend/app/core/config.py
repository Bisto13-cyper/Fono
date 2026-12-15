"""Configuration for the Fono local server.

Two kinds of configuration live here:

* :class:`Settings` - process level settings read from the environment.
* :class:`AppConfigStore` - the small JSON file that remembers which Vault is
  currently open. It lives in the Fono data directory (``~/.fono`` by default),
  never inside the Vault, so that opening a Vault never depends on a previous
  Vault.
"""

from __future__ import annotations

import json
import os
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

APP_NAME = "Fono"
VERSION = "0.6.0"

DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 500
DEFAULT_MAX_EDIT_BYTES = 5 * 1024 * 1024      # 5 MB for the text editors
DEFAULT_MAX_UPLOAD_BYTES = 25 * 1024 * 1024   # 25 MB per attachment upload
DEFAULT_TRASH_RETENTION_DAYS = 30
TRASH_RETENTION_ENV = "FONO_TRASH_RETENTION_DAYS"

LOCAL_ORIGIN_HOSTS = ("127.0.0.1", "localhost", "::1")


def _env_str(name: str, default: str) -> str:
    value = os.environ.get(name)
    return value if value else default


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    """Process level settings."""

    data_dir: Path
    host: str = "127.0.0.1"
    port: int = 8000
    default_page_size: int = DEFAULT_PAGE_SIZE
    max_page_size: int = MAX_PAGE_SIZE
    trash_retention_days: int = DEFAULT_TRASH_RETENTION_DAYS
    scan_on_open: bool = True
    extra_origins: Tuple[str, ...] = field(default_factory=tuple)
    max_edit_bytes: int = DEFAULT_MAX_EDIT_BYTES
    max_upload_bytes: int = DEFAULT_MAX_UPLOAD_BYTES
    watch_enabled: bool = True
    watch_interval_seconds: float = 3.0

    @property
    def config_path(self) -> Path:
        return self.data_dir / "config.json"

    @property
    def log_path(self) -> Path:
        return self.data_dir / "logs" / "fono.log"

    def allowed_origins(self) -> Tuple[str, ...]:
        base = (
            f"http://127.0.0.1:{self.port}",
            f"http://localhost:{self.port}",
        )
        return tuple(dict.fromkeys(base + tuple(self.extra_origins)))


def load_settings() -> Settings:
    """Build :class:`Settings` from the environment.

    ``FONO_DATA_DIR``   application data directory (default ``~/.fono``)
    ``FONO_HOST``       bind address (default 127.0.0.1, never 0.0.0.0 by default)
    ``FONO_PORT``       port (default 8000)
    ``FONO_TRASH_RETENTION_DAYS``  Trash retention in days (default 30)
    ``FONO_SCAN_ON_OPEN``          rescan the Vault when it is opened (default on)
    ``FONO_EXTRA_ORIGINS``         comma separated extra origins for CORS
    ``FONO_MAX_EDIT_BYTES``        largest file the text editors will open (default 5 MB)
    ``FONO_MAX_UPLOAD_BYTES``      largest attachment upload (default 25 MB)
    ``FONO_WATCH``                 poll the Vault for external changes (default on)
    ``FONO_WATCH_INTERVAL``        seconds between watcher polls (default 3)
    """

    data_dir = Path(
        _env_str("FONO_DATA_DIR", str(Path.home() / ".fono"))
    ).expanduser()
    extra = tuple(
        origin.strip()
        for origin in _env_str("FONO_EXTRA_ORIGINS", "").split(",")
        if origin.strip()
    )
    return Settings(
        data_dir=data_dir,
        host=_env_str("FONO_HOST", "127.0.0.1"),
        port=_env_int("FONO_PORT", 8000),
        default_page_size=_env_int("FONO_DEFAULT_PAGE_SIZE", DEFAULT_PAGE_SIZE),
        max_page_size=_env_int("FONO_MAX_PAGE_SIZE", MAX_PAGE_SIZE),
        trash_retention_days=max(
            1, _env_int(TRASH_RETENTION_ENV, DEFAULT_TRASH_RETENTION_DAYS)
        ),
        scan_on_open=_env_bool("FONO_SCAN_ON_OPEN", True),
        extra_origins=extra,
        max_edit_bytes=max(1024, _env_int("FONO_MAX_EDIT_BYTES", DEFAULT_MAX_EDIT_BYTES)),
        max_upload_bytes=max(
            1024, _env_int("FONO_MAX_UPLOAD_BYTES", DEFAULT_MAX_UPLOAD_BYTES)
        ),
        watch_enabled=_env_bool("FONO_WATCH", True),
        watch_interval_seconds=max(1.0, _env_int("FONO_WATCH_INTERVAL", 3)),
    )


class AppConfigStore:
    """Reads and writes the active-Vault pointer.

    v1 supports a single active Vault (see docs/decisions.md). The store keeps
    the id and the absolute root path so a request can open the right database
    without guessing.
    """

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.RLock()

    def read(self) -> Dict[str, Any]:
        with self._lock:
            if not self.path.exists():
                return {}
            try:
                with open(self.path, "r", encoding="utf-8") as handle:
                    data = json.load(handle)
            except (json.JSONDecodeError, OSError):
                return {}
            return data if isinstance(data, dict) else {}

    def write(self, data: Dict[str, Any]) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".json.tmp")
            with open(tmp, "w", encoding="utf-8") as handle:
                json.dump(data, handle, indent=2, sort_keys=True)
                handle.write("\n")
            os.replace(tmp, self.path)

    def active_vault(self) -> Optional[Dict[str, str]]:
        data = self.read()
        vault_id = data.get("active_vault_id")
        root_path = data.get("active_vault_path")
        if not vault_id or not root_path:
            return None
        return {"id": str(vault_id), "root_path": str(root_path)}

    def set_active_vault(self, vault_id: str, root_path: str) -> None:
        data = self.read()
        data["active_vault_id"] = vault_id
        data["active_vault_path"] = root_path
        data["fono_version"] = VERSION
        self.write(data)

    def clear_active_vault(self) -> None:
        data = self.read()
        data.pop("active_vault_id", None)
        data.pop("active_vault_path", None)
        data["fono_version"] = VERSION
        self.write(data)
