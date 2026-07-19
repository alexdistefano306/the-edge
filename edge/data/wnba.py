"""WNBA box scores (free JSON) for dispersion calibration.

RECON (2026-07-11, from this Windows machine, dates probed 2026-07-10):
  WINNER: ESPN's public hidden JSON API (site.api.espn.com) -- no auth, no
  Referer/token, only a browser User-Agent needed.
    scoreboard: /apis/site/v2/sports/basketball/wnba/scoreboard?dates=YYYYMMDD
    boxscore:   /apis/site/v2/sports/basketball/wnba/summary?event={id}
  The brief's four candidates were all dead here:
    1. cdn.wnba.com liveData todaysScoreboard_10.json -> 200 but an HTML landing
       page (Akamai), not JSON; cdn.nba.com league-10 variant -> 403 Access Denied.
    2. stats.wnba.com scoreboardv3/v2 -> ConnectionReset/ReadTimeout on every
       retry (blocked at TCP even locally, not just from datacenter).
    3. data.wnba.com mobile feeds -> 403 AccessDenied (S3-style) on all paths.
    4. basketball-reference day index -> 404 for the date; not needed once ESPN won.

DATACENTER REACHABILITY (for Task 6): verified working LOCALLY only. ESPN's
site.api is a public, header-light CDN endpoint (unlike stats.wnba.com, which is
often datacenter-blocked and is fully blocked from this machine), so it is very
likely to work from CI too -- but since I could not test from a datacenter IP,
Task 6 should attempt it from CI and fall back to the local loop if ESPN blocks.

DNP MARKER: a scratch has `didNotPlay: true` AND an empty `stats: []`. Do NOT key
off `reason` -- ESPN reports `reason: "COACH'S DECISION"` even for players who
logged minutes, so only didNotPlay/empty-stats reliably flags a real DNP. Dropping
DNPs matters: grading a scratch as 0 would bias the dispersion c downward.

NAME SPELLING (Step 5, live 2026-07-10, 61 players across 3 finals): ESPN
`athlete.displayName` matches the PP/UD board-key style closely -- apostrophes
kept ("A'ja Wilson"), hyphens kept ("Olivia Nelson-Ododa", "Charlisse
Leger-Walker"), no Jr./III suffixes on WNBA rosters. ONE latent mismatch: ESPN
strips diacritics to ASCII (the Lithuanian "Justė Jocytė" comes through as "Juste
Jocyte"), so if a book keeps accents that row would miss. Join is on
lower().strip(); no extra normalization (accent-folding, etc.) until a real miss
shows up in misses["player_missing"] -- deliberately out of scope here.

TLS: fetchers hit HTTPS through whatever TLS the process has. On this machine
Avast MITMs some hosts, so the caller (calibration CLI) should
`truststore.inject_into_ssl()` first, as edge/live_run_cli.py does -- not injected
here, to keep this module a thin, side-effect-free fetcher pair. Parser is pure;
fetchers raise on failure (the calibration CLI catches per-date, fail-soft)."""
import requests

TIMEOUT = 25
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                         "AppleWebKit/537.36 (KHTML, like Gecko) "
                         "Chrome/126.0.0.0 Safari/537.36"}
BASE = "https://site.api.espn.com/apis/site/v2/sports/basketball/wnba"
SCOREBOARD_URL = BASE + "/scoreboard"
SUMMARY_URL = BASE + "/summary"
INJURIES_URL = BASE + "/injuries"

# ESPN stat rows are aligned to statistics[0]["keys"]; these are the ESPN keys
# for the counting stats the WNBA prop map + v1 projection model need. Personal
# fouls' ESPN key is "fouls" (confirmed against a real trimmed payload) even
# though the output dict below names it "personalFouls".
_KEY_POINTS = "points"
_KEY_REBOUNDS = "rebounds"
_KEY_ASSISTS = "assists"
_KEY_THREES = "threePointFieldGoalsMade-threePointFieldGoalsAttempted"
_KEY_MINUTES = "minutes"
_KEY_STEALS = "steals"
_KEY_BLOCKS = "blocks"
_KEY_TURNOVERS = "turnovers"
_KEY_FOULS = "fouls"

# Counting stats a season-to-date reducer accumulates (excludes "starter",
# which is a per-game flag, not a summable count).
SEASON_COUNTING_KEYS = ("points", "rebounds", "assists", "threes",
                        "steals", "blocks", "turnovers", "personalFouls")

# Recent-form minutes window (games): the number of most-recent games whose mean
# minutes re-projects a player's CURRENT role, defeating a stale whole-season
# minutes average for mid-season role-risers (bench->starter). See recent_minutes
# and edge/projection/wnba_context.expected_minutes.
RECENT_WINDOW = 5


