"""Confirm the stock-footage key works: search a few mystery-style queries and report matches (downloads nothing).

    python -m curio.footage_check
"""
from __future__ import annotations

import os
import sys

import requests

QUERIES = ["foggy forest night", "ancient ruins", "deep ocean underwater", "abandoned ship", "starry night sky"]


def main() -> int:
    key = os.environ.get("PIXABAY_API_KEY", "").strip()
    if not key:
        print("PIXABAY_API_KEY is not set.")
        return 1
    ok = 0
    for q in QUERIES:
        r = requests.get("https://pixabay.com/api/videos/", params={"key": key, "q": q, "per_page": 20}, timeout=30)
        if r.status_code != 200:
            print(f"Pixabay error {r.status_code}: {r.text[:200]}")
            return 1
        hits = r.json().get("hits", [])
        hd = [h for h in hits if max(v.get("height", 0) for v in h.get("videos", {}).values()) >= 1080]
        ok += bool(hd)
        print(f"  {q!r}: {len(hits)} clips, {len(hd)} in full HD or better")
    print(f"Pixabay key OK: footage found for {ok} of {len(QUERIES)} test searches")
    return 0


if __name__ == "__main__":
    sys.exit(main())
