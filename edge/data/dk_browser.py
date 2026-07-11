"""DraftKings LOCAL browser fetcher for The Edge.

DK sits behind Akamai Bot Manager: plain HTTP (requests/curl_cffi) 403s on every
host/IP, and cookie-replay to `requests` also 403s because Akamai binds `_abck`
to the browser's TLS fingerprint. A Camoufox stealth browser on the user's
RESIDENTIAL IP, however, loads real odds and the modern sportscontent JSON API
returns 200 IN-BROWSER. So the fetch happens via the live page
(`page.evaluate(fetch(...))`), on the user's machine only — this will NOT work
from GitHub CI, which is expected. The plain-HTTP `edge/data/dk.py` stays as the
honest fail-soft CI source; this module is invoked only by LOCAL runners.

`parse_dk_sportscontent` is a PURE parser (no network) and is what the tests hit.
The `fetch_*` functions drive Camoufox and are never exercised in tests.

Two participant realities (verified 2026-07-11):
  - MLB/WNBA: DK types the athlete as participant.type == 'Player'
    (parse with individual=False; auto-drops team totals / game props).
  - Tennis/golf: DK types the lone athlete as type == 'Team' (there is no
    opposing side on a per-player O/U), so the Player filter finds NOTHING. Pass
    individual=True to fall back to market SHAPE instead of participant type.
"""
import json
import re

from edge.sources import canonical_stat

LEAGUE = "84240"  # DK MLB league id (sportId 7)

# Category-nav endpoint: lists categories + subcategories (each {id, name, ...}).
NAV_URL = (
    "https://sportsbook-nash.draftkings.com/sites/US-SB/api/sportscontent/"
    "dkusva/v1/leagues/{league}"
)
# Markets for one subcategory. {SC} is substituted with the subcategory id and
# {league} with the league id; the OData filters are pre-URL-encoded.
MARKETS_URL = (
    "https://sportsbook-nash.draftkings.com/sites/US-SB/api/sportscontent/"
    "controldata/league/leagueSubcategory/v1/markets?isBatchable=false"
    "&templateVars={league}"
    "&eventsQuery=%24filter%3DleagueId%20eq%20%27{league}%27%20AND%20"
    "clientMetadata%2FSubcategories%2Fany%28s%3A%20s%2FId%20eq%20%27{SC}%27%29"
    "&marketsQuery=%24filter%3DclientMetadata%2FsubCategoryId%20eq%20%27{SC}%27"
    "%20AND%20tags%2Fall%28t%3A%20t%20ne%20%27SportcastBetBuilder%27%29"
    "&include=Events&entity=events"
)
PAGE_URL = "https://sportsbook.draftkings.com/leagues/baseball/mlb"
# Sport landing page (all current leagues/tournaments). Used to DISCOVER league
# ids that rotate — tennis tournament ids change weekly, so they can't be pinned.
SPORT_URL = "https://sportsbook.draftkings.com/sports/{sport}"

# Substrings marking a subcategory as a PLAYER O/U prop. Case-insensitive.
PLAYER_PROP_HINTS = (
    "strikeout", "total bases", "hits", "home run", "rbis", "runs", "walks",
    "hits+runs+rbis", "hits + runs + rbis", "pitching outs", "singles",
    "doubles", "bases",
)
# Substrings that mark a subcategory as a team/inning/game prop to skip.
TEAM_PROP_HINTS = ("1st inning", "team", "inning", "1st 3 innings", "game")

# DK league ids ride captured sportscontent request URLs three ways: the nav path
# `/v1/leagues/<id>`, the markets `templateVars=<id>`, and the OData
# `leagueId eq '<id>'` filter (url-encoded %20/%27). Discovery harvests any of them.
_LEAGUE_ID_PATTERNS = (
    re.compile(r"/v1/leagues/(\d+)"),
    re.compile(r"templateVars=(\d+)"),
    re.compile(r"leagueId(?:%20|\+| )eq(?:%20|\+| )(?:%27|')(\d+)(?:%27|')"),
)


def _norm_american(display_odds):
    """DK ships american odds as a string with a UNICODE MINUS (−), not ASCII
    '-'. Normalize then int(); return None if absent/unparseable."""
    if not display_odds:
        return None
    raw = display_odds.get("american")
    if raw is None:
        return None
    raw = str(raw).replace("−", "-").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except (ValueError, TypeError):
        return None


def _market_player(sels, individual):
    """The single player a market's O/U pair belongs to, or None to drop it.

    Default (MLB/WNBA): keep the first participant typed 'Player'. BYTE-IDENTICAL
    to the original filter (keeps searching if a Player entry has an empty name).

    individual=True (tennis/golf): DK types the lone athlete as 'Team', so the
    type filter finds nothing. Fall back to shape — among the Over/Under
    selections carrying a points line, require EXACTLY ONE distinct participant
    name (any type); that's the player. Two names means a match/matchup total, not
    a single-player prop, so drop it."""
    if not individual:
        player = None
        for sel in sels:
            for part in sel.get("participants") or []:
                if part.get("type") == "Player":
                    player = part.get("name")
                    break
            if player:
                break
        return player

    names, has_line = [], False
    for sel in sels:
        if str(sel.get("label", "")).lower() not in ("over", "under"):
            continue
        if sel.get("points") is not None:
            has_line = True
        for part in sel.get("participants") or []:
            nm = part.get("name")
            if nm and nm not in names:
                names.append(nm)
    return names[0] if has_line and len(names) == 1 else None


