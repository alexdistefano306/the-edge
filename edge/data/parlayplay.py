"""ParlayPlay board adapter (GO, cloud — recon 2026-07-12). One public GET returns
the whole board; we emit each stat's MAIN line as a canonical DFS prop priced from
its two-sided decimal alt-line (ParlayPlay is a bet TARGET, registry kind
'sportsbook'). decimalPrice 0.0 means "side not offered" -> None (one-sided).

Header gotcha (load-bearing, recon): the JSON API is Cloudflare-fronted and needs
ALL THREE of User-Agent + X-Requested-With:XMLHttpRequest + X-Parlay-Request:1
together; a bare or partial header set gets the JS-challenge page or a flat 403.
Same-origin only — there is NO api.parlayplay.io."""
import requests

from edge.sources import normalize_prop, canonical_stat
from edge.data.teams import full_name

OFFERING_URL = "https://parlayplay.io/api/v1/crossgame/offering/"
HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "application/json",
           "X-Requested-With": "XMLHttpRequest", "X-Parlay-Request": "1"}

# league registry key -> ParlayPlay match.league.leagueNameShort (uppercased at
# compare time). cs2/soccer shorts are recon-gated: verify the raw label on a live
# slate before that league enables (esports sport-id 171 labeled CS2 "CSGO").
LEAGUE_SHORT = {"mlb": "MLB", "wnba": "WNBA", "tennis": "TENNIS",
                "cs2": "CS2", "soccer": "SOCCER"}


def _decimal_to_american(d):
    """ParlayPlay decimal price -> American int. 0.0/None/<=1.0 == not offered."""
    if d in (None, 0, 0.0):
        return None
    d = float(d)
    if d <= 1.0:
        return None
    return int(round((d - 1.0) * 100.0)) if d >= 2.0 else int(round(-100.0 / (d - 1.0)))


def parse_offering(payload, league_key, mlb_team_names=True):
    """crossgame/offering payload -> normalized props for ONE league. Emits the
    isMainLine value per stat (the standard displayed line the user bets); returns
    [] for a league ParlayPlay does not carry."""
    short = LEAGUE_SHORT.get(league_key)
    if short is None:
        return []
    props = []
    for off in (payload or {}).get("offerings", []):
        match = off.get("match") or {}
        if str((match.get("league") or {}).get("leagueNameShort") or "").upper() != short:
            continue
        player = (off.get("player") or {}).get("fullName")
        if not player:
            continue
        team = ((off.get("player") or {}).get("team") or {}).get("teamAbbreviation")
        for stat in off.get("stats", []):
            values = ((stat.get("altLines") or {}).get("values")) or []
            main = next((v for v in values if v.get("isMainLine")), None)
            if main is None or main.get("selectionPoints") is None:
                continue
            oa = _decimal_to_american(main.get("decimalPriceOver"))
            ua = _decimal_to_american(main.get("decimalPriceUnder"))
            if oa is None and ua is None:
                continue
            props.append(normalize_prop(
                player=player,
                prop_type=canonical_stat(stat.get("challengeName")),
                line=main.get("selectionPoints"),
                platform="parlayplay",
                team=full_name(team) if (mlb_team_names and team) else team,
                odds={"over": {"american": oa, "multiplier": None},
                      "under": {"american": ua, "multiplier": None}}))
    return props


def fetch_offering():
    """One GET returns the entire board (~6MB, no pagination). Callers slice it via
    parse_offering(league_key=...). Raises on hard failure (caller is fail-soft)."""
    r = requests.get(OFFERING_URL, headers=HEADERS, timeout=25)
    r.raise_for_status()
    return r.json()
