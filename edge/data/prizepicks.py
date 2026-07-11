"""PrizePicks board adapter. league_id parametrizes the sport (MLB=2, WNBA=3,
tennis=5, ...); most lines are demon/goblin (juiced alternates), we default to
standard lines for clean prediction.

api.prizepicks.com is DataDome-walled (403 + geo.captcha-delivery.com challenge,
even through curl_cffi Chrome impersonation). partner-api.prizepicks.com serves
the identical /projections payload with no bot wall, so fetch_board tries it
first and only falls back to the legacy host if that ever stops working.

partner-api also sits behind Cloudflare rate limiting: two /projections pulls
back-to-back 429 ("Error 1015", wants >=30s cooldown) — fetch_board sleeps
RETRY_429_S once and retries the same host before conceding to the legacy host.

Non-MLB leagues carry entity shapes MLB never does: 2-player combo parlays
(new_player attrs.combo == true, e.g. "Olivia Miles + Breanna Stewart") and,
for tennis, slash-joined doubles pairs ("Arevalo M / Pavic M") that do NOT set
the combo flag — both are filtered out of parse_projections."""
import time

from edge.data import http

from edge.sources import normalize_prop, canonical_stat
from edge.data.teams import full_name

PARTNER_API = "https://partner-api.prizepicks.com/projections"
LEGACY_API = "https://api.prizepicks.com/projections"
MLB_LEAGUE_ID = "2"
HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
RETRY_429_S = 35


def _is_combo_entity(name, attrs):
    """True for PrizePicks' 2-player parlay entities. Prefer the real
    attributes.combo flag; only fall back to a name heuristic (" + " for combo,
    " / " for tennis doubles, which never set the flag) when combo is absent."""
    combo_flag = attrs.get("combo")
    if combo_flag is not None:
        return bool(combo_flag) or " / " in name
    return " + " in name or " / " in name


def parse_projections(payload, league_id=MLB_LEAGUE_ID, standard_only=True, mlb_team_names=True):
    """Turn a PrizePicks /projections payload into normalized props for one league."""
    players = {inc["id"]: inc.get("attributes", {})
               for inc in payload.get("included", [])
               if inc.get("type") == "new_player"}

    props = []
    for item in payload.get("data", []):
        if item.get("type") != "projection":
            continue
        rel = item.get("relationships", {})
        item_league_id = (rel.get("league", {}).get("data") or {}).get("id")
        if item_league_id != league_id:
            continue
        attrs = item.get("attributes", {})
        if standard_only and attrs.get("odds_type") != "standard":
            continue
        if attrs.get("is_live"):
            continue
        pid = (rel.get("new_player", {}).get("data") or {}).get("id")
        pa = players.get(pid, {})
        name = pa.get("display_name") or pa.get("name")
        line = attrs.get("line_score")
        if not name or line is None:
            continue
        if _is_combo_entity(name, pa):
            continue
        team = pa.get("team")
        props.append(normalize_prop(
            player=name,
            prop_type=canonical_stat(attrs.get("stat_type")),
            line=line,
            platform="PrizePicks",
            # WNBA "ATL" is the Atlanta Dream, NOT the Braves -- full_name is an
            # MLB-only abbreviation table, so non-MLB leagues keep the raw abbr.
            team=full_name(team) if mlb_team_names else team,
        ))
    return props


def fetch_board(league_id=MLB_LEAGUE_ID, standard_only=True, mlb_team_names=True):
    params = {"league_id": league_id, "per_page": 1000}
    # One attempt on the open partner host; a 429 gets one cooldown-then-retry on
    # the same host; any other failure (or a second 429) falls back to the
    # legacy (walled) host for a single further attempt. No further retry loops —
    # a raise here is caught fail-soft by the caller (source ships ok=false).
    try:
        r = http.get(PARTNER_API, params=params, headers=HEADERS, timeout=25)
        try:
            r.raise_for_status()
        except Exception as exc:
            resp = getattr(exc, "response", None)
            status = getattr(r, "status_code", None) or getattr(resp, "status_code", None)
            if status != 429:
                raise
            time.sleep(RETRY_429_S)
            r = http.get(PARTNER_API, params=params, headers=HEADERS, timeout=25)
            r.raise_for_status()
    except Exception:
        r = http.get(LEGACY_API, params=params, headers=HEADERS, timeout=25)
        r.raise_for_status()
    return parse_projections(r.json(), league_id=league_id, standard_only=standard_only,
                              mlb_team_names=mlb_team_names)
