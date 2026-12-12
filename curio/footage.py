"""Real stock video from Pixabay or Pexels (free API keys, free to use, no attribution required).

Set PIXABAY_API_KEY (https://pixabay.com/api/docs/, key shown there once you're logged in) and/or PEXELS_API_KEY.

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
        self.pixabay = os.environ.get("PIXABAY_API_KEY", "").strip()
        self.used: set = set()
        self.log = log
        self.count = 0

    @property
    def enabled(self) -> bool:
        return bool(self.key or self.pixabay)

    def fetch(self, query: str, portrait: bool, min_seconds: float, out: Path) -> Path | None:
        """Download a matching clip to `out` (.mp4). Returns None if nothing suitable was found."""
        if not (self.enabled and query.strip()):
            return None
        if out.exists():
            return out
        if self.pixabay:
            got = self._pixabay(query, portrait, min_seconds, out)
            if got or not self.key:
                return got
        return self._pexels(query, portrait, min_seconds, out)

    def _download(self, url: str, out: Path) -> bool:
        try:
            with requests.get(url, stream=True, timeout=120) as d:
                d.raise_for_status()
                with open(out, "wb") as fh:
                    for chunk in d.iter_content(1 << 16):
                        fh.write(chunk)
            return True
        except Exception as e:  # noqa: BLE001
            self.log(f"    footage download failed: {e}")
            out.unlink(missing_ok=True)
            time.sleep(2)
            return False

    def _pixabay(self, query: str, portrait: bool, min_seconds: float, out: Path) -> Path | None:
        try:
            r = requests.get("https://pixabay.com/api/videos/", timeout=30, params={
                "key": self.pixabay, "q": query[:100], "per_page": 20, "safesearch": "true", "order": "popular"})
            if r.status_code == 429:
                self.log("    Pixabay rate limit reached")
                return None
            r.raise_for_status()
            hits = r.json().get("hits", [])
        except Exception as e:  # noqa: BLE001
            self.log(f"    Pixabay search failed for {query!r}: {e}")
            return None
        for h in sorted(hits, key=lambda h: (("pb", h["id"]) in self.used, h.get("duration", 0) < min_seconds)):
            if ("pb", h["id"]) in self.used or h.get("duration", 0) < 4:
                continue
            vids = [v for v in (h.get("videos") or {}).values() if v.get("url") and v.get("width")]
            # right orientation, at least HD on the short side; prefer 1080p over 4K to keep downloads quick
            right = [v for v in vids if (v["height"] > v["width"]) == portrait and min(v["width"], v["height"]) >= 720]
            if not right and portrait:  # few vertical clips exist: centre-crop a 1080p+ landscape clip instead
                right = [v for v in vids if v["height"] >= 1080]
            vids = right
            if not vids:
                continue
            best = min(vids, key=lambda v: abs(min(v["width"], v["height"]) - 1080))
            if self._download(best["url"], out):
                self.used.add(("pb", h["id"]))
                self.count += 1
                return out
        return None

    def _pexels(self, query: str, portrait: bool, min_seconds: float, out: Path) -> Path | None:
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