def _yyyymmdd(date):
    """Accept 'YYYY-MM-DD', a date, or 'YYYYMMDD' -> ESPN's 'YYYYMMDD'."""
    return "".join(ch for ch in str(date) if ch.isdigit())[:8]


def _int(v):
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return 0


def _cell(stats, i):
    """A plain-int cell by column index; 0 when the column is absent."""
    if i is None or i >= len(stats):
        return 0
    return _int(stats[i])


def _made(stats, i):
    """A 'made-attempted' cell (e.g. '1-3') -> made only; 0 when absent."""
    if i is None or i >= len(stats):
        return 0
    return _int(str(stats[i]).split("-")[0])


def _minutes(stats, i):
    """Minutes cell -> float. WNBA box scores observed as plain whole-minute
    strings ("27"), but tolerate a 'MM:SS' form defensively; 0.0 when absent."""
    if i is None or i >= len(stats):
        return 0.0
    raw = str(stats[i]).strip()
    if ":" in raw:
        mm, _, ss = raw.partition(":")
        try:
            return int(mm or 0) + int(ss or 0) / 60.0
        except ValueError:
            return 0.0
    try:
        return float(raw)
    except ValueError:
        return 0.0


# ---- pure parser (fixture-tested) -----------------------------------------


def parse_boxscore_stats(payload):
    """ESPN summary payload -> {player_lower: {points, rebounds, assists, threes,
    minutes, steals, blocks, turnovers, personalFouls, starter}} across both team
    blocks. threes = 3-pointers MADE (the '3PT' column is 'made-attempted', so we
    split off the made count). starter is the box-score starter flag (bool). DNP
    players (didNotPlay or empty stats) are DROPPED -- grading a scratch as 0
    would bias c, and it would also corrupt a minutes-based season rate."""
    out = {}
    for block in ((payload.get("boxscore") or {}).get("players") or []):
        table = (block.get("statistics") or [{}])[0] or {}
        idx = {k: i for i, k in enumerate(table.get("keys") or [])}
        i_pts, i_reb = idx.get(_KEY_POINTS), idx.get(_KEY_REBOUNDS)
        i_ast, i_3pm = idx.get(_KEY_ASSISTS), idx.get(_KEY_THREES)
        i_min, i_stl = idx.get(_KEY_MINUTES), idx.get(_KEY_STEALS)
        i_blk, i_to = idx.get(_KEY_BLOCKS), idx.get(_KEY_TURNOVERS)
        i_pf = idx.get(_KEY_FOULS)
        for a in table.get("athletes") or []:
            row = a.get("stats") or []
            if a.get("didNotPlay") or not row:   # scratch -> drop, don't zero-fill
                continue
            name = str(((a.get("athlete") or {}).get("displayName")) or "").lower().strip()
            if not name:
                continue
            out[name] = {"points": _cell(row, i_pts),
                         "rebounds": _cell(row, i_reb),
                         "assists": _cell(row, i_ast),
                         "threes": _made(row, i_3pm),
                         "minutes": _minutes(row, i_min),
                         "steals": _cell(row, i_stl),
                         "blocks": _cell(row, i_blk),
                         "turnovers": _cell(row, i_to),
                         "personalFouls": _cell(row, i_pf),
                         "starter": bool(a.get("starter"))}
    return out


def reduce_season_games(games):
    """Pure reducer -- the season-to-date aggregation logic, separated from the
    live fetch so it's unit-testable off a hand-built list. `games` = a list of
    per-game stat dicts for ONE player, as yielded by parse_boxscore_stats'
    values (already DNP-dropped: a scratch must never appear here, or it would
    silently zero-fill a game the player didn't play).

    -> {stat: {"count": summed total, "minutes_played": summed minutes,
    "games": games played}} for each of SEASON_COUNTING_KEYS. minutes_played
    and games are the same denominator repeated across every stat's sub-dict
    (the games this player actually logged minutes in) so a caller can compute
    rate_stat = (count + prior_per_min*K) / (minutes_played + K) directly off
    one stat's sub-dict without a second lookup."""
    n = len(games)
    minutes_played = sum(g.get("minutes", 0.0) or 0.0 for g in games)
    return {stat: {"count": sum(g.get(stat, 0) or 0 for g in games),
                   "minutes_played": minutes_played,
                   "games": n}
            for stat in SEASON_COUNTING_KEYS}


