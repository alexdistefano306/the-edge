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

# ESPN stat rows are aligned to statistics[0]["keys"]; these are the ESPN keys
# for the four base counting stats the WNBA prop map needs.
_KEY_POINTS = "points"
_KEY_REBOUNDS = "rebounds"
_KEY_ASSISTS = "assists"
_KEY_THREES = "threePointFieldGoalsMade-threePointFieldGoalsAttempted"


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


# ---- pure parser (fixture-tested) -----------------------------------------


def parse_boxscore_stats(payload):
    """ESPN summary payload -> {player_lower: {points, rebounds, assists, threes}}
    across both team blocks. threes = 3-pointers MADE (the '3PT' column is
    'made-attempted', so we split off the made count). DNP players (didNotPlay or
    empty stats) are DROPPED -- grading a scratch as 0 would bias c."""
    out = {}
    for block in ((payload.get("boxscore") or {}).get("players") or []):
        table = (block.get("statistics") or [{}])[0] or {}
        idx = {k: i for i, k in enumerate(table.get("keys") or [])}
        i_pts, i_reb = idx.get(_KEY_POINTS), idx.get(_KEY_REBOUNDS)
        i_ast, i_3pm = idx.get(_KEY_ASSISTS), idx.get(_KEY_THREES)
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
                         "threes": _made(row, i_3pm)}
    return out


def final_game_ids(scoreboard):
    """Scoreboard payload -> list of event ids whose status is completed (final)."""
    ids = []
    for ev in scoreboard.get("events") or []:
        comp = (ev.get("competitions") or [{}])[0] or {}
        status = ((comp.get("status") or ev.get("status") or {}).get("type") or {})
        if status.get("completed") and ev.get("id"):
            ids.append(ev["id"])
    return ids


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
