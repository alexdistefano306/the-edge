"""Underdog board adapter. The v5 over_under_lines payload bundles separate
players / appearances / games arrays; a line links to a player via
over_under.appearance_stat.appearance_id -> appearance.player_id. MLB is
sport_id 'MLB'. Team/opponent are derived from the game's 'AWAY @ HOME' matchup."""
import requests

from edge.sources import normalize_prop, canonical_stat
from edge.data.teams import full_name

API_V5 = "https://api.underdogfantasy.com/beta/v5/over_under_lines"
HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}


def _team_and_opponent(appearance, games_by_id):
    game = games_by_id.get(str(appearance.get("match_id")))
    if not game:
        return (None, None)
    matchup = game.get("matchup_text") or game.get("title") or ""
    parts = [p.strip() for p in matchup.split("@")]
    if len(parts) != 2:
        return (None, None)
    away_abbr, home_abbr = parts
    tid = appearance.get("team_id")
    if tid and tid == game.get("home_team_id"):
        return (full_name(home_abbr), full_name(away_abbr))
    if tid and tid == game.get("away_team_id"):
        return (full_name(away_abbr), full_name(home_abbr))
    return (None, None)


_CHOICE_SIDE = {"higher": "over", "lower": "under"}


def _parse_odds(options):
    """Per-side odds from an Underdog line's options. None if nothing priced."""
    sides = {}
    for o in options or []:
        side = _CHOICE_SIDE.get(o.get("choice"))
        if not side:
            continue
        ap, pm = o.get("american_price"), o.get("payout_multiplier")
        sides[side] = {
            "american": int(ap) if ap not in (None, "") else None,
            "multiplier": float(pm) if pm not in (None, "") else None,
        }
    return sides or None


def _is_live(line, ou):
    """Live-entry detection. Confirmed against a real UD v5 payload (2026-07-09):
    the in-play flag is `line["live_event"]` (bool; False pregame), with
    `line["live_event_stat"]` carrying the live stat. `ou` is kept in the signature
    for the shared `_props(payload, keep)` walker but isn't needed for the flag."""
    return bool(line.get("live_event"))


def _props(payload, keep):
    players = {p["id"]: p for p in payload.get("players", [])}
    apps = {a["id"]: a for a in payload.get("appearances", [])}
    games = {str(g["id"]): g for g in payload.get("games", [])}

    props = []
    for line in payload.get("over_under_lines", []):
        ou = line.get("over_under") or {}
        if ou.get("category") != "player_prop":
            continue
        if not keep(line, ou):                                   # <- insertion 1
            continue
        astat = ou.get("appearance_stat") or {}
        app = apps.get(astat.get("appearance_id"))
        if not app:
            continue
        player = players.get(app.get("player_id"))
        if not player or player.get("sport_id") != "MLB":
            continue
        name = f"{player.get('first_name', '')} {player.get('last_name', '')}".strip()
        line_val = line.get("stat_value")
        if not name or line_val is None:
            continue
        team, opponent = _team_and_opponent(app, games)
        props.append(normalize_prop(
            player=name,
            prop_type=canonical_stat(astat.get("display_stat")),
            line=line_val,
            platform="Underdog",
            team=team,
            opponent=opponent,
            odds=_parse_odds(line.get("options")),
        ))
    return props


def parse_over_unders(payload):
    """Turn an Underdog over_under_lines payload into normalized MLB props."""
    return _props(payload, keep=lambda line, ou: True)


def parse_live_lines(payload):
    """Only the live/in-game entries, marked live=True — Feed 3's board."""
    out = _props(payload, keep=_is_live)
    for p in out:                                                # <- insertion 2
        p["live"] = True
    return out


def fetch_board():
    r = requests.get(API_V5, headers=HEADERS, timeout=25)
    r.raise_for_status()
    return parse_over_unders(r.json())


def fetch_live_board():
    from edge.data import http
    r = http.get(API_V5, headers=HEADERS, timeout=25)
    r.raise_for_status()
    return parse_live_lines(r.json())
