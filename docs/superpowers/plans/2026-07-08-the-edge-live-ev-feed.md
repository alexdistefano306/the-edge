# The Edge — Live EV Feed (Program §C) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A local game-night engine (`python -m edge.live_run_cli`) that polls Underdog's live lines + the book scrapers on a ~12s tick, reuses Feed 2's devig engine to open/expire live edge alerts (+4.0 pt threshold) with GUMBO game-state context, archives everything to SQLite, and serves a Live workspace in the locally-run dashboard — every logged bet tagged `Feed = live-ev`.

**Architecture:** Everything reuses what exists: `edge/ev.py` for devig/consensus/join (verbatim), the book scrapers from Feed 2, `edge/data/http.get` from the scraper-unblock plan, the Live workspace shell from the redesign. New parts are pure and small: a live-line filter on the Underdog parser (behavior-preserving refactor), a GUMBO live-feed parser, an alert-lifecycle module, a SQLite archive module, the polling CLI, and a file-reading `/api/live` + `LiveBoard` component. No cloud writes on the fast clock — the deployed site keeps showing the offline state.

**Tech Stack:** Python 3.12 stdlib (`sqlite3`) + requests/curl_cffi · MLB StatsAPI GUMBO (`/api/v1.1/game/{pk}/feed/live`) · TypeScript 5.5 / Next.js 14 / Vitest.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-07-06-the-edge-three-feed-program-design.md` §C (+ §C3's honest expectations — they're the point).
- **Prerequisites, in order:** the scraper-unblock plan (provides `edge.data.http`) and the dashboard-redesign plan (provides the Live workspace + `LiveOffline`, which Task 7 replaces) must be merged first.
- **Free-only; local-only fast clock.** The engine runs on the user's PC during game hours; it writes `live_board.json` + `live/YYYY-MM-DD.db` at the repo root; NOTHING live is pushed to Blob/cloud. The deployed site always shows the offline state.
- **Manual execution only.** The system surfaces alerts; the user's thumb places bets in the app. A log action records to the Bets table with `feed: "live-ev"` — it never places anything.
- Live alert threshold `LIVE_HIGHLIGHT = 0.04` (+4.0 pts — live holds are fatter than pregame; tunable constant). Exact line match required, same as Feed 2.
- **Empirical discovery honesty (Tasks 1, 4):** Underdog's live-entry flagging and the books' in-play payloads are verified against real responses during a live game window. Adjust parser + fixture together to the real shape; if live entries can't be identified, stop and report — do NOT guess a flag key into production.
- All Python archives are append-only; the SQLite file is the evaluation record (spec: no conclusions before 50 settled `live-ev` slips AND archive-confirmed alert validity).
- Commands from repo root; Windows shell. Tests: `python -m pytest tests/ -q` · `cd dashboard` + `npx vitest run` + `npx tsc --noEmit`. Conventional commits, no `Co-Authored-By`.
- PR-1 = Tasks 1–5 (branch `feat/live-engine`), PR-2 = Tasks 6–7 (branch `feat/live-board`), Task 8 = verify + deploy + first live night.
- Ignore rules: add `live_board.json` and `live/` to `.gitignore` in Task 4's commit.

---

### Task 1: Underdog live-line parsing (behavior-preserving refactor + live filter)

**Files:**
- Modify: `edge/data/underdog.py`
- Test: `tests/data/test_underdog.py` (append)

**Interfaces:**
- Produces: `parse_live_lines(payload) -> list[prop]` — same normalized prop shape as `parse_over_unders` (player/prop_type/line/platform/team/opponent/odds) but ONLY entries flagged live, each with `"live": True` added. `fetch_live_board() -> list[prop]` (same endpoint; live entries ride the same v5 payload).
- Refactor rule: `parse_over_unders(payload)` behavior must not change — all existing tests in `tests/data/test_underdog.py` keep passing untouched. Internally both parsers share one `_props(payload, keep)` walker; live detection = `_is_live(line, ou)` checking, tolerantly, `line["live"]`, `ou["live"]`, or `ou["live_event"]` truthiness (the real key is confirmed in Task 8's live-window probe and this predicate narrowed to it).

- [ ] **Step 1: Branch + failing tests**

```bash
git checkout main
git pull
git checkout -b feat/live-engine
```

Append to `tests/data/test_underdog.py` (reuse the file's existing payload fixture helper; extend it so one line carries a live flag — the snippet below builds a minimal standalone payload if no helper fits):

```python
from edge.data.underdog import parse_live_lines, parse_over_unders


def _live_payload():
    return {
        "players": [{"id": "p1", "sport_id": "MLB", "first_name": "Kevin", "last_name": "Gausman"},
                    {"id": "p2", "sport_id": "MLB", "first_name": "Riley", "last_name": "Greene"}],
        "appearances": [{"id": "a1", "player_id": "p1", "match_id": 9, "team_id": "t1"},
                        {"id": "a2", "player_id": "p2", "match_id": 9, "team_id": "t2"}],
        "games": [{"id": 9, "matchup_text": "TOR @ DET", "home_team_id": "t2", "away_team_id": "t1"}],
        "over_under_lines": [
            {"stat_value": 7.5, "over_under": {"category": "player_prop", "live": True,
                "appearance_stat": {"appearance_id": "a1", "display_stat": "Strikeouts"}},
             "options": [{"choice": "higher", "american_price": -110, "payout_multiplier": 1.0},
                         {"choice": "lower", "american_price": -120, "payout_multiplier": 1.0}]},
            {"stat_value": 1.5, "over_under": {"category": "player_prop",
                "appearance_stat": {"appearance_id": "a2", "display_stat": "Total Bases"}},
             "options": [{"choice": "higher", "american_price": -130, "payout_multiplier": 1.0}]},
        ],
    }


