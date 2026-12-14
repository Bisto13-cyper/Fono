"""Path safety tests: the rules every operation depends on."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[2]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.paths import (  # noqa: E402
    PathSafetyError,
    VaultRoot,
    normalize_rel_path,
    validate_item_name,
)


class TestNormalizeRelPath:
    def test_plain_path(self) -> None:
        assert normalize_rel_path("Notes/Ideas.md") == "Notes/Ideas.md"

    def test_leading_dot_slash_is_collapsed(self) -> None:
        assert normalize_rel_path("./Notes//Ideas.md") == "Notes/Ideas.md"

    def test_empty_means_root(self) -> None:
        assert normalize_rel_path("") == ""
        assert normalize_rel_path(".") == ""

    def test_windows_separators_become_forward_slashes(self) -> None:
        assert normalize_rel_path("Notes\\Sub\\Idea.md") == "Notes/Sub/Idea.md"

    @pytest.mark.parametrize(
        "bad",
        [
            "../../etc/passwd",
            "..\\..\\windows\\win.ini",
            "Notes/../../etc/passwd",
            "Notes/../Ideas.md",
            "..",
        ],
    )
    def test_traversal_is_rejected(self, bad: str) -> None:
        with pytest.raises(PathSafetyError) as excinfo:
            normalize_rel_path(bad)
        assert excinfo.value.code in {"path_traversal", "absolute_path"}

    @pytest.mark.parametrize(
        "bad", ["/etc/passwd", "C:\\Windows\\win.ini", "c:/Windows", "\\\\server\\share"]
    )
    def test_absolute_paths_are_rejected(self, bad: str) -> None:
        with pytest.raises(PathSafetyError):
            normalize_rel_path(bad)

    def test_null_byte_is_rejected(self) -> None:
        with pytest.raises(PathSafetyError):
            normalize_rel_path("Notes/Ideas\x00.md")

    def test_none_is_rejected(self) -> None:
        with pytest.raises(PathSafetyError):
            normalize_rel_path(None)  # type: ignore[arg-type]


class TestValidateItemName:
    @pytest.mark.parametrize(
        "name", ["Ideas.md", "My Notes", "بيت.md", "2026-plan.txt", "a.b.c.md"]
    )
    def test_valid_names(self, name: str) -> None:
        assert validate_item_name(name) == name

    def test_empty_name_is_rejected(self) -> None:
        with pytest.raises(PathSafetyError):
            validate_item_name("   ")

    @pytest.mark.parametrize("name", ["a/b.md", "a\\b.md", "con", "NUL.txt", "PRN"])
    def test_separators_and_reserved_names_are_rejected(self, name: str) -> None:
        with pytest.raises(PathSafetyError):
            validate_item_name(name)

    @pytest.mark.parametrize("name", ["bad:name.md", "bad?name.md", "bad*name.md"])
    def test_invalid_characters_are_rejected(self, name: str) -> None:
        with pytest.raises(PathSafetyError):
            validate_item_name(name)

    def test_trailing_dot_is_rejected(self) -> None:
        with pytest.raises(PathSafetyError):
            validate_item_name("trailing.")

    def test_surrounding_spaces_are_trimmed(self) -> None:
        assert validate_item_name("  trailing ") == "trailing"

    def test_too_long_is_rejected(self) -> None:
        with pytest.raises(PathSafetyError):
            validate_item_name("a" * 300 + ".md")

    def test_dot_names_are_rejected(self) -> None:
        with pytest.raises(PathSafetyError):
            validate_item_name("..")


class TestVaultRoot:
    def test_absolute_resolves_inside(self, tmp_path: Path) -> None:
        vault = VaultRoot(tmp_path)
        assert vault.absolute("Notes/Ideas.md") == (tmp_path / "Notes" / "Ideas.md").resolve()

    def test_root_relative_is_the_root(self, tmp_path: Path) -> None:
        vault = VaultRoot(tmp_path)
        assert vault.absolute("") == tmp_path.resolve()

    def test_escape_is_rejected(self, tmp_path: Path) -> None:
        vault = VaultRoot(tmp_path)
        with pytest.raises(PathSafetyError):
            vault.absolute("../outside.txt")

    def test_relpath_round_trip(self, tmp_path: Path) -> None:
        vault = VaultRoot(tmp_path)
        assert vault.relpath(tmp_path / "a" / "b.md") == "a/b.md"

    @pytest.mark.skipif(sys.platform == "win32", reason="symlinks need extra rights on Windows")
    def test_symlink_out_of_vault_is_rejected(self, tmp_path: Path) -> None:
        vault_dir = tmp_path / "vault"
        vault_dir.mkdir()
        outside = tmp_path / "outside"
        outside.mkdir()
        (outside / "secret.txt").write_text("secret", encoding="utf-8")
        os.symlink(outside, vault_dir / "link")
        vault = VaultRoot(vault_dir)
        with pytest.raises(PathSafetyError) as excinfo:
            vault.absolute("link/secret.txt")
        assert excinfo.value.code == "outside_vault"

    @pytest.mark.skipif(sys.platform == "win32", reason="symlinks need extra rights on Windows")
    def test_symlink_inside_vault_is_allowed(self, tmp_path: Path) -> None:
        vault_dir = tmp_path / "vault"
        (vault_dir / "real").mkdir(parents=True)
        (vault_dir / "real" / "note.md").write_text("hi", encoding="utf-8")
        os.symlink(vault_dir / "real", vault_dir / "alias")
        vault = VaultRoot(vault_dir)
        resolved = vault.absolute("alias/note.md")
        assert resolved.exists()
        assert resolved.read_text(encoding="utf-8") == "hi"

    def test_atomic_write_leaves_no_temp_files(self, tmp_path: Path) -> None:
        vault = VaultRoot(tmp_path)
        vault.atomic_write_text(tmp_path / "note.md", "hello")
        assert (tmp_path / "note.md").read_text(encoding="utf-8") == "hello"
        leftovers = list((tmp_path / ".fono" / "cache" / "tmp").glob("*"))
        assert leftovers == []

    def test_missing_root_is_refused(self, tmp_path: Path) -> None:
        with pytest.raises(PathSafetyError):
            VaultRoot(tmp_path / "nope")
