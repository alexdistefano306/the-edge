"""CS2 data adapter for The Edge: bo3.gg public JSON API (historical pull),
game_version CS2 gate, a fail-soft disk cache, and grading resolution (match ->
per-player maps-1-2 aggregation). The analogue of edge/data/lol.py.

RECON (2026-07-14): the bo3.gg schema below is CONFIRMED live from this machine
(saved payloads in the recon scratchpad). Three endpoints, all under
`https://api.bo3.gg/api/v1`:

  * `/matches`  -- a PAGINATED LIST: `{"total": {count,pages,offset,limit},
    "results": [ ...match-summary rows... ], "links": {self,next,last}}`.
    Each summary row carries `id`, `slug`, `status`, `game_version`, `bo_type`,
    `start_date`, `end_date`, `discipline_id`, `team1_score`, `team2_score`,
    `parsed_status`, `winner_team_id`, `maps_score`, `tournament_id`. Walked via
    `page[offset]`/`page[limit]`; filterable by `filter[matches.status][in]=
    finished` and `filter[matches.discipline_id][eq]=1`; `sort=-start_date`.
  * `/matches/{slug}?with=games`  -- the match detail (the summary fields PLUS a
    `games` list). Each game (= one MAP) carries `id`, `number` (the 1-based map
    index -- this is what maps-1-2 aggregation keys on, given DIRECTLY by bo3,
    unlike LoL where it had to be derived), `status`, `map_name`, `rounds_count`.
    `game_version` lives at the MATCH level, not per-game.
  * `/games/{game_id}/players_stats`  -- a LIST of per-player rows for that one
    map. CONFIRMED fields honored here: `kills` (int), `death` (int, SINGULAR --
    NOT "deaths"), `assists` (int), `headshots` (int -- an HS-kill COUNT, not a
    %), `win`, `clan_name` / `enemy_clan_name` (team strings), `game_id`, and
    `steam_profile.nickname` (the player name). OT rounds are already included in
    these per-map totals (recon: "overtime stats in the maps DO count"), so no
    special OT handling is needed.

game_version GATE: `game_version == 2` is CS2; `== 1` is legacy CS:GO (the
recon's own sample match id=1, a 2020 Bo3, was game_version 1). `parse_match_detail`
REJECTS anything but 2, so CS:GO maps can never contaminate CS2 realized values.
`discipline_id == 1` covers BOTH CS:GO and CS2 -- only game_version distinguishes
them, which is why the gate is game_version and not discipline.

THE LIST-WALK PROBLEM (match id -> its map-level player rows), resolved here:
`/matches` gives no player stats and no per-map ids; the walk is
`/matches` list (paginated, date/status/CS2-filtered) -> each match `slug` ->
`/matches/{slug}?with=games` -> each played game's `id` + `number` ->
`/games/{id}/players_stats` -> per-player rows, stitched back to (match, map
number, ET date) by `join_match_players`.

FORFEIT / RETIREMENT / UNPLAYED-MAP-2 RULE (recon: "forfeits void"): a map is
counted only if it was actually PLAYED (`status` finished AND a `rounds_count`).
A Bo3 that ends 2-0 played EXACTLY maps 1 and 2 (recon's CS:GO sample confirms
both were `finished`), so maps-1-2 is gradeable. But a match that never reached
map 2 -- a Bo1, or a forfeit/retirement after map 1 -- has no map-2 row, and
`realized_for_date` then returns `None` for the maps-1-2 keys (DROP, never guess
"just map 1"), exactly the LoL drop-don't-guess discipline. Map 3+ is never
summed into a maps-1-2 total (recon: "Do NOT model map 3 for maps-1-2 totals").

LOCAL-ONLY / CI POSTURE (mirrors edge/data/lol.py and edge/data/dk_browser.py):
bo3.gg is fetched only by hand on the user's residential machine; every `fetch_*`
below is NEVER run in tests. Only the PURE parsers (`parse_match_list`,
`parse_match_detail`, `parse_players_stats`, `join_match_players`) and the pure
grading helper (`realized_for_date`) are unit-tested, against hand-built fixtures.

TLS (PROVISIONAL): the recon probe had to disable cert verification because
bo3.gg's CA chain trips py3.14's strict Basic-Constraints check. Production
should `truststore.inject_into_ssl()` first (same convention as
edge/live_run_cli.py); if the chain still fails under truststore, the fetch layer
is the ONLY place to relax verification, never the parsers -- CONFIRM on the
first live pull.

PROVISIONAL (confirm on first live pull): the exact query-parameter spelling for
a date-windowed `/matches` filter (the walk here paginates `sort=-start_date` and
stops once rows predate the window, rather than trusting a server-side date
filter); whether `/games/{id}/players_stats` ever wraps its list as
`{"results": [...]}` (both shapes are accepted defensively); and the precise
`status` string for a played map (`"finished"` is confirmed; the integer `2` and
a present `rounds_count` are accepted as corroborating fallbacks).
"""
import json
import os
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

