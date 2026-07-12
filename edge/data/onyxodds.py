"""OnyxOdds adapter (GO-local — recon 2026-07-12). OnyxOdds is a bet TARGET
(registry kind 'sportsbook'): every player prop is two-sided (the same player +
selectionPoints appears once with selectionLine 'over' and once 'under'), each
side carrying an American price in `lastPrice`, so it devigs.

`parse_mainlines` is the PURE, fully-tested core (no network). It walks the
mainLines payload -> per-game markets -> keeps only market types prefixed
`player_`, pairs each player+line's over/under selections into ONE normalized
prop priced in the Underdog `odds` shape.

`fetch_onyxodds_board` is the LOCAL-ONLY live fetch. It is UNVERIFIED (see its
docstring): OnyxOdds authenticates with an in-memory bearer token (a JS closure,
NOT cookies/localStorage), so a plain cookie-replay GET 401s. The fetch mirrors
edge/data/dk_browser.py — a Camoufox stealth browser on the user's residential IP
with their logged-in session — but adds the one thing DK doesn't need: it reads
the bearer token off the app's OWN authenticated requests and reuses it for an
in-page fetch of the odds API. It CANNOT run in CI (no browser, no session) and is
never exercised by tests."""
import json

from edge.sources import normalize_prop, canonical_stat

# app_fetcher() token-capture + odds API. The app is served from app.onyxodds.com;
# the odds JSON lives cross-origin on api.onyxodds.com.
APP_URL = "https://app.onyxodds.com"
API_URL = "https://api.onyxodds.com/api/odds/mainLines/{league}"

# league registry key -> OnyxOdds uppercase league code in the mainLines path.
# Verified-real for WNBA (the captured fixture); MLB/NBA/NHL follow Onyx's uniform
# uppercase-code scheme (recon). An unmapped league (e.g. tennis, code unconfirmed)
# yields an empty board and is skipped fail-soft — never an error.
_LEAGUE_CODE = {"wnba": "WNBA", "mlb": "MLB", "nba": "NBA", "nhl": "NHL"}


def _american(sel):
    """OnyxOdds `lastPrice` (American odds int) -> int, or None if absent/unparseable
    or the side is missing entirely (one-sided market)."""
    if sel is None:
        return None
    price = sel.get("lastPrice")
    if price is None:
        return None
    try:
        return int(price)
    except (TypeError, ValueError):
        return None


def parse_mainlines(payload, league_key=None):
    """PURE parser for a mainLines payload
    ({"data": {"<gameId>": {markets: {"<type>": {"<key>": selection}}}}}).

    Keeps only market types prefixed `player_` (skips moneyline / team_total /
    quarter totals). Within each market type, pairs the two selections at the same
    (selection, selectionPoints) — one 'over', one 'under' — into ONE normalized
    prop (platform 'onyxodds') priced in the Underdog odds shape:
      {"over": {"american": int|None, "multiplier": None}, "under": {...}}.
    Skips isLocked selections and, for v1, every non-main line (isMain != True).
    A market present on only one side emits one-sided odds (the other None).
    `league_key` is informational only — rows join by player/prop/line."""
    props = []
    data = (payload or {}).get("data") or {}
    for game in data.values():
        markets = (game or {}).get("markets") or {}
        for market_type, selections in markets.items():
            if not str(market_type).startswith("player_"):
                continue
            # Pair over/under WITHIN this market type only, so a Points 4.5 line is
            # never crossed with a Rebounds 4.5 line for the same player.
            pairs = {}
            for sel in (selections or {}).values():
                if not isinstance(sel, dict):
                    continue
                if sel.get("isLocked") or not sel.get("isMain"):
                    continue
                player = sel.get("selection")
                points = sel.get("selectionPoints")
                side = str(sel.get("selectionLine") or "").lower()
                if not player or points is None or side not in ("over", "under"):
                    continue
                slot = pairs.setdefault(
                    (player, points),
                    {"over": None, "under": None,
                     "stat": sel.get("marketName") or sel.get("market")})
                slot[side] = sel
            for (player, points), slot in pairs.items():
                oa = _american(slot["over"])
                ua = _american(slot["under"])
                if oa is None and ua is None:
                    continue
                props.append(normalize_prop(
                    player=player,
                    prop_type=canonical_stat(slot["stat"]),
                    line=points,
                    platform="onyxodds",
                    odds={"over": {"american": oa, "multiplier": None},
                          "under": {"american": ua, "multiplier": None}}))
    return props


