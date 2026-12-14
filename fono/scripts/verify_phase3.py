"""Phase 3 verification: run against a live Fono server on a 300-file Vault.

Usage::

    FONO_BASE=http://127.0.0.1:8124 python scripts/verify_phase3.py

It prints a transcript: every request, the status, and the fields that matter.
It creates the Vault itself, so it is safe to run against a scratch server.
"""

from __future__ import annotations

import json
import os
import random
import shutil
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = os.environ.get("FONO_BASE", "http://127.0.0.1:8124")
VAULT = Path(os.environ.get("FONO_VAULT", "/tmp/fono-verify-p3"))
WORDS = [
    "lantern", "harbour", "meridian", "quarry", "orchard", "tundra", "velvet",
    "anvil", "cobalt", "juniper", "saffron", "wicker", "tessellate", "gossamer",
]


def call(method: str, path: str, body=None):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(
        f"{BASE}{path}",
        data=data,
        method=method,
        headers={"Content-Type": "application/json"} if data else {},
    )
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            payload = json.loads(response.read().decode() or "null")
            status = response.status
    except urllib.error.HTTPError as exc:  # an error body is part of the proof
        payload = json.loads(exc.read().decode() or "null")
        status = exc.code
    return status, payload, int((time.perf_counter() - started) * 1000)


def say(title: str) -> None:
    print(f"\n=== {title} ===")


def build_vault(count: int = 300) -> None:
    if VAULT.exists():
        shutil.rmtree(VAULT)
    (VAULT / "Notes").mkdir(parents=True)
    (VAULT / "Notes" / "Index.md").write_text(
        "---\ntags: [index]\n---\n\n# Index\n\nLinks: [Alpha](Alpha%20000.md) and [[Projects Alpha]].\n",
        encoding="utf-8",
    )
    (VAULT / "Projects" / "Projects Alpha").mkdir(parents=True)
    (VAULT / "Projects" / "Projects Alpha" / "index.md").write_text(
        "# Projects Alpha\n\nA folder-backed page.\n", encoding="utf-8"
    )
    random.seed(7)
    for index in range(count):
        word = WORDS[index % len(WORDS)]
        folder = VAULT / "Notes" / f"Section {index // 25}"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"Note {index:03d}.md").write_text(
            f"---\ntags: [batch, group{index % 5}]\n---\n\n"
            f"# Note {index:03d}\n\nThis page talks about {word} and the shared word lantern.\n",
            encoding="utf-8",
        )
    (VAULT / "Tables").mkdir()
    (VAULT / "Tables" / "Books.csv").write_text(
        "title,author\nDune,Herbert\nSolaris,Lem\n", encoding="utf-8"
    )


