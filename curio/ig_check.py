"""Confirm the Instagram token works, which account it posts to, and when it expires (posts nothing).

    python -m curio.ig_check
"""
from __future__ import annotations

import datetime as dt
import sys

import requests

from .instagram import GRAPH, _base, _token, resolve_user


def main() -> int:
    ver = "v23.0"
    token = _token()
    if not token:
        print("IG_ACCESS_TOKEN is not set.")
        return 1
    try:
        ig = resolve_user(ver, token)
    except Exception as e:  # noqa: BLE001
        print(f"Instagram login FAILED: {e}")
        return 1
    info = requests.get(f"{_base(token)}/{ver}/{ig}", params={"fields": "username,followers_count,media_count",
                                                               "access_token": token}, timeout=30).json()
    print(f"Instagram login OK -> @{info.get('username')} (id {ig}), "
          f"{info.get('followers_count', '?')} followers, {info.get('media_count', '?')} posts")
    if _base(token) == GRAPH:
        me = requests.get(f"{GRAPH}/{ver}/me", params={"fields": "id,name", "access_token": token}, timeout=30).json()
        print(f"Token belongs to: {me.get('name')} ({'Page' if me.get('name') == 'Daily Curio' else 'person or other Page'})")
        try:
            from .facebook import _page
            _, _, page_name = _page(ver, token)
            print(f"Facebook Reels would go to Page: {page_name}")
        except Exception as e:  # noqa: BLE001
            print(f"Facebook Page check failed: {e}")
        d = requests.get(f"{GRAPH}/{ver}/debug_token", params={"input_token": token, "access_token": token},
                         timeout=30).json().get("data", {})
        exp = d.get("expires_at") or 0
        kind = d.get("type", "?")
        when = "never" if not exp else dt.datetime.fromtimestamp(exp, dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        print(f"Token type: {kind}; expires: {when}; scopes: {', '.join(d.get('scopes', []))}")
        if exp and exp - dt.datetime.now(dt.timezone.utc).timestamp() < 7 * 86400:
            print("WARNING: this token expires soon. Use the Page token from the extended user token instead.")
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
