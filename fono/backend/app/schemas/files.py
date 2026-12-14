"""File and folder creation models."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class FileCreateRequest(BaseModel):
    folder_id: Optional[str] = Field(
        None, description="Folder to create the file in. Omit or use 'root' for the Vault root."
    )
    name: str = Field(
        ...,
        min_length=1,
        description="File name including the extension, for example 'Ideas.md'.",
        examples=["Ideas.md"],
    )
    content: Optional[str] = Field(
        "",
        description="Optional initial text. Fono never overwrites an existing file.",
    )


class FolderCreateRequest(BaseModel):
    parent_id: Optional[str] = Field(
        None, description="Folder to create inside. Omit or use 'root' for the Vault root."
    )
    name: str = Field(..., min_length=1, examples=["Projects"])
