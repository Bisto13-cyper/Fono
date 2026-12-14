"""Models for search, pages, tags, favorites, recent items and templates."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from .common import Pagination
from .items import ItemOut


class SearchHit(BaseModel):
    id: str
    kind: str
    name: str
    title: str
    rel_path: str
    ext: Optional[str] = None
    mime_type: Optional[str] = None
    size_bytes: int = 0
    modified_at: Optional[str] = None
    is_page: bool = False
    is_folder_index: bool = False
    score: float = Field(..., description="bm25 score; lower is a better match")
    snippet: str = Field("", description="Body excerpt with <mark> around the match")
    title_snippet: str = ""


class SearchFilters(BaseModel):
    folder_id: Optional[str] = None
    kind: Optional[str] = None
    ext: Optional[str] = None
    tag: Optional[str] = None
    modified_since: Optional[str] = None
    modified_until: Optional[str] = None
    sort: str = "relevance"


class SearchResponse(BaseModel):
    query: str
    match: str = Field(..., description="The FTS5 expression actually used")
    results: List[SearchHit]
    pagination: Pagination
    filters: SearchFilters
    took_ms: int
    indexed_rows: int


class PageInfo(BaseModel):
    item_id: str
    title: str
    title_source: str = Field(..., description="derived from the file, or manual override")
    icon: Optional[str] = None
    cover: Optional[str] = None
    is_folder_page: bool = False
    index_item_id: Optional[str] = None
    parent_page_id: Optional[str] = None
    updated_at: Optional[str] = None


class PageSummary(BaseModel):
    id: str
    title: str
    icon: Optional[str] = None
    rel_path: str
    kind: Optional[str] = None
    modified_at: Optional[str] = None


class BacklinkOut(BaseModel):
    id: str
    title: str
    name: str
    rel_path: str
    kind: str
    raw_target: str
    link_kind: str


class OutgoingLinkOut(BaseModel):
    raw_target: str
    link_kind: str
    resolved: bool
    target_id: Optional[str] = None
    target_title: Optional[str] = None
    target_rel_path: Optional[str] = None


class PageBreadcrumb(BaseModel):
    id: str
    title: str
    icon: Optional[str] = None
    rel_path: str


class PageOut(BaseModel):
    item: ItemOut
    page: PageInfo
    tags: List[str] = Field(default_factory=list)
    favorite: bool = False
    favorited_at: Optional[str] = None
    subpages: List[PageSummary] = Field(default_factory=list)
    backlinks: List[BacklinkOut] = Field(default_factory=list)
    outgoing_links: List[OutgoingLinkOut] = Field(default_factory=list)
    page_breadcrumbs: List[PageBreadcrumb] = Field(default_factory=list)


class PagePatchRequest(BaseModel):
    title: Optional[str] = Field(None, description="Page title override. Empty is refused.")
    icon: Optional[str] = Field(None, description="Short icon, for example an emoji.")
    cover: Optional[str] = Field(None, description="Cover image path relative to the page.")
    clear_icon: bool = False
    clear_cover: bool = False


class TagOut(BaseModel):
    id: str
    name: str
    color: Optional[str] = None
    count: int = 0


class TagListOut(BaseModel):
    tags: List[TagOut]


class ItemTagsOut(BaseModel):
    item_id: str
    tags: List[str]


class FavoriteOut(BaseModel):
    item_id: str
    favorite: bool


class RecentListOut(BaseModel):
    items: List[Dict[str, Any]]


class TemplateOut(BaseModel):
    name: str
    file_name: str
    title: str
    preview: str
    size_bytes: int


class TemplateListOut(BaseModel):
    templates: List[TemplateOut]


class TemplateCreateRequest(BaseModel):
    name: str = Field(..., description="Template name; '.md' is added if missing.")
    body: str = Field(..., description="Template text. {{title}} and {{date}} are substituted.")


class TemplateApplyRequest(BaseModel):
    file_name: str = Field(..., description="File name for the new page.")
    folder_id: Optional[str] = Field(None, description="Folder to create it in.")