def parse_dk_sportscontent(payload, individual=False):
    """PURE parser for a DK sportscontent markets payload
    ({sports, leagues, events, markets, selections, ...}).

    For each market, gather its selections (join by selection.marketId ==
    market.id), identify the player via `_market_player` (participant type by
    default, market shape when individual=True), pair the Over/Under selections,
    read the line from `points`, and normalize the unicode-minus american odds.
    Emits the same normalized book-row shape as pinnacle/fanduel:
      {"book":"dk", "player", "prop_type", "line":float,
       "over_american":int|None, "under_american":int|None}
    """
    if isinstance(payload, str):
        payload = json.loads(payload)
    payload = payload or {}
    markets = payload.get("markets") or []
    selections = payload.get("selections") or []

    by_market = {}
    for sel in selections:
        by_market.setdefault(sel.get("marketId"), []).append(sel)

    rows = []
    for market in markets:
        sels = by_market.get(market.get("id")) or []
        player = _market_player(sels, individual)
        if not player:
            continue

        prop_type = canonical_stat((market.get("marketType") or {}).get("name"))

        over_american = under_american = None
        line = None
        for sel in sels:
            side = str(sel.get("label", "")).lower()
            if side not in ("over", "under"):
                continue
            if sel.get("points") is not None:
                line = sel.get("points")
            american = _norm_american(sel.get("displayOdds"))
            if side == "over":
                over_american = american
            else:
                under_american = american

        if line is None:
            continue
        rows.append({
            "book": "dk",
            "player": player,
            "prop_type": prop_type,
            "line": float(line),
            "over_american": over_american,
            "under_american": under_american,
        })
    return rows


def _looks_like_player_prop(name):
    low = str(name or "").lower()
    if any(t in low for t in TEAM_PROP_HINTS):
        return False
    return any(h in low for h in PLAYER_PROP_HINTS)


def _select_subcategory_ids(nav_json, subcategory_names=None):
    """From the nav payload's categories + subcategories, pick leaf subcategory
    ids that look like player props. If `subcategory_names` is given, match those
    names (case-insensitive substring) instead of the default hint list — e.g. the
    WNBA hints ('points o/u', …) pick the two-sided O/U subcats and skip the
    milestone 'Points'/'Double-Double' subcats that share the word 'points'."""
    subcats = (nav_json or {}).get("subcategories") or []
    ids = []
    seen = set()
    wanted = [str(n).lower() for n in subcategory_names] if subcategory_names else None
    for sc in subcats:
        sc_id, name = sc.get("id"), sc.get("name")
        if sc_id is None or sc_id in seen:
            continue
        if wanted is not None:
            if not any(w in str(name or "").lower() for w in wanted):
                continue
        elif not _looks_like_player_prop(name):
            continue
        seen.add(sc_id)
        ids.append(sc_id)
    return ids


def _league_ids_from_request_urls(urls):
    """Extract DK league ids from captured sportscontent request URLs, first-seen
    order, de-duped. Only sportscontent URLs are considered — other page requests
    carry unrelated numeric ids. Pure (no browser) so it's unit-tested."""
    ids, seen = [], set()
    for url in urls or []:
        if "sportscontent" not in url:
            continue
        for pat in _LEAGUE_ID_PATTERNS:
            for lid in pat.findall(url):
                if lid not in seen:
                    seen.add(lid)
                    ids.append(lid)
    return ids


def _dedupe_rows(rows):
    """Collapse identical (player, prop_type, line) rows, keeping first seen."""
    deduped, seen = [], set()
    for r in rows:
        key = (r["player"], r["prop_type"], r["line"])
        if key in seen:
            continue
        seen.add(key)
        deduped.append(r)
    return deduped


def _in_page_fetch(page, url):
    # credentials:'omit' is REQUIRED: the sportscontent markets endpoint
    # (sportsbook-nash) rejects credentialed cross-origin requests — the CORS
    # response forbids credentials, so the browser fails a credentialed fetch with
    # a bare NetworkError before any status is seen. These are public odds; no auth
    # is needed. Sending credentials returns 0 rows for the whole slate.
    return page.evaluate(
        """async (u) => {
            const r = await fetch(u, {credentials: 'omit'});
            if (!r.ok) throw new Error('HTTP ' + r.status);
            return await r.text();
        }""",
        url,
    )