_ET = ZoneInfo("America/New_York")

TIMEOUT = 25

BO3_BASE = "https://api.bo3.gg/api/v1"
# A browser-like UA: bo3.gg's public JSON API 403s an obviously-scripted client
# (recon). Not a shared community resource like Leaguepedia Cargo, so this is a
# plain browser UA rather than a contact-string research UA.
BO3_HEADERS = {
    "accept": "application/json, text/plain, */*",
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/126.0.0.0 Safari/537.36"),
}

CS2_GAME_VERSION = 2   # 1 == legacy CS:GO (excluded); 2 == CS2
CS_DISCIPLINE_ID = 1   # Counter-Strike (both CS:GO and CS2); game_version splits


def _int(v, default=0):
    """int(str(v)) raises on a float-shaped value (`int("14.0")` and
    `str(14.0)` -> `int("14.0")` both raise ValueError -- int() cannot parse a
    decimal point), so a present-but-float-shaped numeric (bo3.gg serializing
    an integer stat as 14.0, or a JSON round-trip through the disk cache) must
    coerce via float FIRST. `default` is returned only for a genuinely absent
    (None), empty, or unparseable value -- never for a present numeric."""
    try:
        return int(float(str(v).strip()))
    except (TypeError, ValueError):
        return default


def _opt_int(v):
    """Like _int but preserves None (a genuinely absent numeric, e.g. an
    unplayed map's rounds_count) rather than coercing it to 0."""
    if v is None:
        return None
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return None


def _et_date(dt_str):
    """bo3.gg's ISO timestamp (e.g. '2026-07-11T00:30:00.000+00:00', explicit
    UTC offset) -> its ET CALENDAR date (isoformat). A REAL timezone conversion
    (parse with its offset, convert via ZoneInfo), NOT a naive slice of the
    string's date portion -- CS2 is globally scheduled, so a late-UTC match
    lands on the PREVIOUS ET calendar date (a 01:30 UTC start is 21:30 the prior
    day in EDT). `calib.grade_observations` joins by this same ET-date
    convention, so this is what makes the join line up (identical to
    edge/data/lol.py's _et_date)."""
    if not dt_str:
        return None
    s = str(dt_str).strip()
    try:
        if "T" in s:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        else:
            dt = datetime.strptime(s[:19], "%Y-%m-%d %H:%M:%S").replace(
                tzinfo=timezone.utc)
    except ValueError:
        return None
    return dt.astimezone(_ET).date().isoformat()


def _unwrap(payload, key="results"):
    """A bo3 list payload is either a bare list or `{"<key>": [...]}` (the
    JSON:API `/matches` shape). Return the inner list for either; [] otherwise."""
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        inner = payload.get(key)
        if isinstance(inner, list):
            return inner
    return []


# ---------------------------------------------------------------------------
# PURE parsers
# ---------------------------------------------------------------------------


