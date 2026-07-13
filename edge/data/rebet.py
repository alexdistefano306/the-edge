"""Rebet adapter (GO, cloud — recon 2026-07-12, superseding the earlier NO-GO in
docs/recon/2026-07-12-app-recon.md which only probed the native-app-only
api.rebet.app host). Rebet's odds live on a public CloudFront CDN with no auth:

  GET https://d18egz9kdmewpc.cloudfront.net/sportsbook/v3/events
      ?tab=MKT&sport_id={sr:sport:N}&league_id={sr:tournament:N}&item_id={CATEGORY}

CATEGORY is a per-stat player-prop category id (PLAYER_POINTS, PLAYER_REBOUNDS,
PLAYER_ASSISTS, PLAYER_3PT — from /tabs/sports/{sport_id}); there is no single
whole-board GET the way ParlayPlay/Underdog have one, so like ProphetX this
adapter discovers per-league via ids the caller supplies (edge/leagues.py), not
via a shared payload_fn (see edge/ev_run_cli.py's CLOUD_APP_FETCHERS wiring).

Response shape: data.events[].odds.market[]. A player-prop market has
tab_name == "Player Props" (Game Lines and other tabs are skipped). Each such
market carries player_name in "Last, First" order (normalized to "First Last"
here) and its line inside a pipe-delimited `specifiers` string
("player=sr:player:X|total=10.5") rather than its own field. The stat itself
is embedded in a noisy market `name` ("<Last, First> total points (incl.
overtime)") — extracted by substring match, then mapped via
edge.sources.canonical_stat (aliases added to STAT_ALIASES). "Milestone Player
Points" (item_id 768, card player_milestone) is a different shape and out of
scope — skipped naturally since its tab_name isn't "Player Props" the same way
(and it carries no total= specifier)."""
import requests

from edge.sources import normalize_prop, canonical_stat

CDN_URL = "https://d18egz9kdmewpc.cloudfront.net/sportsbook/v3/events"

# Bare phrases substring-matched out of a market's noisy `name` field, checked in
# this order (none is a substring of another, so order is not load-bearing today,
# but keep the more specific "total <stat>" phrases first for readability).
_STAT_PHRASES = ("total points", "total rebounds", "total assists", "three")


def _stat_phrase(name):
    lname = str(name or "").lower()
    for phrase in _STAT_PHRASES:
        if phrase in lname:
            return phrase
    return None


def _line_from_specifiers(specifiers):
    """Pull the numeric line out of 'player=sr:player:X|total=10.5' -> 10.5.
    Returns None if there's no total= segment (unparseable / non-total market)."""
    for part in str(specifiers or "").split("|"):
        if part.startswith("total="):
            try:
                return float(part.split("=", 1)[1])
            except ValueError:
                return None
    return None


def _normalize_player(name):
    """Rebet ships 'Last, First' -> engine-standard 'First Last'. Names with no
    comma (unexpected shape) pass through unchanged rather than raising."""
    if not name or "," not in name:
        return name
    last, first = name.split(",", 1)
    return f"{first.strip()} {last.strip()}"


def _parse_american(american):
    """display_odds.american is a string like '-108' or '+121'; int() already
    accepts a leading '+' or '-' sign, so this just guards None/blank/junk."""
    if american in (None, ""):
        return None
    try:
        return int(american)
    except (TypeError, ValueError):
        return None


def parse_events(payload):
    """data.events[].odds.market[] -> normalized props (platform 'rebet'). Keeps
    only tab_name == 'Player Props' markets with a parseable total= line and a
    mappable stat; both sides present -> two-sided, one side present -> that
    side only. Defensive against missing/malformed keys throughout (a single bad
    market is skipped, never raises)."""
    props = []
    events = ((payload or {}).get("data") or {}).get("events") or []
    for event in events:
        markets = ((event.get("odds") or {}).get("market")) or []
        for market in markets:
            if market.get("tab_name") != "Player Props":
                continue
            line = _line_from_specifiers(market.get("specifiers"))
            if line is None:
                continue
            prop_type = canonical_stat(_stat_phrase(market.get("name")))
            if prop_type is None:
                continue
            player = _normalize_player(market.get("player_name"))
            if not player:
                continue
            over_american = under_american = None
            for outcome in market.get("outcome") or []:
                oname = str(outcome.get("name") or "").lower()
                american = _parse_american((outcome.get("display_odds") or {}).get("american"))
                if oname.startswith("over "):
                    over_american = american
                elif oname.startswith("under "):
                    under_american = american
            if over_american is None and under_american is None:
                continue
            team = (market.get("player_team") or {}).get("name")
            props.append(normalize_prop(
                player=player, prop_type=prop_type, line=line, platform="rebet",
                team=team, opponent=None,
                odds={"over": {"american": over_american, "multiplier": None},
                      "under": {"american": under_american, "multiplier": None}}))
    return props


def fetch_rebet_props(sport_id, league_id,
                       categories=("PLAYER_POINTS", "PLAYER_REBOUNDS",
                                   "PLAYER_ASSISTS", "PLAYER_3PT"),
                       http=requests):
    """One GET per category (no auth), parsed + merged into one prop list.

    Fail-soft is PARTIAL only: a single bad category is skipped and logged while
    the rest still run (some categories carrying no props is a normal, healthy
    day). But if EVERY category call fails — the signature of a CDN outage / IP
    block — this re-raises the last exception so the caller's try/except
    (edge.ev_run_cli's _pull_into) marks the rebet lane ok:false rather than
    recording a healthy-empty {ok:True, props:0}. That distinction keeps the
    feed's per-source staleness honest (ev_run_cli's module docstring): a real
    outage must never masquerade as "Rebet had no props today". Mirrors
    ProphetX, where the discovery GET is un-guarded (systemic failure
    propagates) and only per-event failures are swallowed."""
    props, ok, last_exc = [], 0, None
    for category in categories:
        try:
            r = http.get(CDN_URL, params={"tab": "MKT", "sport_id": sport_id,
                                          "league_id": league_id, "item_id": category},
                         timeout=25)
            r.raise_for_status()
            props += parse_events(r.json())
            ok += 1
        except Exception as exc:  # noqa: BLE001 - one dead category must not kill the pull
            print(f"[rebet] category {category} failed: {exc}")
            last_exc = exc
    if ok == 0 and last_exc is not None:   # every category failed -> CDN down, not empty
        raise last_exc
    return props
