"""Search, pages, tags, favorites, recent items and templates."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Body, Depends, Query

from ...schemas.organization import (
    FavoriteOut,
    ItemTagsOut,
    PageOut,
    PagePatchRequest,
    PageSummary,
    RecentListOut,
    SearchResponse,
    TagListOut,
    TagOut,
    TemplateApplyRequest,
    TemplateCreateRequest,
    TemplateListOut,
)
from ...services import pages_service, search_service
from ...services.vault_service import VaultContext, VaultManager
from ..deps import get_ctx, get_manager

search_router = APIRouter(prefix="/search", tags=["search"])
pages_router = APIRouter(prefix="/pages", tags=["pages"])
tags_router = APIRouter(tags=["tags"])
favorites_router = APIRouter(prefix="/favorites", tags=["favorites"])
recent_router = APIRouter(prefix="/recent", tags=["recent"])
templates_router = APIRouter(prefix="/templates", tags=["templates"])
index_router = APIRouter(prefix="/index", tags=["index"])
watcher_router = APIRouter(prefix="/watcher", tags=["watcher"])
graph_router = APIRouter(prefix="/graph", tags=["graph"])


# ---------------------------------------------------------------------------
# search
# ---------------------------------------------------------------------------
@search_router.get("", response_model=SearchResponse)
def search(
    q: str = Query(..., min_length=1, description="Words to look for. Quotes make a phrase."),
    folder_id: Optional[str] = Query(None, description="Limit to a folder and its subfolders."),
    kind: Optional[str] = Query(None, description="file or folder."),
    type: Optional[str] = Query(None, description="Extension such as md or csv."),
    tag: Optional[str] = Query(None, description="Only items carrying this tag."),
    modified_since: Optional[str] = Query(None, description="ISO date or timestamp."),
    modified_until: Optional[str] = Query(None, description="ISO date or timestamp."),
    sort: str = Query("relevance", description="relevance | modified | name"),
    page: int = Query(1, ge=1),
    page_size: Optional[int] = Query(None, ge=1, le=500),
    ctx: VaultContext = Depends(get_ctx),
) -> SearchResponse:
    """Full-text search over the FTS5 index.

    Never scans the Vault: it reads the index that the watcher and the save path
    keep up to date.
    """

    payload = search_service.search(
        ctx,
        q,
        folder_id=folder_id,
        kind=kind,
        ext=type,
        tag=tag,
        modified_since=modified_since,
        modified_until=modified_until,
        sort=sort,
        page=page,
        page_size=page_size,
    )
    return SearchResponse(**payload)


# ---------------------------------------------------------------------------
# pages
# ---------------------------------------------------------------------------
@pages_router.get("/{item_id}", response_model=PageOut)
def get_page(item_id: str, ctx: VaultContext = Depends(get_ctx)) -> PageOut:
    """Page metadata, tags, subpages, backlinks and outgoing links."""

    return PageOut(**pages_service.get_page(ctx, item_id))


@pages_router.patch("/{item_id}", response_model=PageOut)
def patch_page(
    item_id: str, payload: PagePatchRequest, ctx: VaultContext = Depends(get_ctx)
) -> PageOut:
    """Set a page's title, icon or cover.

    The title is an override stored in the database; the file's own heading is
    never rewritten.
    """

    return PageOut(
        **pages_service.update_page(
            ctx,
            item_id,
            title=payload.title,
            icon=payload.icon,
            cover=payload.cover,
            clear_icon=payload.clear_icon,
            clear_cover=payload.clear_cover,
        )
    )


@graph_router.get("/overview")
def graph_view(
    limit: int = Query(300, ge=10, le=2000),
    focus_id: Optional[str] = Query(None, description="Centre the view on this item."),
    ctx: VaultContext = Depends(get_ctx),
) -> Dict[str, Any]:
    """A capped link graph: the most connected pages, never the whole Vault."""

    return pages_service.graph(ctx, limit=limit, focus_id=focus_id)


@pages_router.get("/{item_id}/backlinks", response_model=List[Dict[str, Any]])
def backlinks(item_id: str, ctx: VaultContext = Depends(get_ctx)) -> List[Dict[str, Any]]:
    """Items that link to this page."""

    return pages_service.get_page(ctx, item_id)["backlinks"]


# ---------------------------------------------------------------------------
# tags
# ---------------------------------------------------------------------------
@tags_router.get("/tags", response_model=TagListOut)
def list_tags(ctx: VaultContext = Depends(get_ctx)) -> TagListOut:
    """Every tag with how many items carry it."""

    return TagListOut(**pages_service.list_tags(ctx))


@tags_router.get("/tags/{name}/items")
def tag_items(
    name: str,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=500),
    ctx: VaultContext = Depends(get_ctx),
) -> Dict[str, Any]:
    """Items carrying one tag."""

    return pages_service.items_with_tag(ctx, name, page=page, page_size=page_size)


@tags_router.post("/items/{item_id}/tags", response_model=ItemTagsOut)
def add_tag(
    item_id: str, name: str = Body(..., embed=True), ctx: VaultContext = Depends(get_ctx)
) -> ItemTagsOut:
    """Attach a tag to an item."""

    return ItemTagsOut(**pages_service.add_tag(ctx, item_id, name))


@tags_router.delete("/items/{item_id}/tags/{tag_id}", response_model=ItemTagsOut)
def remove_tag(
    item_id: str, tag_id: str, ctx: VaultContext = Depends(get_ctx)
) -> ItemTagsOut:
    """Detach a tag from an item."""

    return ItemTagsOut(**pages_service.remove_tag(ctx, item_id, tag_id))


# ---------------------------------------------------------------------------
# favorites and recent
# ---------------------------------------------------------------------------
@favorites_router.get("", response_model=RecentListOut)
def list_favorites(
    limit: int = Query(100, ge=1, le=500), ctx: VaultContext = Depends(get_ctx)
) -> RecentListOut:
    return RecentListOut(**pages_service.list_favorites(ctx, limit=limit))


@favorites_router.post("/{item_id}", response_model=FavoriteOut)
def add_favorite(item_id: str, ctx: VaultContext = Depends(get_ctx)) -> FavoriteOut:
    return FavoriteOut(**pages_service.add_favorite(ctx, item_id))


@favorites_router.delete("/{item_id}", response_model=FavoriteOut)
def remove_favorite(item_id: str, ctx: VaultContext = Depends(get_ctx)) -> FavoriteOut:
    return FavoriteOut(**pages_service.remove_favorite(ctx, item_id))


@recent_router.get("", response_model=RecentListOut)
def list_recent(
    limit: int = Query(30, ge=1, le=200), ctx: VaultContext = Depends(get_ctx)
) -> RecentListOut:
    """Recently opened files and pages."""

    return RecentListOut(**pages_service.list_recent(ctx, limit=limit))


@recent_router.post("/{item_id}", response_model=Dict[str, Any])
def touch_recent(item_id: str, ctx: VaultContext = Depends(get_ctx)) -> Dict[str, Any]:
    """Record that an item was opened."""

    pages_service.touch_recent(ctx, item_id)
    return {"item_id": item_id, "recorded": True}


# ---------------------------------------------------------------------------
# templates
# ---------------------------------------------------------------------------
@templates_router.get("", response_model=TemplateListOut)
def list_templates(ctx: VaultContext = Depends(get_ctx)) -> TemplateListOut:
    """Templates stored in `.fono/templates`."""

    return TemplateListOut(**pages_service.list_templates(ctx))


@templates_router.post("", response_model=TemplateListOut, status_code=201)
def create_template(
    payload: TemplateCreateRequest, ctx: VaultContext = Depends(get_ctx)
) -> TemplateListOut:
    return TemplateListOut(**pages_service.create_template(ctx, payload.name, payload.body))


@templates_router.post("/{name}/use", status_code=201)
def use_template(
    name: str, payload: TemplateApplyRequest, ctx: VaultContext = Depends(get_ctx)
) -> Dict[str, Any]:
    """Create a new page from a template, substituting the title and date."""

    result = pages_service.apply_template(
        ctx, name, payload.file_name, payload.folder_id
    )
    return {
        "item": result["item"],
        "template": result["template"],
        "preview": result["content"][:400],
    }


# ---------------------------------------------------------------------------
# index maintenance
# ---------------------------------------------------------------------------
@index_router.get("/status")
def index_status(
    ctx: VaultContext = Depends(get_ctx), manager: VaultManager = Depends(get_manager)
) -> Dict[str, Any]:
    """What the index and the watcher are doing right now."""

    status = search_service.index_stats(ctx)
    status["watcher"] = manager.watcher_status()
    status["schema_version"] = ctx.vault.schema_version
    return status


@index_router.post("/rebuild")
def rebuild_index(
    ctx: VaultContext = Depends(get_ctx), manager: VaultManager = Depends(get_manager)
) -> Dict[str, Any]:
    """Throw the derived tables away and rebuild them from the files.

    The item index is reconciled first, so the result is exactly what a fresh
    scan of the Vault would produce.
    """

    from ...services import organize_service

    scan = manager.rescan(ctx)
    derived = organize_service.rebuild_derived(ctx)
    status = search_service.index_stats(ctx)
    return {
        "scan": scan,
        "derived": derived,
        "index": status,
        "watcher": manager.watcher_status(),
    }


@watcher_router.get("")
def watcher_status(manager: VaultManager = Depends(get_manager)) -> Dict[str, Any]:
    """Is the watcher running, how often does it poll, when did it last look."""

    return manager.watcher_status()


@watcher_router.post("/tick")
def watcher_tick(manager: VaultManager = Depends(get_manager)) -> Dict[str, Any]:
    """Poll the Vault once, right now, instead of waiting for the next interval.

    The sidebar uses this for its "check now" button; the tests use it so the
    watcher path can be exercised without sleeping.
    """

    watcher = manager.watcher
    if watcher is None:
        return {"ran": False, "reason": "watcher is not running", "status": manager.watcher_status()}
    changes = watcher.tick()
    return {"ran": True, "changes": changes, "status": manager.watcher_status()}