def test_parse_live_lines_keeps_only_live_flagged_entries():
    live = parse_live_lines(_live_payload())
    assert len(live) == 1
    assert live[0]["player"] == "Kevin Gausman"
    assert live[0]["line"] == 7.5
    assert live[0]["live"] is True
    assert live[0]["odds"]["over"]["american"] == -110


def test_parse_over_unders_still_returns_everything_without_live_marker():
    allp = parse_over_unders(_live_payload())
    assert len(allp) == 2
    assert all("live" not in p for p in allp)
```

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/data/test_underdog.py -q` — new tests FAIL (`parse_live_lines` missing); existing tests still pass.

- [ ] **Step 3: Refactor + implement in `edge/data/underdog.py`**

Rename the body of `parse_over_unders` to a private walker with a `keep` predicate, then define both public parsers over it (the walker body is the CURRENT `parse_over_unders` loop verbatim, with two marked insertions):

```python
def _is_live(line, ou):
    """Live-entry detection. Tolerant across the key spellings seen in UD payloads;
    narrowed to the confirmed key after the first real live-window probe (Task 8)."""
    return bool(line.get("live") or ou.get("live") or ou.get("live_event"))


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


def fetch_live_board():
    from edge.data import http
    r = http.get(API_V5, headers=HEADERS, timeout=25)
    r.raise_for_status()
    return parse_live_lines(r.json())
```

(Keep the existing `fetch_board()` untouched on plain `requests` — it works.)

- [ ] **Step 4: Run + commit**

Run: `python -m pytest tests/data/test_underdog.py -q` — ALL PASS (old + new).

```bash
git add edge/data/underdog.py tests/data/test_underdog.py
git commit -m "feat(live): Underdog live-line parser (behavior-preserving walker refactor)"
```

---

### Task 2: GUMBO live-feed parser

**Files:**
- Modify: `edge/data/mlb.py` (append)
- Test: `tests/data/test_mlb.py` (append)

**Interfaces:**
- Produces: `parse_live_state(feed) -> dict` — `{game_pk, abstract_state, inning, half, outs, batter, pitcher, pitcher_pitch_count, player_stats}` where `player_stats` maps **lowercased full name** → `{"strikeOuts": int, "hits": int, "totalBases": int, "numberOfPitches": int|None}` merged from both teams' boxscores (pitching Ks for pitchers, batting for hitters — pitcher strikeOuts come from the pitching stat line); `fetch_live_feed(game_pk) -> dict` (GET `https://statsapi.mlb.com/api/v1.1/game/{game_pk}/feed/live`).
- Name-keyed (not id-keyed) because the join target is DFS prop rows, which carry names — same matching convention as everywhere else (`pick_key` uses names).

- [ ] **Step 1: Write the failing tests** (append to `tests/data/test_mlb.py`)

```python
from edge.data.mlb import parse_live_state

GUMBO = {"gamePk": 777, "gameData": {"status": {"abstractGameState": "Live"}},
 "liveData": {
   "linescore": {"currentInning": 6, "inningHalf": "Bottom", "outs": 2},
   "plays": {"currentPlay": {"matchup": {
       "batter": {"id": 2, "fullName": "Riley Greene"},
       "pitcher": {"id": 1, "fullName": "Kevin Gausman"}}}},
   "boxscore": {"teams": {
     "away": {"players": {"ID1": {"person": {"fullName": "Kevin Gausman"},
                                  "stats": {"pitching": {"strikeOuts": 7, "numberOfPitches": 82}}}}},
     "home": {"players": {"ID2": {"person": {"fullName": "Riley Greene"},
                                  "stats": {"batting": {"hits": 2, "totalBases": 5}}}}},
   }},
 }}


def test_parse_live_state_reads_situation_and_matchup():
    s = parse_live_state(GUMBO)
    assert s["game_pk"] == 777 and s["abstract_state"] == "Live"
    assert (s["inning"], s["half"], s["outs"]) == (6, "Bottom", 2)
    assert s["batter"] == "Riley Greene" and s["pitcher"] == "Kevin Gausman"
    assert s["pitcher_pitch_count"] == 82


def test_parse_live_state_player_stats_keyed_by_lower_name():
    stats = parse_live_state(GUMBO)["player_stats"]
    assert stats["kevin gausman"]["strikeOuts"] == 7
    assert stats["riley greene"]["hits"] == 2
    assert stats["riley greene"]["totalBases"] == 5


def test_parse_live_state_tolerates_empty():
    s = parse_live_state({})
    assert s["player_stats"] == {} and s["inning"] is None
```

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/data/test_mlb.py -q` — FAIL (import).

- [ ] **Step 3: Implement in `edge/data/mlb.py`** (append)

```python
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


