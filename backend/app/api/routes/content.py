"""Reading, saving and serving file content for the editors."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import FileResponse

from ...core.errors import bad_request
from ...schemas.content import AttachmentOut, ContentOut, ContentSaveRequest, VersionOut
from ...services import content_service
from ...services.vault_service import VaultContext
from ..deps import get_ctx

router = APIRouter(prefix="/files", tags=["content"])
attachments_router = APIRouter(prefix="/attachments", tags=["content"])

#: Types the browser may render inline. Everything else is a download, so user
#: HTML or JavaScript can never run in the app's origin.
INLINE_TYPES = {
    "image/png", "image/jpeg", "image/gif", "image/webp", "image/bmp", "image/avif",
}
SANDBOXED_TYPES = {"image/svg+xml"}


def serving_headers(mime: str, filename: str) -> dict:
    headers = {
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "no-store",
    }
    if mime in INLINE_TYPES:
        headers["Content-Disposition"] = f'inline; filename="{filename}"'
    elif mime in SANDBOXED_TYPES:
        headers["Content-Disposition"] = f'inline; filename="{filename}"'
        headers["Content-Security-Policy"] = (
            "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:"
        )
    else:
        headers["Content-Disposition"] = f'attachment; filename="{filename}"'
        headers["Content-Security-Policy"] = "sandbox; default-src 'none'"
    return headers


@router.get("/{item_id}/content", response_model=ContentOut)
def get_content(item_id: str, ctx: VaultContext = Depends(get_ctx)) -> ContentOut:
    """Read a file for the editor, with the version needed to save it back."""

    return ContentOut(**content_service.get_content(ctx, item_id))


@router.put("/{item_id}/content", response_model=ContentOut)
def put_content(
    item_id: str, payload: ContentSaveRequest, ctx: VaultContext = Depends(get_ctx)
) -> ContentOut:
    """Save a file.

    Refused with `409 content_conflict` when the file changed on disk since the
    version in `base_version`. `force: true` overwrites deliberately.
    """

    return ContentOut(
        **content_service.write_content(
            ctx,
            item_id,
            payload.content,
            payload.base_version,
            payload.force,
            payload.line_ending,
            payload.had_bom,
        )
    )


@router.get("/{item_id}/version", response_model=VersionOut)
def get_version(item_id: str, ctx: VaultContext = Depends(get_ctx)) -> VersionOut:
    """Cheap version check used to notice external changes while editing."""

    return VersionOut(**content_service.get_version(ctx, item_id))


@router.get("/{item_id}/raw")
def get_raw(item_id: str, ctx: VaultContext = Depends(get_ctx)) -> FileResponse:
    """Serve the bytes of a file.

    Images render inline; anything else is delivered as a download with a
    sandboxing CSP header, so a user's HTML can never execute in this origin.
    """

    target, mime, _size = content_service.raw_path(ctx, item_id)
    return FileResponse(
        path=str(target),
        media_type=mime,
        headers=serving_headers(mime, Path(target).name),
    )


@router.get("/{item_id}/asset")
def get_asset(
    item_id: str,
    path: str = Query(..., description="Path relative to the page, e.g. assets/logo.png"),
    ctx: VaultContext = Depends(get_ctx),
) -> FileResponse:
    """Serve an asset referenced by a page, resolved inside the Vault only."""

    target, mime = content_service.resolve_asset(ctx, item_id, path)
    return FileResponse(
        path=str(target),
        media_type=mime,
        headers=serving_headers(mime, Path(target).name),
    )


@attachments_router.post("", response_model=AttachmentOut, status_code=201)
def upload_attachment(
    page_id: str = Form(..., description="Page the attachment belongs to."),
    file: UploadFile = File(..., description="The file to copy into the Vault."),
    name: Optional[str] = Form(None, description="Optional name to store it under."),
    ctx: VaultContext = Depends(get_ctx),
) -> AttachmentOut:
    """Copy an uploaded file into `assets/` beside the page.

    The destination is fixed and predictable so the Markdown link Fono returns
    keeps working in any editor.
    """

    if not file.filename:
        raise bad_request("filename_required", "The upload needs a file name.")
    result = content_service.save_attachment(
        ctx, page_id, file.filename, file.file, name
    )
    return AttachmentOut(**result)


@router.get("/{item_id}/versions")
def list_versions(item_id: str, ctx: VaultContext = Depends(get_ctx)) -> Dict[str, Any]:
    """Saved versions of this page, newest first. They are files on disk."""

    return content_service.list_versions(ctx, item_id)


@router.get("/{item_id}/versions/{name}")
def read_version(
    item_id: str, name: str, ctx: VaultContext = Depends(get_ctx)
) -> Dict[str, Any]:
    """One saved version, as text."""

    return content_service.read_version(ctx, item_id, name)
