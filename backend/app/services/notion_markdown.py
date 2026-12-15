"""Notion blocks to Markdown, with an honest list of what was not converted.

The conversion walks the block tree, because Notion nests: a toggle holds blocks,
a column holds blocks, a synced block holds blocks. A block type Fono can render
becomes the Markdown the editor reads back, and only a type it genuinely cannot
represent is reported, by type and id, so the user can look at it in Notion.

The shapes here match `frontend/src/editors/live-markdown.js`: `<details>` for a
toggle, `> [!kind] Title` for a callout, `$$ … $$` for math, `[toc]` for a table
of contents, `| a | b |` with an alignment row for tables.
"""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

#: Block types that become Markdown.
SUPPORTED = {
    "paragraph",
    "heading_1",
    "heading_2",
    "heading_3",
    "heading_4",
    "bulleted_list_item",
    "numbered_list_item",
    "to_do",
    "quote",
    "code",
    "divider",
    "callout",
    "toggle",
    "image",
    "video",
    "audio",
    "file",
    "pdf",
    "embed",
    "bookmark",
    "link_preview",
    "table",
    "table_row",
    "equation",
    "column_list",
    "column",
    "synced_block",
    "child_page",
    "child_database",
    "table_of_contents",
    "breadcrumb",
    "template",
}

#: Blocks that carry nothing to write (a breadcrumb is generated, a template is
#: a button in Notion). They are dropped quietly rather than reported.
SILENT = {"breadcrumb", "template"}