def _collect_league_rows(page, league, subcategory_names=None, individual=False):
    """In-page fetch a league's nav, select its player-prop subcategories, then
    pull + parse each subcategory's markets. Per-subcategory try/except so one bad
    subcat can't kill the league. Returns un-deduped rows."""
    nav_json = json.loads(_in_page_fetch(page, NAV_URL.format(league=league)))
    sc_ids = _select_subcategory_ids(nav_json, subcategory_names)
    rows = []
    for sc_id in sc_ids:
        try:
            text = _in_page_fetch(page, MARKETS_URL.format(league=league, SC=sc_id))
            rows.extend(parse_dk_sportscontent(json.loads(text), individual=individual))
        except Exception as exc:  # noqa: BLE001 - one bad subcat must not kill the pull
            print(f"[dk_browser] subcategory {sc_id} failed: {exc}")
            continue
    return rows


def _collect_discovered_sport(page, cfg):
    """Tennis path: league ids are PER-TOURNAMENT and rotate weekly (this week's
    Wimbledon ids are worthless next week), so they MUST be discovered live. Attach
    a request listener, goto the SPORT page, harvest the sportscontent URLs DK
    fires (which bear the live tournament league ids), then pull each with the
    cfg's hints + individual flag. Per-tournament try/except keeps a dead
    tournament from killing the sport."""
    captured = []

    def _grab(request):
        if "sportscontent" in request.url:
            captured.append(request.url)

    page.on("request", _grab)
    try:
        page.goto(SPORT_URL.format(sport=cfg["discover_sport"]),
                  wait_until="domcontentloaded")
        page.wait_for_timeout(6000)  # tournaments hydrate slower than one league page
        league_ids = _league_ids_from_request_urls(captured)
    finally:
        page.remove_listener("request", _grab)

    rows = []
    for league in league_ids:
        try:
            rows.extend(_collect_league_rows(
                page, league, cfg.get("subcat_hints"),
                individual=bool(cfg.get("individual"))))
        except Exception as exc:  # noqa: BLE001 - one dead tournament must not kill the sport
            print(f"[dk_browser] tournament league {league} failed: {exc}")
            continue
    return rows


def fetch_dk_props_browser(league=LEAGUE, subcategory_names=None):
    """LOCAL-ONLY browser fetcher. Launches Camoufox on the user's residential
    IP, loads the DK MLB page, then in-page fetches the sportscontent nav and the
    per-subcategory markets APIs (200 in-browser only). Returns de-duped book
    rows. Raises on hard failure (the runner's _pull wraps it -> ok=false); a
    single bad subcategory is logged and skipped so it can't kill the rest.
    """
    import truststore
    truststore.inject_into_ssl()  # honor Avast/OS trust store for TLS.

    from camoufox.sync_api import Camoufox

    with Camoufox(headless=True, humanize=True) as browser:
        page = browser.new_page()
        page.goto(PAGE_URL, wait_until="domcontentloaded")
        page.wait_for_timeout(3000)  # small settle for Akamai sensor + hydration.
        rows = _collect_league_rows(page, league, subcategory_names, individual=False)

    return _dedupe_rows(rows)


def fetch_dk_props_browser_multi(league_cfgs):
    """LOCAL-ONLY: source several DK leagues in ONE Camoufox session (Akamai
    context is established once, then reused for every league's in-page fetches —
    a fresh browser per league would re-pay the warmup and raise the bot-detection
    surface).

    Each cfg is a dict:
      {"key", "league", "page", "subcat_hints", "individual",
       "discover_sport"(optional)}
    A cfg with a static "league" id: goto its page, then nav -> hint subcats ->
    markets -> parse(individual). A cfg with "discover_sport" (tennis): discover
    the live tournament league ids from the sport page, then pull each with
    individual=True.

    Returns (rows_by_key, health_by_key) where health_by_key[key] =
    {"ok": bool, "props": int, "error"?: str}. Per-league fail-soft: one dead
    league is recorded and skipped, never kills the session."""
    import truststore
    truststore.inject_into_ssl()  # honor Avast/OS trust store for TLS.

    from camoufox.sync_api import Camoufox

    rows_by_key, health_by_key = {}, {}
    with Camoufox(headless=True, humanize=True) as browser:
        page = browser.new_page()
        # One Akamai warmup on the MLB page seeds the sensor for the whole session.
        page.goto(PAGE_URL, wait_until="domcontentloaded")
        page.wait_for_timeout(3000)

        for cfg in league_cfgs:
            key = cfg.get("key")
            try:
                if cfg.get("discover_sport"):
                    rows = _collect_discovered_sport(page, cfg)
                else:
                    if cfg.get("page"):
                        page.goto(cfg["page"], wait_until="domcontentloaded")
                        page.wait_for_timeout(3000)
                    rows = _collect_league_rows(
                        page, cfg["league"], cfg.get("subcat_hints"),
                        individual=bool(cfg.get("individual")))
                rows = _dedupe_rows(rows)
                rows_by_key[key] = rows
                health_by_key[key] = {"ok": True, "props": len(rows)}
            except Exception as exc:  # noqa: BLE001 - one dead league must not kill the rest
                print(f"[dk_browser] league {key} failed: {exc}")
                rows_by_key[key] = []
                health_by_key[key] = {"ok": False, "props": 0, "error": str(exc)}

    return rows_by_key, health_by_key
