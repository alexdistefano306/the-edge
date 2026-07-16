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


def _ip_to_float(ip):
    """MLB innings pitched like '6.2' = 6 and 2/3 innings -> 6.667."""
    parts = str(ip).split(".")
    whole = int(parts[0]) if parts[0] else 0
    outs = int(parts[1]) if len(parts) > 1 and parts[1] else 0
    return whole + outs / 3.0


def _reversed_gamelog(data):
    """A gameLog stats payload -> the same shape with splits reversed newest-first.
    Tolerates a missing/empty `stats` list (StatsAPI returns `"stats": []` for a
    player with no games this season, e.g. injured all year)."""
    splits = (data.get("stats") or [{}])[0].get("splits", [])
    data["stats"] = [{"splits": list(reversed(splits))}]
    return data


def aggregate_pitcher_gamelog(stats_json, last_n=None):
    splits = _splits(stats_json)
    if last_n:
        splits = splits[:last_n]
    k = sum(s["stat"].get("strikeOuts", 0) for s in splits)
    bf = sum(s["stat"].get("battersFaced", 0) for s in splits)
    pitches = [s["stat"].get("numberOfPitches", 0) for s in splits]
    ips = [_ip_to_float(s["stat"].get("inningsPitched", 0)) for s in splits]
    start_ips = [_ip_to_float(s["stat"].get("inningsPitched", 0))
                 for s in splits if s["stat"].get("gamesStarted")]
    return {
        "games": len(splits),
        "k_pct": (k / bf) if bf else 0.0,
        "bf": bf,
        "avg_pitches": (sum(pitches) / len(pitches)) if pitches else 0.0,
        "avg_ip": (sum(ips) / len(ips)) if ips else 0.0,
        "starts": len(start_ips),
        "avg_ip_starts": (sum(start_ips) / len(start_ips)) if start_ips else 0.0,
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
        "pa": pa,
        "hits_per_pa": (hits / pa) if pa else 0.0,
        "tb_per_pa": (tb / pa) if pa else 0.0,
    }


def recent_form(splits, stat_key, line, last_n=15):
    """Per-game series (newest first) of `stat_key` vs `line`, with over-rate.
    `splits` are gamelog splits as returned by fetch_*_gamelog (newest first).
    Tolerates missing date/opponent/isHome fields."""
    window = splits[:last_n]
    games = []
    for s in window:
        v = s.get("stat", {}).get(stat_key, 0)
        opp = (s.get("opponent") or {}).get("name") or ""
        if opp and not s.get("isHome", True):
            opp = "@" + opp
        games.append({"date": s.get("date"), "opp": opp, "value": v, "over": v > line})
    over_count = sum(1 for g in games if g["over"])
    vals = [g["value"] for g in games]
    l5 = vals[:5]
    return {
        "stat_key": stat_key,
        "games": games,
        "sample": len(games),
        "over_count": over_count,
        "over_rate_vs_current_line": round(over_count / len(games), 4) if games else None,
        "l5_avg": round(sum(l5) / len(l5), 3) if l5 else 0.0,
        "l15_avg": round(sum(vals) / len(vals), 3) if vals else 0.0,
    }


def splits_summary(splits, stat_key):
    """Home vs away per-game average of `stat_key`. Defaults missing isHome to home."""
    home = [s.get("stat", {}).get(stat_key, 0) for s in splits if s.get("isHome", True)]
    away = [s.get("stat", {}).get(stat_key, 0) for s in splits if not s.get("isHome", True)]
    def summ(vals):
        return {"games": len(vals), "avg": round(sum(vals) / len(vals), 3) if vals else 0.0}
    return {"home": summ(home), "away": summ(away)}


def _to_float(v):
    """MLB stat strings like '.318' / '0.318' -> float; None/'' / junk -> None."""
    if v in (None, "", "-.--", ".---"):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def parse_team_hitting(stats_json):
    """Opponent lineup context from a team season-hitting payload:
    {'k_pct': strikeouts/PA, 'obp': on-base pct}. Missing keys are omitted."""
    sp = _splits(stats_json)
    if not sp:
        return {}
    s = sp[0].get("stat", {})
    out = {}
    pa, ks = s.get("plateAppearances", 0), s.get("strikeOuts", 0)
    if pa:
        out["k_pct"] = ks / pa
    obp = _to_float(s.get("obp"))
    if obp is not None:
        out["obp"] = obp
    return out


