"""CLI: post the 5pm digest to Discord. Opt-in: no DISCORD_WEBHOOK_URL -> prints a
notice and exits 0 (the feature simply isn't configured). Board/EV fetches are
fail-soft — a missing artifact degrades the message, never crashes it."""
import os

import requests

from edge.digest import build_message

DASH_URL = "https://dashboard-beige-phi-85.vercel.app"


def _fetch_json(url):
    if not url:
        return None
    try:
        r = requests.get(url, timeout=30)
        r.raise_for_status()
        return r.json()
    except Exception as e:
        print(f"fetch failed ({e}); degrading")
        return None


def main():
    webhook = os.environ.get("DISCORD_WEBHOOK_URL")
    if not webhook:
        print("no webhook configured — digest is opt-in, exiting cleanly")
        return
    board = _fetch_json(os.environ.get("BOARD_BLOB_URL"))
    ev = _fetch_json(os.environ.get("EV_BLOB_URL"))
    msg = build_message(board, ev, DASH_URL)
    r = requests.post(webhook, json={"content": msg}, timeout=30)
    r.raise_for_status()
    print(f"posted ({len(msg)} chars)")


if __name__ == "__main__":
    main()