def main() -> int:
    build_vault()
    say("open a 300-file Vault")
    status, opened, ms = call("POST", "/api/vault/open", {"path": str(VAULT)})
    print(status, json.dumps(opened["scan"]), f"{ms} ms")

    say("index status after the first scan")
    status, info, ms = call("GET", "/api/index/status")
    print(status, json.dumps({k: info[k] for k in ("items", "fts_rows", "pages", "links", "tags")}), f"{ms} ms")
    print("watcher:", json.dumps(info["watcher"]))

    say("search for a real word")
    status, found, ms = call("GET", "/api/search?q=meridian&page_size=3")
    print(status, "match:", found["match"], "total:", found["pagination"]["total"], f"{ms} ms")
    for hit in found["results"]:
        print(f"  {hit['score']:>8}  {hit['rel_path']}  {hit['snippet'][:80]!r}")

    say("prefix search, phrase search, and FTS syntax typed by a user")
    for query in ("merid", "%22shared%20word%22", "AND%20OR%20(%20)%20*"):
        status, body, ms = call("GET", f"/api/search?q={query}")
        print(status, query, "->", body["match"], "total:", body["pagination"]["total"], f"{ms} ms")

    say("tag filter narrows the same query")
    _, all_hits, _ = call("GET", "/api/search?q=lantern&page_size=1")
    _, tagged, _ = call("GET", "/api/search?q=lantern&tag=group3&page_size=1")
    print("lantern:", all_hits["pagination"]["total"], "with tag group3:", tagged["pagination"]["total"])

    say("csv cell values are searchable")
    _, csv_hits, _ = call("GET", "/api/search?q=herbert&type=csv")
    print("herbert:", [hit["rel_path"] for hit in csv_hits["results"]])

    say("a real internal link shows as a backlink")
    _, listing, _ = call("GET", "/api/files")
    notes = next(item for item in listing["items"] if item["name"] == "Notes")
    _, inside, _ = call("GET", f"/api/files?folder_id={notes['id']}")
    index_item = next(item for item in inside["items"] if item["name"] == "Index.md")
    _, page, _ = call("GET", f"/api/pages/{index_item['id']}")
    print("outgoing:", [(link["raw_target"], link["resolved"]) for link in page["outgoing_links"]])
    alpha = next(
        (link for link in page["outgoing_links"] if link["raw_target"] == "Projects Alpha"),
        None,
    )
    if alpha and alpha["resolved"]:
        _, target_page, _ = call("GET", f"/api/pages/{alpha['target_id']}")
        print("backlinks on the target:", [link["title"] for link in target_page["backlinks"]])
        print("target page:", json.dumps(target_page["page"]))

    say("editing a file updates the index without a rescan")
    _, before, _ = call("GET", "/api/search?q=zeppelin")
    print("before:", before["pagination"]["total"], "hits")
    _, content, _ = call("GET", f"/api/files/{index_item['id']}/content")
    status, saved, ms = call(
        "PUT",
        f"/api/files/{index_item['id']}/content",
        {
            "content": "# Index\n\nNow it mentions a zeppelin, and still links [Alpha](Alpha%20000.md).\n",
            "base_version": content["version"],
        },
    )
    print(status, "save", f"{ms} ms")
    _, after, ms = call("GET", "/api/search?q=zeppelin")
    print("after:", after["pagination"]["total"], "hits", f"search {ms} ms",
          [hit["rel_path"] for hit in after["results"]])

    say("a file added outside the app is picked up by the watcher")
    outside = VAULT / "Notes" / "Outside.md"
    outside.write_text("# Outside\n\nA trampoline appeared in the garden.\n", encoding="utf-8")
    deadline = time.time() + 10
    found_hits = []
    while time.time() < deadline:
        _, hits, _ = call("GET", "/api/search?q=trampoline")
        found_hits = hits["results"]
        if found_hits:
            break
        time.sleep(0.5)
    print("watcher picked it up:", [hit["rel_path"] for hit in found_hits])

    say("a file deleted outside the app leaves the index")
    outside.unlink()
    deadline = time.time() + 10
    remaining = [1]
    while time.time() < deadline:
        _, hits, _ = call("GET", "/api/search?q=trampoline")
        remaining = hits["results"]
        if not remaining:
            break
        time.sleep(0.5)
    print("hits after deletion:", len(remaining))

    say("a rebuild reproduces the same index")
    _, before_rebuild, _ = call("GET", "/api/search?q=lantern&page_size=200")
    before_ids = sorted(hit["id"] for hit in before_rebuild["results"])
    status, rebuilt, ms = call("POST", "/api/index/rebuild")
    print(status, json.dumps(rebuilt["derived"]), f"{ms} ms")
    _, after_rebuild, _ = call("GET", "/api/search?q=lantern&page_size=200")
    after_ids = sorted(hit["id"] for hit in after_rebuild["results"])
    print("same result set:", before_ids == after_ids, f"({len(after_ids)} ids)")

    say("a manual page title survives the rebuild")
    status, patched, _ = call("PATCH", f"/api/pages/{index_item['id']}", {"title": "Index page"})
    print(status, json.dumps(patched["page"]))
    _, rebuilt, _ = call("POST", "/api/index/rebuild")
    _, patched_again, _ = call("GET", f"/api/pages/{index_item['id']}")
    print("after rebuild:", json.dumps(patched_again["page"]["title"]), patched_again["page"]["title_source"])

    say("timings on this Vault")
    _, final, _ = call("GET", "/api/index/status")
    print(json.dumps({k: final[k] for k in ("items", "fts_rows", "pages", "links", "tags")}))
    for query in ("lantern", "meridian", "quarry"):
        _, body, ms = call("GET", f"/api/search?q={query}&page_size=25")
        print(f"search {query!r}: {ms} ms, {body['pagination']['total']} hits")
    return 0


if __name__ == "__main__":
    sys.exit(main())
