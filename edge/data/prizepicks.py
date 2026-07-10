"""PrizePicks board adapter. MLB is league_id 2. Most lines are demon/goblin
(juiced alternates); we default to standard lines for clean prediction.

api.prizepicks.com is DataDome-walled (403 + geo.captcha-delivery.com challenge,
even through curl_cffi Chrome impersonation). partner-api.prizepicks.com serves
the identical /projections payload with no bot wall, so fetch_board tries it
first and only falls back to the legacy host if that ever stops working."""
from edge.data import http

from edge.sources import normalize_prop, canonical_stat
from edge.data.teams import full_name

PARTNER_API = "https://partner-api.prizepicks.com/projections"
LEGACY_API = "https://api.prizepicks.com/projections"
MLB_LEAGUE_ID = "2"
HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}


def parse_projections(payload, standard_only=True):
    """Turn a PrizePicks /projections payload into normalized MLB props."""
    players = {inc["id"]: inc.get("attributes", {})
               for inc in payload.get("included", [])
               if inc.get("type") == "new_player"}

    props = []
    for item in payload.get("data", []):
        if item.get("type") != "projection":
            continue
        rel = item.get("relationships", {})
        league_id = (rel.get("league", {}).get("data") or {}).get("id")
        if league_id != MLB_LEAGUE_ID:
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
        props.append(normalize_prop(
            player=name,
            prop_type=canonical_stat(attrs.get("stat_type")),
            line=line,
            platform="PrizePicks",
            team=full_name(pa.get("team")),
        ))
    return props


def fetch_board(standard_only=True):
    params = {"league_id": MLB_LEAGUE_ID, "per_page": 1000}
    # One attempt on the open partner host; only if that raises do we fall back
    # to the legacy (walled) host for a single further attempt. No retry loops —
    # a raise here is caught fail-soft by the caller (source ships ok=false).
    try:
        r = http.get(PARTNER_API, params=params, headers=HEADERS, timeout=25)
        r.raise_for_status()
    except Exception:
        r = http.get(LEGACY_API, params=params, headers=HEADERS, timeout=25)
        r.raise_for_status()
    return parse_projections(r.json(), standard_only=standard_only)
