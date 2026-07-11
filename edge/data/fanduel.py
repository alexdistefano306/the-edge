"""FanDuel public web API (Betfair stack; read-only, personal use). FD is the
sharpest US retail prop trader — high-value consensus input. Pure parsers + thin
fetcher; blocked/rotated-key responses ship the source dead, never fatal.

Parametrized per league (the runner passes the registry's fd knobs):
  - MLB/WNBA use the '<Player> - <Stat>' market shape with player-prefixed
    'X Over'/'X Under' runners -> parse_fd_props (WNBA verified identical to MLB).
  - Tennis uses a DIFFERENT shape: markets named '<Player> <Stat> <line>' (no
    ' - ' delimiter) with bare 'Over'/'Under' runners -> parse_fd_player_line_markets.

Event filtering (content-managed-page events carry competitionId + openDate):
  - competition_ids: WNBA shares eventTypeId 7522 with NBA Summer League +
    eBasketball sims, so competitionId is the only separator.
  - within_hours: tennis eventTypeId 2 spans dozens of worldwide matches; the
    window bounds how many per-event calls we make.

The default event page carries game markets only — player O/U props live on the
per-sport tabs ('pitcher-props', 'player-points', 'player-markets', ...). GOTCHA:
the `tab` param only works as the lowercased-hyphenated tab TITLE slug; an
unrecognized slug is SILENTLY IGNORED and FD returns the DEFAULT tab's markets
(never an error), so never infer 'no props' from a non-empty response — the
parsers key on market SHAPE, not on trusting the tab we asked for."""
import re
from datetime import datetime, timedelta, timezone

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

# Tennis 'player-markets' stat phrases FD prices as two-sided player O/U (verified
# 2026-07-11). Anchor the parse on these; the rest of the tab is non-O/U junk.
TENNIS_LINE_STATS = ("Total Games", "Total Double Faults")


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


_LINE_RE_CACHE = {}


def _line_market_re(stat_phrase):
    """Anchored matcher for the tennis 'player-line-in-name' shape: the market
    name must END with '<stat_phrase> <number>', e.g. 'Linda Noskova Total Games
    20.5'. The leading group is the player (non-greedy so the stat/line anchor
    wins). Cached per raw phrase."""
    rx = _LINE_RE_CACHE.get(stat_phrase)
    if rx is None:
        rx = re.compile(r"^(?P<player>.+?)\s+" + re.escape(stat_phrase) +
                        r"\s+(?P<line>\d+(?:\.\d+)?)$")
        _LINE_RE_CACHE[stat_phrase] = rx
    return rx


def parse_fd_player_line_markets(event_json, stats=TENNIS_LINE_STATS):
    """FanDuel tennis 'player-markets' tab -> normalized book rows.

    Tennis does NOT use the '<Player> - <Stat>' shape. Market names are
    '<Player> <Stat> <line>' with no ' - ' delimiter (e.g. 'Linda Noskova Total
    Games 20.5') and the Over/Under runners are BARE 'Over 20.5'/'Under 20.5' (no
    player prefix, so detect the side by prefix). The runner `handicap` is 0 here
    — NOT the line — so the line is read off the market name's trailing number.

    Extraction is ANCHORED on the known `stats` phrases (name must end with
    '<stat> <number>'), never generic splitting: the same tab ships non-O/U junk
    that generic splitting would mangle — 'to win at least one set' (Yes/No),
    'Score of First Service Game' ladders, 'Moneyline' — none of which match a
    stat-anchored tail, so they're dropped. `stats` are the RAW FD phrases; the
    emitted prop_type is their canonical form (e.g. 'Total Double Faults' ->
    'Double Faults')."""
    patterns = [(_line_market_re(s), canonical_stat(s)) for s in stats]
    rows = []
    markets = ((event_json.get("attachments") or {}).get("markets")) or {}
    for m in markets.values():
        name = str(m.get("marketName", ""))
        matched = None
        for rx, stat in patterns:
            hit = rx.match(name)
            if hit:
                matched = (stat, hit.group("player").strip(), hit.group("line"))
                break
        if not matched:
            continue
        stat, player, line_str = matched
        sides = {}
        for r in m.get("runners") or []:
            rn = str(r.get("runnerName", "")).strip().lower()
            if rn.startswith("over"):
                side = "over"
            elif rn.startswith("under"):
                side = "under"
            else:
                continue
            odds = (((r.get("winRunnerOdds") or {}).get("americanDisplayOdds")) or {})
            sides[side] = _american(odds.get("americanOdds"))
        if player and sides:
            rows.append({"book": "fanduel", "player": player, "prop_type": stat,
                         "line": float(line_str),
                         "over_american": sides.get("over"),
                         "under_american": sides.get("under")})
    return rows


def _parse_open_date(raw):
    """FD openDate is ISO-8601 UTC like '2026-07-12T15:00:00.000Z'. Parse to an
    aware datetime; None if absent/malformed (such events drop out when a time
    window is in force)."""
    if not raw:
        return None
    try:
        return datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None


def _select_event_ids(events, competition_ids=None, within_hours=None, now=None):
    """Pick event ids from the content-managed-page events attachment, filtering
    to a set of competitionIds and/or to events opening within the next
    `within_hours`. Only an UPPER time bound is applied — far-future matches are
    what blow up the tennis per-event call count; already-started (in-play) events
    still carry live edges and FD purges finished ones from the listing, so no
    lower bound. Returns a sorted, de-duped list of int ids."""
    comp_set = {int(c) for c in competition_ids} if competition_ids else None
    cutoff = None
    if within_hours is not None:
        cutoff = (now or datetime.now(timezone.utc)) + timedelta(hours=within_hours)
    ids = []
    for eid, ev in (events or {}).items():
        if comp_set is not None:
            cid = ev.get("competitionId")
            if cid is None or int(cid) not in comp_set:
                continue
        if cutoff is not None:
            od = _parse_open_date(ev.get("openDate"))
            if od is None or od > cutoff:
                continue
        ids.append(int(eid))
    return sorted(set(ids))


def fetch_fd_props(event_type=MLB_EVENT_TYPE, tabs=("pitcher-props",),
                   competition_ids=None, market_style="player-dash-stat",
                   within_hours=None):
    """List a sport's events, then pull each requested tab per surviving event and
    parse it with the shape `market_style` selects. Raises on hard failure (the
    runner's _pull wraps it -> ok=false)."""
    lst = requests.get(f"{BASE}/content-managed-page",
                       params={"page": "SPORT", "eventTypeId": event_type, "_ak": PUBLIC_AK},
                       headers=HEADERS, timeout=TIMEOUT)
    lst.raise_for_status()
    body = lst.json()
    events = ((body.get("attachments") or {}).get("events")) or {}
    event_ids = _select_event_ids(events, competition_ids, within_hours)

    parse = (parse_fd_player_line_markets if market_style == "player-line-in-name"
             else parse_fd_props)
    rows = []
    for eid in event_ids:
        for tab in tabs:
            # Ask for the tab title slug; an unknown slug silently returns the
            # default tab, so we rely on the parser's shape check, not the tab.
            r = requests.get(f"{BASE}/event-page",
                             params={"eventId": eid, "tab": tab, "_ak": PUBLIC_AK},
                             headers=HEADERS, timeout=TIMEOUT)
            r.raise_for_status()
            rows.extend(parse(r.json()))
    return rows
