"""Kalshi player-prop source (public API; read-only). Parses an event's 'X+'
threshold markets into per-(player, stat) survival ladders, devigging each
rung's P(X>=k) from its two-sided yes/no and dropping wide-spread (illiquid)
rungs. kalshi_prob_rows() then prices the specific DFS lines on the board.

Kalshi is a probability SOURCE (peer of pinnacle/fanduel), NOT a DFS bet target;
it is not in edge/apps.py. ToS posture: API only, never website scraping.

Dedupe gotcha (reviewer note from A1, real-data driven): a (player, stat)
ladder must never carry two rungs for the same threshold k. Kalshi occasionally
repeats a "<Player>: k+" sub_title across markets (data-quality duplicates); if
a k repeats, keep the first LIQUID price seen for that threshold and ignore the
rest. Illiquid rungs are already dropped by the spread gate before dedupe runs,
so "first liquid" falls out naturally from iteration order."""
import re

import requests

from edge.clv import pick_key
from edge.kalshi_ladder import p_over
from edge.sources import canonical_stat

BASE = "https://api.elections.kalshi.com/trade-api/v2"
HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
TIMEOUT = 25
# Kalshi expiration_value (stat) -> canonical prop type. Extend as series grow.
STAT_MAP = {"points": "Points", "rebounds": "Rebounds", "assists": "Assists",
            "pra": "Pts+Rebs+Asts", "passing_yards": "Passing Yards",
            "rushing_yards": "Rushing Yards"}
_SUBTITLE = re.compile(r"^(?P<player>.+?):\s*(?P<k>\d+)\+")


def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _devig_ge(m):
    """A rung's devigged P(X>=k) from its two-sided yes/no mid prices, or None.
    Returns (p_ge, yes_spread) -- yes_spread is the liquidity proxy the caller
    gates on; both are None when the market's quotes aren't usable."""
    ya, yb = _f(m.get("yes_ask_dollars")), _f(m.get("yes_bid_dollars"))
    na, nb = _f(m.get("no_ask_dollars")), _f(m.get("no_bid_dollars"))
    if None in (ya, yb, na, nb):
        return None, None
    yes_mid, no_mid = (ya + yb) / 2.0, (na + nb) / 2.0
    total = yes_mid + no_mid
    if total <= 0:
        return None, None
    spread = abs(ya - yb)  # yes side spread as the liquidity proxy
    return (yes_mid / total), spread


def parse_event_ladders(event_json, max_spread=0.10):
    """Event markets -> {pick_key(player, canonical_stat): [(k, p_ge), ...]}.
    Drops rungs with no usable two-sided price or a yes spread wider than
    max_spread, then dedupes by k within a ladder (keeps the first liquid
    price seen for a repeated threshold). Ladders that end up empty are
    omitted entirely."""
    ladders = {}  # pick_key -> {k: p_ge}, first-liquid-wins
    for m in (event_json or {}).get("markets", []):
        mt = _SUBTITLE.match(m.get("no_sub_title") or "")
        if not mt:
            continue
        stat = STAT_MAP.get(str(m.get("expiration_value", "")).lower())
        if not stat:
            continue
        p_ge, spread = _devig_ge(m)
        if p_ge is None or spread is None or spread > max_spread:
            continue  # illiquid / unpriced rung dropped
        player = mt.group("player").strip()
        k = int(mt.group("k"))
        key = pick_key(player, canonical_stat(stat))
        rungs = ladders.setdefault(key, {})
        if k not in rungs:  # dedupe: first liquid rung per threshold wins
            rungs[k] = p_ge
    return {key: sorted(r.items()) for key, r in ladders.items() if r}


def kalshi_prob_rows(ladders, dfs_props):
    """ladders + the DFS board's props -> [{"book":"kalshi",...,"p_over"}] for
    every (player, stat, line) a ladder can price; silently skips the rest
    (no ladder for the player/stat, or the line is out of interpolation range)."""
    out = []
    for p in dfs_props:
        key = pick_key(p["player"], canonical_stat(p["prop_type"]))
        rungs = ladders.get(key)
        if not rungs:
            continue
        pov = p_over(rungs, float(p["line"]))
        if pov is None:
            continue
        out.append({"book": "kalshi", "player": p["player"],
                     "prop_type": p["prop_type"], "line": float(p["line"]),
                     "p_over": pov})
    return out


def fetch_kalshi_ladders(series_tickers, http=requests):
    """Fetch + parse ladders across player-prop series. Fail-soft: a series
    that errors or returns non-2xx is skipped, not fatal; a hard exception
    (e.g. connection failure) still raises for the caller's per-source
    try/except. Merges per-event ladders across a series (and across series),
    keeping the first-seen price for any k that repeats across events."""
    ladders = {}
    for series in series_tickers:
        r = http.get(f"{BASE}/events", headers=HEADERS, timeout=TIMEOUT,
                     params={"series_ticker": series, "with_nested_markets": "true",
                             "status": "open", "limit": 200})
        if r.status_code >= 300:
            continue
        for ev in r.json().get("events", []):
            for key, rungs in parse_event_ladders(ev).items():
                merged = dict(ladders.get(key, []))
                for k, p in rungs:
                    merged.setdefault(k, p)  # first-seen wins, no duplicate k
                ladders[key] = sorted(merged.items())
    return ladders