def parse_pitcher_season_baa(stats_json):
    """Opposing-starter quality: batting average against (BAA) from a season
    pitching payload. Returns a float, or None when unavailable."""
    sp = _splits(stats_json)
    if not sp:
        return None
    return _to_float(sp[0].get("stat", {}).get("avg"))


def parse_game_weather(feed_json):
    """Weather from a game feed's gameData.weather: {'condition','temp_f','wind'}.
    Empty dict when the feed has no weather yet (it populates near game time)."""
    w = (feed_json.get("gameData", {}) or {}).get("weather", {}) or {}
    out = {}
    if w.get("condition"):
        out["condition"] = w["condition"]
    temp = w.get("temp")
    if temp not in (None, ""):
        try:
            out["temp_f"] = int(temp)
        except (TypeError, ValueError):
            out["temp_f"] = temp
    if w.get("wind"):
        out["wind"] = w["wind"]
    return out


def parse_person_hand(people_json):
    """people/{id} payload -> throwing/batting sides. None when absent."""
    people = people_json.get("people") or [{}]
    p = people[0] if people else {}
    return {"pitch": (p.get("pitchHand") or {}).get("code") or None,
            "bat": (p.get("batSide") or {}).get("code") or None}


def parse_platoon_splits(stats_json, group="hitting"):
    """A statSplits payload (sitCodes vl,vr) -> per-side rates. Hitting sides carry
    {pa, hits_per_pa, tb_per_pa}; pitching sides {bf, k_pct}. Sides missing from the
    payload are omitted. Tolerates split.code and sitCode key styles."""
    out = {}
    for s in _splits(stats_json):
        code = str((s.get("split") or {}).get("code") or s.get("sitCode") or "").lower()
        if code not in ("vl", "vr"):
            continue
        st = s.get("stat", {})
        if group == "hitting":
            pa = st.get("plateAppearances", 0)
            out[code] = {"pa": pa,
                         "hits_per_pa": (st.get("hits", 0) / pa) if pa else 0.0,
                         "tb_per_pa": (st.get("totalBases", 0) / pa) if pa else 0.0}
        else:
            bf = st.get("battersFaced", 0)
            out[code] = {"bf": bf,
                         "k_pct": (st.get("strikeOuts", 0) / bf) if bf else 0.0}
    return out


def parse_lineup_slots(boxscore_json):
    """Boxscore -> {player_id: batting slot 1-9}, both teams flattened.
    battingOrder is empty until lineups post (~1-4h pre-game)."""
    slots = {}
    for side in (boxscore_json.get("teams") or {}).values():
        for i, pid in enumerate(side.get("battingOrder") or [], start=1):
            if i <= 9:
                slots[pid] = i
    return slots


def parse_lineup_sides(boxscore_json):
    """Boxscore -> {team name (lowercased): [player_ids in batting order]}."""
    sides = {}
    for side in (boxscore_json.get("teams") or {}).values():
        name = str(((side.get("team") or {}).get("name")) or "").lower()
        order = side.get("battingOrder") or []
        if name and order:
            sides[name] = list(order)
    return sides


def parse_team_relief(stats_json):
    """Team pitching statSplits (sitCode rp) -> bullpen aggregate {'k_pct','era','ip'},
    or {} when the payload has no relief split."""
    for s in _splits(stats_json):
        code = str((s.get("split") or {}).get("code") or s.get("sitCode") or "").lower()
        if code != "rp":
            continue
        st = s.get("stat", {})
        out = {}
        bf = st.get("battersFaced", 0)
        if bf:
            out["k_pct"] = st.get("strikeOuts", 0) / bf
        era = _to_float(st.get("era"))
        if era is not None:
            out["era"] = era
        if st.get("inningsPitched") is not None:
            out["ip"] = _ip_to_float(st["inningsPitched"])
        return out
    return {}


def pitcher_workload(splits, today):
    """Newest-first gamelog splits -> rest/workload context. days_rest counts from the
    most recent dated appearance to `today` (YYYY-MM-DD). Derivable from data the scan
    already fetched — costs no API calls."""
    from datetime import date
    for s in splits:
        d = s.get("date")
        if not d:
            continue
        try:
            days = (date.fromisoformat(str(today)) - date.fromisoformat(d)).days
        except ValueError:
            continue
        return {"days_rest": days, "last_pitch_count": s.get("stat", {}).get("numberOfPitches")}
    return {"days_rest": None, "last_pitch_count": None}


