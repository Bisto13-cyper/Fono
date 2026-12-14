"""Item (file or folder) request and response models."""

from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field

from .common import Pagination, SortInfo


class ItemOut(BaseModel):
    id: str = Field(..., description="Stable internal id. Never changes on rename or move.")
    parent_id: Optional[str] = None
    kind: str = Field(..., description="file or folder")
    name: str
    rel_path: str = Field(..., description="Path relative to the Vault root, '/' separated.")
    ext: Optional[str] = Field(None, description="Lower-case extension including the dot.")
    mime_type: Optional[str] = None
    size_bytes: int = Field(0, description="0 for folders.")
    created_at: Optional[str] = None
    modified_at: Optional[str] = None
    is_page: bool = Field(False, description="True for .md, .markdown, .html and .htm files.")
    is_folder_index: bool = Field(False, description="True for index.md inside a folder.")
    has_children: Optional[bool] = Field(
        None, description="Folders only: whether this folder has any child."
    )


class RestoreResponse(ItemOut):
    restored_from_trash_id: str = Field(
        ..., description="Trash entry that was restored."
    )
    note: Optional[str] = Field(
        None,
        description=(
            "Set when the item could not return to its original folder and was "
            "restored to the Vault root instead."
        ),
    )


class FolderRef(BaseModel):
    id: str
    name: str
    rel_path: str
    kind: str


class Breadcrumb(BaseModel):
    id: str
    name: str
    rel_path: str
    kind: str


class FileListResponse(BaseModel):
    folder: FolderRef
    breadcrumbs: List[Breadcrumb]
    items: List[ItemOut]
    pagination: Pagination
    sort: SortInfo


class ItemPatchRequest(BaseModel):
    name: str = Field(
        ...,
        min_length=1,
        description="New name for the item. The extension is part of the name.",
        examples=["Meeting notes.md"],
    )


class MoveRequest(BaseModel):
    destination_folder_id: Optional[str] = Field(
        None,
        description=(
            "Folder id to move into. Omit to keep the current folder; use 'root' "
            "for the Vault root."
        ),
    )


class CopyRequest(BaseModel):
    destination_folder_id: Optional[str] = Field(
        None,
        description=(
            "Folder id to copy into. Omit to duplicate in place; use 'root' for "
            "the Vault root."
        ),
    )
    name: Optional[str] = Field(
        None,
        description="Optional name for the copy. Defaults to the original name with ' (copy)'.",
    )


class FolderTreeFolder(BaseModel):
    id: str
    name: str
    rel_path: str
    has_children: bool = Field(
        ..., description="Whether this folder has child folders, so the tree can draw its arrow."
    )


class FolderTreeParent(BaseModel):
    id: str
    name: str
    rel_path: str


class FolderTreeResponse(BaseModel):
    parent: FolderTreeParent
    folders: List[FolderTreeFolder]
