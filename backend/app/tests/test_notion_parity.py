"""Import his page shape: Arabic title, nested toggles, callout, table, code.

The fixture is the shape his Notion page had in the screenshot: a toggle holding
toggles, a callout, a table, a code block, and mixed Arabic/English paragraphs.
The import must produce Markdown the editor can render, and report nothing it can
render as unsupported.
"""

from __future__ import annotations

import json
import pathlib

import pytest
from fastapi.testclient import TestClient

from app.services import integration_service, providers
from app.services.notion_markdown import blocks_to_markdown

PAGE_ID = "2f1b3c4d-5e6f-7a8b-9c0d-1e2f3a4b5c6d"


def rich_text(text: str) -> list:
    return [{"type": "text", "plain_text": text, "href": None, "annotations": {}}]


_counter = {"n": 0}


def _next_id() -> str:
    _counter["n"] += 1
    return f"00000000-0000-4000-8000-{_counter['n']:012d}"


def paragraph(text: str) -> dict:
    return {"id": _next_id(), "type": "paragraph", "has_children": False,
            "paragraph": {"rich_text": rich_text(text)}}


def toggle(title: str, children: list) -> dict:
    return {
        "id": _next_id(),
        "type": "toggle",
        "has_children": True,
        "toggle": {"rich_text": rich_text(title), "color": "default"},
        "children": children,
    }


def callout(text: str, colour: str = "yellow_background", emoji: str = "💡") -> dict:
    return {
        "id": _next_id(),
        "type": "callout",
        "has_children": False,
        "callout": {
            "rich_text": rich_text(text),
            "icon": {"type": "emoji", "emoji": emoji},
            "color": colour,
        },
    }


def code(text: str, language: str = "python") -> dict:
    return {
        "id": _next_id(),
        "type": "code",
        "has_children": False,
        "code": {"rich_text": rich_text(text), "language": language},
    }


def table(rows: list) -> dict:
    return {
        "id": _next_id(),
        "type": "table",
        "has_children": True,
        "table": {"table_width": len(rows[0]), "has_column_header": True},
        "children": [
            {
                "id": _next_id(),
                "type": "table_row",
                "has_children": False,
                "table_row": {"cells": [rich_text(cell) for cell in row]},
            }
            for index, row in enumerate(rows)
        ],
    }


HIS_PAGE = [
    {"id": _next_id(), "type": "heading_1", "has_children": False,
     "heading_1": {"rich_text": rich_text("أفكار:")}},
    paragraph("A first line in English, then عربي في نفس السطر, then back."),
    toggle("المشروع", [
        paragraph("الخطوة الأولى"),
        toggle("التفاصيل", [
            paragraph("مستوى تالت"),
            toggle("أعمق", [paragraph("آخر مستوى")]),
        ]),
    ]),
    callout("لا تنسَ النسخ الاحتياطي", "red_background", "⚠️"),
    code('def greet(name):\n    return f"hello {name}"', "python"),
    table([["المكان", "Cost"], ["الإسكندرية", "400"]]),
    {"id": _next_id(), "type": "table_of_contents", "has_children": False,
     "table_of_contents": {"color": "default"}},
    {"id": _next_id(), "type": "equation", "has_children": False,
     "equation": {"expression": "e = mc^2"}},
]


class TreeNotion:
    """Serves the page and its block tree, one level per call."""

    def __init__(self):
        self.calls = []

    def __call__(self, method, url, headers, body):
        self.calls.append(url)
        if "/pages/" in url and method == "GET":
            return 200, {}, json.dumps({
                "object": "page",
                "id": PAGE_ID,
                "url": f"https://www.notion.so/{PAGE_ID.replace('-', '')}",
                "parent": {"type": "page_id", "page_id": "11111111-2222-3333-4444-555555555555"},
                "properties": {"title": {"type": "title", "title": rich_text("أفكار:")}},
                "last_edited_time": "2026-12-15T09:00:00Z",
            }).encode()
        if "/blocks/" in url and "children" in url:
            block_id = url.split("/blocks/")[1].split("/")[0]
            if block_id == PAGE_ID:
                results = HIS_PAGE
            else:
                results = next(
                    (block.get("children", []) for block in _walk(HIS_PAGE)
                     if block.get("id") == block_id),
                    [],
                )
            return 200, {}, json.dumps({"results": results, "has_more": False}).encode()
        return 200, {}, b"{}"


def _walk(blocks):
    for block in blocks:
        yield block
        yield from _walk(block.get("children", []))


@pytest.fixture()
def imported(opened: dict, monkeypatch):
    transport = TreeNotion()
    provider = providers.NotionProvider("fake-token", transport=transport)

    def build(settings, name, transport=None):
        return provider

    monkeypatch.setattr(integration_service, "build_provider", build)
    client: TestClient = opened["client"]
    response = client.post("/api/integrations/notion/import", json={"page_id": PAGE_ID})
    assert response.status_code == 200, response.text
    body = response.json()
    content = client.get(f"/api/files/{body['item']['id']}/content").json()["content"]
    return {"body": body, "content": content, "transport": transport}


def test_his_page_imports_without_reporting_anything_it_can_render(imported) -> None:
    assert imported["body"]["unsupported_blocks"] == []
    assert imported["body"]["warnings"] == 0


def test_a_toggle_becomes_details_with_its_body(imported) -> None:
    content = imported["content"]
    assert "<details>" in content
    assert "<summary>المشروع</summary>" in content
    assert "الخطوة الأولى" in content


def test_nested_toggles_nest_to_the_same_depth(imported) -> None:
    content = imported["content"]
    assert content.count("<details>") == 3
    assert content.count("</details>") == 3
    # The deepest body sits after the innermost summary.
    deepest = content.index("آخر مستوى")
    assert content.index("<summary>أعمق</summary>") < deepest
    assert content.rindex("</details>") > deepest


def test_callout_code_table_math_and_toc_all_convert(imported) -> None:
    content = imported["content"]
    assert "> [!danger] ⚠️ لا تنسَ النسخ الاحتياطي" in content
    assert "```python" in content
    assert '| المكان | Cost |' in content
    assert "$$\ne = mc^2\n$$" in content
    assert "[toc]" in content


def test_the_arabic_heading_keeps_its_colon_on_the_right(imported) -> None:
    # The colon is part of the text, so it saves as typed; the editor decides the
    # visual side with dir="auto".
    assert "# أفكار:" in imported["content"]


def test_the_converted_page_round_trips_through_the_converter(imported) -> None:
    result = blocks_to_markdown(HIS_PAGE)
    assert result["unsupported"] == []
    assert result["markdown"].count("<details>") == 3


def test_the_imported_markdown_is_written_for_the_browser_check(imported, tmp_path) -> None:
    target = pathlib.Path("/tmp/domtest/imported-page.md")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(imported["content"], encoding="utf-8")
    assert target.exists()
