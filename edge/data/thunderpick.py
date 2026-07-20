"""Thunderpick LOCAL browser fetcher for The Edge (LoL series moneyline).

Thunderpick's odds API (`POST https://thunderpick.io/api/matches` ->
`{"data":{"upcoming":[match,...]}}`, also `GET /api/matches?matchesIds=<id>...`
-> `{"data":{"matches":[...]}}`) sits behind Cloudflare Bot Management: plain
HTTP (requests/curl_cffi) 403s on every host/IP, and only a real stealth
browser on the user's RESIDENTIAL IP loads the JSON in-browser. So the fetch
happens via the live page (`page.evaluate(fetch(...))`), on the user's machine
only -- this will NOT work from GitHub CI / a datacenter IP, which is EXPECTED
and by design. The LoL enricher fails soft to today's neutral favorite whenever
this returns empty/raises (see edge/scan.py make_lol_enricher).

This mirrors edge/data/dk_browser.py's posture exactly: the PURE parsers
(`parse_thunderpick_matches`, `series_win_probs`, `matches_by_team`,
`_normalize_team`) are what the tests hit; `fetch_thunderpick_lol` drives
Camoufox and is NEVER exercised in tests.

The odds carried are a 2-way SERIES moneyline in DECIMAL odds plus an explicit
`bestOf` int. LoL matches are `gameId == 3`; every other gameId (CS2, Dota,
etc.) is filtered out. The devigged per-team series win prob feeds the kill
model's `series_p` (edge/projection/lol.py inverts it to a per-map win prob via
edge/devig_series.py); Thunderpick's explicit `bestOf` supplies `best_of`.
"""
import json
import math
import re

LOL_GAME_ID = 3  # Thunderpick's gameId for League of Legends (confirmed live 2026-07-19)

# Hook for known Thunderpick <-> Leaguepedia org-name diffs. The user's join is
# by team NAME, so a Thunderpick display name that differs from the historical
# (Cargo/OE) team name is reconciled here. Keys and values are both already
# lowercased + internal-whitespace-collapsed + stripped (the alias is applied
# AFTER _normalize_team's normalization, so casing/spacing variants never need
# an entry -- they're already unified).
#
# Deliberately (near-)empty: the Cargo/Leaguepedia team-name vocabulary is not
# confirmable from CI (the base LoL history pull is residential-gated), so we do
# NOT guess canonical spellings. A wrong alias would ACTIVELY break an otherwise
# correct join, whereas an UNmapped name that misses simply fails soft to the
# neutral favorite (series_p=None) -- the safe outcome. Fix 2's whitespace
# collapse plus lowercasing already handle the common display diffs (e.g.
# "Weibo  Gaming" -> "weibo gaming"). Add an entry ONLY when a real Cargo-side
# join miss is observed on a residential run and the canonical spelling is known.
# Intended format (key/value both already normalized), e.g.:
#     "thunderpick display name": "canonical cargo name",
TEAM_ALIASES = {}

# In-page fetch endpoints (same-origin once the page has navigated to thunderpick.io).
MATCHES_URL = "https://thunderpick.io/api/matches"
PAGE_URL = "https://thunderpick.io/en/esports/lol"


def _num(x):
    """Coerce a decimal-odds value to a positive finite float, or None. Rejects
    bools (a bool is an int subclass and is never a real price) and any
    non-positive / non-finite value (decimal odds are always > 1)."""
    if x is None or isinstance(x, bool):
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v) or v <= 0.0:
        return None
    return v


def _int_or_none(x):
    if x is None or isinstance(x, bool):
        return None
    try:
        return int(x)
    except (TypeError, ValueError):
        return None


def _is_lol(match):
    """True only for a LoL match (gameId == 3). Tolerant of int 3 or str "3";
    a missing/None/other gameId is filtered out."""
    try:
        return int(match.get("gameId")) == LOL_GAME_ID
    except (TypeError, ValueError):
        return False