def hitter_workload(splits, today, window=7):
    """Games played in the last `window` days — fatigue context for hitter props."""
    from datetime import date, timedelta
    try:
        cutoff = date.fromisoformat(str(today)) - timedelta(days=window)
    except ValueError:
        return {"games_last_7": None}
    n = 0
    for s in splits:
        d = s.get("date")
        try:
            if d and date.fromisoformat(d) >= cutoff:
                n += 1
        except ValueError:
            continue
    return {"games_last_7": n}


def extract_boxscore_stat(boxscore_json, player_id, stat_key, group=None):
    """Return a player's box-score stat. If `group` ('pitching'/'batting') is
    given, only that group is read — required for two-way players where keys like
    'hits'/'runs' exist in BOTH groups. If None, falls back to pitching then batting."""
    key = "ID" + str(player_id)
    groups = (group,) if group else ("pitching", "batting")
    for side in boxscore_json.get("teams", {}).values():
        player = side.get("players", {}).get(key)
        if not player:
            continue
        stats = player.get("stats", {})
        for g in groups:
            if stat_key in stats.get(g, {}):
                return stats[g][stat_key]
    return None


def find_game_pk(games, team_name):
    """Return the game_pk of the parsed game involving team_name (home or away).
    Prefers an exact (case-insensitive) team-name match; falls back to a substring
    match only when it is unambiguous (exactly one game matches). None otherwise."""
    if not team_name:
        return None
    t = str(team_name).strip().lower()
    for g in games:
        if t in (str(g.get("home_team") or "").lower(),
                 str(g.get("away_team") or "").lower()):
            return g.get("game_pk")
    matches = [g.get("game_pk") for g in games
               if t in str(g.get("home_team") or "").lower()
               or t in str(g.get("away_team") or "").lower()]
    return matches[0] if len(matches) == 1 else None


# ---- thin live fetchers (smoke-tested manually) ---------------------------


def fetch_schedule(date_str, sport_id=1):
    """date_str: 'YYYY-MM-DD'. Returns parsed games with probables."""
    url = f"{BASE}/schedule"
    params = {"sportId": sport_id, "date": date_str,
              "hydrate": "probablePitcher,venue"}
    r = requests.get(url, params=params, timeout=TIMEOUT)
    r.raise_for_status()
    return parse_schedule_probables(r.json())


