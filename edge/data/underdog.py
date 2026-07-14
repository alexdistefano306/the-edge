"""Underdog board adapter. The v5 over_under_lines payload bundles separate
players / appearances / games / solo_games arrays; a line links to a player via
over_under.appearance_stat.appearance_id -> appearance.player_id. sport_id
parametrizes the player-sport filter ('MLB', 'WNBA', 'TENNIS', ...).

The one ~9MB v5 GET returns EVERY sport in one payload -- there is no per-sport
query param -- so fetch_payload/parse_over_unders are split: fetch once, parse
per league.

Team sports: appearance.match_type == 'Game', match_id -> payload['games'];
team/opponent come from the game's 'AWAY @ HOME' matchup. Individual sports
(TENNIS, PGA, MMA) instead carry match_type == 'SoloGame', match_id ->
payload['solo_games'] (a differently-shaped record: home_player_id/name +
away_player_id/name, no team ids at all) -- team is always None there and
opponent is the other player's name. WNBA quirk: matchup_text is null with the
'AWAY @ HOME' string living in the game's 'title' instead; the fallback below
covers both team-sport shapes."""
import requests

from edge.sources import normalize_prop, canonical_stat
from edge.data.teams import full_name

API_V5 = "https://api.underdogfantasy.com/beta/v5/over_under_lines"
HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}


def _team_and_opponent(appearance, games_by_id, solo_games_by_id, mlb_team_names=True):
    if appearance.get("match_type") == "SoloGame":
        game = solo_games_by_id.get(str(appearance.get("match_id")))
        if not game:
            return (None, None)
        pid = appearance.get("player_id")
        if pid == game.get("home_player_id"):
            return (None, game.get("away_player_name"))
        if pid == game.get("away_player_id"):
            return (None, game.get("home_player_name"))
        return (None, None)

    game = games_by_id.get(str(appearance.get("match_id")))
    if not game:
        return (None, None)
    matchup = game.get("matchup_text") or game.get("title") or ""
    parts = [p.strip() for p in matchup.split("@")]
    if len(parts) != 2:
        return (None, None)
    away_abbr, home_abbr = parts
    name = full_name if mlb_team_names else (lambda a: a)
    tid = appearance.get("team_id")
    if tid and tid == game.get("home_team_id"):
        return (name(home_abbr), name(away_abbr))
    if tid and tid == game.get("away_team_id"):
        return (name(away_abbr), name(home_abbr))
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


def _props(payload, keep, sport_id="MLB", mlb_team_names=True):
    players = {p["id"]: p for p in payload.get("players", [])}
    apps = {a["id"]: a for a in payload.get("appearances", [])}
    games = {str(g["id"]): g for g in payload.get("games", [])}
    solo_games = {str(g["id"]): g for g in payload.get("solo_games", [])}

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
        if not player or player.get("sport_id") != sport_id:
            continue
        name = f"{player.get('first_name', '')} {player.get('last_name', '')}".strip()
        line_val = line.get("stat_value")
        if not name or line_val is None:
            continue
        team, opponent = _team_and_opponent(app, games, solo_games, mlb_team_names)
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


def parse_over_unders(payload, sport_id="MLB", mlb_team_names=True):
    """Turn an Underdog over_under_lines payload into normalized props for one
    player sport_id. mlb_team_names=False keeps raw abbrs (the MLB full_name
    table would otherwise mangle non-MLB team abbreviations, e.g. WNBA 'ATL')."""
    return _props(payload, keep=lambda line, ou: True, sport_id=sport_id, mlb_team_names=mlb_team_names)


def parse_live_lines(payload):
    """Only the live/in-game entries, marked live=True — Feed 3's board (MLB-only)."""
    out = _props(payload, keep=_is_live)
    for p in out:                                                # <- insertion 2
        p["live"] = True
    return out


def fetch_payload():
    """One GET returns UD's entire v5 catalog (all sports, ~9MB) -- there is no
    per-sport query param. Callers slice it via parse_over_unders(sport_id=...)."""
    r = requests.get(API_V5, headers=HEADERS, timeout=25)
    r.raise_for_status()
    return r.json()


def fetch_board(sport_id="MLB", mlb_team_names=True):
    """Fetch + parse the UD board for one player sport. Defaults (MLB, full team
    names) keep the pre-multisport MLB call byte-identical; Feed 1's
    `scan.collect_props` passes each league's own `ud_sport_id`/`mlb_team_names`
    from the registry (e.g. WNBA/'LOL', mlb_team_names=False)."""
    return parse_over_unders(fetch_payload(), sport_id=sport_id, mlb_team_names=mlb_team_names)


def fetch_live_board():
    from edge.data import http
    r = http.get(API_V5, headers=HEADERS, timeout=25)
    r.raise_for_status()
    return parse_live_lines(r.json())