def parse_thunderpick_matches(payload):
    """PURE parser for a Thunderpick matches payload. Reads
    `payload["data"]["upcoming"]` (fallback `payload["data"]["matches"]`), keeps
    only LoL matches (`gameId == 3`), and requires a 2-way `market` with numeric
    `home.odds` and `away.odds` (a null `market`, a missing side, or a
    non-numeric price is skipped). Accepts a dict or a raw JSON string.

    Emits one normalized row per surviving match:
      {"match_id", "best_of", "home_team", "away_team",
       "home_odds": float, "away_odds": float, "competition"}
    """
    if isinstance(payload, str):
        payload = json.loads(payload)
    data = (payload or {}).get("data") or {}
    matches = data.get("upcoming")
    if matches is None:
        matches = data.get("matches") or []

    rows = []
    for m in matches:
        if not isinstance(m, dict) or not _is_lol(m):
            continue
        market = m.get("market")
        if not isinstance(market, dict):
            continue
        home, away = market.get("home"), market.get("away")
        if not isinstance(home, dict) or not isinstance(away, dict):
            continue
        home_odds = _num(home.get("odds"))
        away_odds = _num(away.get("odds"))
        if home_odds is None or away_odds is None:
            continue
        # Placeholder / suspended market: a REAL decimal price is always > 1.0.
        # Thunderpick ships home.odds==away.odds==1 for a suspended series (seen
        # live on "LUA Gaming vs UB Alma Mater"). Devigging 1.0/1.0 would assert
        # a fake 0.5/0.5 series_p; skip instead so the team is simply absent and
        # the enricher stays neutral (honest "no data"), which is correct.
        if home_odds <= 1.0 or away_odds <= 1.0:
            continue

        teams = m.get("teams") or {}
        home_team = str((teams.get("home") or {}).get("name") or home.get("name") or "").strip()
        away_team = str((teams.get("away") or {}).get("name") or away.get("name") or "").strip()
        competition = str((m.get("competition") or {}).get("name") or "").strip() or None

        rows.append({
            "match_id": m.get("id"),
            "best_of": _int_or_none(m.get("bestOf")),
            "home_team": home_team,
            "away_team": away_team,
            "home_odds": home_odds,
            "away_odds": away_odds,
            "competition": competition,
        })
    return rows


def series_win_probs(home_odds, away_odds):
    """Devig a 2-way DECIMAL series moneyline into (p_home, p_away) that sum to
    1.0. Multiplicative (proportional) method: strip the implied probs' overround
    directly -- NO round-trip through American odds."""
    ih = 1.0 / home_odds
    ia = 1.0 / away_odds
    o = ih + ia
    return ih / o, ia / o


def _normalize_team(name):
    """Team-name join key: internal whitespace runs collapsed to a single space,
    lowercased + stripped, then TEAM_ALIASES-remapped. Collapsing internal runs
    (not just outer strip) unifies Thunderpick's occasional double-space display
    names with the single-space Cargo/Leaguepedia name -- e.g. "Weibo  Gaming"
    -> "weibo gaming" (would otherwise never join a single-space "Weibo Gaming")."""
    key = re.sub(r"\s+", " ", str(name)).strip().lower()
    return TEAM_ALIASES.get(key, key)


def matches_by_team(parsed):
    """Index parsed matches by normalized team name -> that team's OWN devigged
    series win prob (both sides of every match are keyed). Value:
      {"series_p": float, "best_of": int|None, "opponent": str, "match_id"}
    """
    out = {}
    for m in parsed:
        p_home, p_away = series_win_probs(m["home_odds"], m["away_odds"])
        out[_normalize_team(m["home_team"])] = {
            "series_p": p_home,
            "best_of": m["best_of"],
            "opponent": m["away_team"],
            "match_id": m["match_id"],
        }
        out[_normalize_team(m["away_team"])] = {
            "series_p": p_away,
            "best_of": m["best_of"],
            "opponent": m["home_team"],
            "match_id": m["match_id"],
        }
    return out


def fetch_thunderpick_lol():
    """LOCAL-ONLY browser fetcher. Launches Camoufox on the user's residential
    IP, loads the Thunderpick LoL esports page (to establish the Cloudflare
    clearance cookie), then in-page fetches the matches API (200 same-origin
    in-browser only) and returns the raw payload dict. Raises on hard failure --
    make_lol_enricher wraps this in try/except and falls soft to today's neutral
    favorite. This will 403 from CI / a datacenter IP; that is expected.

    Same posture as edge/data/dk_browser.py: never exercised in tests.
    """
    import truststore
    truststore.inject_into_ssl()  # honor Avast/OS trust store for TLS.

    from camoufox.sync_api import Camoufox

    with Camoufox(headless=True, humanize=True) as browser:
        page = browser.new_page()
        page.goto(PAGE_URL, wait_until="domcontentloaded")
        page.wait_for_timeout(3000)  # settle for the Cloudflare challenge + hydration.
        # Same-origin POST with a JSON body `{"gameIds":[3]}` -> the LoL slate
        # `{"data":{"upcoming":[...]}}` (confirmed live 2026-07-20). The body is
        # REQUIRED: a bodyless POST (or the singular `{gameId:3}`) returns 0
        # matches. `gameIds` is a plural ARRAY. (The GET-by-ids form,
        # `${MATCHES_URL}?matchesIds=<id>...` -> {"data":{"matches":[...]}}, is a
        # fallback the parser also accepts.)
        text = page.evaluate(
            """async ([u, gid]) => {
                const r = await fetch(u, {
                    method: 'POST',
                    headers: {'content-type': 'application/json'},
                    body: JSON.stringify({gameIds: [gid]}),
                });
                if (!r.ok) throw new Error('HTTP ' + r.status);
                return await r.text();
            }""",
            [MATCHES_URL, LOL_GAME_ID],
        )
    return json.loads(text)