def parse_match_list(payload):
    """PURE parser for a `/matches` list payload (`{"results": [...]}` or a bare
    list) -> list of normalized match-summary dicts. Rows missing an id or slug
    are dropped (can't fetch detail without a slug). No game_version filtering
    here -- the caller decides (fetch narrows to CS2 finished matches; the CS2
    gate itself lives in `parse_match_detail`)."""
    out = []
    for row in _unwrap(payload):
        if not isinstance(row, dict):
            continue
        mid = row.get("id")
        slug = row.get("slug")
        if mid is None or not slug:
            continue
        out.append({
            "match_id": mid,
            "slug": slug,
            "status": row.get("status"),
            "parsed_status": row.get("parsed_status"),
            "game_version": _opt_int(row.get("game_version")),
            "bo_type": _opt_int(row.get("bo_type")),
            "start_date": row.get("start_date"),
            "end_date": row.get("end_date"),
            "discipline_id": _opt_int(row.get("discipline_id")),
            "team1_score": _opt_int(row.get("team1_score")),
            "team2_score": _opt_int(row.get("team2_score")),
            "winner_team_id": row.get("winner_team_id"),
            "maps_score": row.get("maps_score"),
            "tournament_id": row.get("tournament_id"),
        })
    return out


def parse_match_detail(payload):
    """PURE parser for a `/matches/{slug}?with=games` payload -> a normalized
    match dict with a `games` list, OR None.

    Returns None when: there is no match id; or `game_version != 2` (CS2 GATE --
    legacy CS:GO game_version 1 is excluded so it can never contaminate CS2
    realized values). Accepts the match dict directly, or a `{"match": {...}}` /
    `{"results": {...}}` wrapper defensively.

    Each game (one MAP) is normalized to {game_id, number, status, map_name,
    rounds_count}; `number` is bo3's own 1-based map index (given directly, so
    maps-1-2 aggregation needs no derivation, unlike LoL)."""
    m = payload
    if isinstance(m, dict) and "games" not in m:
        for wrapper_key in ("match", "results", "data"):
            inner = m.get(wrapper_key)
            if isinstance(inner, dict):
                m = inner
                break
    if not isinstance(m, dict) or m.get("id") is None:
        return None
    if _opt_int(m.get("game_version")) != CS2_GAME_VERSION:
        return None   # not CS2 (CS:GO or unknown) -- excluded

    games = []
    for g in (m.get("games") or []):
        if not isinstance(g, dict):
            continue
        games.append({
            "game_id": g.get("id"),
            "number": _opt_int(g.get("number")),
            "status": g.get("status"),
            "map_name": g.get("map_name"),
            "rounds_count": _opt_int(g.get("rounds_count")),
        })
    return {
        "match_id": m.get("id"),
        "slug": m.get("slug"),
        "status": m.get("status"),
        "parsed_status": m.get("parsed_status"),
        "bo_type": _opt_int(m.get("bo_type")),
        "game_version": _opt_int(m.get("game_version")),
        "start_date": m.get("start_date"),
        "end_date": m.get("end_date"),
        "team1_score": _opt_int(m.get("team1_score")),
        "team2_score": _opt_int(m.get("team2_score")),
        "winner_team_id": m.get("winner_team_id"),
        "maps_score": m.get("maps_score"),
        "tournament_id": m.get("tournament_id"),
        "games": games,
    }


def _player_name(row):
    """steam_profile.nickname (confirmed player-name location); fall back to the
    nested player.nickname, then the steam_profile_id as a last resort. Empty
    string when nothing identifies the player (the row is then dropped)."""
    sp = row.get("steam_profile") or {}
    name = sp.get("nickname")
    if not name:
        name = ((sp.get("player") or {}).get("nickname"))
    if not name:
        spid = row.get("steam_profile_id")
        name = str(spid) if spid is not None else ""
    return str(name).strip()


def parse_players_stats(payload):
    """PURE parser for a `/games/{game_id}/players_stats` payload (a bare list,
    or `{"results": [...]}`) -> list of normalized per-player dicts. `deaths` is
    read from the SINGULAR `death` field; `headshots` is preserved as its integer
    count. A row with no player identity, or with no `kills` (can't grade), is
    dropped -- never zero-filled."""
    out = []
    for row in _unwrap(payload):
        if not isinstance(row, dict):
            continue
        if row.get("kills") is None:
            continue   # no kills -> ungradeable, drop (don't zero-fill a gap)
        name = _player_name(row)
        if not name:
            continue
        hs_raw = row.get("headshots")
        out.append({
            "player": name,
            "team": row.get("clan_name"),
            "opponent": row.get("enemy_clan_name"),
            "kills": _int(row.get("kills")),
            "deaths": _int(row.get("death")),      # SINGULAR bo3 field
            "assists": _int(row.get("assists")),
            # A genuine gap (field absent or JSON-null) stays None so the
            # strict maps-1-2 sum DROPS it, same discipline kills already
            # gets -- but a REAL present 0 (a player can genuinely record 0
            # headshots on a played map) must still sum as 0, not be
            # conflated with the gap.
            "headshots": None if hs_raw is None else _int(hs_raw),
            "win": _opt_int(row.get("win")),
            "game_id": row.get("game_id"),
            "steam_profile_id": row.get("steam_profile_id"),
        })
    return out