def fetch_schedule_raw(date_str, sport_id=1):
    """Raw StatsAPI schedule JSON (keeps per-game status; parse_schedule_probables
    drops it). The live engine needs abstractGameState to pick which games to poll."""
    r = requests.get(f"{BASE}/schedule", params={"sportId": sport_id, "date": date_str}, timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()


def fetch_pitcher_gamelog(player_id, season):
    url = f"{BASE}/people/{player_id}/stats"
    params = {"stats": "gameLog", "group": "pitching", "season": season}
    r = requests.get(url, params=params, timeout=TIMEOUT)
    r.raise_for_status()
    return _reversed_gamelog(r.json())


def fetch_hitter_gamelog(player_id, season):
    url = f"{BASE}/people/{player_id}/stats"
    params = {"stats": "gameLog", "group": "hitting", "season": season}
    r = requests.get(url, params=params, timeout=TIMEOUT)
    r.raise_for_status()
    return _reversed_gamelog(r.json())


def fetch_boxscore(game_pk):
    url = f"{BASE}/game/{game_pk}/boxscore"
    r = requests.get(url, timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()


def fetch_player_id(name, team=None):
    """Look up an MLB player id by name. If `team` is given, prefer the match whose
    currentTeam matches it (disambiguates common names). Else first active match."""
    url = f"{BASE}/people/search"
    r = requests.get(url, params={"names": name}, timeout=TIMEOUT)
    r.raise_for_status()
    people = r.json().get("people", [])
    if not people:
        return None
    if team:
        t = str(team).strip().lower()
        for p in people:
            ct = str((p.get("currentTeam") or {}).get("name") or "").lower()
            if ct and (t == ct or t in ct or ct in t):
                return p.get("id")
    active = next((p for p in people if p.get("active")), people[0])
    return active.get("id")


# ---- Phase D live fetchers (opponent + weather; smoke-tested manually) -----


def fetch_team_id(team_name, sport_id=1):
    """Resolve a team name/abbr to its MLB team id."""
    r = requests.get(f"{BASE}/teams", params={"sportId": sport_id}, timeout=TIMEOUT)
    r.raise_for_status()
    t = str(team_name).strip().lower()
    for tm in r.json().get("teams", []):
        names = (str(tm.get("name") or "").lower(), str(tm.get("teamName") or "").lower(),
                 str(tm.get("abbreviation") or "").lower(), str(tm.get("shortName") or "").lower())
        if t in names:
            return tm.get("id")
    return None


def fetch_team_hitting(team_id, season):
    r = requests.get(f"{BASE}/teams/{team_id}/stats",
                     params={"stats": "season", "group": "hitting", "season": season}, timeout=TIMEOUT)
    r.raise_for_status()
    return parse_team_hitting(r.json())


def fetch_pitcher_season_baa(player_id, season):
    r = requests.get(f"{BASE}/people/{player_id}/stats",
                     params={"stats": "season", "group": "pitching", "season": season}, timeout=TIMEOUT)
    r.raise_for_status()
    return parse_pitcher_season_baa(r.json())


def fetch_game_weather(game_pk):
    r = requests.get(f"{BASE}/game/{game_pk}/feed/live", timeout=TIMEOUT)
    r.raise_for_status()
    return parse_game_weather(r.json())


# ---- matchup-ingestor live fetchers (smoke-tested manually) -----------------


def fetch_person_hand(player_id):
    r = requests.get(f"{BASE}/people/{player_id}", timeout=TIMEOUT)
    r.raise_for_status()
    return parse_person_hand(r.json())


def fetch_platoon_splits(player_id, season, group="hitting"):
    r = requests.get(f"{BASE}/people/{player_id}/stats",
                     params={"stats": "statSplits", "group": group,
                             "sitCodes": "vl,vr", "season": season}, timeout=TIMEOUT)
    r.raise_for_status()
    return parse_platoon_splits(r.json(), group=group)


def fetch_lineup_slots(game_pk):
    return parse_lineup_slots(fetch_boxscore(game_pk))


def fetch_lineup_sides(game_pk):
    return parse_lineup_sides(fetch_boxscore(game_pk))


def fetch_team_relief(team_id, season):
    r = requests.get(f"{BASE}/teams/{team_id}/stats",
                     params={"stats": "statSplits", "group": "pitching",
                             "sitCodes": "rp", "season": season}, timeout=TIMEOUT)
    r.raise_for_status()
    return parse_team_relief(r.json())


# ---- Feed 3 live-feed parser + fetcher (GUMBO) ------------------------------

LIVE_FEED_URL = "https://statsapi.mlb.com/api/v1.1/game/{game_pk}/feed/live"


def parse_live_state(feed):
    """GUMBO live feed -> the slice the live engine needs: situation, current
    matchup, and per-player counting stats keyed by lowercased full name (the
    join target is DFS prop rows, which carry names)."""
    live = feed.get("liveData") or {}
    ls = live.get("linescore") or {}
    matchup = (((live.get("plays") or {}).get("currentPlay")) or {}).get("matchup") or {}
    stats = {}
    pitcher_pitches = None
    for side in ((live.get("boxscore") or {}).get("teams") or {}).values():
        for entry in (side.get("players") or {}).values():
            name = str(((entry.get("person") or {}).get("fullName")) or "").lower().strip()
            if not name:
                continue
            st = entry.get("stats") or {}
            pitching, batting = st.get("pitching") or {}, st.get("batting") or {}
            stats[name] = {
                "strikeOuts": pitching.get("strikeOuts", batting.get("strikeOuts", 0)),
                "hits": batting.get("hits", 0),
                "totalBases": batting.get("totalBases", 0),
                "numberOfPitches": pitching.get("numberOfPitches"),
            }
    pitcher = ((matchup.get("pitcher") or {}).get("fullName"))
    if pitcher:
        pitcher_pitches = (stats.get(pitcher.lower().strip()) or {}).get("numberOfPitches")
    return {
        "game_pk": feed.get("gamePk"),
        "abstract_state": (((feed.get("gameData") or {}).get("status")) or {}).get("abstractGameState"),
        "inning": ls.get("currentInning"), "half": ls.get("inningHalf"), "outs": ls.get("outs"),
        "batter": (matchup.get("batter") or {}).get("fullName"),
        "pitcher": pitcher,
        "pitcher_pitch_count": pitcher_pitches,
        "player_stats": stats,
    }


def feed_abstract_state(feed):
    """GUMBO live feed -> gameData.status.abstractGameState (e.g. 'Final',
    'Live', 'Preview'), or None when absent. Trivial, but named so the grader
    can gate on a Final game without reaching into the nested dict inline."""
    return (((feed.get("gameData") or {}).get("status")) or {}).get("abstractGameState")


def parse_inning_runs_allowed(feed_json, pitcher_id, inning=1):
    """Count scoring events CHARGED to `pitcher_id` in a given `inning` from a
    GUMBO live feed (empirically validated against real 2026 feeds).

    For each play in liveData.plays.allPlays whose about.inning == `inning`, each
    runner whose details.isScoringEvent is True and whose
    details.responsiblePitcher.id == pitcher_id counts as one run. Unearned runs
    COUNT (we deliberately do NOT filter on details.earned). responsiblePitcher
    is the pitcher CHARGED with the run, which can differ from matchup.pitcher
    after a mid-inning pitching change — the charged pitcher is the correct one
    for a "runs allowed" prop. Malformed plays/runners contribute nothing.

    Pass inning=None to count across ALL innings — that all-innings total is the
    integrity guard: it must equal the boxscore pitching-group 'runs' for the
    pitcher, else the feed is inconsistent and the caller returns None.

    runners[] is per-MOVEMENT-SEGMENT, and the same runner CAN appear in several
    segments of one play (observed on real feeds, non-scoring case) — so within
    each play we count DISTINCT runner ids (details.runner.id) among qualifying
    scoring segments, making double-counting structurally impossible even if a
    feed ever double-flags isScoringEvent across a runner's segments. A segment
    missing the runner id falls back to a unique per-segment sentinel (counted
    once per segment): we cannot tell two id-less segments apart, details.runner
    was populated on 100% of observed scoring events, and any inflation this
    fallback could introduce is caught by the boxscore integrity guard."""
    count = 0
    plays = ((feed_json.get("liveData") or {}).get("plays") or {}).get("allPlays") or []
    for play in plays:
        if not isinstance(play, dict):
            continue
        if inning is not None and (play.get("about") or {}).get("inning") != inning:
            continue
        scorers = set()
        for seg_idx, runner in enumerate(play.get("runners") or []):
            if not isinstance(runner, dict):
                continue
            det = runner.get("details") or {}
            if not det.get("isScoringEvent"):
                continue
            rp = det.get("responsiblePitcher") or {}
            if rp.get("id") != pitcher_id:
                continue
            runner_id = (det.get("runner") or {}).get("id")
            scorers.add(("seg", seg_idx) if runner_id is None else ("id", runner_id))
        count += len(scorers)
    return count


def fetch_live_feed(game_pk):
    r = requests.get(LIVE_FEED_URL.format(game_pk=game_pk), timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()


# ---- backtest boxscore parser (grading join) --------------------------------


def parse_boxscore_stats(boxscore_json):
    """Full boxscore -> {lowercased player name: counting stats}, both teams.
    Pitcher strikeOuts come from the PITCHING line (a pitcher's batting Ks must
    not grade his K prop); hitter stats from the batting line. Name-keyed — the
    backtest joins on names, the system-wide convention.

    runs/rbi/doubles/triples/homeRuns/stolenBases are only added when the
    batting group actually carries them — NOT zero-filled — because a
    universal-DH-era pitcher's entry often has no batting group at all, and a
    zero there would grade a DNP as a real under (see calib._need)."""
    out = {}
    for side in (boxscore_json.get("teams") or {}).values():
        for entry in (side.get("players") or {}).values():
            name = str(((entry.get("person") or {}).get("fullName")) or "").lower().strip()
            if not name:
                continue
            st = entry.get("stats") or {}
            pitching, batting = st.get("pitching") or {}, st.get("batting") or {}
            row = {
                "strikeOuts": pitching.get("strikeOuts", batting.get("strikeOuts", 0)),
                "hits": batting.get("hits", 0),
                "totalBases": batting.get("totalBases", 0),
            }
            for k in ("runs", "rbi", "doubles", "triples", "homeRuns", "stolenBases"):
                if k in batting:
                    row[k] = batting[k]
            out[name] = row
    return out