def recent_minutes(games, n=RECENT_WINDOW):
    """Mean minutes over the LAST `n` games of `games` (a chronologically ordered
    per-game stat list for ONE player, DNP-dropped -- same input contract as
    reduce_season_games), plus the count actually used (`min(n, len(games))`).

    Empty list -> `(None, 0)` (no recent signal; the projector then falls back to
    the whole-season minutes mean, unchanged). Because the list is ordered oldest
    -> newest, `games[-n:]` are the most recent games; a mid-season role-riser's
    higher current minutes therefore dominate this window even while the
    whole-season average still lags."""
    if not games:
        return None, 0
    window = games[-n:]
    used = len(window)
    total = sum(g.get("minutes", 0.0) or 0.0 for g in window)
    return total / used, used


def final_game_ids(scoreboard):
    """Scoreboard payload -> list of event ids whose status is completed (final)."""
    ids = []
    for ev in scoreboard.get("events") or []:
        comp = (ev.get("competitions") or [{}])[0] or {}
        status = ((comp.get("status") or ev.get("status") or {}).get("type") or {})
        if status.get("completed") and ev.get("id"):
            ids.append(ev["id"])
    return ids


def parse_injuries(payload, as_of_date):
    """ESPN /injuries payload -> {team_displayName: [{"player", "status",
    "return_date"}, ...]}. `return_date` comes from `details.returnDate` (the
    top-level `date` field is when the report was FILED, not an expected return).

    `as_of_date` ('YYYY-MM-DD', or None) drops any report FILED after it --
    avoids look-ahead when this is run for a historical slate date instead of
    "now" (ESPN's /injuries only ever reflects the current state; there's no
    historical-snapshot endpoint, so this filter is the only lookahead guard
    available). Pass None to keep every report (today's live use)."""
    cutoff = str(as_of_date)[:10] if as_of_date else None
    out = {}
    for team in payload.get("injuries") or []:
        team_name = team.get("displayName")
        if not team_name:
            continue
        rows = []
        for inj in team.get("injuries") or []:
            reported = str(inj.get("date") or "")[:10]
            if cutoff and reported and reported > cutoff:
                continue
            player = str((inj.get("athlete") or {}).get("displayName") or "").strip()
            if not player:
                continue
            rows.append({"player": player,
                        "status": inj.get("status"),
                        "return_date": (inj.get("details") or {}).get("returnDate")})
        if rows:
            out[team_name] = rows
    return out


def parse_game_lines(scoreboard):
    """ESPN scoreboard payload -> {team_displayName: {"implied_team_total",
    "proj_margin"}} from each competition's first odds provider (`odds[0]` --
    ESPN's site.api lists the priority book first; DraftKings in practice).

    SIGN CONVENTION (verified live against a real fixture's own nested
    pointSpread.home/away breakdown -- ATL home favorite: top-level
    `spread`=-8.5 matches pointSpread.home.close.line="-8.5", and
    pointSpread.away.close.line="+8.5"): ESPN's `spread` is the HOME team's
    own spread (negative = home favored). This fn re-signs it per team --
    team_spread = spread if that team is home else -spread -- so `proj_margin`
    is always THAT team's own signed spread: negative when that team is the
    favorite, positive when it's the underdog ("favorite negative", i.e. we
    keep ESPN's raw sign convention rather than flip it to a "positive =
    winning" framing).

    implied_team_total = overUnder/2 - team_spread/2 (the two teams' implied
    totals sum back to overUnder by construction -- see the fixture's
    home+away sum assertion in the test). Games with no odds market yet
    (pre-release, or the block ESPN drops post-game) are simply absent from
    the result -- callers must treat a missing team as "no odds yet" and run
    the env_mult/blowout terms neutral (§4.2.2)."""
    out = {}
    for ev in scoreboard.get("events") or []:
        comp = (ev.get("competitions") or [{}])[0] or {}
        odds_list = comp.get("odds") or []
        if not odds_list:
            continue
        odds = odds_list[0]
        spread, total = odds.get("spread"), odds.get("overUnder")
        if spread is None or total is None:
            continue
        for c in comp.get("competitors") or []:
            team = (c.get("team") or {}).get("displayName")
            if not team:
                continue
            team_spread = spread if c.get("homeAway") == "home" else -spread
            out[team] = {"implied_team_total": total / 2 - team_spread / 2,
                        "proj_margin": team_spread}
    return out


# ---- thin live fetchers (smoke-tested via recon) --------------------------


