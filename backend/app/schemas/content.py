"""Content, version and attachment models."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field

from .items import ItemOut


class ContentOut(BaseModel):
    item: ItemOut
    version: str = Field(
        ...,
        description="SHA-256 of the bytes on disk. Send it back as base_version when saving.",
    )
    size_bytes: int
    modified_at: Optional[str] = None
    is_text: bool = Field(..., description="True for types the text editors can open.")
    editable: bool = Field(..., description="True when it is text and within the size limit.")
    encoding: str = "utf-8"
    line_ending: str = Field("lf", description="'lf' or 'crlf', detected from the file.")
    had_bom: bool = Field(False, description="True when the file starts with a UTF-8 BOM.")
    max_edit_bytes: int
    reason: Optional[str] = Field(
        None, description="Why the file is not editable, when it is not."
    )
    content: Optional[str] = Field(None, description="File text. Omitted for non-text files.")
    saved_at: Optional[str] = None


class ContentSaveRequest(BaseModel):
    content: str = Field(..., description="Full new text of the file.")
    base_version: Optional[str] = Field(
        None,
        description=(
            "The version you last read. When it no longer matches the disk the save is "
            "refused with 409 content_conflict, so nothing is overwritten blindly."
        ),
    )
    force: bool = Field(
        False, description="Write even if the version does not match. Explicit only."
    )
    line_ending: Optional[str] = Field(
        None, description="'lf' or 'crlf'. Omit to keep the file's current style."
    )
    had_bom: Optional[bool] = Field(
        None, description="Omit to keep the file's current BOM state."
    )


class VersionOut(BaseModel):
    item_id: str
    version: str
    size_bytes: int
    modified_at: Optional[str] = None


class AttachmentOut(BaseModel):
    item: ItemOut
    markdown_path: str = Field(
        ..., description="Path to use in Markdown, relative to the page, e.g. assets/logo.png"
    )
    markdown_snippet: str
    page_rel_path: str
    bytes_written: int
    created_assets_folder: bool