def fetch_live_feed(game_pk):
    r = requests.get(LIVE_FEED_URL.format(game_pk=game_pk), timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()
```

- [ ] **Step 4: Run + commit**

Run: `python -m pytest tests/data/test_mlb.py -q` — ALL PASS.

```bash
git add edge/data/mlb.py tests/data/test_mlb.py
git commit -m "feat(live): GUMBO live-feed parser — situation, matchup, per-player pace"
```

---

### Task 3: Alert lifecycle (pure) — `edge/livefeed.py`

**Files:**
- Create: `edge/livefeed.py` (NOT `edge/live.py` — that module exists and holds the projector)
- Test: `tests/test_livefeed.py`

**Interfaces:**
- Consumes: EV rows as produced by `edge.ev.ev_rows` (`{player, prop_type, line, side, dfs_breakeven, consensus_p, market_edge, books, line_match, ...}`); live state from Task 2.
- Produces: `LIVE_HIGHLIGHT = 0.04`; `alert_key(row) -> str` (`player|prop|line|side` lowered); `update_alerts(open_alerts: dict, rows: list, now: str) -> (open_alerts, opened, closed)` — opens on `line_match and market_edge >= LIVE_HIGHLIGHT`, updates prices in place, closes (stamped `closed_at`) anything no longer qualifying; `context_line(row, live_state) -> str | None` — e.g. `"Ks 7 · 82 pitches · Bot 6, 2 out"` for a Strikeouts prop, `"H 2 · TB 5 · Bot 6, 2 out"` for hitter props, None when the player isn't in any live boxscore.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_livefeed.py`:

```python
from edge.livefeed import LIVE_HIGHLIGHT, alert_key, update_alerts, context_line


def _row(edge=0.05, player="Kevin Gausman", prop="Strikeouts", line=7.5, side="over"):
    return {"player": player, "prop_type": prop, "line": line, "side": side,
            "dfs_platform": "Underdog", "dfs_breakeven": 0.5345,
            "consensus_p": 0.5345 + edge, "market_edge": edge,
            "books": ["pinnacle"], "line_match": True, "book_line": line}


def test_opens_at_threshold_updates_and_closes():
    alerts, opened, closed = update_alerts({}, [_row(0.05)], "t1")
    assert len(opened) == 1 and closed == []
    k = alert_key(_row())
    assert alerts[k]["opened_at"] == "t1" and alerts[k]["market_edge"] == 0.05

    alerts, opened, closed = update_alerts(alerts, [_row(0.06)], "t2")
    assert opened == [] and closed == []
    assert alerts[k]["market_edge"] == 0.06          # updated in place
    assert alerts[k]["opened_at"] == "t1"            # opening time preserved

    alerts, opened, closed = update_alerts(alerts, [_row(0.01)], "t3")
    assert alerts == {} and len(closed) == 1
    assert closed[0]["closed_at"] == "t3"


def test_below_threshold_never_opens():
    alerts, opened, _ = update_alerts({}, [_row(LIVE_HIGHLIGHT - 0.001)], "t1")
    assert alerts == {} and opened == []


def test_disappeared_row_closes():
    alerts, _, _ = update_alerts({}, [_row(0.05)], "t1")
    alerts, _, closed = update_alerts(alerts, [], "t2")
    assert alerts == {} and len(closed) == 1


LIVE_STATE = {"inning": 6, "half": "Bottom", "outs": 2,
              "player_stats": {"kevin gausman": {"strikeOuts": 7, "hits": 0, "totalBases": 0,
                                                 "numberOfPitches": 82}}}


def test_context_line_pitcher_and_missing_player():
    assert context_line(_row(), LIVE_STATE) == "Ks 7 · 82 pitches · Bot 6, 2 out"
    assert context_line(_row(player="Nobody"), LIVE_STATE) is None
```

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/test_livefeed.py -q` — FAIL (module missing).

- [ ] **Step 3: Implement `edge/livefeed.py`**

```python
"""Live-alert lifecycle (pure). An alert opens when a live UD line's market edge
clears LIVE_HIGHLIGHT with an exact line match, updates in place while it lasts,
and closes the moment it stops qualifying — expired alerts are archive material,
never display material. Fatter live holds justify the higher bar vs pregame."""

LIVE_HIGHLIGHT = 0.04   # +4.0 pts; pregame's bar is +3.0 (edge/ev.py HIGHLIGHT_EDGE)


def alert_key(row):
    return "|".join([str(row["player"]).lower().strip(), str(row["prop_type"]).lower().strip(),
                     str(row["line"]), str(row["side"])])


def update_alerts(open_alerts, rows, now):
    """(current open alerts keyed by alert_key, this tick's ev rows, timestamp) ->
    (next open alerts, newly opened list, newly closed list)."""
    qualifying = {alert_key(r): r for r in rows
                  if r.get("line_match") and (r.get("market_edge") or 0) >= LIVE_HIGHLIGHT}
    nxt, opened, closed = {}, [], []
    for k, r in qualifying.items():
        if k in open_alerts:
            keep = dict(open_alerts[k])
            keep.update(r)                       # refresh prices/edge
            nxt[k] = keep
        else:
            fresh = dict(r)
            fresh["opened_at"] = now
            nxt[k] = fresh
            opened.append(fresh)
    for k, a in open_alerts.items():
        if k not in qualifying:
            dead = dict(a)
            dead["closed_at"] = now
            closed.append(dead)
    return nxt, opened, closed


_SITCH = {"Top": "Top", "Bottom": "Bot"}


def context_line(row, live_state):
    """One glanceable line of game context for an alert, or None if the player
    isn't in any live boxscore yet."""
    stats = (live_state.get("player_stats") or {}).get(str(row["player"]).lower().strip())
    if not stats:
        return None
    if row["prop_type"] == "Strikeouts":
        bits = [f"Ks {stats.get('strikeOuts', 0)}"]
        if stats.get("numberOfPitches") is not None:
            bits.append(f"{stats['numberOfPitches']} pitches")
    else:
        bits = [f"H {stats.get('hits', 0)}", f"TB {stats.get('totalBases', 0)}"]
    half = _SITCH.get(str(live_state.get("half")), str(live_state.get("half") or ""))
    if live_state.get("inning") is not None:
        bits.append(f"{half} {live_state['inning']}, {live_state.get('outs', 0)} out")
    return " · ".join(bits)
```

- [ ] **Step 4: Run + commit**

Run: `python -m pytest tests/test_livefeed.py -q` — ALL PASS.

```bash
git add edge/livefeed.py tests/test_livefeed.py
git commit -m "feat(live): pure alert lifecycle + game-context lines"
```

---

### Task 4: SQLite archive — `edge/livestore.py`

**Files:**
- Create: `edge/livestore.py`
- Modify: `.gitignore` (add `live_board.json` and `live/`)
- Test: `tests/test_livestore.py`

**Interfaces:**
- Produces: `open_store(path) -> sqlite3.Connection` (creates schema, WAL mode); `log_snapshot(conn, ts, kind, payload_dict)`; `log_alert_open(conn, alert)`; `log_alert_close(conn, alert)`; `night_summary(conn) -> {"snapshots": int, "alerts_opened": int, "alerts_closed": int}`. Schema: `snapshots(ts TEXT, kind TEXT, payload TEXT)` and `alerts(akey TEXT, opened_at TEXT, closed_at TEXT, player TEXT, prop_type TEXT, line REAL, side TEXT, consensus_p REAL, breakeven REAL, edge REAL, context TEXT)`.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_livestore.py`:

```python
import json

from edge.livestore import open_store, log_snapshot, log_alert_open, log_alert_close, night_summary


def _alert(**kw):
    a = {"player": "Kevin Gausman", "prop_type": "Strikeouts", "line": 7.5, "side": "over",
         "consensus_p": 0.58, "dfs_breakeven": 0.5345, "market_edge": 0.046,
         "opened_at": "t1", "context": "Ks 7"}
    a.update(kw)
    return a


def test_snapshots_and_alerts_round_trip():
    conn = open_store(":memory:")
    log_snapshot(conn, "t1", "ud_live", {"props": 3})
    log_alert_open(conn, _alert())
    log_alert_close(conn, _alert(closed_at="t2"))
    s = night_summary(conn)
    assert s == {"snapshots": 1, "alerts_opened": 1, "alerts_closed": 1}
    row = conn.execute("SELECT kind, payload FROM snapshots").fetchone()
    assert row[0] == "ud_live" and json.loads(row[1]) == {"props": 3}
    closed = conn.execute("SELECT closed_at FROM alerts WHERE closed_at IS NOT NULL").fetchone()
    assert closed[0] == "t2"
```

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/test_livestore.py -q` — FAIL (module missing).

- [ ] **Step 3: Implement `edge/livestore.py`**

```python
"""Append-only SQLite archive for live nights — the evaluation record. Every poll
snapshot and every alert open/close lands here, so live-feed CLV and alert hit
rates are computable later for every alert ever shown, bet or not."""
import json
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshots (ts TEXT, kind TEXT, payload TEXT);
CREATE TABLE IF NOT EXISTS alerts (
  akey TEXT, opened_at TEXT, closed_at TEXT,
  player TEXT, prop_type TEXT, line REAL, side TEXT,
  consensus_p REAL, breakeven REAL, edge REAL, context TEXT
);
"""


def open_store(path):
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    return conn


def log_snapshot(conn, ts, kind, payload_dict):
    conn.execute("INSERT INTO snapshots VALUES (?, ?, ?)", (ts, kind, json.dumps(payload_dict)))
    conn.commit()


def _alert_row(a, closed_at=None):
    key = f"{str(a['player']).lower()}|{str(a['prop_type']).lower()}|{a['line']}|{a['side']}"
    return (key, a.get("opened_at"), closed_at, a["player"], a["prop_type"], a["line"], a["side"],
            a.get("consensus_p"), a.get("dfs_breakeven"), a.get("market_edge"), a.get("context"))


def log_alert_open(conn, alert):
    conn.execute("INSERT INTO alerts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", _alert_row(alert))
    conn.commit()


def log_alert_close(conn, alert):
    conn.execute("INSERT INTO alerts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                 _alert_row(alert, closed_at=alert.get("closed_at")))
    conn.commit()


def night_summary(conn):
    q = lambda sql: conn.execute(sql).fetchone()[0]
    return {"snapshots": q("SELECT COUNT(*) FROM snapshots"),
            "alerts_opened": q("SELECT COUNT(*) FROM alerts WHERE closed_at IS NULL"),
            "alerts_closed": q("SELECT COUNT(*) FROM alerts WHERE closed_at IS NOT NULL")}
```

Append to `.gitignore`:

```
live_board.json
live/
```

- [ ] **Step 4: Run + commit**

Run: `python -m pytest tests/test_livestore.py -q` — ALL PASS.

```bash
git add edge/livestore.py tests/test_livestore.py .gitignore
git commit -m "feat(live): append-only SQLite night archive"
```

---

### Task 5: The engine — `edge/live_run_cli.py`; open PR-1

**Files:**
- Create: `edge/live_run_cli.py`
- Test: none new (network/loop shell; all logic is Tasks 1–4 + reused `edge/ev.py`)

**Interfaces:**
- Consumes: `fetch_live_board` (Task 1), `fetch_live_feed`/`parse_live_state`/`fetch_schedule`/`find_game_pk` (mlb.py), `consensus`/`ev_rows` (edge/ev.py), `update_alerts`/`context_line` (Task 3), `livestore` (Task 4), book fetchers (dk/pinnacle/fanduel), `zoneinfo` ET dates.
- Produces: `live_board.json` at repo root every tick: `{generated_at, tick_seconds, sources: {...ok/error...}, games: [live_state...], alerts: [open alerts w/ context], closed_recent: [last 10 closed], summary: night_summary}`.

- [ ] **Step 1: Implement `edge/live_run_cli.py`**

```python
"""Feed 3 (Live EV) engine — runs on YOUR machine on game nights. Ctrl+C to stop.

Run:  python -m edge.live_run_cli

Every ~12s: pull Underdog's LIVE lines + the book scrapers, devig to consensus
(edge/ev.py, verbatim), open/refresh/expire alerts at +4.0 pts, attach GUMBO game
context, write live_board.json (read by the locally-running dashboard) and the
append-only live/YYYY-MM-DD.db archive. Books are polled every other tick — their
lines move slower than UD's and it halves the request volume. Everything is
fail-soft: a dead source is a red chip in the board, never a crash."""
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from edge.data.underdog import fetch_live_board
from edge.data.dk import fetch_dk_props
from edge.data.pinnacle import fetch_pinnacle_props
from edge.data.fanduel import fetch_fd_props
from edge.data.mlb import fetch_schedule, fetch_live_feed, parse_live_state
from edge.ev import consensus, ev_rows   # Feed 2's devig engine, reused verbatim
from edge.livefeed import update_alerts, context_line
from edge.livestore import open_store, log_snapshot, log_alert_open, log_alert_close, night_summary
from edge.sources import dedupe_props

TICK_SECONDS = 12


def _now():
    return datetime.now(timezone.utc).isoformat()


def _et_today():
    return datetime.now(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")


def _pull(name, fn, health):
    try:
        out = fn()
        health[name] = {"ok": True, "at": _now()}
        return out
    except Exception as e:
        health[name] = {"ok": False, "error": str(e)[:200], "at": _now()}
        return []


def _live_game_pks(schedule):
    pks = []
    for date in schedule.get("dates", []):
        for g in date.get("games", []):
            if (g.get("status") or {}).get("abstractGameState") == "Live":
                pks.append(g.get("gamePk"))
    return pks


def main():
    today = _et_today()
    Path("live").mkdir(exist_ok=True)
    conn = open_store(f"live/{today}.db")
    alerts, tick, book_rows = {}, 0, []
    print(f"live engine up — {today}, tick {TICK_SECONDS}s. Ctrl+C to stop.")
    try:
        while True:
            t0 = time.monotonic()
            health = {}
            ud_live = _pull("underdog_live", fetch_live_board, health)
            if tick % 2 == 0:   # books every other tick — they move slower than UD
                rows = []
                rows += _pull("dk", fetch_dk_props, health)
                rows += _pull("pinnacle", fetch_pinnacle_props, health)
                rows += _pull("fanduel", fetch_fd_props, health)
                if rows:
                    book_rows = rows
            games = []
            try:
                for pk in _live_game_pks(fetch_schedule(today)):
                    games.append(parse_live_state(fetch_live_feed(pk)))
                health["gumbo"] = {"ok": True, "at": _now()}
            except Exception as e:
                health["gumbo"] = {"ok": False, "error": str(e)[:200], "at": _now()}

            market = consensus(book_rows)
            rows, _unmatched = ev_rows(dedupe_props(ud_live), market)
            merged_state = {"player_stats": {}}
            for g in games:
                merged_state["player_stats"].update(g.get("player_stats", {}))
                merged_state.update({k: g.get(k) for k in ("inning", "half", "outs")})
            alerts, opened, closed = update_alerts(alerts, rows, _now())
            for a in alerts.values():
                a["context"] = context_line(a, merged_state)
            for a in opened:
                log_alert_open(conn, a)
                print(f"ALERT  {a['player']} {a['prop_type']} {a['side']} {a['line']} "
                      f"+{a['market_edge'] * 100:.1f} pts  {a.get('context') or ''}")
            for a in closed:
                log_alert_close(conn, a)
            log_snapshot(conn, _now(), "tick",
                         {"ud_live": len(ud_live), "book_rows": len(book_rows),
                          "alerts": len(alerts), "games": len(games)})

            board = {"generated_at": _now(), "tick_seconds": TICK_SECONDS, "sources": health,
                     "games": games, "alerts": sorted(alerts.values(),
                                                      key=lambda a: a["opened_at"], reverse=True),
                     "closed_recent": closed[-10:], "summary": night_summary(conn)}
            Path("live_board.json").write_text(json.dumps(board), encoding="utf-8")

            tick += 1
            time.sleep(max(1.0, TICK_SECONDS - (time.monotonic() - t0)))
    except KeyboardInterrupt:
        print("\nstopped.", night_summary(conn))


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Dry smoke (works even with zero live games — daytime OK)**

Run: `python -m edge.live_run_cli` for ~30 seconds, then Ctrl+C.
Expected: tick lines write `live_board.json` (check it exists and parses: `python -c "import json; print(json.load(open('live_board.json'))['summary'])"`), `live/<today>.db` exists, no crash with zero live games / dead books. Run `python -m pytest tests/ -q` — clean. Delete the local artifacts (`rm live_board.json; rm -rf live/`) — they're gitignored but keep the tree tidy.

- [ ] **Step 3: Commit + open PR-1**

```bash
git add edge/live_run_cli.py
git commit -m "feat(live): game-night engine — 12s tick, alerts, GUMBO context, night archive"
git push -u origin feat/live-engine
gh pr create --title "feat: Live EV engine (Feed 3, local game-night robot)" --body "Program §C per docs/superpowers/specs/2026-07-06-the-edge-three-feed-program-design.md: UD live lines + book consensus through the Feed-2 devig engine, +4.0pt alert lifecycle, GUMBO context, SQLite night archives, live_board.json for the local dashboard. UD live-flag key to be confirmed in the first live window (predicate is tolerant until then)."
```

After review: `gh pr merge --merge`.

---

### Task 6: `/api/live` + `LiveBoard` component (PR-2)

**Files:**
- Create: `dashboard/app/api/live/route.ts`
- Create: `dashboard/components/LiveBoard.tsx`
- Modify: `dashboard/components/DashboardShell.tsx` (swap `LiveOffline` → `LiveBoard`)
- Test: `dashboard/__tests__/liveBoard.test.ts`

**Interfaces:**
- Produces: `GET /api/live` → `{ board: LiveBoardData | null }` (null when `../live_board.json` doesn't exist or is stale >60s — the deployed site and idle local site both show offline); `lib` logic stays inside the route + a pure `isFresh(generatedAt: string, now: string): boolean` exported from `dashboard/lib/liveBoard.ts` for testability; `LiveBoard` renders offline state itself (keep `LiveOffline` as its empty state — import and reuse, don't delete).

- [ ] **Step 1: Branch + failing test**

```bash
git checkout main
git pull
git checkout -b feat/live-board
```

Create `dashboard/lib/liveBoard.ts` types + freshness first, test-driven. Test `dashboard/__tests__/liveBoard.test.ts`:

```ts
import { describe, it, expect } from "vitest";
import { isFresh } from "@/lib/liveBoard";

describe("live board freshness", () => {
  it("fresh within 60s, stale after", () => {
    expect(isFresh("2026-07-08T22:00:00Z", "2026-07-08T22:00:45Z")).toBe(true);
    expect(isFresh("2026-07-08T22:00:00Z", "2026-07-08T22:01:30Z")).toBe(false);
    expect(isFresh("junk", "2026-07-08T22:00:00Z")).toBe(false);
  });
});
```

Run: `cd dashboard` then `npx vitest run __tests__/liveBoard.test.ts` — FAIL (module missing).

- [ ] **Step 2: Implement `dashboard/lib/liveBoard.ts`**

```ts
// Feed 3's local board. The engine rewrites live_board.json every ~12s; anything
// older than 60s means the engine stopped — show offline, not zombie data.
export interface LiveAlert {
  player: string; prop_type: string; line: number; side: string;
  consensus_p: number | null; dfs_breakeven: number | null; market_edge: number | null;
  books: string[]; opened_at: string; closed_at?: string; context?: string | null;
}
export interface LiveGame {
  game_pk: number | null; inning: number | null; half: string | null; outs: number | null;
  batter: string | null; pitcher: string | null; pitcher_pitch_count: number | null;
}
export interface LiveBoardData {
  generated_at: string; tick_seconds: number;
  sources: Record<string, { ok: boolean; error?: string; at: string }>;
  games: LiveGame[]; alerts: LiveAlert[]; closed_recent: LiveAlert[];
  summary: { snapshots: number; alerts_opened: number; alerts_closed: number };
}

export function isFresh(generatedAt: string, now: string, maxMs = 60_000): boolean {
  const age = new Date(now).getTime() - new Date(generatedAt).getTime();
  return !Number.isNaN(age) && age >= 0 && age <= maxMs;
}
```

Run: `npx vitest run __tests__/liveBoard.test.ts` — ALL PASS.

- [ ] **Step 3: Implement `dashboard/app/api/live/route.ts`**

```ts
import { NextResponse } from "next/server";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { isFresh, type LiveBoardData } from "@/lib/liveBoard";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

// The engine writes live_board.json at the REPO root; next dev/start runs in
// dashboard/. On Vercel the file never exists -> permanent offline state.
const BOARD_PATH = path.resolve(process.cwd(), "..", "live_board.json");

export async function GET() {
  try {
    const raw = await readFile(BOARD_PATH, "utf-8");
    const board = JSON.parse(raw) as LiveBoardData;
    if (!isFresh(board.generated_at, new Date().toISOString())) {
      return NextResponse.json({ board: null, reason: "stale" });
    }
    return NextResponse.json({ board });
  } catch {
    return NextResponse.json({ board: null });
  }
}
```

- [ ] **Step 4: Implement `dashboard/components/LiveBoard.tsx`**

```tsx
"use client";
import { useEffect, useRef, useState } from "react";
import type { LiveBoardData, LiveAlert } from "@/lib/liveBoard";
import { fmtPct } from "@/lib/format";
import { LiveOffline } from "./LiveOffline";

const akey = (a: LiveAlert) => `${a.player}|${a.prop_type}|${a.line}|${a.side}`;

export function LiveBoard() {
  const [board, setBoard] = useState<LiveBoardData | null>(null);
  const [notify, setNotify] = useState(false);
  const seen = useRef<Set<string>>(new Set());

  useEffect(() => {
    let stop = false;
    const poll = async () => {
      try {
        const j = await (await fetch("/api/live", { cache: "no-store" })).json();
        if (!stop) setBoard(j.board ?? null);
      } catch { if (!stop) setBoard(null); }
    };
    void poll();
    const t = setInterval(poll, 5_000);
    return () => { stop = true; clearInterval(t); };
  }, []);

  useEffect(() => {
    if (!board || !notify || typeof Notification === "undefined") return;
    for (const a of board.alerts) {
      const k = akey(a);
      if (!seen.current.has(k)) {
        seen.current.add(k);
        if (Notification.permission === "granted") {
          new Notification(`Live EV: ${a.player} ${a.prop_type} ${a.side} ${a.line}`,
            { body: `+${((a.market_edge ?? 0) * 100).toFixed(1)} pts · ${a.context ?? ""}` });
        }
      }
    }
  }, [board, notify]);

  if (!board) return <LiveOffline />;

  const ageS = Math.round((Date.now() - new Date(board.generated_at).getTime()) / 1000);
  return (
    <div className="mt-4 space-y-4 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs uppercase tracking-wider text-amber-400">Live · tick {board.tick_seconds}s · {ageS}s ago</span>
        <span className="flex items-center gap-3 text-xs">
          {Object.entries(board.sources).map(([n, s]) => (
            <span key={n} className={s.ok ? "text-emerald-400" : "text-red-400"}>{n} {s.ok ? "✓" : "✗"}</span>
          ))}
          <label className="flex items-center gap-1 text-faint">
            <input type="checkbox" checked={notify}
              onChange={(e) => { setNotify(e.target.checked); if (e.target.checked && typeof Notification !== "undefined") void Notification.requestPermission(); }} />
            notify
          </label>
        </span>
      </div>

      <div className="rounded-lg border border-line bg-panel p-3">
        <div className="mb-2 text-[10px] uppercase tracking-wider text-faint">Alerts ({board.alerts.length})</div>
        {board.alerts.length === 0 && <div className="py-3 text-faint">No live edges ≥ +4.0 pts right now.</div>}
        {board.alerts.map((a) => (
          <div key={akey(a)} className="flex items-center justify-between border-b border-line/50 py-1.5 last:border-0">
            <span>
              <span className="font-medium text-zinc-100">{a.player}</span> {a.prop_type} {a.side} {a.line}
              {a.context && <span className="ml-2 text-faint">{a.context}</span>}
            </span>
            <span className="font-mono">
              <span className="mr-3 text-muted">{fmtPct(a.consensus_p)} vs {fmtPct(a.dfs_breakeven)}</span>
              <span className="font-medium text-amber-400">+{((a.market_edge ?? 0) * 100).toFixed(1)}</span>
              <span className="ml-2 text-[10px] text-faint">{a.books.join("+")}</span>
            </span>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {board.games.map((g) => (
          <div key={String(g.game_pk)} className="rounded-lg border border-line bg-panel p-3 text-xs">
            <div className="text-faint">{g.half} {g.inning} · {g.outs} out</div>
            <div className="mt-1 text-zinc-200">{g.pitcher ?? "—"} <span className="text-faint">P{g.pitcher_pitch_count ?? "—"}</span></div>
            <div className="text-muted">vs {g.batter ?? "—"}</div>
          </div>
        ))}
      </div>

      {board.closed_recent.length > 0 && (
        <details className="text-xs text-faint">
          <summary>recently expired ({board.closed_recent.length})</summary>
          {board.closed_recent.map((a, i) => (
            <div key={i} className="py-0.5">{a.player} {a.prop_type} {a.side} {a.line} — edge closed</div>
          ))}
        </details>
      )}
      <div className="text-[10px] text-faint">
        Night: {board.summary.alerts_opened + board.summary.alerts_closed} alerts · {board.summary.snapshots} snapshots archived ·
        execution is manual — log taken bets in the Ledger with feed <span className="text-amber-400">live-ev</span>.
      </div>
    </div>
  );
}
```

- [ ] **Step 5: Swap into the shell**

In `dashboard/components/DashboardShell.tsx`: replace the `LiveOffline` import with `import { LiveBoard } from "./LiveBoard";` and the branch `{nav.feed === "live" && <LiveOffline />}` with `{nav.feed === "live" && <LiveBoard />}`. (`LiveOffline` stays — `LiveBoard` uses it as its empty state.)

- [ ] **Step 6: Full check + commit**

Run: `cd dashboard` then `npx vitest run`, `npx tsc --noEmit`, `npx next build` — all clean.

```bash
git add dashboard/lib/liveBoard.ts dashboard/app/api/live/route.ts dashboard/components/LiveBoard.tsx dashboard/components/DashboardShell.tsx dashboard/__tests__/liveBoard.test.ts
git commit -m "feat(live): /api/live + LiveBoard workspace (offline-aware, notifications)"
```

---

### Task 7: BetForm feed selector + runbook; open PR-2

**Files:**
- Modify: `dashboard/components/BetForm.tsx`
- Modify: `docs/the-edge-runbook.md`

The runbook's logging flow ("log it in the Ledger with feed live-ev") requires the manual BetForm to be able to SET a feed — today it posts without one and everything defaults to `reasoning`.

- [ ] **Step 1: Add a feed selector to `dashboard/components/BetForm.tsx`**

Read the file first, then three surgical additions matching its existing style:

1. Import the type: `import type { FeedTag } from "@/lib/betTypes";` (extend the existing betTypes import if one exists).
2. State beside the existing platform/play-type state: `const [feed, setFeed] = useState<FeedTag>("reasoning");`
3. A select rendered next to the platform selector (reuse the form's existing select styling classes verbatim):

```tsx
        <select value={feed} onChange={(e) => setFeed(e.target.value as FeedTag)}>
          <option value="reasoning">reasoning</option>
          <option value="market-ev">market-ev</option>
          <option value="live-ev">live-ev</option>
        </select>
```

4. Include `feed,` in the JSON object the form's save handler POSTs to `/api/bets` (the body already carries platform/play_type/stake/legs — add the key beside them). `buildSlipFromInput` already validates it (unknown → `reasoning`), so no server change.

Verify: `cd dashboard` then `npx vitest run` and `npx tsc --noEmit` — clean. Manual: `npx next dev` → Ledger workspace → BetForm shows the feed select defaulting to `reasoning`.

```bash
git add dashboard/components/BetForm.tsx
git commit -m "feat(live): feed selector on the manual BetForm (live-ev logging path)"
```

- [ ] **Step 2: Add the game-night section to the runbook** (after the nightly-loop section)

```markdown
## Live nights (Feed 3)

1. Start the engine at first pitch: `python -m edge.live_run_cli` (repo root; Ctrl+C to stop).
2. Open the dashboard locally beside it (`cd dashboard && npm run dev`) → **Live** workspace.
   The deployed site always shows "engine offline" — live is local-only by design.
3. Alerts open at **+4.0 pts** vs the sharp-book consensus and expire the moment the edge
   closes. The context line (Ks/pitches/inning) is GUMBO game state, not a verdict.
4. Execution is your thumb in the Underdog app. Log anything you take in the **Ledger**
   with feed **live-ev** (2+ legs, same platform) so live P/L reports separately.
5. Every alert and snapshot lands in `live/YYYY-MM-DD.db` — the night is evaluable later
   whether or not you bet. No conclusions before 50 settled live-ev slips.
```

- [ ] **Step 3: Commit + PR**

```bash
git add docs/the-edge-runbook.md
git commit -m "docs(live): game-night runbook"
git push -u origin feat/live-board
gh pr create --title "feat: Live workspace — alerts board + game panels (local engine)" --body "/api/live reads the engine's live_board.json (60s freshness gate; deployed site stays offline-state). LiveBoard: alerts with GUMBO context + notifications, game panels, night summary. Runbook game-night section."
```

After review: `gh pr merge --merge`.

---

### Task 8: Verification + first live window (manual)

- [ ] **Step 1: Green sweep on `main`** — `python -m pytest tests/ -q`; `cd dashboard`: `npx vitest run`, `npx tsc --noEmit`, `npx next build`.
- [ ] **Step 2: MANUAL — deploy** (Live workspace's offline state must ship): `cd dashboard && npx vercel --prod --yes` with explicit OK. Smoke: deployed Live workspace shows the offline card.
- [ ] **Step 3: MANUAL — first live window (an evening with MLB games in progress):**
  - Start engine + local dashboard. Confirm: UD live source chip green and `ud_live > 0` in the tick snapshots **← this confirms the live-flag key**; if `ud_live` stays 0 while games are live, dump one payload (`python -c "import requests,json; ..."` per Task 1's predicate) and narrow `_is_live` to the real key, updating the fixture — that's the expected empirical step, done once.
  - Watch one alert open and expire; confirm it's in `live/<date>.db` (`python -c "from edge.livestore import open_store, night_summary; print(night_summary(open_store('live/<date>.db')))"`).
  - If you take one: log it (feed `live-ev`) and confirm the Ledger filter isolates it.
- [ ] **Step 4:** Record in the PR comment: the confirmed UD live-flag key, which books were alive during the window, and the night summary.

---

## Out of scope (per spec §C)

NBA source modules (October — engine is sport-parameterized already via the fetchers). Sound alerts. Auto-refresh of book weights. Multi-outcome live Kelly. Anything that places a bet. Cloud/Blob writes on the fast clock.