API_HOST = "api.onyxodds.com"


def _make_bearer_grabber(holder):
    """Build the request listener that records the first `Authorization: Bearer …`
    header the app sends TO ITS OWN API host. Gating on `API_HOST` in the request
    URL is load-bearing: third-party/analytics requests can carry a DIFFERENT
    bearer, and replaying that to api.onyxodds.com would 401 confusingly. Mirrors
    how dk_browser filters its capture by "sportscontent" in request.url. Returned
    (not attached) so the caller can page.remove_listener it in a finally."""
    def _grab(request):
        if holder["bearer"]:
            return
        if API_HOST not in (getattr(request, "url", "") or ""):
            return
        try:
            auth = (request.headers or {}).get("authorization")
        except Exception:  # noqa: BLE001 - header access is best-effort
            auth = None
        if auth and auth.lower().startswith("bearer "):
            holder["bearer"] = auth
    return _grab


def _in_page_fetch(page, url, bearer):
    """Fetch the odds API FROM the app page, replaying the captured bearer token so
    the request is authenticated exactly as the app authenticates its own. Runs in
    the page so it shares the app's TLS/origin context. credentials:'omit' keeps
    this a pure bearer-token auth (cookies don't authenticate OnyxOdds and a
    wildcard CORS + credentials combo would fail)."""
    return page.evaluate(
        """async ({u, tok}) => {
            const r = await fetch(u, {
                credentials: 'omit',
                headers: {'Authorization': tok, 'Accept': 'application/json'},
            });
            if (!r.ok) throw new Error('HTTP ' + r.status);
            return await r.text();
        }""",
        {"u": url, "tok": bearer},
    )


def fetch_onyxodds_board(league_key, settle_ms=6000):
    """LOCAL-ONLY, UNVERIFIED live fetch. Returns the raw mainLines payload (dict)
    for one league; pass it to parse_mainlines. Raises on hard failure so the local
    runner's per-league try/except (edge/ev_run_cli._pull_into) marks the lane dead
    rather than crashing the run.

    VERIFICATION STATUS: NOT verified in CI or the build session — it needs the
    user's live, logged-in OnyxOdds browser session, which cannot exist in CI (no
    browser, no residential IP, no auth). Written against the DK precedent
    (edge/data/dk_browser.fetch_dk_props_browser) plus the one Onyx-specific step
    (bearer capture). Confirm with a local `python -m edge.ev_run_local` smoke test
    before trusting its output. Unsupported leagues return {} (empty board).

    Mechanism (mirrors dk_browser, adapted to the in-memory bearer):
      1. Launch Camoufox (stealth) on the user's residential IP + session.
      2. Load app.onyxodds.com; the SPA authenticates and fires its own API calls.
      3. Capture the bearer token off those requests' Authorization header.
      4. In-page fetch api.onyxodds.com/api/odds/mainLines/<CODE> with that token
         (200 in-browser only), returning the JSON the app itself would receive."""
    code = _LEAGUE_CODE.get(league_key)
    if code is None:
        return {}

    import truststore
    truststore.inject_into_ssl()  # honor Avast/OS trust store for TLS (see dk_browser).

    from camoufox.sync_api import Camoufox

    with Camoufox(headless=True, humanize=True) as browser:
        page = browser.new_page()
        holder = {"bearer": None}
        grab = _make_bearer_grabber(holder)
        page.on("request", grab)
        try:
            page.goto(APP_URL, wait_until="domcontentloaded")
            page.wait_for_timeout(settle_ms)  # let the SPA authenticate + fire its API calls.
        finally:
            page.remove_listener("request", grab)
        bearer = holder["bearer"]
        if not bearer:
            raise RuntimeError(
                "onyxodds: no api.onyxodds.com bearer token seen on app load — not "
                "logged in, or the app changed how it attaches auth")
        text = _in_page_fetch(page, API_URL.format(league=code), bearer)

    return json.loads(text)