# The exact normalized per-(player, map) row-key set join_match_players produces
# -- the shape realized_for_date (and, downstream, calib) is written against.
ROW_KEYS = {
    "player", "team", "opponent", "kills", "deaths", "assists", "headshots",
    "win", "game_id", "match_id", "date", "game_number", "rounds_count",
    "map_name", "tournament", "game_version", "bo_type",
}


def _is_played(game):
    """A map counts only if it was actually PLAYED. `status == "finished"` is the
    confirmed marker; the integer `2` and a present positive `rounds_count` are
    accepted as corroborating fallbacks (PROVISIONAL -- confirm the exact status
    vocabulary on the first live pull)."""
    status = game.get("status")
    if status in ("finished", 2):
        return True
    return bool(game.get("rounds_count"))


def join_match_players(match, players_by_game):
    """JOIN a parsed match-detail dict (`parse_match_detail` output) to a
    {game_id: [parsed player rows]} mapping -> normalized per-(player, map) rows
    (ROW_KEYS). Fail-soft to [] when `match` is None (e.g. a CS:GO match that
    `parse_match_detail` rejected).

    Only PLAYED maps with a resolvable 1-based `number` contribute rows (an
    unplayed map 2 simply produces no row, which is what makes maps-1-2 grading
    drop rather than guess). `date` is the match's ET calendar date."""
    if not match:
        return []
    date = _et_date(match.get("start_date"))
    rows = []
    for g in match.get("games", []):
        number = g.get("number")
        if number is None or not _is_played(g):
            continue
        gid = g.get("game_id")
        for p in players_by_game.get(gid, []):
            rows.append({
                "player": p["player"],
                "team": p.get("team"),
                "opponent": p.get("opponent"),
                "kills": p.get("kills"),
                "deaths": p.get("deaths"),
                "assists": p.get("assists"),
                "headshots": p.get("headshots"),
                "win": p.get("win"),
                "game_id": gid,
                "match_id": match.get("match_id"),
                "date": date,
                "game_number": number,
                "rounds_count": g.get("rounds_count"),
                "map_name": g.get("map_name"),
                "tournament": match.get("tournament_id"),
                "game_version": match.get("game_version"),
                "bo_type": match.get("bo_type"),
            })
    return rows


# ---------------------------------------------------------------------------
# Live fetchers (LOCAL-ONLY, UNTESTED -- bo3.gg is fetched only by hand on the
# user's residential machine; never run in CI/tests)
# ---------------------------------------------------------------------------


