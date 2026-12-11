"""Real stock video from Pexels (free API key, free to use, no attribution required).

Each shot can carry a short English `footage` search query. We pick an HD clip in the right orientation,
skip clips already used in this video, and download it. Shots with no query (or no good match) fall back to a
realistic AI image.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

import requests

API = "https://api.pexels.com/videos/search"


class Footage:
    def __init__(self, log=print):
        self.key = os.environ.get("PEXELS_API_KEY", "").strip()
        self.used: set[int] = set()
        self.log = log
        self.count = 0

    @property
    def enabled(self) -> bool:
        return bool(self.key)

    def fetch(self, query: str, portrait: bool, min_seconds: float, out: Path) -> Path | None:
        """Download a matching clip to `out` (.mp4). Returns None if nothing suitable was found."""
        if not (self.enabled and query.strip()):
            return None
        if out.exists():
            return out
        try:
            r = requests.get(API, headers={"Authorization": self.key}, timeout=30, params={
                "query": query, "orientation": "portrait" if portrait else "landscape",
                "size": "medium", "per_page": 15})
            if r.status_code == 429:
                self.log("    Pexels rate limit reached; using images for the rest")
                self.key = ""
                return None
            r.raise_for_status()
            videos = r.json().get("videos", [])
        except Exception as e:  # noqa: BLE001
            self.log(f"    Pexels search failed for {query!r}: {e}")
            return None

        def score(v):  # prefer unused, long-enough clips
            return (v["id"] in self.used, v.get("duration", 0) < min_seconds, -min(v.get("duration", 0), 30))

        for v in sorted(videos, key=score):
            if v["id"] in self.used or v.get("duration", 0) < 4:
                continue
            f = self._best_file(v, portrait)
            if not f:
                continue
            try:
                with requests.get(f["link"], stream=True, timeout=120) as d:
                    d.raise_for_status()
                    with open(out, "wb") as fh:
                        for chunk in d.iter_content(1 << 16):
                            fh.write(chunk)
                self.used.add(v["id"])
                self.count += 1
                return out
            except Exception as e:  # noqa: BLE001
                self.log(f"    Pexels download failed: {e}")
                out.unlink(missing_ok=True)
                time.sleep(2)
        return None

    @staticmethod
    def _best_file(v: dict, portrait: bool) -> dict | None:
        """The smallest MP4 that is still at least HD on its short side (keeps downloads quick)."""
        files = [f for f in v.get("video_files", []) if f.get("file_type") == "video/mp4" and f.get("width")]
        short = (lambda f: f["width"]) if portrait else (lambda f: f["height"])
        good = [f for f in files if short(f) >= 1080]
        if not good:
            good = [f for f in files if short(f) >= 720]
        return min(good, key=lambda f: f["width"] * f["height"]) if good else None