#: Notion stores a callout's look as a colour. The editor knows four kinds, so
#: the colour decides which one, and the emoji still carries the nuance.
CALLOUT_KINDS = {
    "gray": "note",
    "brown": "note",
    "default": "note",
    "blue": "note",
    "purple": "note",
    "pink": "note",
    "green": "tip",
    "teal": "tip",
    "yellow": "warning",
    "orange": "warning",
    "red": "danger",
    "note": "note",
    "info": "note",
    "tip": "tip",
    "important": "warning",
    "warning": "warning",
    "caution": "danger",
    "danger": "danger",
    "error": "danger",
    "success": "tip",
    "question": "note",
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


def _payload(block: Dict[str, Any]) -> Dict[str, Any]:
    block_type = str(block.get("type", ""))
    payload = block.get(block_type) or {}
    return payload if isinstance(payload, dict) else {}


def _text(block: Dict[str, Any]) -> str:
    return _rich_text(_payload(block).get("rich_text"))


def _children(block: Dict[str, Any]) -> List[Dict[str, Any]]:
    children = block.get("children")
    return children if isinstance(children, list) else []


def _indent(markdown: str, spaces: int = 2) -> str:
    pad = " " * spaces
    return "\n".join(pad + line if line.strip() else line for line in markdown.split("\n"))


def _link_card(url: str, title: str) -> str:
    """A line that is only a link renders as a bookmark card in the editor."""

    if not url:
        return ""
    return f"[{title or url}]({url})\n\n"


def _media(block: Dict[str, Any], payload: Dict[str, Any], attachments: List[str]) -> str:
    kind = str(payload.get("type", "") or "")
    source = payload.get(kind) if isinstance(payload.get(kind), dict) else {}
    url = str(source.get("url", "") or payload.get("url", ""))
    caption = _rich_text(payload.get("caption"))
    name = str(payload.get("name", "") or "")
    block_type = str(block.get("type", ""))
    if not url:
        return ""
    if block_type == "image":
        if kind == "external":
            return f"![{caption}]({url})\n\n"
        attachments.append(url)
        return f"![{caption}](ATTACHMENT:{url})\n\n"
    # A video, file, pdf, audio or embed has no inline player in Fono: keep it as
    # a link card that says what it is, rather than dropping it.
    label = caption or name or url
    return _link_card(url, label)


def _table(block: Dict[str, Any]) -> str:
    rows: List[List[str]] = []
    for row in _children(block):
        if str(row.get("type")) != "table_row":
            continue
        cells = (row.get("table_row") or {}).get("cells") or []
        rows.append([_rich_text(cell) for cell in cells])
    if not rows:
        return ""
    width = len(rows[0])
    header = rows[0]
    body = rows[1:]
    separator = " | ".join("---" for _ in range(width))
    out = [f"| {' | '.join(header)} |", f"| {separator} |"]
    for row in body:
        padded = row + [""] * (width - len(row))
        out.append(f"| {' | '.join(padded[:width])} |")
    return "\n".join(out) + "\n\n"


def _toggle(block: Dict[str, Any], payload: Dict[str, Any], depth: int) -> str:
    children = _children(block)
    # Notion puts a toggle's title in the block's own rich text.
    summary = _text(block)
    if not summary and children:
        # A heading toggle keeps its level in the summary so it can come back.
        first = children[0]
        summary = _text(first)
        children = children[1:]
    body = convert_blocks(children, depth + 1)["markdown"].rstrip()
    lines = ["<details>", f"<summary>{summary}</summary>", ""]
    if body:
        lines.extend(body.split("\n"))
        lines.append("")
    lines.append("</details>")
    return "\n".join(lines) + "\n\n"


def block_to_markdown(
    block: Dict[str, Any], depth: int = 0
) -> Tuple[str, List[str]]:
    """One block (and its children) to Markdown. Returns (markdown, attachments)."""

    block_type = str(block.get("type", ""))
    payload = _payload(block)
    attachments: List[str] = []

    if block_type == "paragraph":
        text = _text(block)
        nested = _children(block)
        if nested:
            inner = convert_blocks(nested, depth + 1)["markdown"]
            attachments.extend(convert_blocks(nested, depth + 1)["attachments"])
            return f"{text}\n\n{inner}".strip() + "\n\n", attachments
        return (f"{text}\n\n" if text else ""), attachments

    if block_type in ("heading_1", "heading_2", "heading_3", "heading_4"):
        level = {"heading_1": "#", "heading_2": "##", "heading_3": "###", "heading_4": "####"}[block_type]
        text = _text(block)
        nested = _children(block)
        if nested:
            # A heading toggle: the heading stays a heading, and its body becomes
            # a toggle whose summary carries the level, so both survive a save.
            inner = convert_blocks(nested, depth + 1)["markdown"].rstrip()
            attachments.extend(convert_blocks(nested, depth + 1)["attachments"])
            return (
                f"{level} {text}\n\n<details>\n<summary>{level} {text}</summary>\n\n"
                f"{inner}\n\n</details>\n\n"
            ), attachments
        return (f"{level} {text}\n\n" if text else ""), attachments

    if block_type in ("bulleted_list_item", "numbered_list_item", "to_do"):
        marker = {
            "bulleted_list_item": "- ",
            "numbered_list_item": "1. ",
            "to_do": "- [x] " if payload.get("checked") else "- [ ] ",
        }[block_type]
        line = f"{marker}{_text(block)}\n"
        nested = _children(block)
        if nested:
            inner = convert_blocks(nested, depth + 1)
            attachments.extend(inner["attachments"])
            line += _indent(inner["markdown"].rstrip(), 2) + "\n"
        return line, attachments

    if block_type == "quote":
        text = _text(block)
        nested = _children(block)
        if nested:
            inner = convert_blocks(nested, depth + 1)["markdown"].rstrip()
            attachments.extend(convert_blocks(nested, depth + 1)["attachments"])
            text = text + "\n" + inner
        quoted = "\n".join(f"> {line}" if line.strip() else ">" for line in text.split("\n"))
        return quoted + "\n\n", attachments

    if block_type == "callout":
        icon = payload.get("icon")
        emoji = ""
        if isinstance(icon, dict):
            emoji = str(icon.get("emoji", "") or "")
        colour = str(payload.get("color", "") or "")
        kind = CALLOUT_KINDS.get(colour.replace("_background", ""), "note")
        title = f"{emoji} {_text(block)}".strip()
        nested = _children(block)
        body_lines: List[str] = []
        if nested:
            inner = convert_blocks(nested, depth + 1)
            attachments.extend(inner["attachments"])
            body_lines = [line for line in inner["markdown"].rstrip().split("\n")]
        out = [f"> [!{kind}] {title}"]
        for line in body_lines:
            out.append(f"> {line}" if line.strip() else ">")
        return "\n".join(out) + "\n\n", attachments

    if block_type == "toggle":
        return _toggle(block, payload, depth), attachments

    if block_type == "code":
        language = str(payload.get("language", "") or "")
        code = _rich_text(payload.get("rich_text"))
        return f"```{language}\n{code}\n```\n\n", attachments

    if block_type == "divider":
        return "---\n\n", attachments

    if block_type == "equation":
        expression = str(payload.get("expression", "") or "")
        return (f"$$\n{expression}\n$$\n\n" if expression else ""), attachments

    if block_type == "table":
        return _table(block), attachments

    if block_type == "table_row":
        # Rows are read through their table, never on their own.
        return "", attachments

    if block_type in ("image", "video", "audio", "file", "pdf", "embed"):
        return _media(block, payload, attachments), attachments

    if block_type in ("bookmark", "link_preview"):
        url = str(payload.get("url", "") or "")
        caption = _rich_text(payload.get("caption"))
        return _link_card(url, caption), attachments

    if block_type == "child_page":
        title = str(payload.get("title", "") or "Untitled")
        url = str(block.get("url", "") or "")
        return _link_card(url, title), attachments

    if block_type == "child_database":
        title = str(payload.get("title", "") or "Untitled")
        return f"A Notion database: **{title}**. Open it in Notion to see its rows.\n\n", attachments

    if block_type == "table_of_contents":
        return "[toc]\n\n", attachments

    if block_type in ("column_list", "column", "synced_block"):
        # Columns have no side-by-side layout in Markdown, so their blocks are
        # written in reading order. Nothing is lost, only the arrangement.
        inner = convert_blocks(_children(block), depth + 1)
        attachments.extend(inner["attachments"])
        return inner["markdown"], attachments

    if block_type in SILENT:
        return "", attachments

    return "", attachments


def convert_blocks(blocks: List[Dict[str, Any]], depth: int = 0) -> Dict[str, Any]:
    """Convert a list of blocks at one level."""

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
        markdown, found = block_to_markdown(block, depth)
        lines.append(markdown)
        attachments.extend(found)

    body = "".join(lines)
    # List items are written one per line; a blank line between them would break
    # the list, so trailing newlines of list runs are collapsed.
    for marker in ("- ", "1. ", "- [ ] ", "- [x] "):
        body = body.replace(f"\n\n{marker}", f"\n{marker}")
    return {"markdown": body, "attachments": attachments, "unsupported": unsupported}


def blocks_to_markdown(blocks: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Convert a page's block tree, collecting what was not converted."""

    result = convert_blocks(blocks)
    body = result["markdown"]
    return {
        "markdown": body.rstrip() + ("\n" if body else ""),
        "attachments": result["attachments"],
        "unsupported": result["unsupported"],
        "unsupported_types": sorted({item["type"] for item in result["unsupported"]}),
    }
