#!/usr/bin/env python3
"""Fetch the per-video metadata build_movies.py needs (yt-dlp + YouTube oEmbed), one JSON file per id.

    python scripts/fetch_meta.py --ids ids.txt --out meta/            # one video id per line
    python scripts/fetch_meta.py --flat playlist.jsonl --out meta/    # `yt-dlp --flat-playlist --dump-json` output

Uses the web_embedded player client, which needs no sign-in. Results are cached, so it can be re-run
and resumes where it stopped. Keeps only: title, duration, description, tags, categories,
upload_date, playable_in_embed, age_limit, availability, live_status, and the oEmbed HTTP status.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

KEEP = ["id", "title", "duration", "description", "tags", "categories", "upload_date",
        "playable_in_embed", "age_limit", "availability", "live_status", "language"]


def oembed(vid: str) -> int:
    url = f"https://www.youtube.com/oembed?format=json&url=https://www.youtube.com/watch?v={vid}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "2DayMovieCatalog/1.0"}), timeout=20) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return 0


def fetch(vid: str, out: Path) -> str:
    f = out / f"{vid}.json"
    if f.exists():
        return "cached"
    cmd = [sys.executable, "-m", "yt_dlp", "-j", "--skip-download", "--no-warnings", "--ignore-config",
           "--ignore-no-formats-error", "--extractor-args", "youtube:player_client=web_embedded",
           f"https://www.youtube.com/watch?v={vid}"]
    for attempt in range(5):
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        line = p.stdout.strip().splitlines()[-1:] 
        if line:
            d = json.loads(line[0])
            rec = {k: d.get(k) for k in KEEP}
            rec["oembed"] = oembed(vid)
            f.write_text(json.dumps(rec, ensure_ascii=False))
            return "ok"
        if "not a bot" in p.stderr or "429" in p.stderr:
            time.sleep(15 * (attempt + 1))
            continue
        f.write_text(json.dumps({"id": vid, "error": p.stderr.strip().splitlines()[-1:], "oembed": oembed(vid)}))
        return "error"
    return "blocked"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", type=Path)
    ap.add_argument("--flat", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=5)
    a = ap.parse_args()
    ids: list[str] = []
    if a.ids:
        ids += [l.strip() for l in a.ids.read_text().splitlines() if l.strip()]
    if a.flat:
        ids += [json.loads(l)["id"] for l in a.flat.read_text(encoding="utf-8").splitlines() if l.strip()]
    a.out.mkdir(parents=True, exist_ok=True)
    stats: dict[str, int] = {}
    with cf.ThreadPoolExecutor(a.workers) as ex:
        for i, s in enumerate(ex.map(lambda v: fetch(v, a.out), ids), 1):
            stats[s] = stats.get(s, 0) + 1
            if i % 50 == 0:
                print(i, stats, file=sys.stderr, flush=True)
    print(stats)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
