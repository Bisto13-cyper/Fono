"""Path safety for every filesystem operation.

The rules implemented here are the ones the specification requires:

* every requested path is resolved against the Vault root;
* path traversal is rejected, never "cleaned up and allowed";
* symlinks that resolve outside the Vault are refused;
* writes go through a temporary file and an atomic replace;
* names are validated so a file created through the API stays portable
  between Windows, macOS and Linux.
"""

from __future__ import annotations

import os
import re
import uuid
from pathlib import Path, PurePosixPath
from typing import Iterable, List, Optional

FONO_DIR_NAME = ".fono"

#: Characters that are not portable in a file name on Windows or macOS.
INVALID_NAME_CHARS = set('<>:"/\\|?*')

#: Windows device names, reserved with or without an extension.
WINDOWS_RESERVED_NAMES = {
    "con", "prn", "aux", "nul",
    *{f"com{i}" for i in range(1, 10)},
    *{f"lpt{i}" for i in range(1, 10)},
}

MAX_NAME_LENGTH = 255


class PathSafetyError(Exception):
    """Raised when a requested path is unsafe or a name is not portable."""

    def __init__(self, message: str, code: str = "unsafe_path") -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _looks_absolute(raw: str) -> bool:
    if raw.startswith("/") or raw.startswith("\\"):
        return True
    if re.match(r"^[A-Za-z]:", raw):
        return True
    return False


def normalize_rel_path(rel: Optional[str]) -> str:
    """Normalize a Vault-relative path.

    Returns a ``/`` separated relative path with no empty segments. Raises
    :class:`PathSafetyError` for anything that could escape the Vault. A ``..``
    segment is always rejected: Vault-relative paths never need one.
    """

    if rel is None:
        raise PathSafetyError("A relative path is required.")
    if not isinstance(rel, str):
        raise PathSafetyError("A relative path must be a string.")
    if "\x00" in rel:
        raise PathSafetyError("Paths may not contain null bytes.")

    raw = rel.strip()
    if raw in ("", "."):
        return ""
    if _looks_absolute(raw):
        raise PathSafetyError(
            "Absolute paths are not allowed. Use a path relative to the Vault root.",
            code="absolute_path",
        )

    unified = raw.replace("\\", "/")
    parts: List[str] = []
    for segment in unified.split("/"):
        if segment in ("", "."):
            continue
        if segment == "..":
            raise PathSafetyError(
                "Path traversal is not allowed: '..' segments are refused.",
                code="path_traversal",
            )
        if "\x00" in segment:
            raise PathSafetyError("Paths may not contain null bytes.")
        parts.append(segment)
    return "/".join(parts)


def validate_item_name(name: Optional[str]) -> str:
    """Validate a single file or folder name and return it unchanged."""

    if name is None:
        raise PathSafetyError("A name is required.")
    if not isinstance(name, str):
        raise PathSafetyError("A name must be a string.")
    candidate = name.strip()
    if not candidate:
        raise PathSafetyError("A name is required.")
    if candidate in (".", ".."):
        raise PathSafetyError("'.' and '..' are not valid names.")
    if "\x00" in candidate:
        raise PathSafetyError("Names may not contain null bytes.")
    if len(candidate) > MAX_NAME_LENGTH:
        raise PathSafetyError(
            f"Names may be at most {MAX_NAME_LENGTH} characters long.",
            code="name_too_long",
        )
    for char in candidate:
        if char in INVALID_NAME_CHARS:
            raise PathSafetyError(
                f"The character {char!r} is not allowed in a name.",
                code="invalid_name",
            )
        if ord(char) < 32:
            raise PathSafetyError(
                "Control characters are not allowed in a name.",
                code="invalid_name",
            )
    if candidate.endswith(".") or candidate.endswith(" "):
        raise PathSafetyError(
            "Names may not end with a dot or a space.", code="invalid_name"
        )
    stem = candidate.split(".")[0].lower()
    if stem in WINDOWS_RESERVED_NAMES:
        raise PathSafetyError(
            f"'{candidate}' is a reserved device name on Windows.",
            code="invalid_name",
        )
    return candidate


def split_name(name: str) -> tuple[str, str]:
    """Split a name into (stem, suffix) where suffix includes the dot."""

    path = PurePosixPath(name)
    return path.stem, path.suffix


