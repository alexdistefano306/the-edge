"""LoL data adapter for The Edge: Leaguepedia Cargo (primary) + Oracle's Elixir
CSV (fallback) historical pull, lolesports format gate, a fail-soft disk cache,
and grading resolution (series -> per-player maps-1-2 aggregation).

RECON (2026-07-14): Leaguepedia Cargo's schema is CONFIRMED live from this
machine (`action=cargoquery`, JSON: `{"cargoquery": [{"title": {...fields}},
...]}`). `ScoreboardPlayers` fields: Name, Team, TeamVs, Champion, Kills,
Deaths, Assists, CS, TeamKills, Role, IngameRole, Side, GameId, MatchId,
DateTime_UTC, Tournament. `ScoreboardGames` fields: Tournament, Team1, Team2,
Winner, DateTime_UTC, Gamelength_Number, Team1Kills, Team2Kills, Patch, GameId,
MatchId. JOIN on GameId. Oracle's Elixir's Drive export was QUOTA-BLOCKED this
session -- its header below is COMMUNITY-DOCUMENTED, NOT independently
verified; `parse_oe_csv` is written tolerant to column-name drift for exactly
this reason, and its docstring repeats the warning: confirm the literal header
on the first successful live download before trusting it in production.

LOCAL-ONLY / CI POSTURE (mirrors edge/data/dk_browser.py exactly): Leaguepedia
Cargo is IP-rate-limited from this CI-like sandbox and Oracle's Elixir's Drive
link is quota-blocked here, so every `fetch_*` function below is exercised only
by hand, on the user's residential machine, and is NEVER run in tests. Only the
PURE parsers (`parse_cargo_players`, `parse_cargo_games`, `join_player_games`,
`parse_oe_csv`, `parse_schedule`) and the pure grading/inference helpers
(`realized_for_date`, `infer_league`, `build_team_league_map`) are unit-tested,
against hand-built fixtures matching the confirmed schemas.

TLS: any live fetch should `truststore.inject_into_ssl()` first (Avast MITMs
some hosts on this machine), same convention as edge/live_run_cli.py -- not
injected here, to keep the fetchers themselves side-effect-free besides the
one network call.
"""
import csv
import io
import json
import os
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

_ET = ZoneInfo("America/New_York")

TIMEOUT = 25

# ---------------------------------------------------------------------------
# Leaguepedia Cargo (primary)
# ---------------------------------------------------------------------------

CARGO_URL = "https://lol.fandom.com/api.php"
# Descriptive User-Agent per Fandom API etiquette (contact + purpose, not a
# generic browser UA -- Cargo is a shared community resource, not a bot-walled
# odds API like DK).
CARGO_HEADERS = {
    "User-Agent": "TheEdgePropModel/1.0 (+alexdistefano306@gmail.com; "
                  "research use, backoff-respecting)"
}
_PLAYER_FIELDS = ("Name,Team,TeamVs,Champion,Kills,Deaths,Assists,CS,"
                  "TeamKills,Role,IngameRole,Side,GameId,MatchId,"
                  "DateTime_UTC,Tournament")
_GAME_FIELDS = ("Tournament,Team1,Team2,Winner,DateTime_UTC,"
                "Gamelength_Number,Team1Kills,Team2Kills,Patch,GameId,MatchId")


def _int(v, default=0):
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return default


def _float(v, default=0.0):
    try:
        return float(str(v).strip())
    except (TypeError, ValueError):
        return default


