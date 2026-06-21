import requests

BASE = "https://statsapi.mlb.com/api/v1"
TIMEOUT = 20

# ---- pure parsers (unit-tested) -------------------------------------------


def parse_schedule_probables(schedule_json):
    games = []
    for date in schedule_json.get("dates", []):
        for g in date.get("games", []):
            teams = g.get("teams", {})
            home, away = teams.get("home", {}), teams.get("away", {})
            games.append({
                "game_pk": g.get("gamePk"),
                "venue": (g.get("venue") or {}).get("name"),
                "home_team": (home.get("team") or {}).get("name"),
                "away_team": (away.get("team") or {}).get("name"),
                "home_pitcher": home.get("probablePitcher") or {},
                "away_pitcher": away.get("probablePitcher") or {},
            })
    return games


def _splits(stats_json):
    stats = stats_json.get("stats") or [{}]
    return stats[0].get("splits", []) if stats else []


def aggregate_pitcher_gamelog(stats_json, last_n=None):
    splits = _splits(stats_json)
    if last_n:
        splits = splits[:last_n]
    k = sum(s["stat"].get("strikeOuts", 0) for s in splits)
    bf = sum(s["stat"].get("battersFaced", 0) for s in splits)
    pitches = [s["stat"].get("numberOfPitches", 0) for s in splits]
    return {
        "games": len(splits),
        "k_pct": (k / bf) if bf else 0.0,
        "avg_pitches": (sum(pitches) / len(pitches)) if pitches else 0.0,
    }


def aggregate_hitter_gamelog(stats_json, last_n=None):
    splits = _splits(stats_json)
    if last_n:
        splits = splits[:last_n]
    pa = sum(s["stat"].get("plateAppearances", 0) for s in splits)
    hits = sum(s["stat"].get("hits", 0) for s in splits)
    tb = sum(s["stat"].get("totalBases", 0) for s in splits)
    return {
        "games": len(splits),
        "hits_per_pa": (hits / pa) if pa else 0.0,
        "tb_per_pa": (tb / pa) if pa else 0.0,
    }


def extract_boxscore_stat(boxscore_json, player_id, stat_key):
    key = "ID" + str(player_id)
    for side in boxscore_json.get("teams", {}).values():
        player = side.get("players", {}).get(key)
        if not player:
            continue
        stats = player.get("stats", {})
        for group in ("pitching", "batting"):
            if stat_key in stats.get(group, {}):
                return stats[group][stat_key]
    return None


def find_game_pk(games, team_name):
    """Return the game_pk of the parsed game involving team_name (home or away),
    or None if no game matches. Case-insensitive substring match."""
    if not team_name:
        return None
    t = str(team_name).strip().lower()
    for g in games:
        home = str(g.get("home_team") or "").lower()
        away = str(g.get("away_team") or "").lower()
        if t in home or t in away or home in t or away in t:
            return g.get("game_pk")
    return None


# ---- thin live fetchers (smoke-tested manually) ---------------------------


def fetch_schedule(date_str, sport_id=1):
    """date_str: 'YYYY-MM-DD'. Returns parsed games with probables."""
    url = f"{BASE}/schedule"
    params = {"sportId": sport_id, "date": date_str,
              "hydrate": "probablePitcher,venue"}
    r = requests.get(url, params=params, timeout=TIMEOUT)
    r.raise_for_status()
    return parse_schedule_probables(r.json())


def fetch_pitcher_gamelog(player_id, season):
    url = f"{BASE}/people/{player_id}/stats"
    params = {"stats": "gameLog", "group": "pitching", "season": season}
    r = requests.get(url, params=params, timeout=TIMEOUT)
    r.raise_for_status()
    data = r.json()
    splits = (data.get("stats") or [{}])[0].get("splits", [])
    data["stats"][0]["splits"] = list(reversed(splits))  # newest first
    return data


def fetch_hitter_gamelog(player_id, season):
    url = f"{BASE}/people/{player_id}/stats"
    params = {"stats": "gameLog", "group": "hitting", "season": season}
    r = requests.get(url, params=params, timeout=TIMEOUT)
    r.raise_for_status()
    data = r.json()
    splits = (data.get("stats") or [{}])[0].get("splits", [])
    data["stats"][0]["splits"] = list(reversed(splits))
    return data


def fetch_boxscore(game_pk):
    url = f"{BASE}/game/{game_pk}/boxscore"
    r = requests.get(url, timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()


def fetch_player_id(name):
    """Look up an MLB player id by name. Returns the first active match's id, or None."""
    url = f"{BASE}/people/search"
    r = requests.get(url, params={"names": name}, timeout=TIMEOUT)
    r.raise_for_status()
    people = r.json().get("people", [])
    if not people:
        return None
    active = next((p for p in people if p.get("active")), people[0])
    return active.get("id")
