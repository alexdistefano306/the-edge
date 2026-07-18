"""OnyxOdds adapter (GO-local — recon 2026-07-12). OnyxOdds is a bet TARGET
(registry kind 'sportsbook'): every player prop is two-sided (the same player +
selectionPoints appears once with selectionLine 'over' and once 'under'), each
side carrying an American price in `lastPrice`, so it devigs.

`parse_mainlines` is the PURE, fully-tested core (no network). It walks the
mainLines payload -> per-game markets -> keeps only market types prefixed
`player_`, pairs each player+line's over/under selections into ONE normalized
prop priced in the Underdog `odds` shape.

`fetch_onyxodds_board` is the LOCAL-ONLY live fetch. OnyxOdds authenticates with
an in-memory bearer token (a JS closure, NOT cookies/localStorage), so a plain
cookie-replay GET 401s. The fetch mirrors edge/data/dk_browser.py — a Camoufox
stealth browser on the user's residential IP — but adds the one thing DK doesn't
need: it reads the bearer token off the app's OWN authenticated requests and
reuses it for an in-page fetch of the odds API.

SESSION REALITY (verified live 2026-07-17): app.onyxodds.com is a hard login
wall — an anonymous visitor is bounced to /login and the SPA never fires an
authenticated API call, so the original ephemeral-profile launch could NEVER
capture a bearer ("no bearer token seen" every run; the API 401s
"You must be logged in" unauthenticated). The fix is a PERSISTENT Camoufox
profile (`profile_dir()`): the user logs in ONCE via
    python -m edge.onyx_login_cli
(headful, same profile), the session persists on disk, and every later headless
fetch re-authenticates from it and captures a fresh bearer. It CANNOT run in CI
(no browser, no session) and is never exercised by tests."""
import json
import os
from pathlib import Path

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


def profile_dir():
    """Directory of the persistent Camoufox profile that holds the user's
    logged-in OnyxOdds session. Override with EDGE_ONYX_PROFILE; default lives
    under the user's home so repo clones/worktrees all share one login."""
    override = os.environ.get("EDGE_ONYX_PROFILE")
    if override:
        return Path(override)
    return Path.home() / ".the-edge" / "onyx-profile"


def _camoufox(headless):
    """A Camoufox launcher bound to the persistent profile (created on first
    use). Import inside so the module stays importable without camoufox."""
    from camoufox.sync_api import Camoufox

    pdir = profile_dir()
    pdir.mkdir(parents=True, exist_ok=True)
    return Camoufox(headless=headless, humanize=True,
                    persistent_context=True, user_data_dir=str(pdir))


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
    """LOCAL-ONLY live fetch. Returns the raw mainLines payload (dict) for one
    league; pass it to parse_mainlines. Raises on hard failure so the local
    runner's per-league try/except (edge/ev_run_cli._pull_into) marks the lane
    dead rather than crashing the run. Unsupported leagues return {} (empty
    board). Requires a one-time `python -m edge.onyx_login_cli` (see module
    docstring); without it the app is a login wall and no bearer ever appears.

    Mechanism (mirrors dk_browser, adapted to the in-memory bearer):
      1. Launch Camoufox (stealth) on the PERSISTENT logged-in profile.
      2. Load app.onyxodds.com; the SPA re-authenticates from the stored session
         and fires its own API calls.
      3. Capture the bearer token off those requests' Authorization header.
      4. In-page fetch api.onyxodds.com/api/odds/mainLines/<CODE> with that token
         (200 in-browser only), returning the JSON the app itself would receive."""
    code = _LEAGUE_CODE.get(league_key)
    if code is None:
        return {}

    import truststore
    truststore.inject_into_ssl()  # honor Avast/OS trust store for TLS (see dk_browser).

    with _camoufox(headless=True) as browser:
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
                "onyxodds: no api.onyxodds.com bearer token seen on app load — the "
                f"persistent profile ({profile_dir()}) has no live login (run "
                "`python -m edge.onyx_login_cli` once), or the app changed how it "
                "attaches auth")
        text = _in_page_fetch(page, API_URL.format(league=code), bearer)

    return json.loads(text)