def _et_date(dt_str):
    """Cargo/OE's naive 'YYYY-MM-DD HH:MM:SS' (or ISO) UTC timestamp -> its ET
    CALENDAR date (isoformat). This is a real timezone conversion (parse as
    UTC, convert via ZoneInfo), NOT a naive slice of the UTC string's date
    portion -- LoL is globally scheduled, so a KR/EU match after ~20:00 UTC
    lands on the PREVIOUS ET calendar date, exactly like the case this
    module's own fixtures exercise. `calib.grade_observations` joins by this
    same ET-date convention, so this is what makes the join line up."""
    if not dt_str:
        return None
    s = str(dt_str).strip()
    try:
        if "T" in s:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        else:
            dt = datetime.strptime(s[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return dt.astimezone(_ET).date().isoformat()


def parse_cargo_players(cargo_json):
    """PURE parser for a Leaguepedia `ScoreboardPlayers` cargoquery payload
    (`{"cargoquery": [{"title": {...fields}}, ...]}`) -> list of per-row dicts
    with the raw Cargo field names, numeric fields coerced. Rows missing a
    Name or GameId are dropped (can't join / can't identify the player)."""
    out = []
    for item in (cargo_json or {}).get("cargoquery") or []:
        row = item.get("title") or {}
        name = str(row.get("Name") or "").strip()
        gid = row.get("GameId")
        if not name or not gid:
            continue
        out.append({
            "Name": name,
            "Team": row.get("Team"),
            "TeamVs": row.get("TeamVs"),
            "Champion": row.get("Champion"),
            "Kills": _int(row.get("Kills")),
            "Deaths": _int(row.get("Deaths")),
            "Assists": _int(row.get("Assists")),
            "CS": _int(row.get("CS")),
            "TeamKills": _int(row.get("TeamKills")),
            # Role is the legacy/qualitative field; IngameRole is the newer
            # one -- prefer Role, fall back when it's blank (recon: both are
            # present on current rows, but older archive rows may lack Role).
            "Role": row.get("Role") or row.get("IngameRole"),
            "Side": row.get("Side"),
            "GameId": gid,
            "MatchId": row.get("MatchId"),
            "DateTime_UTC": row.get("DateTime_UTC"),
            "Tournament": row.get("Tournament"),
        })
    return out


def parse_cargo_games(cargo_json):
    """PURE parser for a Leaguepedia `ScoreboardGames` cargoquery payload ->
    {GameId: gameinfo dict} (raw Cargo field names, numeric fields coerced).
    Rows missing a GameId are dropped (nothing to join on)."""
    out = {}
    for item in (cargo_json or {}).get("cargoquery") or []:
        row = item.get("title") or {}
        gid = row.get("GameId")
        if not gid:
            continue
        out[gid] = {
            "Tournament": row.get("Tournament"),
            "Team1": row.get("Team1"),
            "Team2": row.get("Team2"),
            "Winner": row.get("Winner"),
            "DateTime_UTC": row.get("DateTime_UTC"),
            "Gamelength_Number": _float(row.get("Gamelength_Number")),
            "Team1Kills": _int(row.get("Team1Kills")),
            "Team2Kills": _int(row.get("Team2Kills")),
            "Patch": row.get("Patch"),
            "GameId": gid,
            "MatchId": row.get("MatchId"),
        }
    return out


# The exact normalized row-key set every parser in this module (Cargo AND OE)
# produces -- the shape calib.REALIZED['lol'] and this module's own
# realized_for_date are written against.
ROW_KEYS = {
    "player", "team", "opponent", "role", "side", "kills", "deaths", "assists",
    "cs", "team_kills", "game_id", "match_id", "date", "tournament",
    "gamelength_min", "team1_kills", "team2_kills", "winner", "patch",
    "game_number",
}


def join_player_games(players, games):
    """JOIN parse_cargo_players' rows to parse_cargo_games' dict on GameId,
    producing the normalized per-player-per-map row shape (ROW_KEYS) that the
    rest of this module (and edge.calib.REALIZED['lol']) consumes.

    `game_number` is DERIVED per MatchId, ordered by DateTime_UTC ascending --
    Cargo's confirmed ScoreboardPlayers/ScoreboardGames schema carries no
    explicit map-index field. Ties (shouldn't occur -- two maps of one series
    always have distinct start times) break on GameId string order so the
    result is deterministic."""
    by_match = {}
    for gid, g in games.items():
        by_match.setdefault(g.get("MatchId"), []).append(g)
    game_number_by_gid = {}
    for _match_id, glist in by_match.items():
        ordered = sorted(glist, key=lambda g: (g.get("DateTime_UTC") or "",
                                                g.get("GameId") or ""))
        for i, g in enumerate(ordered, start=1):
            game_number_by_gid[g["GameId"]] = i

    rows = []
    for p in players:
        gid = p.get("GameId")
        g = games.get(gid)
        if g is None:
            continue  # a player row with no matching game -- drop, don't fabricate
        rows.append({
            "player": p["Name"],
            "team": p.get("Team"),
            "opponent": p.get("TeamVs"),
            "role": p.get("Role"),
            "side": p.get("Side"),
            "kills": p.get("Kills"),
            "deaths": p.get("Deaths"),
            "assists": p.get("Assists"),
            "cs": p.get("CS"),
            "team_kills": p.get("TeamKills"),
            "game_id": gid,
            "match_id": p.get("MatchId") or g.get("MatchId"),
            "date": _et_date(g.get("DateTime_UTC") or p.get("DateTime_UTC")),
            "tournament": p.get("Tournament") or g.get("Tournament"),
            "gamelength_min": g.get("Gamelength_Number"),
            "team1_kills": g.get("Team1Kills"),
            "team2_kills": g.get("Team2Kills"),
            "winner": g.get("Winner"),
            "patch": g.get("Patch"),
            "game_number": game_number_by_gid.get(gid),
        })
    return rows


# ---------------------------------------------------------------------------
# Oracle's Elixir CSV (fallback)
# ---------------------------------------------------------------------------

# Column-name aliases, lower-cased. The primary names are the CONFIRMED-per-
# task header; a couple of tolerant synonyms are listed defensively in case the
# real export drifts slightly -- but see the module docstring: this header is
# COMMUNITY-DOCUMENTED, not independently verified this session.
_OE_ALIASES = {
    "game_id": ("gameid",),
    "league": ("league",),
    "date": ("date",),
    "patch": ("patch",),
    "side": ("side",),
    "position": ("position", "role"),
    "player": ("playername", "player"),
    "team": ("teamname", "team"),
    "kills": ("kills",),
    "deaths": ("deaths",),
    "assists": ("assists",),
    "team_kills": ("teamkills", "team kills"),
    "cs": ("total cs", "totalcs", "total_cs", "cs"),
    "gamelength": ("gamelength", "game length"),
    "game_number": ("game",),
    "data_completeness": ("datacompleteness", "data completeness"),
}


def _oe_col(fieldnames, names):
    lower_map = {str(f).strip().lower(): f for f in (fieldnames or [])}
    for n in names:
        if n in lower_map:
            return lower_map[n]
    return None


def parse_oe_csv(text):
    """FALLBACK PURE parser for an Oracle's Elixir bulk CSV export -> the SAME
    normalized row shape (ROW_KEYS) as join_player_games. `team1_kills`,
    `team2_kills`, and `winner` are always None here: the CONFIRMED-per-task OE
    header (gameid, league, date, patch, side, position, playername, teamname,
    kills, deaths, assists, teamkills, total cs, gamelength, game) carries no
    Team1/Team2 split or a result/winner column, so those are left unguessed
    rather than fabricated from `side`.

    `match_id` is SYNTHESIZED as `"{date}|{sorted team pair}"`: OE's documented
    header has no literal series/match-id column (unlike Cargo's MatchId) --
    `game` is the in-series map number, but nothing ties games 1/2/3 of one
    series together except (date, the two teams). Two independent series
    between the same two teams on the same date would collide under this key
    -- a known, documented v1 limitation.

    `gamelength_min` assumes OE's `gamelength` column is already in MINUTES
    (matching Cargo's Gamelength_Number) -- CONFIRM this against the real
    header on the first successful live pull; if OE actually reports seconds,
    this needs a /60 conversion before use.

    Tolerant to header drift (case/spacing-insensitive column lookup, common
    synonyms) since the header itself is unverified. Rows are dropped when:
    the essential `player`/`gameid` columns are missing entirely (unrecognized
    header shape -> empty result); `position` == "team" (OE's team-level
    aggregate row, not a per-player row); or `datacompleteness` == "partial"
    AND `league` == "LPL" (the one documented partial-data quirk -- other
    partial rows are kept)."""
    reader = csv.DictReader(io.StringIO(text))
    fields = reader.fieldnames or []
    col = {k: _oe_col(fields, v) for k, v in _OE_ALIASES.items()}
    if col["player"] is None or col["game_id"] is None:
        return []  # unrecognized header shape -- fail soft, not a crash

    raw = []
    for r in reader:
        pos = str(r.get(col["position"]) or "").strip().lower() if col["position"] else ""
        if pos == "team":
            continue
        player = str(r.get(col["player"]) or "").strip()
        if not player:
            continue
        dc_col = col.get("data_completeness")
        if dc_col:
            completeness = str(r.get(dc_col) or "").strip().lower()
            league = str(r.get(col["league"]) or "").strip().upper() if col["league"] else ""
            if completeness == "partial" and league == "LPL":
                continue
        raw.append(r)

    def _team(r):
        return str(r.get(col["team"]) or "").strip() if col["team"] else ""

    def _game_id(r):
        return str(r.get(col["game_id"]) or "").strip()

    def _date(r):
        return str(r.get(col["date"]) or "")[:10] if col["date"] else None

    teams_by_game, date_by_game = {}, {}
    for r in raw:
        gid = _game_id(r)
        teams_by_game.setdefault(gid, set()).add(_team(r))
        date_by_game.setdefault(gid, _date(r))

    match_key_by_game = {}
    for gid, teams in teams_by_game.items():
        pair = "-".join(sorted(t for t in teams if t))
        match_key_by_game[gid] = f"{date_by_game.get(gid)}|{pair}"

    def _num(r, key, cast=int):
        c = col.get(key)
        if not c:
            return None
        try:
            return cast(r.get(c))
        except (TypeError, ValueError):
            return None

    out = []
    for r in raw:
        gid = _game_id(r)
        team = _team(r)
        opponent = next((t for t in teams_by_game.get(gid, ()) if t and t != team), None)
        out.append({
            "player": str(r.get(col["player"]) or "").strip(),
            "team": team or None,
            "opponent": opponent,
            "role": str(r.get(col["position"]) or "").strip() if col["position"] else None,
            "side": str(r.get(col["side"]) or "").strip() if col["side"] else None,
            "kills": _num(r, "kills"),
            "deaths": _num(r, "deaths"),
            "assists": _num(r, "assists"),
            "cs": _num(r, "cs"),
            "team_kills": _num(r, "team_kills"),
            "game_id": gid,
            "match_id": match_key_by_game.get(gid),
            "date": date_by_game.get(gid),
            "tournament": str(r.get(col["league"]) or "").strip() if col["league"] else None,
            "gamelength_min": _num(r, "gamelength", float),
            "team1_kills": None,
            "team2_kills": None,
            "winner": None,
            "patch": str(r.get(col["patch"]) or "").strip() if col["patch"] else None,
            "game_number": _num(r, "game_number"),
        })
    return out


# ---------------------------------------------------------------------------
# lolesports schedule (format gate: bestOf vs playAll)
# ---------------------------------------------------------------------------

SCHEDULE_URL = "https://esports-api.lolesports.com/persisted/gw/getSchedule"
LOLESPORTS_API_KEY = "0TvQnueqKa5mxJntVWt0w4LpLfEkrV1Ta8rQBb9Z"


def parse_schedule(payload):
    """PURE parser for the lolesports `getSchedule` payload ->
    {match_id: {"best_of": int|None, "is_bestof": bool}}.

    FORMAT GATE: `is_bestof` requires `strategy.type == "bestOf"` LITERALLY --
    a `playAll` format (count=2, BOTH maps always played regardless of who
    wins map 1 -- a minor-league format, recon 2026-07-14) is NOT a best-of and
    must never be treated as one. Checking `count` alone would misclassify a
    playAll count=2 event as a Bo3 swept 2-0 (structurally indistinguishable
    from the score alone); only `strategy.type` disambiguates it."""
    out = {}
    events = (((payload or {}).get("data") or {}).get("schedule") or {}).get("events") or []
    for ev in events:
        match = ev.get("match") or {}
        match_id = match.get("id")
        if match_id is None:
            continue
        strategy = match.get("strategy") or {}
        is_bestof = strategy.get("type") == "bestOf"
        count = strategy.get("count")
        out[str(match_id)] = {
            "best_of": int(count) if is_bestof and count is not None else None,
            "is_bestof": is_bestof,
        }
    return out


def fetch_schedule(league_id=None):
    """LIVE (LOCAL-ONLY, UNTESTED): lolesports getSchedule -> parse_schedule.
    Never exercised in CI/tests -- mirrors edge/data/dk_browser.py's posture.
    `league_id` (lolesports league id, not this repo's league key) narrows the
    schedule when given; omitted, pulls the default (live) slate."""
    import requests
    params = {"leagueId": league_id} if league_id else {}
    r = requests.get(SCHEDULE_URL, headers={"x-api-key": LOLESPORTS_API_KEY},
                     params=params, timeout=TIMEOUT)
    r.raise_for_status()
    return parse_schedule(r.json())


# ---------------------------------------------------------------------------
# Live fetchers (LOCAL-ONLY, UNTESTED — Cargo is IP-rate-limited and the OE
# Drive export is quota-blocked from this sandbox; exercised only by hand)
# ---------------------------------------------------------------------------


def _cargoquery(tables, fields, where, limit=500, offset=0):
    """LIVE: one action=cargoquery call with retry-on-`ratelimited` backoff."""
    import requests
    params = {
        "action": "cargoquery", "format": "json", "tables": tables,
        "fields": fields, "where": where,
        "limit": str(limit), "offset": str(offset),
    }
    backoff = 5
    for _attempt in range(6):
        r = requests.get(CARGO_URL, params=params, headers=CARGO_HEADERS, timeout=TIMEOUT)
        r.raise_for_status()
        payload = r.json()
        if "error" in payload and "ratelimited" in str(payload["error"]).lower():
            time.sleep(backoff)
            backoff = min(backoff * 2, 60)
            continue
        return payload
    raise RuntimeError("Leaguepedia Cargo: exhausted retries under rate limiting")


def _cargo_paginate(tables, fields, where, page_size=500):
    """LIVE: accumulate cargoquery pages (the API caps ~500 rows/call) into one
    {"cargoquery": [...]} payload parse_cargo_players/parse_cargo_games can
    consume directly."""
    all_rows = []
    offset = 0
    while True:
        payload = _cargoquery(tables, fields, where, limit=page_size, offset=offset)
        page = payload.get("cargoquery") or []
        all_rows.extend(page)
        if len(page) < page_size:
            break
        offset += page_size
    return {"cargoquery": all_rows}


def fetch_cargo_matches(since_date):
    """LIVE (LOCAL-ONLY, UNTESTED): paginates Leaguepedia's ScoreboardPlayers +
    ScoreboardGames since `since_date` (a 'YYYY-MM-DD' string, compared against
    DateTime_UTC), joins them via join_player_games, and returns normalized
    rows. Requires a residential/backoff-tolerant IP -- a free Fandom account
    unlocks the bulk export endpoint if throttling persists (spec §7)."""
    players_payload = _cargo_paginate(
        "ScoreboardPlayers", _PLAYER_FIELDS,
        f'ScoreboardPlayers.DateTime_UTC >= "{since_date}"')
    games_payload = _cargo_paginate(
        "ScoreboardGames", _GAME_FIELDS,
        f'ScoreboardGames.DateTime_UTC >= "{since_date}"')
    players = parse_cargo_players(players_payload)
    games = parse_cargo_games(games_payload)
    return join_player_games(players, games)


_OE_DRIVE_IDS = {2026: "1hnpbrUpBMS1TZI7IovfpKeZfWJH1Aptm",
                 2025: "1v6LRphp2kYciU4SXp0PCjEMuev1bDejc"}
OE_DRIVE_URL = "https://drive.google.com/uc?export=download&id={id}&confirm=t"


def fetch_oe_csv(year):
    """LIVE (LOCAL-ONLY, UNTESTED): downloads `year`'s Oracle's Elixir bulk CSV
    from its known Google Drive file id and parses it with parse_oe_csv.
    Quota-blocked in this session -- CONFIRM the literal header on the first
    successful download (see module + parse_oe_csv docstrings) before trusting
    the parsed rows in production."""
    import requests
    file_id = _OE_DRIVE_IDS.get(int(year))
    if file_id is None:
        raise ValueError(f"no known Oracle's Elixir Drive id for year {year}")
    r = requests.get(OE_DRIVE_URL.format(id=file_id), timeout=60)
    r.raise_for_status()
    return parse_oe_csv(r.text)


# ---------------------------------------------------------------------------
# Disk cache (fail-soft: any live-fetch failure falls back to the last cache,
# never crashes the pipeline)
# ---------------------------------------------------------------------------

_HERE = os.path.dirname(os.path.abspath(__file__))
# Repo-root-anchored, gitignored local artifact directory -- same convention as
# board.json/calibration.json/training.sqlite (see .gitignore).
CACHE_DIR = os.path.join(_HERE, "..", "..", "cache", "lol")


def _cache_path(source):
    return os.path.join(CACHE_DIR, f"matches_{source}.json")


def load_cached_matches(source="cargo"):
    """Local disk cache read -> [] if no cache file exists yet (fresh checkout
    / first run) or the file is unreadable/corrupt. Never raises."""
    path = _cache_path(source)
    if not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return []


def save_cached_matches(rows, source="cargo"):
    """Local disk cache write (best-effort -- a write failure is logged, not
    raised, so a read-only filesystem can't crash the pull)."""
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        with open(_cache_path(source), "w", encoding="utf-8") as fh:
            json.dump(rows, fh, indent=2, default=str)
    except OSError as exc:
        print(f"[lol] cache write failed ({source}): {exc}")


def matches(since, source="cargo"):
    """Orchestrates fetch -> normalize -> cache for one source. LIVE (LOCAL-
    ONLY, UNTESTED): calls a real `fetch_*`, so this is never exercised in
    CI/tests either -- but its fail-soft CONTRACT (fall back to the last cache
    on any fetch failure, log a gap, never raise) is the behavior the rest of
    the pipeline depends on. `source="cargo"` fetches since a 'YYYY-MM-DD'
    date; `source="oe"` treats `since` as year-granular (only the first 4
    chars are used) since the OE bulk export is a full-year file, not an
    incremental pull."""
    try:
        if source == "cargo":
            rows = fetch_cargo_matches(since)
        elif source == "oe":
            rows = fetch_oe_csv(str(since)[:4])
        else:
            raise ValueError(f"unknown source {source!r}")
        save_cached_matches(rows, source=source)
        return rows
    except Exception as exc:  # noqa: BLE001 - fail-soft to cache, never crash the pipeline
        print(f"[lol] live fetch failed ({source}): {exc} -- falling back to cache")
        return load_cached_matches(source=source)


# ---------------------------------------------------------------------------
# Grading resolution (MAJOR 8): per-player series resolution + maps-1-2 sum
# ---------------------------------------------------------------------------


def _sum_maps(rows_for_match, key, game_numbers):
    vals = [r.get(key) for r in rows_for_match if r.get("game_number") in game_numbers
            and r.get(key) is not None]
    return float(sum(vals)) if vals else None


def _map_value(rows_for_match, key, game_number):
    for r in rows_for_match:
        if r.get("game_number") == game_number and r.get(key) is not None:
            return float(r[key])
    return None


def realized_for_date(date, rows=None, hints=None):
    """Resolve, per player, THE series playing on ET calendar date `date`, and
    pre-aggregate its maps -> {player_lower: {kills, assists, kills_map_1,
    kills_maps_1_2, assists_maps_1_2}}. This is what feeds calib's
    `stats_by_date`; `calib.REALIZED['lol']` extractors just read these keys
    (the GameId/MatchId resolution can't live in the extractor -- board props
    carry no GameId -- so it happens here, upstream, per spec §4.2/MAJOR 8).

    `rows` is the normalized per-player-per-map row list (join_player_games /
    parse_oe_csv output, or edge.data.lol.matches()'s return) -- PASSED IN so
    this function is pure and testable; a caller wiring this into a live run
    should pass `matches(...)`'s result (not fetched here, to keep this
    function network-free).

    DOUBLE-SERIES-SAME-DAY: if a player appears under TWO OR MORE distinct
    match_ids on `date`, that's ambiguous (which series does a board prop's
    (date, player) key refer to?). `hints` (optional) may carry
    {player_lower: {"opponent": ..., "scheduled_time": ...}} to disambiguate
    by opponent name or start time when a caller has that context; without a
    hint that resolves to exactly one match, the player is DROPPED (never
    silently pick wrong) and a gap is logged.
    """
    rows = rows or []
    hints = hints or {}

    matches_by_id = {}
    for r in rows:
        if r.get("date") != date:
            continue
        matches_by_id.setdefault(r.get("match_id"), []).append(r)

    by_player = {}
    for match_id, match_rows in matches_by_id.items():
        for r in match_rows:
            by_player.setdefault(str(r["player"]).lower().strip(), {}).setdefault(
                match_id, []).append(r)

    out = {}
    for player_lower, by_match in by_player.items():
        match_ids = list(by_match)
        if len(match_ids) > 1:
            hint = hints.get(player_lower)
            resolved = None
            if hint:
                candidates = [mid for mid in match_ids
                              if any(hint.get("opponent") == r.get("opponent")
                                     for r in by_match[mid])]
                if len(candidates) == 1:
                    resolved = candidates[0]
            if resolved is None:
                print(f"[lol] realized_for_date({date}): dropping {player_lower!r} "
                      f"-- {len(match_ids)} distinct series on this date, "
                      f"undisambiguated")
                continue
            match_ids = [resolved]

        match_rows = by_match[match_ids[0]]
        out[player_lower] = {
            "kills": _sum_maps(match_rows, "kills", set(range(1, 100))),
            "assists": _sum_maps(match_rows, "assists", set(range(1, 100))),
            "kills_map_1": _map_value(match_rows, "kills", 1),
            "assists_map_1": _map_value(match_rows, "assists", 1),
            "kills_maps_1_2": _sum_maps(match_rows, "kills", {1, 2}),
            "assists_maps_1_2": _sum_maps(match_rows, "assists", {1, 2}),
        }
    return out


# ---------------------------------------------------------------------------
# League inference for Underdog (UD rows carry no league field)
# ---------------------------------------------------------------------------

# Substring hints against a joined row's `tournament` string -> league code.
# Deliberately conservative (only common current LoL leagues) -- an
# unrecognized tournament name contributes nothing rather than guessing.
_TOURNAMENT_LEAGUE_HINTS = {
    "lck": "LCK", "lpl": "LPL", "lec": "LEC", "lta": "LTA", "lcs": "LCS",
    "pcs": "PCS", "vcs": "VCS", "cblol": "CBLOL", "worlds": "WORLDS", "msi": "MSI",
}


def _league_from_tournament(tournament):
    low = str(tournament or "").lower()
    for token, league in _TOURNAMENT_LEAGUE_HINTS.items():
        if token in low:
            return league
    return None


def build_team_league_map(rows):
    """Historical joined rows (Cargo or OE, same normalized shape) -> {team_
    lower: league}, inferred from each row's own `tournament`/league string --
    no separate team/league reference table needed. Fail-soft: a tournament
    string this module doesn't recognize contributes nothing (never guesses).
    If a team appears under multiple recognized leagues (e.g. it also played
    an international event), the LAST row seen wins -- an acceptable v1
    approximation, flagged rather than resolved with real scheduling data."""
    out = {}
    for r in rows:
        team = str(r.get("team") or "").strip().lower()
        if not team:
            continue
        league = _league_from_tournament(r.get("tournament"))
        if league:
            out[team] = league
    return out


def infer_league(team_name, team_league_map=None):
    """`team_name` -> its inferred league code, or None. Fail-soft: an unknown
    team/league still gets priced (with league-agnostic priors + a data_gap
    upstream, per spec §4.2) rather than raising. `team_league_map` defaults to
    empty when omitted -- this function has no implicit global state or
    network access; callers own building the map (via build_team_league_map
    over the historical pull) and passing it in."""
    m = team_league_map or {}
    return m.get(str(team_name or "").strip().lower())
