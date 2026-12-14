"""Notion blocks to Markdown, with an honest list of what was not converted.

The conversion is deliberately explicit rather than clever: a block type Fono
understands becomes Markdown, a block type it does not is reported by type and
id so the user can look at it in Notion. Nothing is invented, and the job record
carries the list.
"""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

SUPPORTED = {
    "paragraph",
    "heading_1",
    "heading_2",
    "heading_3",
    "bulleted_list_item",
    "numbered_list_item",
    "to_do",
    "quote",
    "code",
    "divider",
    "callout",
    "image",
    "bookmark",
}

#: Blocks that are reported but do not stop an import.
KNOWN_UNSUPPORTED = {
    "child_page",
    "child_database",
    "table",
    "table_row",
    "toggle",
    "column_list",
    "column",
    "synced_block",
    "embed",
    "video",
    "file",
    "pdf",
    "audio",
    "equation",
    "link_preview",
    "template",
    "breadcrumb",
    "table_of_contents",
    "unsupported",
}


def _rich_text(items: Any) -> str:
    if not isinstance(items, list):
        return ""
    parts: List[str] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        text = str(item.get("plain_text", ""))
        if not text:
            continue
        href = item.get("href")
        annotations = item.get("annotations") or {}
        if annotations.get("code"):
            text = f"`{text}`"
        if annotations.get("bold"):
            text = f"**{text}**"
        if annotations.get("italic"):
            text = f"*{text}*"
        if annotations.get("strikethrough"):
            text = f"~~{text}~~"
        if href:
            text = f"[{text}]({href})"
        parts.append(text)
    return "".join(parts)


def _block_text(block: Dict[str, Any]) -> str:
    block_type = str(block.get("type", ""))
    payload = block.get(block_type) or {}
    if not isinstance(payload, dict):
        return ""
    return _rich_text(payload.get("rich_text"))


def block_to_markdown(block: Dict[str, Any]) -> Tuple[str, List[str]]:
    """One block to Markdown. Returns (markdown, list of attachment URLs)."""

    block_type = str(block.get("type", ""))
    payload = block.get(block_type) or {}
    if not isinstance(payload, dict):
        payload = {}
    attachments: List[str] = []

    if block_type == "paragraph":
        text = _block_text(block)
        return (f"{text}\n\n" if text else ""), attachments
    if block_type in ("heading_1", "heading_2", "heading_3"):
        level = {"heading_1": "#", "heading_2": "##", "heading_3": "###"}[block_type]
        text = _block_text(block)
        return (f"{level} {text}\n\n" if text else ""), attachments
    if block_type == "bulleted_list_item":
        return f"- {_block_text(block)}\n", attachments
    if block_type == "numbered_list_item":
        return f"1. {_block_text(block)}\n", attachments
    if block_type == "to_do":
        checked = "x" if payload.get("checked") else " "
        return f"- [{checked}] {_block_text(block)}\n", attachments
    if block_type == "quote":
        return f"> {_block_text(block)}\n\n", attachments
    if block_type == "callout":
        icon = (payload.get("icon") or {}).get("emoji") if isinstance(payload.get("icon"), dict) else None
        prefix = f"{icon} " if icon else ""
        return f"> {prefix}{_block_text(block)}\n\n", attachments
    if block_type == "code":
        language = str(payload.get("language", "") or "")
        code = _rich_text(payload.get("rich_text"))
        return f"```{language}\n{code}\n```\n\n", attachments
    if block_type == "divider":
        return "---\n\n", attachments
    if block_type == "image":
        kind = str(payload.get("type", ""))
        source = payload.get(kind) if isinstance(payload.get(kind), dict) else {}
        url = str(source.get("url", ""))
        caption = _rich_text(payload.get("caption"))
        if kind == "external" and url:
            return f"![{caption}]({url})\n\n", attachments
        if url:
            attachments.append(url)
            return f"![{caption}](ATTACHMENT:{url})\n\n", attachments
        return "", attachments
    if block_type == "bookmark":
        url = str(payload.get("url", ""))
        caption = _rich_text(payload.get("caption")) or url
        return (f"[{caption}]({url})\n\n" if url else ""), attachments
    return "", attachments


def blocks_to_markdown(blocks: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Convert a page's blocks, collecting unsupported ones by type."""

    lines: List[str] = []
    attachments: List[str] = []
    unsupported: List[Dict[str, str]] = []

    for block in blocks:
        if not isinstance(block, dict):
            continue
        block_type = str(block.get("type", ""))
        if block_type not in SUPPORTED:
            unsupported.append(
                {
                    "type": block_type,
                    "id": str(block.get("id", "")),
                    "reason": "Fono does not convert this block type yet.",
                }
            )
            continue
        markdown, found = block_to_markdown(block)
        lines.append(markdown)
        attachments.extend(found)

    body = "".join(lines)
    # List items are written one per line; a blank line between them would break
    # the list, so trailing newlines of list runs are collapsed.
    body = body.replace("\n\n- ", "\n- ").replace("\n\n1. ", "\n1. ")
    return {
        "markdown": body.rstrip() + ("\n" if body else ""),
        "attachments": attachments,
        "unsupported": unsupported,
        "unsupported_types": sorted({item["type"] for item in unsupported}),
    }
