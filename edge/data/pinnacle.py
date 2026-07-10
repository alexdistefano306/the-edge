"""Pinnacle guest API (the public key their own web client ships). Pinnacle is the
canonical sharp book — its devigged price is the best free estimate of true
probability. Pure parser + thin fetcher; 401/403 = source ships dead, never fatal."""
import re

import requests

from edge.sources import canonical_stat

BASE = "https://guest.api.arcadia.pinnacle.com/0.1"
MLB_LEAGUE = 246
# Public guest key from pinnacle.com's web client. If rotated (401), the source
# reports ok=false until the new public key is read from their site's requests.
GUEST_KEY = "CmX2KcMrXuFmNg6YFbmTxE0y9CIrOi0R"
HEADERS = {"X-API-Key": GUEST_KEY, "User-Agent": "Mozilla/5.0", "Accept": "application/json"}
TIMEOUT = 25
# Live descriptions read 'Player (Stat)(must start)' — the trailing settlement
# qualifier must be stripped first or the greedy split grabs it as the stat.
DESC_RE = re.compile(r"^(.*)\(([^)]+)\)\s*$")
QUALIFIER_RE = re.compile(r"\(\s*must start\s*\)\s*$", re.IGNORECASE)


def parse_pinnacle_props(matchups_json, markets_json):
    """Join player-prop matchups (Over/Under participant ids) to straight-market
    prices (american price + points line per participant)."""
    prices = {}
    for m in markets_json or []:
        for p in m.get("prices") or []:
            prices[(m.get("matchupId"), p.get("participantId"))] = p
    rows = []
    for mu in matchups_json or []:
        sp = mu.get("special") or {}
        if sp.get("category") != "Player Props":
            continue
        match = DESC_RE.match(QUALIFIER_RE.sub("", str(sp.get("description", ""))).strip())
        if not match:
            continue
        player, stat = match.group(1).strip(), canonical_stat(match.group(2))
        sides = {}
        line = None
        for part in mu.get("participants") or []:
            price = prices.get((mu.get("id"), part.get("id")))
            if not price:
                continue
            side = str(part.get("name", "")).lower()
            if side in ("over", "under"):
                sides[side] = price.get("price")
                line = price.get("points") if price.get("points") is not None else line
        if player and stat and line is not None and sides:
            rows.append({"book": "pinnacle", "player": player, "prop_type": stat,
                         "line": float(line),
                         "over_american": sides.get("over"),
                         "under_american": sides.get("under")})
    return rows


def fetch_pinnacle_props(league=MLB_LEAGUE):
    mu = requests.get(f"{BASE}/leagues/{league}/matchups", headers=HEADERS, timeout=TIMEOUT)
    mu.raise_for_status()
    mk = requests.get(f"{BASE}/leagues/{league}/markets/straight", headers=HEADERS, timeout=TIMEOUT)
    mk.raise_for_status()
    return parse_pinnacle_props(mu.json(), mk.json())
