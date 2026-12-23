"""Post already-made Shorts (from earlier runs' artifacts) as Instagram + Facebook Reels, oldest first.

    python -m curio.post_reels DIR [DIR ...]     # each DIR holds short.mp4 + video.json from one run
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from . import facebook, instagram

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    cfg = json.loads((ROOT / "config.json").read_text())
    dirs = [Path(d) for d in sys.argv[1:]]
    posted = 0
    for n, d in enumerate(dirs):
        short = next(iter(sorted(d.rglob("short.mp4"))), None)
        meta = short.with_name("video.json") if short else None
        if not (short and meta.exists()):
            print(f"skip {d}: no short.mp4/video.json")
            continue
        v = json.loads(meta.read_text())
        caption = instagram.build_caption(v["short"]["title"], v["short"]["description"], v["title"], cfg)
        print(f"posting: {v['short']['title']}")
        try:
            instagram.post_reel(str(short), caption, cfg)
            posted += 1
        except Exception as e:  # noqa: BLE001
            print(f"::warning::Instagram failed for {d}: {e}")
        if cfg.get("facebook", {}).get("enabled") and facebook.have_credentials():
            try:
                facebook.post_reel(str(short), caption, cfg)
            except Exception as e:  # noqa: BLE001
                print(f"::warning::Facebook failed for {d}: {e}")
        if n < len(dirs) - 1:
            time.sleep(90)  # space the posts out a little
    print(f"Posted {posted} of {len(dirs)} Reels to Instagram")
    return 0 if posted else 1


if __name__ == "__main__":
    sys.exit(main())
