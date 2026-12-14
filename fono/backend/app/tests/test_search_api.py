"""Search API: FTS5 ranking, snippets, filters and pagination."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.tests.conftest import find, list_root


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _search(client: TestClient, q: str, **params) -> dict:
    response = client.get("/api/search", params={"q": q, **params})
    assert response.status_code == 200, response.text
    return response.json()


def test_search_finds_a_real_word_with_a_snippet(opened: dict) -> None:
    client = opened["client"]
    _write(
        opened["root"] / "Notes" / "Gardening.md",
        "# Gardening\n\nTomatoes want six hours of sun and steady watering.\n",
    )
    client.post("/api/index/rebuild")

    body = _search(client, "tomatoes")

    assert body["match"] == '"tomatoes"*'
    assert body["results"], body
    hit = body["results"][0]
    assert hit["name"] == "Gardening.md"
    assert hit["title"] == "Gardening"
    assert "tomatoes" in hit["snippet"].lower()
    assert "<mark>" in hit["snippet"]
    assert hit["rel_path"] == "Notes/Gardening.md"
    assert body["pagination"]["total"] == 1
    assert body["indexed_rows"] > 0


def test_search_ranks_the_better_match_first(opened: dict) -> None:
    client = opened["client"]
    root = opened["root"]
    _write(root / "Notes" / "Mention.md", "# Mention\n\nOne passing word about sourdough here.\n")
    _write(
        root / "Notes" / "Sourdough.md",
        "# Sourdough\n\nSourdough starter, sourdough hydration, sourdough baking times.\n",
    )
    client.post("/api/index/rebuild")

    body = _search(client, "sourdough")

    names = [hit["name"] for hit in body["results"]]
    assert names[0] == "Sourdough.md", names
    assert "Mention.md" in names
    scores = [hit["score"] for hit in body["results"]]
    assert scores == sorted(scores), "bm25 score must ascend (lower is better)"


def test_search_prefix_and_phrase(opened: dict) -> None:
    client = opened["client"]
    _write(
        opened["root"] / "Notes" / "Tools.md",
        "# Tools\n\nA single-board microcontroller for the workshop.\n",
    )
    client.post("/api/index/rebuild")

    prefix = _search(client, "microcont")
    assert prefix["match"] == '"microcont"*'
    assert [hit["name"] for hit in prefix["results"]] == ["Tools.md"]

    phrase = _search(client, '"single-board microcontroller"')
    assert phrase["results"], phrase
    # A hyphen splits into two phrase words, the same tokens FTS5 indexes.
    assert phrase["match"] == '"single board microcontroller"'


def test_search_reports_no_hits_plainly(opened: dict) -> None:
    body = _search(opened["client"], "zzzznotpresent")
    assert body["results"] == []
    assert body["pagination"]["total"] == 0


def test_search_rejects_an_empty_query(opened: dict) -> None:
    response = opened["client"].get("/api/search", params={"q": ""})
    assert response.status_code == 422


def test_search_survives_fts_syntax_characters(opened: dict) -> None:
    body = _search(opened["client"], 'welcome " AND OR ( ) *')
    assert body["match"]
    assert isinstance(body["results"], list)


def test_tag_filter_narrows_results(opened: dict) -> None:
    client = opened["client"]
    root = opened["root"]
    _write(root / "Notes" / "Tagged.md", "---\ntags: [research, ai]\n---\n\n# Tagged\n\nVector search notes.\n")
    _write(root / "Notes" / "Untagged.md", "# Untagged\n\nVector search notes too.\n")
    client.post("/api/index/rebuild")

    everything = _search(client, "vector")
    assert everything["pagination"]["total"] == 2

    narrowed = _search(client, "vector", tag="research")
    assert [hit["name"] for hit in narrowed["results"]] == ["Tagged.md"]
    assert narrowed["filters"]["tag"] == "research"


def test_folder_filter_limits_to_a_subtree(opened: dict) -> None:
    client = opened["client"]
    root = opened["root"]
    _write(root / "Notes" / "Scope.md", "# Scope\n\nShared keyword ledger.\n")
    _write(root / "Projects" / "Scope.md", "# Scope\n\nShared keyword ledger.\n")
    client.post("/api/index/rebuild")

    tree = client.get("/api/files").json()
    projects = find(tree["items"], "Projects")

    body = _search(client, "ledger", folder_id=projects["id"])
    assert [hit["rel_path"] for hit in body["results"]] == ["Projects/Scope.md"]


def test_type_filter_and_csv_cells(opened: dict) -> None:
    client = opened["client"]
    body = _search(client, "herbert", type="csv")
    assert [hit["name"] for hit in body["results"]] == ["Reading List.csv"]

    md_only = _search(client, "herbert", type="md")
    assert md_only["results"] == []


def test_html_text_is_indexed_without_tags(opened: dict) -> None:
    client = opened["client"]
    _write(
        opened["root"] / "Home" / "Report.html",
        "<html><body><h1>Quarterly</h1><p>Revenue rose sharply.</p></body></html>",
    )
    client.post("/api/index/rebuild")

    body = _search(client, "revenue")
    assert [hit["name"] for hit in body["results"]] == ["Report.html"]
    assert "<h1>" not in body["results"][0]["snippet"]


def test_modified_since_filter(opened: dict) -> None:
    client = opened["client"]
    everything = _search(client, "welcome")
    assert everything["results"]

    future = _search(client, "welcome", modified_since="2999-01-01")
    assert future["results"] == []

    past = _search(client, "welcome", modified_since="2000-01-01")
    assert past["results"]


def test_pagination_walks_results(opened: dict) -> None:
    client = opened["client"]
    root = opened["root"]
    for index in range(7):
        _write(root / "Notes" / f"Batch{index}.md", f"# Batch {index}\n\nrepeated pagination word\n")
    client.post("/api/index/rebuild")

    first = _search(client, "pagination", page_size=3)
    assert len(first["results"]) == 3
    assert first["pagination"]["total"] == 7
    assert first["pagination"]["has_more"] is True
    assert first["pagination"]["total_pages"] == 3

    last = _search(client, "pagination", page_size=3, page=3)
    assert len(last["results"]) == 1
    assert last["pagination"]["has_more"] is False

    first_ids = {hit["id"] for hit in first["results"]}
    last_ids = {hit["id"] for hit in last["results"]}
    assert first_ids.isdisjoint(last_ids)


def test_sort_by_name_and_modified(opened: dict) -> None:
    client = opened["client"]
    root = opened["root"]
    _write(root / "Notes" / "Bravo.md", "# Bravo\n\nshared sortword\n")
    _write(root / "Notes" / "Alpha.md", "# Alpha\n\nshared sortword\n")
    client.post("/api/index/rebuild")

    by_name = _search(client, "sortword", sort="name")
    assert [hit["name"] for hit in by_name["results"]] == ["Alpha.md", "Bravo.md"]

    by_modified = _search(client, "sortword", sort="modified")
    assert by_modified["results"]


def test_search_does_not_rescan_the_disk(opened: dict, monkeypatch) -> None:
    """A search must read the index only."""

    client = opened["client"]
    from app.services import search_service

    def explode(*args, **kwargs):
        raise AssertionError("search must not walk the filesystem")

    monkeypatch.setattr("app.services.index_service.reconcile", explode)
    monkeypatch.setattr("app.services.organize_service.rebuild_derived", explode)
    body = _search(client, "welcome")
    assert body["results"]
    assert search_service  # imported for the monkeypatch target above