def fetch_scoreboard(date):
    """date: 'YYYY-MM-DD' (or date/'YYYYMMDD'). Raw ESPN scoreboard JSON."""
    r = requests.get(SCOREBOARD_URL, params={"dates": _yyyymmdd(date)},
                     headers=HEADERS, timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()


def fetch_boxscore(game_id):
    """Raw ESPN summary JSON for one game (carries the boxscore)."""
    r = requests.get(SUMMARY_URL, params={"event": str(game_id)},
                     headers=HEADERS, timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()


def wnba_day_stats(date):
    """All FINAL games on `date`, parsed and merged into one
    {player_lower: counting stats} dict -- the grading join target for that day."""
    merged = {}
    for gid in final_game_ids(fetch_scoreboard(date)):
        merged.update(parse_boxscore_stats(fetch_boxscore(gid)))
    return merged


def _daterange(start, end):
    """Date strings 'YYYY-MM-DD' from `start` up to (exclusive of) `end`."""
    from datetime import date, timedelta
    d, d1 = date.fromisoformat(str(start)[:10]), date.fromisoformat(str(end)[:10])
    while d < d1:
        yield d.isoformat()
        d += timedelta(days=1)


def season_game_ids(as_of_date, season_start=None):
    """All FINAL game ids from `season_start` (default: May 1 of as_of_date's
    year -- the WNBA regular season opens mid-May) up to (exclusive of)
    `as_of_date`. One scoreboard fetch per day -- live-only, exercised
    manually like the rest of this module's thin fetchers, never in CI (a
    full-season backfill is dozens of requests; callers that need this
    repeatedly should cache it, which is out of scope for this data adapter)."""
    as_of = str(as_of_date)
    start = season_start or f"{as_of[:4]}-05-01"
    ids = []
    for d in _daterange(start, as_of):
        try:
            ids.extend(final_game_ids(fetch_scoreboard(d)))
        except requests.RequestException:
            continue
    return ids


def season_to_date_rates(player, as_of_date, season_start=None):
    """Live fetch: `player`'s (name, case/whitespace-insensitive) per-game
    stats across every FINAL game from `season_start` up to (exclusive of)
    `as_of_date` -- the season-to-date rate input for the WNBA projection model
    (§4.2.2).

    Returns a dict that carries BOTH the whole-season reduction and a recent
    minutes summary (so recency survives the reduction without a second fetch):

      {"rates":          reduce_season_games(games)  -- {stat: {count,
                             minutes_played, games}} (the per-minute rate inputs),
       "recent_min_mean": mean minutes over the last RECENT_WINDOW games | None,
       "recent_games":    games actually in that window (<= RECENT_WINDOW),
       "season_min_mean": whole-season mean minutes among played games (0.0 if
                             none) -- the recent-window shrink's prior,
       "games_played":    total games this player logged minutes in}

    The recent fields defeat a stale whole-season minutes average for a
    mid-season role-riser (see recent_minutes / expected_minutes). The games list
    is fetched ONCE and both the reduction and the recent summary derive from it.

    NAME SPELLING: join on lower().strip(), same convention as
    parse_boxscore_stats/wnba_day_stats. ESPN strips diacritics to ASCII (e.g.
    "Justė Jocytė" -> "Juste Jocyte" -- confirmed against a real box score),
    so pass the ESPN-normalized spelling if joining off a book's accented
    name; see the module-level NAME SPELLING note."""
    name = str(player).lower().strip()
    games = []
    for gid in season_game_ids(as_of_date, season_start=season_start):
        day = parse_boxscore_stats(fetch_boxscore(gid))
        if name in day:
            games.append(day[name])
    recent_min_mean, recent_games = recent_minutes(games)
    games_played = len(games)
    season_minutes = sum(g.get("minutes", 0.0) or 0.0 for g in games)
    return {"rates": reduce_season_games(games),
            "recent_min_mean": recent_min_mean,
            "recent_games": recent_games,
            "season_min_mean": season_minutes / games_played if games_played else 0.0,
            "games_played": games_played}


def fetch_injuries(as_of_date):
    """Live fetch: ESPN's current WNBA injury report, filtered to `as_of_date`
    (see parse_injuries -- ESPN has no historical injuries snapshot, so this
    filter only guards against look-ahead when as_of_date is in the past)."""
    r = requests.get(INJURIES_URL, headers=HEADERS, timeout=TIMEOUT)
    r.raise_for_status()
    return parse_injuries(r.json(), as_of_date)


def fetch_game_lines(date):
    """Live fetch: `date`'s ESPN scoreboard -> per-team game-line odds (see
    parse_game_lines). Returns {} for any team whose game has no odds market
    yet -- callers must treat that as "no odds yet", not zero."""
    return parse_game_lines(fetch_scoreboard(date))
