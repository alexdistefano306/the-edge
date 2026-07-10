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
`fetch_dk_props_browser` drives Camoufox and is never exercised in tests.
"""
import json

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

# Substrings marking a subcategory as a PLAYER O/U prop. Case-insensitive.
PLAYER_PROP_HINTS = (
    "strikeout", "total bases", "hits", "home run", "rbis", "runs", "walks",
    "hits+runs+rbis", "hits + runs + rbis", "pitching outs", "singles",
    "doubles", "bases",
)
# Substrings that mark a subcategory as a team/inning/game prop to skip.
TEAM_PROP_HINTS = ("1st inning", "team", "inning", "1st 3 innings", "game")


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


def parse_dk_sportscontent(payload):
    """PURE parser for a DK sportscontent markets payload
    ({sports, leagues, events, markets, selections, ...}).

    For each market, gather its selections (join by selection.marketId ==
    market.id). Keep the market ONLY if a selection carries a `participants[]`
    entry with type == 'Player' (auto-drops team totals / game props). Pair the
    Over/Under selections, read the line from `points`, and normalize the
    unicode-minus american odds. Emits the same normalized book-row shape as
    pinnacle/fanduel:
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
        # Keep only markets with a Player participant on some selection.
        player = None
        for sel in sels:
            for part in sel.get("participants") or []:
                if part.get("type") == "Player":
                    player = part.get("name")
                    break
            if player:
                break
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
    names (case-insensitive substring) instead of the default hint list."""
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

    rows = []
    with Camoufox(headless=True, humanize=True) as browser:
        page = browser.new_page()
        page.goto(PAGE_URL, wait_until="domcontentloaded")
        page.wait_for_timeout(3000)  # small settle for Akamai sensor + hydration.

        def in_page_fetch(url):
            # credentials:'omit' is REQUIRED: the sportscontent markets endpoint
            # (sportsbook-nash) rejects credentialed cross-origin requests — the
            # CORS response forbids credentials, so the browser fails a
            # credentialed fetch with a bare NetworkError before any status is
            # seen. These are public odds; no auth is needed. Sending credentials
            # returns 0 rows for the whole slate.
            return page.evaluate(
                """async (u) => {
                    const r = await fetch(u, {credentials: 'omit'});
                    if (!r.ok) throw new Error('HTTP ' + r.status);
                    return await r.text();
                }""",
                url,
            )

        nav_text = in_page_fetch(NAV_URL.format(league=league))
        nav_json = json.loads(nav_text)
        sc_ids = _select_subcategory_ids(nav_json, subcategory_names)

        for sc_id in sc_ids:
            try:
                url = MARKETS_URL.format(league=league, SC=sc_id)
                text = in_page_fetch(url)
                rows.extend(parse_dk_sportscontent(json.loads(text)))
            except Exception as exc:  # noqa: BLE001 - one bad subcat must not kill the pull
                print(f"[dk_browser] subcategory {sc_id} failed: {exc}")
                continue

    # De-dup identical (player, prop_type, line) rows, keeping first seen.
    deduped = []
    seen = set()
    for r in rows:
        key = (r["player"], r["prop_type"], r["line"])
        if key in seen:
            continue
        seen.add(key)
        deduped.append(r)
    return deduped