def _get(url):
    """LIVE: one bo3.gg GET -> parsed JSON. Lazy-imports requests (and injects
    truststore) so importing this module and running the pure parsers never
    touches the network. See the module docstring's TLS note."""
    import requests
    try:
        import truststore
        truststore.inject_into_ssl()
    except Exception:  # noqa: BLE001 - truststore is best-effort; fetch is local-only
        pass
    r = requests.get(url, headers=BO3_HEADERS, timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()


def fetch_match_list(offset=0, limit=50, status="finished",
                     discipline_id=CS_DISCIPLINE_ID):
    """LIVE (LOCAL-ONLY, UNTESTED): one page of `/matches`, newest first,
    optionally filtered to a status and discipline -> parse_match_list rows."""
    parts = [f"page%5Boffset%5D={int(offset)}", f"page%5Blimit%5D={int(limit)}",
             "sort=-start_date"]
    if status:
        parts.append(f"filter%5Bmatches.status%5D%5Bin%5D={status}")
    if discipline_id is not None:
        parts.append(f"filter%5Bmatches.discipline_id%5D%5Beq%5D={int(discipline_id)}")
    return parse_match_list(_get(f"{BO3_BASE}/matches?" + "&".join(parts)))


def fetch_match_detail(slug):
    """LIVE (LOCAL-ONLY, UNTESTED): `/matches/{slug}?with=games` ->
    parse_match_detail (None for a non-CS2 match)."""
    return parse_match_detail(_get(f"{BO3_BASE}/matches/{slug}?with=games"))


def fetch_players_stats(game_id):
    """LIVE (LOCAL-ONLY, UNTESTED): `/games/{game_id}/players_stats` ->
    parse_players_stats rows."""
    return parse_players_stats(_get(f"{BO3_BASE}/games/{game_id}/players_stats"))


def fetch_cs2_matches(since_date, page_limit=50, max_pages=40):
    """LIVE (LOCAL-ONLY, UNTESTED): walk the paginated `/matches` list newest
    first, and for each FINISHED CS2 (game_version==2) match on/after
    `since_date` (a 'YYYY-MM-DD' ET string), resolve maps 1 and 2 to their
    per-player stats and return the joined, normalized rows.

    The date window is enforced by walking `sort=-start_date` and STOPPING once a
    page's matches all predate `since_date` (server-side date filtering is
    PROVISIONAL -- see the module docstring), capped at `max_pages` as a
    belt-and-suspenders bound against an unbounded walk. Only maps 1 and 2 are
    fetched -- the projector prices nothing past map 2."""
    rows = []
    for page in range(max_pages):
        summaries = fetch_match_list(offset=page * page_limit, limit=page_limit)
        if not summaries:
            break
        page_dates = [_et_date(s.get("start_date")) for s in summaries]
        for s in summaries:
            if _opt_int(s.get("game_version")) != CS2_GAME_VERSION:
                continue
            if (_et_date(s.get("start_date")) or "") < since_date:
                continue
            detail = fetch_match_detail(s["slug"])
            if detail is None:   # not CS2 after all
                continue
            players_by_game = {}
            for g in detail.get("games", []):
                if g.get("number") in (1, 2) and _is_played(g):
                    players_by_game[g["game_id"]] = fetch_players_stats(g["game_id"])
                    time.sleep(0.25)   # be polite to a community API
            rows.extend(join_match_players(detail, players_by_game))
            time.sleep(0.25)
        # newest-first: once every match on a page predates the window, stop.
        if page_dates and all((d or "") < since_date for d in page_dates):
            break
        time.sleep(0.3)
    return rows


# ---------------------------------------------------------------------------
# Disk cache (fail-soft: any live-fetch failure falls back to the last cache,
# never crashes the pipeline -- same discipline as edge/data/lol.py)
# ---------------------------------------------------------------------------

_HERE = os.path.dirname(os.path.abspath(__file__))
# Repo-root-anchored, gitignored (/cache/ in .gitignore) -- same convention as
# edge/data/lol.py's cache dir.
CACHE_DIR = os.path.join(_HERE, "..", "..", "cache", "cs2")
_CACHE_PATH = os.path.join(CACHE_DIR, "matches.json")


def load_cached_matches():
    """Local disk cache read -> [] if no cache file exists yet (fresh checkout /
    first run) or the file is unreadable/corrupt. Never raises."""
    if not os.path.exists(_CACHE_PATH):
        return []
    try:
        with open(_CACHE_PATH, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return []


def save_cached_matches(rows):
    """Local disk cache write (best-effort -- a write failure is logged, not
    raised, so a read-only filesystem can't crash the pull)."""
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        with open(_CACHE_PATH, "w", encoding="utf-8") as fh:
            json.dump(rows, fh, indent=2, default=str)
    except OSError as exc:
        print(f"[cs2] cache write failed: {exc}")


def matches(since):
    """Orchestrate fetch -> normalize -> cache. LIVE (LOCAL-ONLY, UNTESTED): calls
    a real `fetch_*`, so this is never exercised in CI/tests -- but its fail-soft
    CONTRACT (fall back to the last cache on any fetch failure, log a gap, never
    raise) is the behavior the rest of the pipeline depends on. `since` is a
    'YYYY-MM-DD' ET date string."""
    try:
        rows = fetch_cs2_matches(since)
        save_cached_matches(rows)
        return rows
    except Exception as exc:  # noqa: BLE001 - fail-soft to cache, never crash the pipeline
        print(f"[cs2] live fetch failed: {exc} -- falling back to cache")
        return load_cached_matches()


# ---------------------------------------------------------------------------
# Grading resolution: per-player series resolution + maps-1-2 aggregation
# (mirrors edge/data/lol.py.realized_for_date; the maps-1-2 sum is STRICTER --
# it requires BOTH maps present, to honor the forfeit/unplayed-map-2 rule)
# ---------------------------------------------------------------------------


def _map_value(rows_for_match, key, game_number):
    """The `key` value on `game_number`, or None if that map is absent."""
    for r in rows_for_match:
        if r.get("game_number") == game_number and r.get(key) is not None:
            return float(r[key])
    return None


def _sum_all_maps(rows_for_match, key):
    """Loose sum of `key` over whatever maps are present (the full-series total).
    None only when no map carries the key."""
    vals = [r.get(key) for r in rows_for_match if r.get(key) is not None]
    return float(sum(vals)) if vals else None


def _sum_maps_strict(rows_for_match, key, required):
    """STRICT sum of `key` over exactly the `required` game numbers: returns the
    sum ONLY if EVERY required map is present with a non-None value, else None.
    This is what makes a match that never reached map 2 DROP its maps-1-2 total
    (forfeit/retirement/Bo1) rather than silently grade it as just map 1 -- the
    key difference from LoL's looser _sum_maps, per the CS2 forfeit rule."""
    vals = {}
    for r in rows_for_match:
        gn = r.get("game_number")
        if gn in required and r.get(key) is not None:
            vals[gn] = float(r[key])
    if any(gn not in vals for gn in required):
        return None
    return float(sum(vals[gn] for gn in required))


def realized_for_date(date, rows=None, hints=None):
    """Resolve, per player, THE series playing on ET calendar date `date`, and
    pre-aggregate its maps -> {player_lower: {kills, headshots, kills_map_1,
    headshots_map_1, kills_maps_1_2, headshots_maps_1_2}}. This is what feeds
    calib's `stats_by_date`; `calib.REALIZED['cs2']` extractors just read these
    keys (the match/map resolution can't live in the extractor -- board props
    carry no match id -- so it happens here, upstream, exactly like LoL).

    `rows` is the normalized per-(player, map) row list (join_match_players /
    edge.data.cs2.matches() output) -- PASSED IN so this function is pure and
    testable; a live caller passes `matches(...)`'s result (not fetched here, to
    keep this function network-free).

    maps-1-2 keys use a STRICT sum requiring BOTH maps 1 and 2 to be present:
    a match that never reached map 2 (forfeit/retirement/Bo1) yields None for
    those keys (DROP, never guess); map 1 alone stays gradeable for Kills (Map 1).

    DOUBLE-SERIES-SAME-DAY: if a player appears under TWO OR MORE distinct
    match_ids on `date`, that's ambiguous (which series does a board prop's
    (date, player) key refer to?). `hints` (optional) may carry
    {player_lower: {"opponent": ...}} to disambiguate by opponent; without a hint
    that resolves to exactly one match, the player is DROPPED and a gap logged.
    Identical discipline to edge/data/lol.py.
    """
    rows = rows or []
    hints = hints or {}

    by_player = {}
    for r in rows:
        if r.get("date") != date:
            continue
        by_player.setdefault(str(r["player"]).lower().strip(), {}).setdefault(
            r.get("match_id"), []).append(r)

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
                print(f"[cs2] realized_for_date({date}): dropping {player_lower!r} "
                      f"-- {len(match_ids)} distinct series on this date, "
                      f"undisambiguated")
                continue
            match_ids = [resolved]

        match_rows = by_match[match_ids[0]]
        out[player_lower] = {
            "kills": _sum_all_maps(match_rows, "kills"),
            "headshots": _sum_all_maps(match_rows, "headshots"),
            "kills_map_1": _map_value(match_rows, "kills", 1),
            "headshots_map_1": _map_value(match_rows, "headshots", 1),
            "kills_maps_1_2": _sum_maps_strict(match_rows, "kills", {1, 2}),
            "headshots_maps_1_2": _sum_maps_strict(match_rows, "headshots", {1, 2}),
        }
    return out
