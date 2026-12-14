"""Measure Fono on a large Vault.

Builds a Vault with a few thousand files in deep folders, starts a real server,
and measures what the specification asks about: cold open, first index, search
latency, folder listing, and memory.

    python scripts/measure_phase5.py --files 3000 --label before
"""

from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORDS = [
    "lantern", "harbour", "meridian", "quarry", "orchard", "tundra", "velvet",
    "anvil", "cobalt", "juniper", "saffron", "wicker", "gossamer", "basalt",
    "cinder", "dovetail", "ember", "fathom", "gable", "hearth",
]
DEPTHS = [3, 4, 5, 6]


def build_vault(root: Path, files: int) -> dict:
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    random.seed(11)
    folders: list[Path] = []

    def make_chain(depth: int) -> Path:
        path = root
        for level in range(depth):
            path = path / f"Area {level} {random.randint(0, 9)}"
            path.mkdir(parents=True, exist_ok=True)
            folders.append(path)
        return path

    # One folder that holds a few hundred files, to measure a big listing.
    wide = root / "Inbox" / "Everything"
    wide.mkdir(parents=True)
    folders.append(wide)
    for index in range(320):
        word = WORDS[index % len(WORDS)]
        (wide / f"Note {index:03d}.md").write_text(
            f"---\ntags: [wide, group{index % 7}]\n---\n\n# Note {index:03d}\n\n"
            f"A page about {word} and the shared word lantern.\n",
            encoding="utf-8",
        )

    remaining = max(files - 320, 0)
    for index in range(remaining):
        folder = make_chain(random.choice(DEPTHS))
        word = WORDS[index % len(WORDS)]
        (folder / f"Note {index:04d}.md").write_text(
            f"---\ntags: [batch, group{index % 7}]\n---\n\n# Note {index:04d}\n\n"
            f"{word.title()} notes, {index} of them, with the shared word lantern.\n",
            encoding="utf-8",
        )
    (root / "Tables").mkdir()
    (root / "Tables" / "Big.csv").write_text(
        "id,name,note\n" + "".join(f"{i},row {i},value {i}\n" for i in range(2000)),
        encoding="utf-8",
    )
    return {"files": files, "folders": len(folders)}


def rss_mb(pid: int) -> float:
    try:
        with open(f"/proc/{pid}/status", "r", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("VmRSS:"):
                    return round(int(line.split()[1]) / 1024, 1)
    except OSError:
        return 0.0
    return 0.0


def call(base: str, method: str, path: str, body=None):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(
        f"{base}{path}",
        data=data,
        method=method,
        headers={"Content-Type": "application/json"} if data else {},
    )
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            payload = json.loads(response.read().decode() or "null")
            status = response.status
    except urllib.error.HTTPError as exc:
        payload = json.loads(exc.read().decode() or "null")
        status = exc.code
    return status, payload, (time.perf_counter() - started) * 1000


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--files", type=int, default=3000)
    parser.add_argument("--label", default="run")
    parser.add_argument("--port", type=int, default=8131)
    parser.add_argument("--vault", default="/tmp/fono-perf-vault")
    parser.add_argument("--data", default="/tmp/fono-perf-data")
    parser.add_argument("--reuse", action="store_true", help="keep the existing Vault")
    args = parser.parse_args()

    vault = Path(args.vault)
    data = Path(args.data)
    if not args.reuse:
        shutil.rmtree(data, ignore_errors=True)
        info = build_vault(vault, args.files)
        print(f"built vault: {info}")
    else:
        info = {"files": args.files, "folders": None}

    env = dict(os.environ, FONO_DATA_DIR=str(data))
    server = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--app-dir",
            str(ROOT / "backend"),
            "--host",
            "127.0.0.1",
            "--port",
            str(args.port),
        ],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    base = f"http://127.0.0.1:{args.port}"
    results = {"label": args.label, "files": args.files}
    try:
        for _ in range(120):
            try:
                status, _payload, _ms = call(base, "GET", "/api/health")
                if status == 200:
                    break
            except urllib.error.URLError:
                pass
            time.sleep(0.25)
        else:  # pragma: no cover - the server never came up
            raise SystemExit("the server did not start; check the uvicorn output")

        status, opened, cold_ms = call(
            base, "POST", "/api/vault/open", {"path": str(vault)}
        )
        assert status == 200, opened
        scan = opened["scan"]
        results["cold_open_ms"] = round(cold_ms)
        results["first_index_ms"] = scan["duration_ms"]
        results["indexed_items"] = scan["scanned"]
        results["rss_after_open_mb"] = rss_mb(server.pid)

        # A second open of the same Vault: the index already exists.
        call(base, "POST", "/api/vault/close")
        status, reopened, warm_ms = call(
            base, "POST", "/api/vault/open", {"path": str(vault)}
        )
        results["warm_open_ms"] = round(warm_ms)
        results["warm_open_scan_ms"] = reopened["scan"]["duration_ms"]

        for query in ("lantern", "meridian", "quarry"):
            samples = []
            for _ in range(5):
                status, body, ms = call(
                    base, "GET", f"/api/search?q={query}&page_size=25"
                )
                samples.append(ms)
            results[f"search_{query}_median_ms"] = round(statistics.median(samples), 1)
            results[f"search_{query}_hits"] = body["pagination"]["total"]

        # A folder with a few hundred files, first page and a deep page.
        status, listing, list_ms = call(base, "GET", "/api/files?page_size=50")
        inbox = next(item for item in listing["items"] if item["name"] == "Inbox")
        status, inner, _ = call(base, "GET", f"/api/files?folder_id={inbox['id']}")
        everything = next(item for item in inner["items"] if item["name"] == "Everything")
        samples = []
        for _ in range(5):
            status, wide, ms = call(
                base, "GET", f"/api/files?folder_id={everything['id']}&page_size=50"
            )
            samples.append(ms)
        results["folder_list_320_median_ms"] = round(statistics.median(samples), 1)
        results["folder_list_320_total"] = wide["pagination"]["total"]

        samples = []
        for _ in range(5):
            status, deep, ms = call(
                base,
                "GET",
                f"/api/files?folder_id={everything['id']}&page_size=50&page=6",
            )
            samples.append(ms)
        results["folder_list_deep_page_median_ms"] = round(statistics.median(samples), 1)

        samples = []
        for _ in range(3):
            status, rebuilt, ms = call(base, "POST", "/api/index/rebuild")
            samples.append(ms)
        results["rebuild_median_ms"] = round(statistics.median(samples))
        results["rebuild_last"] = rebuilt["derived"]

        results["rss_after_work_mb"] = rss_mb(server.pid)
        status, backup, backup_ms = call(
            base, "POST", "/api/backups", {"destination": f"/tmp/fono-perf-backup-{args.label}"}
        )
        results["backup_ms"] = round(backup_ms)
        results["backup_files"] = backup.get("files_copied") if status == 201 else status
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:  # pragma: no cover
            server.kill()

    print(json.dumps(results, indent=2))
    out = Path(f"/tmp/fono-perf-{args.label}.json")
    out.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"written to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