class VaultRoot:
    """A resolved Vault root plus the path helpers every service uses."""

    def __init__(self, root: Path) -> None:
        resolved = Path(root).expanduser()
        if not resolved.exists() or not resolved.is_dir():
            raise PathSafetyError(
                f"Vault root does not exist or is not a directory: {resolved}",
                code="vault_not_found",
            )
        self.root = resolved.resolve()
        self._root_str = str(self.root)

    # -- conversion -----------------------------------------------------
    def absolute(self, rel: Optional[str]) -> Path:
        """Return the absolute path for a Vault-relative path.

        The result is verified to stay inside the Vault root, including after
        symlink resolution.
        """

        clean = normalize_rel_path(rel)
        candidate = self.root if clean == "" else self.root / Path(*clean.split("/"))
        self.assert_inside(candidate)
        return candidate

    def relpath(self, absolute: Path) -> str:
        """Return the Vault-relative path for an absolute path."""

        try:
            rel = Path(os.path.abspath(str(absolute))).relative_to(self.root)
        except ValueError as exc:  # pragma: no cover - defensive
            raise PathSafetyError(
                "The path is outside the Vault.", code="outside_vault"
            ) from exc
        return "/".join(part for part in rel.parts if part)

    def assert_inside(self, absolute: Path) -> None:
        """Raise when ``absolute`` escapes the Vault, following symlinks."""

        raw = os.path.abspath(str(absolute))
        try:
            common = os.path.commonpath([raw, self._root_str])
        except ValueError as exc:  # different drives on Windows
            raise PathSafetyError(
                "The path is outside the Vault.", code="outside_vault"
            ) from exc
        if common != self._root_str:
            raise PathSafetyError(
                "The path is outside the Vault.", code="outside_vault"
            )

        # Follow symlinks for anything that exists (or whose parent exists) so
        # a link pointing outside the Vault is refused before we touch it.
        probe = Path(raw)
        while not probe.exists() and probe.parent != probe:
            probe = probe.parent
        try:
            resolved = probe.resolve()
        except OSError:  # pragma: no cover - defensive
            resolved = probe
        try:
            resolved_common = os.path.commonpath([str(resolved), self._root_str])
        except ValueError as exc:
            raise PathSafetyError(
                "The path resolves outside the Vault.", code="outside_vault"
            ) from exc
        if resolved_common != self._root_str:
            raise PathSafetyError(
                "The path resolves outside the Vault through a symlink.",
                code="outside_vault",
            )

    # -- convenience ----------------------------------------------------
    @property
    def fono_dir(self) -> Path:
        return self.root / FONO_DIR_NAME

    @property
    def db_path(self) -> Path:
        return self.fono_dir / "database.sqlite"

    @property
    def trash_dir(self) -> Path:
        return self.fono_dir / "trash"

    @property
    def tmp_dir(self) -> Path:
        return self.fono_dir / "cache" / "tmp"

    @property
    def logs_dir(self) -> Path:
        return self.fono_dir / "logs"

    @property
    def backups_dir(self) -> Path:
        return self.fono_dir / "backups"

    @property
    def index_dir(self) -> Path:
        return self.fono_dir / "index"

    def is_fono_path(self, rel: str) -> bool:
        clean = normalize_rel_path(rel)
        return clean == FONO_DIR_NAME or clean.startswith(FONO_DIR_NAME + "/")

    def atomic_write_text(self, target: Path, text: str) -> None:
        """Write text through a temp file and an atomic replace."""

        self.assert_inside(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        self.tmp_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.tmp_dir / f"{uuid.uuid4().hex}.tmp"
        try:
            with open(tmp, "w", encoding="utf-8", newline="") as handle:
                handle.write(text)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, target)
        finally:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:  # pragma: no cover - best effort
                    pass

    def unique_name(self, parent_rel: str, name: str, marker: str = "copy") -> str:
        """Return a name that does not collide inside ``parent_rel``."""

        parent_abs = self.absolute(parent_rel)
        if not (parent_abs / name).exists():
            return name
        stem, suffix = split_name(name)
        # "Page 2", then "Page 3", the way a person numbers things. A hash or a
        # timestamp in a visible name makes a whole folder look like junk.
        index = 2
        while True:
            candidate = f"{stem} {index}{suffix}"
            if not (parent_abs / candidate).exists():
                return candidate
            index += 1
            if index > 999:  # pragma: no cover - defensive
                raise PathSafetyError(
                    "Could not find a free name.", code="name_conflict"
                )
