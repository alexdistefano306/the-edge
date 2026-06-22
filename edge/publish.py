"""Publish board.json to Vercel Blob (overwriting a stable path) so the dashboard
can read it. Fails loudly — a failed upload raises, it does not silently no-op."""
import json
import os

import requests

BLOB_API = "https://blob.vercel-storage.com"
TIMEOUT = 30


def blob_put(path, data, token):
    """PUT bytes to Vercel Blob at `path`, overwriting. Returns the public URL."""
    headers = {
        "authorization": f"Bearer {token}",
        "x-content-type": "application/json",
        "x-add-random-suffix": "0",          # stable path, overwrite each scan
    }
    r = requests.put(f"{BLOB_API}/{path}", data=data, headers=headers, timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()["url"]


def publish_board(env, path="board.json"):
    """Upload a board envelope dict as JSON. Token from BLOB_READ_WRITE_TOKEN."""
    token = os.environ["BLOB_READ_WRITE_TOKEN"]
    data = json.dumps(env, default=str).encode("utf-8")
    return blob_put(path, data, token)
