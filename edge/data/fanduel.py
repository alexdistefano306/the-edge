"""FanDuel public web API (Betfair stack; read-only, personal use). FD is the
sharpest US retail prop trader — high-value consensus input. Pure parser + thin
fetcher; blocked/rotated-key responses ship the source dead, never fatal.

The default event page carries game markets only — O/U player props live on the
pitcher-props tab ('Player - Strikeouts' etc.). The batter tab is one-sided
'To Record 2+ Hits' milestone markets: no Over/Under pair, so nothing to devig."""
import requests

from edge.sources import canonical_stat

BASE = "https://sbapi.nj.sportsbook.fanduel.com/api"
# Public key FD's own web client ships in every request. 401 = rotated; read the
# fresh one from the site's network requests, or the source reports ok=false.
PUBLIC_AK = "FhMFpcPWXMeyZxOx"
MLB_EVENT_TYPE = 7511
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                         "(KHTML, like Gecko) Chrome/126.0 Safari/537.36",
           "Accept": "application/json"}
TIMEOUT = 25


def _american(v):
    if v is None:
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def parse_fd_props(event_json):
    """One FD event page -> normalized book rows. Player-prop markets are named
    'Player Name - Stat'; runner Over/Under carry the line as `handicap`.

    Runner names are PLAYER-PREFIXED, e.g. market 'Shota Imanaga - Strikeouts'
    has runners 'Shota Imanaga Over' / 'Shota Imanaga Under' (NOT bare
    'Over'/'Under'), so detect the side by suffix (endswith, not `in`, to avoid
    false hits). 'Alt …' markets are one-sided milestone ladders ('3+ Strikeouts',
    '4+ Strikeouts', …) — a single price each, handicap 0, no O/U pair to devig —
    so drop them. This player-prefixed format bit us once and dropped every row."""
    rows = []
    markets = ((event_json.get("attachments") or {}).get("markets")) or {}
    for m in markets.values():
        name = str(m.get("marketName", ""))
        if " - " not in name:
            continue
        player, stat_raw = name.split(" - ", 1)
        if stat_raw.strip().lower().startswith("alt"):
            continue
        stat = canonical_stat(stat_raw)
        sides, line = {}, None
        for r in m.get("runners") or []:
            rn = str(r.get("runnerName", "")).lower()
            if rn.endswith("over"):
                side = "over"
            elif rn.endswith("under"):
                side = "under"
            else:
                continue
            line = r.get("handicap") if r.get("handicap") is not None else line
            odds = (((r.get("winRunnerOdds") or {}).get("americanDisplayOdds")) or {})
            sides[side] = _american(odds.get("americanOdds"))
        if player.strip() and stat and line is not None and sides:
            rows.append({"book": "fanduel", "player": player.strip(), "prop_type": stat,
                         "line": float(line),
                         "over_american": sides.get("over"),
                         "under_american": sides.get("under")})
    return rows


def fetch_fd_props():
    lst = requests.get(f"{BASE}/content-managed-page",
                       params={"page": "SPORT", "eventTypeId": MLB_EVENT_TYPE, "_ak": PUBLIC_AK},
                       headers=HEADERS, timeout=TIMEOUT)
    lst.raise_for_status()
    body = lst.json()
    event_ids = sorted({int(e) for e in ((body.get("attachments") or {}).get("events") or {})})
    rows = []
    for eid in event_ids:
        r = requests.get(f"{BASE}/event-page",
                         params={"eventId": eid, "tab": "pitcher-props", "_ak": PUBLIC_AK},
                         headers=HEADERS, timeout=TIMEOUT)
        r.raise_for_status()
        rows.extend(parse_fd_props(r.json()))
    return rows
