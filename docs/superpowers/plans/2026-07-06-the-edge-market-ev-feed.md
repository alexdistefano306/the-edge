# The Edge — Market EV Feed (Feed 2) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A second, fully independent betting feed: scrape DraftKings + Pinnacle + FanDuel player-prop odds, devig to market-consensus probabilities, compare against PrizePicks/Underdog breakevens, publish `ev_board.json`, and surface it in its own dashboard section with a mini slip strip — every bet tagged `Feed = market-ev` so each feed's ROI reports separately.

**Architecture:** Mirrors the house pattern end to end: pure math in `edge/ev.py` (fixture-tested), pure parsers + thin fetchers per book in `edge/data/` (each fail-soft; blocked sources are expected weather), a CLI + its own workflow (`ev.yml`, publishing via the existing Node Blob script pattern), and a dashboard section reading Blob. DFS lines come from the existing `fetch_board()` adapters; breakevens from the existing `edge/odds.py`. No model, no skill, anywhere in this pipeline.

**Tech Stack:** Python 3.12 / pytest / requests · TypeScript 5.5 / Next.js 14 / Vitest · Vercel Blob · GitHub Actions.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-07-06-the-edge-market-ev-feed-design.md` (program context: `2026-07-06-the-edge-three-feed-program-design.md`).
- **Free-only; scraping public endpoints approved** (read-only GETs, browser-like headers, low frequency). A blocked source = `ok: false` in the envelope + surviving sources carry on; NEVER a crash. Workflow exits 0 on blocked sources, non-zero only on unexpected errors.
- **Feeds stay separate:** no model/skill values anywhere in the EV pipeline or section. Feeds meet only in the Ledger (feed tags) and Eval (later).
- Devig: multiplicative, two-sided only (one-sided markets skipped). Consensus = mean of per-book devigged probabilities. **Exact line match required** for a headline edge; near-matches are informational rows. Highlight threshold **+3.0 pts** (display constant, not a filter).
- Join key = `edge.clv.pick_key(player, prop_type)` + exact `line` — the system-wide convention.
- `Feed` field on Bets (`tblNWQpLulcDeT0d6`, base `appZnLemex9T5mqfj`): singleSelect `reasoning` / `market-ev` / `live-ev`, provisioned programmatically (idempotent, Metadata API — same pattern as the CLV fields).
- Commands from repo root; Windows shell (`cd dashboard` then command). Tests: `python -m pytest tests/ -q` · `cd dashboard` + `npx vitest run` + `npx tsc --noEmit`. Conventional commits, no `Co-Authored-By`.
- Merge ≠ live: deploy is `cd dashboard && npx vercel --prod --yes` with explicit per-session OK (final task). New Vercel env var `EV_BLOB_URL` (Task 11).
- PR-1 = Tasks 1–5 incl. 3B (branch `feat/ev-engine`), PR-2 = Tasks 6–10 (branch `feat/ev-section`), Task 11 = verify + deploy.
- **Endpoint discovery honesty (Tasks 2, 3, 3B, 5):** the parsers are fixture-tested against documented shapes; the real endpoints must be verified live during implementation. If a source is blocked from both CI and local, ship it dead (`ok: false`) and say so in the PR body. Do NOT invent alternative endpoints beyond the ones specified; stop and report instead.
- **Consensus = simple mean for v1.** Book weighting (Pinnacle > FanDuel > DK) is deliberately deferred until the health chips show which sources are actually reachable — do not implement weights. BetOnline/Bookmaker scrapers are parked (offshore, heavy bot protection), not in this plan.

---

### Task 1: Pure EV math — devig, consensus, join, edge, envelope

**Files:**
- Create: `edge/ev.py`
- Test: `tests/test_ev.py`

**Interfaces:**
- Consumes: `edge.odds.american_to_implied`, `edge.odds.dfs_breakeven`, `edge.odds.UD_BASE`, `edge.odds.PP_BASE`; `edge.clv.pick_key`; DFS props as produced by `edge.sources.dedupe_props` (entries carry `player`, `prop_type`, `line`, `platforms: [..]`, `odds_by_platform: {platform: {"over": {"american", "multiplier"}, "under": {...}} | None}`).
- Produces: `devig_pair(over_american, under_american) -> float | None` (P(over); None when either side missing); `consensus(book_rows) -> dict[(key, line), {"p_over": float, "books": [str]}]` where `book_rows` are normalized offers `{"book", "player", "prop_type", "line", "over_american", "under_american"}`; `ev_rows(dfs_props, market) -> (rows, unmatched_count)`; `ev_envelope(rows, unmatched, sources, generated_at) -> dict`.
- Row shape (spec §B): `{player, prop_type, line, side, dfs_platform, dfs_breakeven, consensus_p, market_edge, books, line_match, book_line}` — `line_match=False` rows carry `book_line` and null edge fields.

- [ ] **Step 1: Branch + failing tests**

```bash
git checkout main
git pull
git checkout -b feat/ev-engine
```

Create `tests/test_ev.py`:

```python
from edge.ev import devig_pair, consensus, ev_rows, ev_envelope

BOOK_ROWS = [
    {"book": "dk", "player": "Kevin Gausman", "prop_type": "Strikeouts", "line": 6.5,
     "over_american": -130, "under_american": 100},
    {"book": "pinnacle", "player": "Kevin Gausman", "prop_type": "Strikeouts", "line": 6.5,
     "over_american": -120, "under_american": -105},
]


def test_devig_pair_strips_vig_multiplicatively():
    # -130 implies .565217, +100 implies .5; devigged P(over) = .565217/1.065217
    assert abs(devig_pair(-130, 100) - 0.530612) < 1e-4


def test_devig_pair_none_when_one_sided():
    assert devig_pair(-130, None) is None
    assert devig_pair(None, 100) is None


def test_consensus_averages_books_at_same_line():
    m = consensus(BOOK_ROWS)
    entry = m[("kevin gausman|strikeouts", 6.5)]
    dk = 0.530612
    pin = (120/220) / ((120/220) + (105/205))   # devig(-120, -105)
    assert abs(entry["p_over"] - (dk + pin) / 2) < 1e-4
    assert sorted(entry["books"]) == ["dk", "pinnacle"]


def _dfs(platform="Underdog", line=6.5, odds=None):
    if odds is None and platform == "Underdog":
        odds = {"over": {"american": -137, "multiplier": 1.0},
                "under": {"american": -122, "multiplier": 1.0}}
    return {"player": "Kevin Gausman", "prop_type": "Strikeouts", "line": line,
            "platforms": [platform], "odds_by_platform": {platform: odds}}


def test_ev_rows_exact_match_computes_best_side_edge():
    market = consensus(BOOK_ROWS)
    rows, unmatched = ev_rows([_dfs()], market)
    assert unmatched == 0
    r = rows[0]
    assert r["line_match"] is True
    assert r["side"] == "over"                       # consensus p_over > .5
    # UD 1.0x multiplier -> breakeven = 1/UD_BASE = .534522
    assert abs(r["dfs_breakeven"] - 0.534522) < 1e-4
    assert abs(r["market_edge"] - (r["consensus_p"] - r["dfs_breakeven"])) < 1e-9
    assert r["books"] == sorted(r["books"])


def test_ev_rows_prizepicks_flat_breakeven():
    market = consensus(BOOK_ROWS)
    rows, _ = ev_rows([_dfs(platform="PrizePicks", odds=None)], market)
    # PP flat: breakeven = 1/PP_BASE = .549280
    assert abs(rows[0]["dfs_breakeven"] - 0.549280) < 1e-4


def test_ev_rows_line_mismatch_is_informational():
    market = consensus(BOOK_ROWS)
    rows, unmatched = ev_rows([_dfs(line=7.0)], market)
    assert unmatched == 0                            # matched a player, not a line
    r = rows[0]
    assert r["line_match"] is False and r["book_line"] == 6.5
    assert r["market_edge"] is None and r["consensus_p"] is None


def test_ev_rows_counts_unmatched_players():
    rows, unmatched = ev_rows(
        [{"player": "Nobody", "prop_type": "Hits", "line": 1.5,
          "platforms": ["PrizePicks"], "odds_by_platform": {"PrizePicks": None}}],
        consensus(BOOK_ROWS))
    assert rows == [] and unmatched == 1


def test_envelope_shape_and_sorting():
    market = consensus(BOOK_ROWS)
    rows, unmatched = ev_rows([_dfs(), _dfs(line=7.0)], market)
    env = ev_envelope(rows, unmatched, {"dk": {"ok": True, "props": 2}}, "2026-07-06T22:00:00Z")
    assert env["generated_at"] == "2026-07-06T22:00:00Z"
    assert env["unmatched_count"] == 0
    assert env["props"][0]["line_match"] is True     # edged rows sort before informational
    assert env["sources"]["dk"]["ok"] is True
```

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/test_ev.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'edge.ev'`.

- [ ] **Step 3: Implement `edge/ev.py`**

```python
"""Feed 2 (Market EV) pure math: devig sportsbook prop prices, average books into a
consensus true probability, and compare against DFS breakevens. No model, no skill —
this feed's entire thesis is that the market's devigged price beats a DFS line's
implied breakeven often enough to be +EV on its own. Network lives in ev_run_cli."""
from edge.odds import american_to_implied, dfs_breakeven, UD_BASE, PP_BASE
from edge.clv import pick_key

HIGHLIGHT_EDGE = 0.03   # display threshold (dashboard highlights >= +3.0 pts)


def devig_pair(over_american, under_american):
    """Two-sided American prices -> vig-free P(over), multiplicative method.
    One-sided markets return None — you can't strip vig from half a market."""
    if over_american is None or under_american is None:
        return None
    io = american_to_implied(over_american)
    iu = american_to_implied(under_american)
    total = io + iu
    return (io / total) if total else None


def consensus(book_rows):
    """Normalized book offers -> {(pick_key, line): {p_over, books}} averaging the
    devigged P(over) across books that price the SAME line."""
    acc = {}
    for r in book_rows:
        p = devig_pair(r.get("over_american"), r.get("under_american"))
        if p is None:
            continue
        key = (pick_key(r["player"], r["prop_type"]), float(r["line"]))
        acc.setdefault(key, []).append((r["book"], p))
    return {k: {"p_over": sum(p for _, p in v) / len(v),
                "books": sorted(b for b, _ in v)}
            for k, v in acc.items()}


def _breakevens(entry):
    """A deduped DFS prop -> [(platform, side, breakeven)] for every priced side.
    PrizePicks standard is flat both sides; Underdog uses per-side multipliers."""
    out = []
    for platform in entry.get("platforms", []):
        name = str(platform).lower()
        odds = (entry.get("odds_by_platform") or {}).get(platform)
        if "prizepicks" in name:
            be = dfs_breakeven(PP_BASE, 1.0)
            out += [(platform, "over", be), (platform, "under", be)]
        elif "underdog" in name:
            for side in ("over", "under"):
                mult = ((odds or {}).get(side) or {}).get("multiplier")
                if mult:
                    out.append((platform, side, dfs_breakeven(UD_BASE, mult)))
    return out


def ev_rows(dfs_props, market):
    """DFS props (dedupe_props entries) x market consensus -> (rows, unmatched_count).
    Exact line match -> the best (side, platform) edge. Same player+prop at a
    different book line -> informational row (different bet, no edge claimed).
    No market data for the player+prop at all -> counted unmatched, no row."""
    by_key = {}
    for (key, line), entry in market.items():
        by_key.setdefault(key, {})[line] = entry
    rows, unmatched = [], 0
    for p in dfs_props:
        key = pick_key(p["player"], p["prop_type"])
        lines = by_key.get(key)
        if not lines:
            unmatched += 1
            continue
        exact = lines.get(float(p["line"]))
        base = {"player": p["player"], "prop_type": p["prop_type"], "line": p["line"]}
        if exact is None:
            rows.append({**base, "side": None, "dfs_platform": (p.get("platforms") or [None])[0],
                         "dfs_breakeven": None, "consensus_p": None, "market_edge": None,
                         "books": next(iter(lines.values()))["books"],
                         "line_match": False, "book_line": sorted(lines)[0]})
            continue
        best = None
        for platform, side, be in _breakevens(p):
            cp = exact["p_over"] if side == "over" else 1.0 - exact["p_over"]
            edge = cp - be
            if best is None or edge > best["market_edge"]:
                best = {**base, "side": side, "dfs_platform": platform,
                        "dfs_breakeven": round(be, 4), "consensus_p": round(cp, 4),
                        "market_edge": round(edge, 4), "books": exact["books"],
                        "line_match": True, "book_line": p["line"]}
        if best:
            rows.append(best)
    rows.sort(key=lambda r: (r["line_match"], r["market_edge"] or -9), reverse=True)
    return rows, unmatched


def ev_envelope(rows, unmatched, sources, generated_at):
    """Top-level ev_board.json document. generated_at injected for purity."""
    return {"schema_version": 1, "generated_at": generated_at,
            "sources": sources, "unmatched_count": unmatched, "props": rows}
```

- [ ] **Step 4: Run to verify pass**

Run: `python -m pytest tests/test_ev.py -q` — ALL PASS.

- [ ] **Step 5: Commit**

```bash
git add edge/ev.py tests/test_ev.py
git commit -m "feat(ev): pure market math — devig, consensus, DFS join, edge envelope"
```

---

### Task 2: DraftKings scraper (parser + thin fetcher)

**Files:**
- Create: `edge/data/dk.py`
- Test: `tests/data/test_dk.py`

**Interfaces:**
- Produces: `parse_dk_props(eventgroup_json) -> list[book_row]` (Task 1's normalized shape, `book="dk"`, prop names mapped through `edge.sources.canonical_stat`); `fetch_dk_props(event_group=84240) -> list[book_row]` (84240 = MLB).
- DK v5 eventgroups shape: `eventGroup.offerCategories[].offerSubcategoryDescriptors[].offerSubcategory.offers` = list of offer-lists; each offer has `outcomes: [{label: "Over"|"Under", oddsAmerican: "-130", line: 6.5, participant: "Kevin Gausman"}]`; the subcategory descriptor `name` is the stat ("Strikeouts", "Hits", "Total Bases", …). Only player-prop categories matter; others simply produce no two-sided player outcomes and fall out naturally.

- [ ] **Step 1: Write the failing tests**

Create `tests/data/test_dk.py`:

```python
from edge.data.dk import parse_dk_props

FIXTURE = {"eventGroup": {"offerCategories": [
    {"name": "Pitcher Props", "offerSubcategoryDescriptors": [
        {"name": "Strikeouts", "offerSubcategory": {"offers": [[
            {"outcomes": [
                {"label": "Over", "oddsAmerican": "-130", "line": 6.5, "participant": "Kevin Gausman"},
                {"label": "Under", "oddsAmerican": "+100", "line": 6.5, "participant": "Kevin Gausman"},
            ]},
            {"outcomes": [   # one-sided offer -> emitted with under None; devig skips it later
                {"label": "Over", "oddsAmerican": "-115", "line": 5.5, "participant": "Tarik Skubal"},
            ]},
        ]]}},
    ]},
]}}


def test_parse_dk_props_normalizes_two_sided_offer():
    rows = parse_dk_props(FIXTURE)
    g = next(r for r in rows if r["player"] == "Kevin Gausman")
    assert g == {"book": "dk", "player": "Kevin Gausman", "prop_type": "Strikeouts",
                 "line": 6.5, "over_american": -130, "under_american": 100}


def test_parse_dk_props_one_sided_keeps_none():
    rows = parse_dk_props(FIXTURE)
    s = next(r for r in rows if r["player"] == "Tarik Skubal")
    assert s["over_american"] == -115 and s["under_american"] is None


def test_parse_dk_props_tolerates_empty():
    assert parse_dk_props({}) == []
    assert parse_dk_props({"eventGroup": {}}) == []
```

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/data/test_dk.py -q` — FAIL (module missing).

- [ ] **Step 3: Implement `edge/data/dk.py`**

```python
"""DraftKings public sportsbook API (read-only, personal use). Pure parser +
thin fetcher, fail-soft at the call site. DK bot-blocks some clients/IPs (403) —
that's expected weather, reported via the envelope's source health, never fatal."""
import requests

from edge.sources import canonical_stat

EVENTGROUP_URL = "https://sportsbook.draftkings.com/sites/US-SB/api/v5/eventgroups/{group}?format=json"
MLB_EVENT_GROUP = 84240
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/126.0 Safari/537.36",
    "Accept": "application/json",
}
TIMEOUT = 25


def _american(v):
    if v is None:
        return None
    try:
        return int(str(v).replace("+", ""))
    except ValueError:
        return None


def parse_dk_props(eventgroup_json):
    """DK v5 eventgroup payload -> normalized book rows (book='dk'). Offers pair
    Over/Under outcomes per player+line; one-sided offers keep None (devig skips)."""
    rows = []
    eg = eventgroup_json.get("eventGroup") or {}
    for cat in eg.get("offerCategories") or []:
        for desc in cat.get("offerSubcategoryDescriptors") or []:
            stat = canonical_stat(desc.get("name"))
            offers = ((desc.get("offerSubcategory") or {}).get("offers")) or []
            for offer_list in offers:
                for offer in offer_list or []:
                    sides = {}
                    player = line = None
                    for o in offer.get("outcomes") or []:
                        label = str(o.get("label", "")).lower()
                        if label not in ("over", "under"):
                            continue
                        player = o.get("participant") or player
                        line = o.get("line") if o.get("line") is not None else line
                        sides[label] = _american(o.get("oddsAmerican"))
                    if player and line is not None and stat and sides:
                        rows.append({"book": "dk", "player": player, "prop_type": stat,
                                     "line": float(line),
                                     "over_american": sides.get("over"),
                                     "under_american": sides.get("under")})
    return rows


def fetch_dk_props(event_group=MLB_EVENT_GROUP):
    r = requests.get(EVENTGROUP_URL.format(group=event_group), headers=HEADERS, timeout=TIMEOUT)
    r.raise_for_status()
    return parse_dk_props(r.json())
```

- [ ] **Step 4: Run tests, then a live probe**

Run: `python -m pytest tests/data/test_dk.py -q` — ALL PASS.
Live: `python -c "from edge.data.dk import fetch_dk_props; rows=fetch_dk_props(); print(len(rows), rows[:2])"`
Expected: either a row count (working) or a 403 (blocked locally — earlier probing 403'd; CI gets its own chance in Task 5). Either outcome is acceptable; record which in the eventual PR body. If the JSON shape differs from the fixture (keys renamed), adjust the parser AND the fixture together to the real shape — that is the point of the live probe. Do not chase alternative endpoints.

- [ ] **Step 5: Commit**

```bash
git add edge/data/dk.py tests/data/test_dk.py
git commit -m "feat(ev): DraftKings prop scraper (parser + fail-soft fetcher)"
```

---

### Task 3: Pinnacle guest-API scraper (parser + thin fetcher)

**Files:**
- Create: `edge/data/pinnacle.py`
- Test: `tests/data/test_pinnacle.py`

**Interfaces:**
- Produces: `parse_pinnacle_props(matchups_json, markets_json) -> list[book_row]` (`book="pinnacle"`); `fetch_pinnacle_props(league=246) -> list[book_row]` (246 = MLB).
- Guest API shape: `GET https://guest.api.arcadia.pinnacle.com/0.1/leagues/{league}/matchups` → items where `special.category == "Player Props"`, `special.description` like `"Kevin Gausman (Strikeouts)"`, `participants: [{id, name: "Over"|"Under"}]`; `GET .../leagues/{league}/markets/straight` → entries `{matchupId, prices: [{participantId, price (american), points (line)}]}`. Requires header `X-API-Key` — the public guest key embedded in pinnacle.com's own web client (verified at implementation; if it rotates and 401s, the source ships dead and the PR notes it).

- [ ] **Step 1: Write the failing tests**

Create `tests/data/test_pinnacle.py`:

```python
from edge.data.pinnacle import parse_pinnacle_props

MATCHUPS = [
    {"id": 111, "type": "special",
     "special": {"category": "Player Props", "description": "Kevin Gausman (Strikeouts)"},
     "participants": [{"id": 1, "name": "Over"}, {"id": 2, "name": "Under"}]},
    {"id": 222, "type": "matchup"},   # a game, not a prop -> ignored
]
MARKETS = [
    {"matchupId": 111, "prices": [
        {"participantId": 1, "price": -120, "points": 6.5},
        {"participantId": 2, "price": -105, "points": 6.5},
    ]},
]


def test_parse_pinnacle_joins_matchups_to_prices():
    rows = parse_pinnacle_props(MATCHUPS, MARKETS)
    assert rows == [{"book": "pinnacle", "player": "Kevin Gausman",
                     "prop_type": "Strikeouts", "line": 6.5,
                     "over_american": -120, "under_american": -105}]


def test_parse_pinnacle_skips_props_without_prices_or_bad_description():
    rows = parse_pinnacle_props(
        [{"id": 3, "type": "special",
          "special": {"category": "Player Props", "description": "no parens here"},
          "participants": [{"id": 1, "name": "Over"}]}], [])
    assert rows == []
```

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/data/test_pinnacle.py -q` — FAIL (module missing).

- [ ] **Step 3: Implement `edge/data/pinnacle.py`**

```python
"""Pinnacle guest API (the public key their own web client ships). Pinnacle is the
canonical sharp book — its devigged price is the best free estimate of true
probability. Pure parser + thin fetcher; 401/403 = source ships dead, never fatal."""
import re

import requests

from edge.sources import canonical_stat

BASE = "https://guest.api.arcadia.pinnacle.com/0.1"
MLB_LEAGUE = 246
# Public guest key from pinnacle.com's web client. If rotated (401), the source
# reports ok=false until the new public key is read from their site's requests.
GUEST_KEY = "CmX2KcMrXuFmNg6YFbmTxE0y9CIrOi0R"
HEADERS = {"X-API-Key": GUEST_KEY, "User-Agent": "Mozilla/5.0", "Accept": "application/json"}
TIMEOUT = 25
DESC_RE = re.compile(r"^(.*)\(([^)]+)\)\s*$")


def parse_pinnacle_props(matchups_json, markets_json):
    """Join player-prop matchups (Over/Under participant ids) to straight-market
    prices (american price + points line per participant)."""
    prices = {}
    for m in markets_json or []:
        for p in m.get("prices") or []:
            prices[(m.get("matchupId"), p.get("participantId"))] = p
    rows = []
    for mu in matchups_json or []:
        sp = mu.get("special") or {}
        if sp.get("category") != "Player Props":
            continue
        match = DESC_RE.match(str(sp.get("description", "")))
        if not match:
            continue
        player, stat = match.group(1).strip(), canonical_stat(match.group(2))
        sides = {}
        line = None
        for part in mu.get("participants") or []:
            price = prices.get((mu.get("id"), part.get("id")))
            if not price:
                continue
            side = str(part.get("name", "")).lower()
            if side in ("over", "under"):
                sides[side] = price.get("price")
                line = price.get("points") if price.get("points") is not None else line
        if player and stat and line is not None and sides:
            rows.append({"book": "pinnacle", "player": player, "prop_type": stat,
                         "line": float(line),
                         "over_american": sides.get("over"),
                         "under_american": sides.get("under")})
    return rows


def fetch_pinnacle_props(league=MLB_LEAGUE):
    mu = requests.get(f"{BASE}/leagues/{league}/matchups", headers=HEADERS, timeout=TIMEOUT)
    mu.raise_for_status()
    mk = requests.get(f"{BASE}/leagues/{league}/markets/straight", headers=HEADERS, timeout=TIMEOUT)
    mk.raise_for_status()
    return parse_pinnacle_props(mu.json(), mk.json())
```

- [ ] **Step 4: Run tests + live probe**

Run: `python -m pytest tests/data/test_pinnacle.py -q` — ALL PASS.
Live: `python -c "from edge.data.pinnacle import fetch_pinnacle_props; rows=fetch_pinnacle_props(); print(len(rows), rows[:2])"`
Expected: row count, or 401/403 (key rotated / blocked) — either acceptable; adjust parser+fixture together if the real shape differs; record the outcome for the PR body.

- [ ] **Step 5: Commit**

```bash
git add edge/data/pinnacle.py tests/data/test_pinnacle.py
git commit -m "feat(ev): Pinnacle guest-API prop scraper (parser + fail-soft fetcher)"
```

---

### Task 3B: FanDuel scraper (parser + thin fetcher)

FanDuel is widely regarded as the sharpest prop trader among US retail books — the highest-value consensus source after Pinnacle. Same pattern as Tasks 2–3.

**Files:**
- Create: `edge/data/fanduel.py`
- Test: `tests/data/test_fanduel.py`

**Interfaces:**
- Produces: `parse_fd_props(event_json) -> list[book_row]` (`book="fanduel"`); `fetch_fd_props() -> list[book_row]` (lists MLB events, then pulls each event page).
- FD web API shape (Betfair stack): event list via `GET https://sbapi.nj.sportsbook.fanduel.com/api/content-managed-page?page=SPORT&eventTypeId=7511&_ak=FhMFpcPWXMeyZxOx` (7511 = MLB; `_ak` is the public key FD's own web client ships — verified at implementation, 401 = rotated, ship dead); per event `GET .../api/event-page?eventId={id}&_ak=...`. Event pages carry `attachments.markets` keyed by market id: `{marketName: "Kevin Gausman - Strikeouts", runners: [{runnerName: "Over", handicap: 6.5, winRunnerOdds: {americanDisplayOdds: {americanOdds: -130}}}, ...]}`.

- [ ] **Step 1: Write the failing tests**

Create `tests/data/test_fanduel.py`:

```python
from edge.data.fanduel import parse_fd_props

EVENT = {"attachments": {"markets": {
    "m1": {"marketName": "Kevin Gausman - Strikeouts", "runners": [
        {"runnerName": "Over", "handicap": 6.5,
         "winRunnerOdds": {"americanDisplayOdds": {"americanOdds": -130}}},
        {"runnerName": "Under", "handicap": 6.5,
         "winRunnerOdds": {"americanDisplayOdds": {"americanOdds": 100}}},
    ]},
    "m2": {"marketName": "Moneyline", "runners": [
        {"runnerName": "Detroit Tigers",
         "winRunnerOdds": {"americanDisplayOdds": {"americanOdds": -150}}},
    ]},
}}}


def test_parse_fd_props_normalizes_player_dash_stat_markets():
    rows = parse_fd_props(EVENT)
    assert rows == [{"book": "fanduel", "player": "Kevin Gausman",
                     "prop_type": "Strikeouts", "line": 6.5,
                     "over_american": -130, "under_american": 100}]


def test_parse_fd_props_ignores_non_prop_markets_and_empty():
    assert parse_fd_props({}) == []
    assert all(r["player"] != "Detroit Tigers" for r in parse_fd_props(EVENT))
```

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/data/test_fanduel.py -q` — FAIL (module missing).

- [ ] **Step 3: Implement `edge/data/fanduel.py`**

```python
"""FanDuel public web API (Betfair stack; read-only, personal use). FD is the
sharpest US retail prop trader — high-value consensus input. Pure parser + thin
fetcher; blocked/rotated-key responses ship the source dead, never fatal."""
import requests

from edge.sources import canonical_stat

BASE = "https://sbapi.nj.sportsbook.fanduel.com/api"
# Public key FD's own web client ships in every request. 401 = rotated; read the
# fresh one from the site's network requests, or the source reports ok=false.
PUBLIC_AK = "FhMFpcPWXMeyZxOx"
MLB_EVENT_TYPE = 7511
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                         "(KHTML, like Gecko) Chrome/126.0 Safari/537.36",
           "Accept": "application/json"}
TIMEOUT = 25


def _american(v):
    if v is None:
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def parse_fd_props(event_json):
    """One FD event page -> normalized book rows. Player-prop markets are named
    'Player Name - Stat'; runner Over/Under carry the line as `handicap`."""
    rows = []
    markets = ((event_json.get("attachments") or {}).get("markets")) or {}
    for m in markets.values():
        name = str(m.get("marketName", ""))
        if " - " not in name:
            continue
        player, stat_raw = name.split(" - ", 1)
        stat = canonical_stat(stat_raw)
        sides, line = {}, None
        for r in m.get("runners") or []:
            side = str(r.get("runnerName", "")).lower()
            if side not in ("over", "under"):
                continue
            line = r.get("handicap") if r.get("handicap") is not None else line
            odds = (((r.get("winRunnerOdds") or {}).get("americanDisplayOdds")) or {})
            sides[side] = _american(odds.get("americanOdds"))
        if player.strip() and stat and line is not None and sides:
            rows.append({"book": "fanduel", "player": player.strip(), "prop_type": stat,
                         "line": float(line),
                         "over_american": sides.get("over"),
                         "under_american": sides.get("under")})
    return rows


def fetch_fd_props():
    lst = requests.get(f"{BASE}/content-managed-page",
                       params={"page": "SPORT", "eventTypeId": MLB_EVENT_TYPE, "_ak": PUBLIC_AK},
                       headers=HEADERS, timeout=TIMEOUT)
    lst.raise_for_status()
    body = lst.json()
    event_ids = sorted({int(e) for e in ((body.get("attachments") or {}).get("events") or {})})
    rows = []
    for eid in event_ids:
        r = requests.get(f"{BASE}/event-page", params={"eventId": eid, "_ak": PUBLIC_AK},
                         headers=HEADERS, timeout=TIMEOUT)
        r.raise_for_status()
        rows.extend(parse_fd_props(r.json()))
    return rows
```

- [ ] **Step 4: Run tests + live probe**

Run: `python -m pytest tests/data/test_fanduel.py -q` — ALL PASS.
Live: `python -c "from edge.data.fanduel import fetch_fd_props; rows=fetch_fd_props(); print(len(rows), rows[:2])"`
Expected: row count, or 401/403 (key rotated / bot-blocked) — either acceptable; adjust parser+fixture together if the real shape differs (market naming and the odds nesting are the likely variance); record the outcome for the PR body.

- [ ] **Step 5: Commit**

```bash
git add edge/data/fanduel.py tests/data/test_fanduel.py
git commit -m "feat(ev): FanDuel prop scraper (parser + fail-soft fetcher)"
```

---

### Task 4: `edge/ev_run_cli.py` + Blob publish script

**Files:**
- Create: `edge/ev_run_cli.py`
- Create: `scripts/publish-ev-blob.mjs`
- Test: none new (network shell mirroring scan/clv CLIs; all math covered in Tasks 1–3)

**Interfaces:**
- Consumes: `edge.data.prizepicks.fetch_board(standard_only=True)`, `edge.data.underdog.fetch_board()`, `edge.sources.merge_boards` + `dedupe_props`; Task 1–3 functions.
- Produces: writes `ev_board.json` to repo root (CI workspace); the Node script publishes it to Blob at `ev/ev_board.json` (stable, overwrite) + `ev/archive/<stamp>.json` (history), mirroring `scripts/publish-blob.mjs`.

- [ ] **Step 1: Implement `edge/ev_run_cli.py`**

```python
"""CLI: build ev_board.json — Feed 2's market-EV list (no model, no skill).

Run:  python -m edge.ev_run_cli

Every source (DK, Pinnacle, PrizePicks, Underdog) is independently fail-soft:
blocked sources report ok=false in the envelope and the rest carry on. Zero book
sources still publishes an all-dead envelope so the dashboard shows staleness
honestly. Designed to run in CI (ev.yml) or locally when CI IPs are blocked."""
import json
from datetime import datetime, timezone

from edge.ev import consensus, ev_rows, ev_envelope
from edge.data.dk import fetch_dk_props
from edge.data.pinnacle import fetch_pinnacle_props
from edge.data.fanduel import fetch_fd_props
from edge.data.prizepicks import fetch_board as fetch_pp
from edge.data.underdog import fetch_board as fetch_ud
from edge.sources import merge_boards, dedupe_props


def _pull(name, fn):
    try:
        out = fn()
        return out, {"ok": True, "fetched_at": _now(), "props": len(out)}
    except Exception as e:
        print(f"{name}: DEAD ({e})")
        return [], {"ok": False, "fetched_at": _now(), "error": str(e)[:200]}


def _now():
    return datetime.now(timezone.utc).isoformat()


def main():
    dk_rows, dk_health = _pull("dk", fetch_dk_props)
    pin_rows, pin_health = _pull("pinnacle", fetch_pinnacle_props)
    fd_rows, fd_health = _pull("fanduel", fetch_fd_props)
    pp_props, pp_health = _pull("prizepicks", fetch_pp)
    ud_props, ud_health = _pull("underdog", fetch_ud)

    market = consensus(dk_rows + pin_rows + fd_rows)
    dfs = dedupe_props(merge_boards(pp_props, ud_props))
    rows, unmatched = ev_rows(dfs, market)

    env = ev_envelope(rows, unmatched,
                      {"dk": dk_health, "pinnacle": pin_health, "fanduel": fd_health,
                       "prizepicks": pp_health, "underdog": ud_health},
                      _now())
    with open("ev_board.json", "w", encoding="utf-8") as f:
        json.dump(env, f)
    edged = [r for r in rows if r.get("line_match")]
    print(f"ev_board: {len(edged)} edged rows ({len(rows)} total), {unmatched} unmatched, "
          f"books: dk={dk_health['ok']} pinnacle={pin_health['ok']} fanduel={fd_health['ok']}")


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Implement `scripts/publish-ev-blob.mjs`** (mirror of `scripts/publish-blob.mjs`)

```javascript
// Publish ev_board.json (Feed 2) to Vercel Blob: stable path for the dashboard +
// timestamped archive so the feed's calls are evaluable later, bet or not.
import { put } from "@vercel/blob";
import { readFileSync } from "node:fs";

const token = process.env.BLOB_READ_WRITE_TOKEN;
if (!token) {
  console.error("BLOB_READ_WRITE_TOKEN is not set");
  process.exit(1);
}

const raw = readFileSync("ev_board.json");

const blob = await put("ev/ev_board.json", raw, {
  access: "public", contentType: "application/json",
  allowOverwrite: true, addRandomSuffix: false, token,
});
console.log("published ->", blob.url);

const stamp = new Date().toISOString().replace(/[:.]/g, "-");
const arc = await put(`ev/archive/${stamp}.json`, raw, {
  access: "public", contentType: "application/json",
  allowOverwrite: false, addRandomSuffix: false, token,
});
console.log("archived ->", arc.url);
```

Deliberate simplification vs the spec's failure table: when ALL book sources are dead, the CLI still publishes a fresh envelope (empty edged list + all-red health) rather than preserving the last good list under a stale banner — the dashboard's dark chips + empty-list message carry the same honesty, previous lists remain in `ev/archive/`, and keeping last-good would require merge logic that isn't worth its complexity. Do not build last-good preservation.

- [ ] **Step 3: Local smoke** (UD at minimum works locally)

Run: `python -m edge.ev_run_cli`
Expected: prints per-source DEAD/alive lines and the summary; `ev_board.json` exists; with DK+Pinnacle both dead locally you still get `0 edged rows` and honest health — correct behavior. Run `python -m pytest tests/ -q` — no regressions. Delete the local artifact after: `rm ev_board.json` (it's produced fresh by CI; `board.json` is already gitignored — confirm `ev_board.json` is too by adding it to `.gitignore` in this commit).

- [ ] **Step 4: Commit**

```bash
git add edge/ev_run_cli.py scripts/publish-ev-blob.mjs .gitignore
git commit -m "feat(ev): CLI assembles ev_board.json; Blob publish + archive script"
```

---

### Task 5: `ev.yml` workflow; open PR-1

**Files:**
- Create: `.github/workflows/ev.yml`

- [ ] **Step 1: Create `.github/workflows/ev.yml`** (mirror scan.yml's shape and cron window)

```yaml
name: ev

# Feed 2 (Market EV): scrape DK + Pinnacle prop odds, devig to consensus, compare
# against PrizePicks/Underdog breakevens, publish ev/ev_board.json to Blob. Fully
# independent of the scan/board — blocked scrapers report ok=false and the feed
# degrades honestly; this workflow stays green unless something unexpected breaks.

on:
  schedule:
    - cron: "0 16-21 * * *"          # hourly, ~noon-5pm ET
    - cron: "*/30 22-23,0-3 * * *"   # every 30 min through the evening window
  workflow_dispatch: {}

concurrency:
  group: edge-ev
  cancel-in-progress: false

jobs:
  ev:
    runs-on: ubuntu-latest
    timeout-minutes: 15
    steps:
      - uses: actions/checkout@v5

      - name: Set up Python
        uses: actions/setup-python@v6
        with:
          python-version: "3.12"

      - name: Install Python deps
        run: pip install -r requirements.txt

      - name: Build ev_board.json
        run: python -m edge.ev_run_cli

      - name: Set up Node (for the Blob publish)
        uses: actions/setup-node@v5
        with:
          node-version: "20"

      - name: Publish ev_board.json + archive
        env:
          BLOB_READ_WRITE_TOKEN: ${{ secrets.BLOB_READ_WRITE_TOKEN }}
        run: |
          npm i @vercel/blob --no-save
          node scripts/publish-ev-blob.mjs
```

- [ ] **Step 2: Commit + open PR-1**

```bash
git add .github/workflows/ev.yml
git commit -m "feat(ev): ev.yml — Feed 2's own scheduled robot"
git push -u origin feat/ev-engine
gh pr create --title "feat: Market EV feed engine (Feed 2)" --body "Per docs/superpowers/specs/2026-07-06-the-edge-market-ev-feed-design.md: devig/consensus/join math (fixture-tested), DK + Pinnacle scrapers (fail-soft; live status recorded below), ev_run_cli + ev.yml publishing ev/ev_board.json + archives. Source liveness from probes: <fill in DK/Pinnacle local+CI outcomes here>."
```

After review: `gh pr merge --merge`, then prove it from CI:

```bash
gh workflow run ev.yml
```

Wait ~2 min; `gh run list --workflow=ev.yml --limit 1` → `completed success`; `gh run view --log | grep "ev_board:"` shows the summary line, and the publish step printed the Blob URL — **copy that stable URL (`.../ev/ev_board.json`); Task 9 needs it as `EV_BLOB_URL`.** Record in the PR comment which books came up alive from CI.

---

### Task 6: `Feed` field — provisioning + Slip plumbing (PR-2)

**Files:**
- Create: `edge/bets_fields.py`
- Modify: `edge/clv_run_cli.py` (call the new ensure alongside the existing one)
- Modify: `dashboard/lib/betTypes.ts`, `dashboard/lib/airtableServer.ts`, `dashboard/lib/betValidate.ts`
- Test: `tests/test_bets_fields.py`, `dashboard/__tests__/betValidate.test.ts` (append)

**Interfaces:**
- Produces: `edge/bets_fields.py: ensure_feed_field(api_key, base_id, table_id, http=requests) -> list[str]` (idempotent; creates `Feed` singleSelect with options `reasoning`/`market-ev`/`live-ev`). TS: `FeedTag = "reasoning" | "market-ev" | "live-ev"`; `Slip.feed: FeedTag`; `buildSlipFromInput` reads `input.feed` (default `"reasoning"`); `slipToFields`/`fieldsToSlip` map the `Feed` column (missing/legacy rows → `"reasoning"`).

- [ ] **Step 1: Branch + failing tests**

```bash
git checkout main
git pull
git checkout -b feat/ev-section
```

Create `tests/test_bets_fields.py` (reuse the FakeHttp/_Resp stubs pattern from `tests/test_clv.py` — copy those two small classes into this file):

```python
from edge.bets_fields import ensure_feed_field


class _Resp:
    def __init__(self, status, body):
        self.status_code = status
        self._body = body

    def json(self):
        return self._body


class FakeHttp:
    def __init__(self, existing_fields):
        self.posted = []
        self._existing = existing_fields

    def get(self, url, headers=None, timeout=None):
        return _Resp(200, {"tables": [{"id": "tblNWQpLulcDeT0d6",
                                       "fields": [{"name": n} for n in self._existing]}]})

    def post(self, url, headers=None, json=None, timeout=None):
        self.posted.append(json)
        return _Resp(200, {"id": "fldNEW"})


def test_creates_feed_field_with_three_options():
    http = FakeHttp(existing_fields=["Date", "Stake"])
    created = ensure_feed_field("k", "appZnLemex9T5mqfj", "tblNWQpLulcDeT0d6", http=http)
    assert created == ["Feed"]
    spec = http.posted[0]
    assert spec["type"] == "singleSelect"
    assert [c["name"] for c in spec["options"]["choices"]] == ["reasoning", "market-ev", "live-ev"]


def test_noop_when_feed_exists():
    http = FakeHttp(existing_fields=["Feed"])
    assert ensure_feed_field("k", "b", "tblNWQpLulcDeT0d6", http=http) == []
```

Append to `dashboard/__tests__/betValidate.test.ts` (reuse the file's minimal valid input):

```ts
  it("feed defaults to reasoning and accepts explicit tags", () => {
    const base = { platform: "Underdog", play_type: "Power", stake: 10,
      legs: [{ player: "A", prop_type: "Hits", line: 1.5, side: "over", american: null, multiplier: 1, edge: null }] };
    expect(buildSlipFromInput(base).feed).toBe("reasoning");
    expect(buildSlipFromInput({ ...base, feed: "market-ev" }).feed).toBe("market-ev");
    expect(buildSlipFromInput({ ...base, feed: "junk" }).feed).toBe("reasoning");  // unknown -> default
  });
```

- [ ] **Step 2: Run to verify failures**

Run: `python -m pytest tests/test_bets_fields.py -q` — FAIL (module missing).
Run: `cd dashboard` then `npx vitest run __tests__/betValidate.test.ts` — FAIL (`feed` undefined).

- [ ] **Step 3: Implement**

Create `edge/bets_fields.py`:

```python
"""Provision the Feed attribution field on the Bets table (Metadata API, idempotent —
same pattern as clv_fields). Feed separates the three betting streams' P/L forever:
reasoning (Builder default), market-ev (Feed 2), live-ev (Feed 3, reserved)."""
import requests

FEED_FIELD = {"name": "Feed", "type": "singleSelect",
              "options": {"choices": [{"name": "reasoning"},
                                      {"name": "market-ev"},
                                      {"name": "live-ev"}]}}


def ensure_feed_field(api_key, base_id, table_id, http=requests):
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    r = http.get(f"https://api.airtable.com/v0/meta/bases/{base_id}/tables",
                 headers=headers, timeout=30)
    if r.status_code == 403:
        raise RuntimeError("Airtable PAT lacks schema.bases:write — create the Feed "
                           "singleSelect (reasoning/market-ev/live-ev) via MCP/UI instead")
    if r.status_code >= 300:
        raise RuntimeError(f"schema read failed ({r.status_code})")
    table = next((t for t in r.json().get("tables", []) if t.get("id") == table_id), None)
    if table is None:
        raise RuntimeError(f"table {table_id} not found in base {base_id}")
    if any(f["name"] == "Feed" for f in table.get("fields", [])):
        return []
    resp = http.post(f"https://api.airtable.com/v0/meta/bases/{base_id}/tables/{table_id}/fields",
                     headers=headers, json=FEED_FIELD, timeout=30)
    if resp.status_code >= 300:
        raise RuntimeError(f"field create failed ({resp.status_code}): Feed")
    return ["Feed"]
```

In `edge/clv_run_cli.py`, import and call it in `main()` right after the existing `ensure_clv_fields(...)` call (the nightly idempotent provisioning hook — it has the Airtable key in CI, so no manual step exists anywhere):

```python
from edge.bets_fields import ensure_feed_field
from edge.bets import BETS_TABLE_ID
```

```python
    created_feed = ensure_feed_field(api_key, base, os.environ.get("AIRTABLE_BETS_TABLE_ID", BETS_TABLE_ID))
    if created_feed:
        print("Provisioned Bets field: Feed")
```

Dashboard — `dashboard/lib/betTypes.ts`: add near `PlayType`:

```ts
export type FeedTag = "reasoning" | "market-ev" | "live-ev";
```

and to the `Slip` interface (after `settled_by`): `feed: FeedTag;`

`dashboard/lib/betValidate.ts` — in the returned object of `buildSlipFromInput` (after `settled_by: null,`):

```ts
    feed: (["reasoning", "market-ev", "live-ev"] as const).includes(input.feed as FeedTag)
      ? (input.feed as FeedTag) : "reasoning",
```

(add `FeedTag` to the `betTypes` import).

`dashboard/lib/airtableServer.ts` — in `slipToFields` add `Feed: s.feed,`; in `fieldsToSlip` add:

```ts
    feed: (f["Feed"] === "market-ev" || f["Feed"] === "live-ev") ? f["Feed"] as FeedTag : "reasoning",
```

(add `FeedTag` to its `betTypes` import).

- [ ] **Step 4: Run everything**

Run: `python -m pytest tests/ -q` and `cd dashboard` + `npx vitest run` + `npx tsc --noEmit`.
Expected: ALL PASS (any test constructing a `Slip` literal — e.g. `ledger.test.ts` fixtures — gains `feed: "reasoning",`).

- [ ] **Step 5: Commit**

```bash
git add edge/bets_fields.py edge/clv_run_cli.py tests/test_bets_fields.py dashboard/lib/betTypes.ts dashboard/lib/betValidate.ts dashboard/lib/airtableServer.ts dashboard/__tests__/betValidate.test.ts dashboard/__tests__/ledger.test.ts
git commit -m "feat(ev): Feed attribution — provisioned field + slip plumbing (default reasoning)"
```

---

### Task 7: EV board loader + pure section math

**Files:**
- Create: `dashboard/lib/evBoard.ts`
- Test: `dashboard/__tests__/evBoard.test.ts`

**Interfaces:**
- Produces: `interface EvRow { player: string; prop_type: string; line: number; side: "over" | "under" | null; dfs_platform: string | null; dfs_breakeven: number | null; consensus_p: number | null; market_edge: number | null; books: string[]; line_match: boolean; book_line: number | null; }`, `interface EvBoard { schema_version: number; generated_at: string; sources: Record<string, { ok: boolean; fetched_at?: string; props?: number; error?: string }>; unmatched_count: number; props: EvRow[]; }`; `loadEvBoard(): Promise<EvBoard | null>` (env `EV_BLOB_URL`, null on missing/failed — no fixture fallback: this feed shows honest emptiness); `evSlipProb(rows: EvRow[]): number` (product of `consensus_p` for the chosen side — rows already carry the side-consistent probability); `samePlatform(rows: EvRow[]): boolean`.

- [ ] **Step 1: Write the failing tests**

Create `dashboard/__tests__/evBoard.test.ts`:

```ts
import { describe, it, expect } from "vitest";
import { evSlipProb, samePlatform } from "@/lib/evBoard";
import type { EvRow } from "@/lib/evBoard";

const row = (p: number, platform = "Underdog"): EvRow => ({
  player: "A", prop_type: "Hits", line: 1.5, side: "over", dfs_platform: platform,
  dfs_breakeven: 0.53, consensus_p: p, market_edge: p - 0.53, books: ["dk"],
  line_match: true, book_line: 1.5,
});

describe("EV slip math", () => {
  it("slip win probability is the product of consensus probabilities", () => {
    expect(evSlipProb([row(0.6), row(0.55)])).toBeCloseTo(0.33, 6);
  });
  it("samePlatform guards mixed-platform slips", () => {
    expect(samePlatform([row(0.6), row(0.55)])).toBe(true);
    expect(samePlatform([row(0.6), row(0.55, "PrizePicks")])).toBe(false);
  });
});
```

- [ ] **Step 2: Run to verify failure**

Run: `cd dashboard` then `npx vitest run __tests__/evBoard.test.ts` — FAIL (module missing).

- [ ] **Step 3: Implement `dashboard/lib/evBoard.ts`**

```ts
// Feed 2 (Market EV) board: pure market math, no model/skill values anywhere.
// Loaded from Blob (EV_BLOB_URL); null = honest emptiness, never a fixture.

export interface EvRow {
  player: string; prop_type: string; line: number;
  side: "over" | "under" | null;
  dfs_platform: string | null;
  dfs_breakeven: number | null;
  consensus_p: number | null;      // probability of `side` (side-consistent)
  market_edge: number | null;      // consensus_p - dfs_breakeven
  books: string[];
  line_match: boolean;
  book_line: number | null;
}

export interface EvBoard {
  schema_version: number;
  generated_at: string;
  sources: Record<string, { ok: boolean; fetched_at?: string; props?: number; error?: string }>;
  unmatched_count: number;
  props: EvRow[];
}

export const EV_HIGHLIGHT = 0.03;   // >= +3.0 pts gets the highlight row treatment

export async function loadEvBoard(): Promise<EvBoard | null> {
  const url = process.env.EV_BLOB_URL;
  if (!url) return null;
  try {
    const res = await fetch(url, { cache: "no-store" });
    if (!res.ok) return null;
    return (await res.json()) as EvBoard;
  } catch {
    return null;
  }
}

/** Slip win probability = product of the legs' side-consistent consensus probs.
 * Market math end to end — independence assumed, same-game correlation is the
 * user's call at these sizes. */
export function evSlipProb(rows: EvRow[]): number {
  return rows.reduce((acc, r) => acc * (r.consensus_p ?? 0), 1);
}

export function samePlatform(rows: EvRow[]): boolean {
  return new Set(rows.map((r) => r.dfs_platform)).size <= 1;
}
```

- [ ] **Step 4: Run + commit**

Run: `cd dashboard` then `npx vitest run __tests__/evBoard.test.ts` — ALL PASS.

```bash
git add dashboard/lib/evBoard.ts dashboard/__tests__/evBoard.test.ts
git commit -m "feat(ev): EV board loader + slip probability math"
```

---

### Task 8: `/api/ev` route

**Files:**
- Create: `dashboard/app/api/ev/route.ts`

**Interfaces:**
- Produces: `GET /api/ev` → `{ board: EvBoard | null }`, always 200 (the section renders the stale/offline state on null). Behind the site-wide Basic Auth automatically.

- [ ] **Step 1: Implement `dashboard/app/api/ev/route.ts`**

```ts
import { NextResponse } from "next/server";
import { loadEvBoard } from "@/lib/evBoard";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export async function GET() {
  return NextResponse.json({ board: await loadEvBoard() });
}
```

- [ ] **Step 2: Type check + commit**

Run: `cd dashboard` then `npx tsc --noEmit` — clean.

```bash
git add dashboard/app/api/ev/route.ts
git commit -m "feat(ev): /api/ev route serving the EV board"
```

---

### Task 9: Market EV section — table + slip strip + tab wiring

**Files:**
- Create: `dashboard/components/MarketEv.tsx`
- Modify: `dashboard/components/ViewToggle.tsx` (add `"market"`)
- Modify: `dashboard/components/DashboardShell.tsx` (render it)

**Interfaces:**
- Consumes: `/api/ev` (Task 8), `EvRow`/`EvBoard`/`EV_HIGHLIGHT`/`evSlipProb`/`samePlatform` (Task 7), `POST /api/bets` with `feed: "market-ev"` (Task 6), `multiplierFor`/`potentialPayout` from `@/lib/ledger`, `fmtPct` from `@/lib/format`.
- Interim placement note: this ships as a tab in the current `ViewToggle` ("Market EV"); the redesign (program §A) promotes it to a sidebar workspace — content unchanged.

- [ ] **Step 1: Implement `dashboard/components/MarketEv.tsx`**

```tsx
"use client";
import { useEffect, useMemo, useState } from "react";
import type { EvBoard, EvRow } from "@/lib/evBoard";
import { EV_HIGHLIGHT, evSlipProb, samePlatform } from "@/lib/evBoard";
import { multiplierFor, potentialPayout } from "@/lib/ledger";
import type { Platform } from "@/lib/betTypes";
import { fmtPct } from "@/lib/format";

const rowKey = (r: EvRow) => `${r.player}|${r.prop_type}|${r.line}|${r.side}`;

export function MarketEv() {
  const [board, setBoard] = useState<EvBoard | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [selected, setSelected] = useState<EvRow[]>([]);
  const [stake, setStake] = useState(10);
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => {
    fetch("/api/ev", { cache: "no-store" }).then((r) => r.json())
      .then((j) => { setBoard(j.board ?? null); setLoaded(true); })
      .catch(() => setLoaded(true));
  }, []);

  const edged = useMemo(() => (board?.props ?? []).filter((r) => r.line_match), [board]);
  const near = useMemo(() => (board?.props ?? []).filter((r) => !r.line_match), [board]);
  const platform = (selected[0]?.dfs_platform ?? "Underdog") as Platform;
  const mixOk = samePlatform(selected);
  const canSlip = selected.length >= 2 && selected.length <= 6 && mixOk;
  const winP = evSlipProb(selected);
  let multiplier = 0;
  try { multiplier = canSlip ? multiplierFor(platform, "Power", selected.length, selected.map(() => 1)) : 0; } catch { multiplier = 0; }
  const ev = canSlip && multiplier > 0 ? winP * stake * multiplier - stake : null;

  const toggle = (r: EvRow) =>
    setSelected((s) => s.some((x) => rowKey(x) === rowKey(r)) ? s.filter((x) => rowKey(x) !== rowKey(r)) : [...s, r]);

  async function logSlip() {
    setSaving(true); setMsg(null);
    try {
      const res = await fetch("/api/bets", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          platform, play_type: "Power", stake, feed: "market-ev",
          legs: selected.map((r) => ({ player: r.player, prop_type: r.prop_type, line: r.line,
            side: r.side, american: null, multiplier: 1, edge: r.market_edge })),
        }),
      });
      if (!res.ok) throw new Error(`save failed (${res.status})`);
      setSelected([]); setMsg("Logged to Ledger (market-ev).");
    } catch (e) { setMsg(String(e)); } finally { setSaving(false); }
  }

  if (!loaded) return <div className="mt-4 p-6 text-sm text-neutral-500">Loading market EV…</div>;
  if (!board) return (
    <div className="mt-4 rounded border border-neutral-800 bg-neutral-950 p-6 text-sm text-neutral-500">
      No EV board published yet — the ev robot hasn&apos;t run (or EV_BLOB_URL isn&apos;t set).
    </div>
  );

  const when = new Date(board.generated_at).toLocaleString("en-US",
    { timeZone: "America/New_York", hour: "numeric", minute: "2-digit" }) + " ET";

  return (
    <div className="mt-4 rounded border border-neutral-800 bg-neutral-950 p-4 text-sm">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs uppercase tracking-wide text-neutral-500"
              title="pure market math: sportsbook consensus vs DFS breakevens — no model, no skill">
          Market EV · as of {when}
        </span>
        <span className="flex gap-2 text-xs">
          {Object.entries(board.sources).map(([name, s]) => (
            <span key={name} className={s.ok ? "text-emerald-400" : "text-red-400"}>
              {name} {s.ok ? "✓" : "✗"}
            </span>
          ))}
          <span className="text-neutral-600">unmatched {board.unmatched_count}</span>
        </span>
      </div>

      {edged.length === 0 && <div className="mb-3 text-neutral-600">No exact-line matches right now{Object.values(board.sources).every((s) => !s.ok) ? " — all book sources are dark (stale list)" : ""}.</div>}
      <div className="max-h-[28rem] overflow-y-auto">
        {edged.map((r) => {
          const on = selected.some((x) => rowKey(x) === rowKey(r));
          const hot = (r.market_edge ?? 0) >= EV_HIGHLIGHT;
          return (
            <button key={rowKey(r)} onClick={() => toggle(r)}
              className={`flex w-full items-center justify-between border-b border-neutral-900 py-1 text-left hover:bg-neutral-900 ${on ? "bg-neutral-900" : ""}`}>
              <span>
                <input type="checkbox" readOnly checked={on} className="mr-2 align-middle" />
                {r.player} {r.prop_type} {r.side === "under" ? "u" : "o"}{r.line}
                <span className="ml-2 text-neutral-500">{r.dfs_platform}</span>
              </span>
              <span>
                <span className="mr-3 text-neutral-500">{fmtPct(r.consensus_p)} vs {fmtPct(r.dfs_breakeven)}</span>
                <span className={hot ? "font-medium text-emerald-400" : "text-neutral-300"}>
                  {r.market_edge != null ? `+${(r.market_edge * 100).toFixed(1)}` : "—"}
                </span>
                <span className="ml-2 text-[10px] text-neutral-600">{r.books.join("+")}</span>
              </span>
            </button>
          );
        })}
      </div>

      {near.length > 0 && (
        <details className="mt-2 text-xs text-neutral-600">
          <summary>{near.length} near-matches (books price a different line — different bet, no edge claimed)</summary>
          {near.map((r) => (
            <div key={rowKey(r) + String(r.book_line)} className="py-0.5">
              {r.player} {r.prop_type} — DFS {r.line} vs books {r.book_line}
            </div>
          ))}
        </details>
      )}

      <div className="mt-4 border-t border-neutral-800 pt-3">
        <div className="mb-2 text-xs uppercase tracking-wide text-neutral-500">Slip ({selected.length} legs · {platform})</div>
        {!mixOk && <div className="mb-2 rounded border border-red-900/50 bg-red-950/30 p-2 text-xs text-red-400">Legs span platforms — a slip lives on one app; deselect until one platform remains.</div>}
        <div className="flex flex-wrap items-center gap-3">
          <label className="text-xs text-neutral-500">stake $
            <input type="number" value={stake} min={1} onChange={(e) => setStake(Number(e.target.value))}
              className="ml-1 w-20 rounded border border-neutral-700 bg-neutral-900 px-2 py-1" />
          </label>
          <span className="text-xs text-neutral-500">win {selected.length ? fmtPct(winP) : "—"} · EV {ev != null ? `$${ev.toFixed(2)}` : "—"}{multiplier > 0 ? ` @ ${multiplier}x` : ""}</span>
          <button disabled={!canSlip || saving || stake <= 0} onClick={logSlip}
            className="rounded bg-blue-700 px-3 py-1.5 font-medium text-white disabled:opacity-40">
            {saving ? "Saving…" : "Log slip (market-ev)"}
          </button>
        </div>
        {msg && <div className="mt-2 text-xs text-neutral-400">{msg}</div>}
      </div>
    </div>
  );
}
```

- [ ] **Step 2: Wire the tab**

`dashboard/components/ViewToggle.tsx`: extend the union and add the tab after Builder:

```ts
export type View = "focus" | "board" | "ledger" | "builder" | "clv" | "eval" | "market";
```

```tsx
      {tab("market", "Market EV")}
```

(Match the file's actual current `View` union — it already contains `clv`/`eval`; just add `"market"`.)

`dashboard/components/DashboardShell.tsx`: import `{ MarketEv }` from `./MarketEv` and add a branch beside the `clv` one:

```tsx
      ) : view === "market" ? (
        <MarketEv />
```

- [ ] **Step 3: Full dashboard check + commit**

Run: `cd dashboard` then `npx vitest run`, `npx tsc --noEmit`, `npx next build` — all clean.

```bash
git add dashboard/components/MarketEv.tsx dashboard/components/ViewToggle.tsx dashboard/components/DashboardShell.tsx
git commit -m "feat(ev): Market EV section — edge table, health chips, slip strip"
```

---

### Task 10: Ledger feed filter + per-feed summary; open PR-2

**Files:**
- Modify: `dashboard/components/Ledger.tsx`
- Test: `dashboard/__tests__/ledger.test.ts` (append)

**Interfaces:**
- Consumes: `Slip.feed` (Task 6), existing `summarizeLedger`.
- Produces: a feed `<select>` (All / reasoning / market-ev / live-ev) filtering the slip list AND the summary strip; `summarizeLedger` itself stays untouched (filter before calling — verified by test).

- [ ] **Step 1: Failing test** (append to `dashboard/__tests__/ledger.test.ts`, reusing its slip fixture helper; if the file has none, build full `Slip` literals inline — every field of the `Slip` interface from `dashboard/lib/betTypes.ts`, with `legs: []`, `settled_by: null`)

```ts
  it("per-feed summaries come from filtering before summarizing", () => {
    const slips = [
      { ...slipFixture(), feed: "reasoning" as const, result: "Win" as const, stake: 10, multiplier: 3, actual_pl: 20 },
      { ...slipFixture(), feed: "market-ev" as const, result: "Loss" as const, stake: 10, multiplier: 3, actual_pl: -10 },
    ];
    const mkt = summarizeLedger(slips.filter((s) => s.feed === "market-ev"));
    expect(mkt.pl).toBe(-10);
    expect(mkt.wins).toBe(0);
    expect(summarizeLedger(slips).pl).toBe(10);
  });
```

- [ ] **Step 2: Run to verify it fails** (only if fixtures lack `feed` — then it's a type error; after Task 6 the fixture update makes this pass immediately, which is fine: it pins the contract)

Run: `cd dashboard` then `npx vitest run __tests__/ledger.test.ts`

- [ ] **Step 3: Implement in `dashboard/components/Ledger.tsx`**

Add state + filter near the top of the component:

```tsx
  const [feed, setFeed] = useState<"all" | FeedTag>("all");
  const visible = feed === "all" ? slips : slips.filter((s) => s.feed === feed);
```

(import `FeedTag` from `@/lib/betTypes`; compute the existing summary from `visible` instead of `slips`; render the existing list from `visible`.) Add the selector next to the Ledger heading:

```tsx
        <select value={feed} onChange={(e) => setFeed(e.target.value as "all" | FeedTag)}
          className="rounded border border-neutral-700 bg-neutral-900 px-2 py-1 text-xs">
          <option value="all">all feeds</option>
          <option value="reasoning">reasoning</option>
          <option value="market-ev">market-ev</option>
          <option value="live-ev">live-ev</option>
        </select>
```

And tag each slip row with its feed (small label beside the platform):

```tsx
        <span className={`ml-2 text-[10px] uppercase tracking-wide ${s.feed === "market-ev" ? "text-blue-400" : s.feed === "live-ev" ? "text-amber-400" : "text-neutral-600"}`}>{s.feed}</span>
```

- [ ] **Step 4: Full check + PR-2**

Run: `cd dashboard` then `npx vitest run`, `npx tsc --noEmit`, `npx next build` — all clean. `python -m pytest tests/ -q` — clean.

```bash
git add dashboard/components/Ledger.tsx dashboard/__tests__/ledger.test.ts
git commit -m "feat(ev): ledger feed filter + per-feed P/L attribution"
git push -u origin feat/ev-section
gh pr create --title "feat: Market EV dashboard section + Feed attribution" --body "Feed field (provisioned nightly, idempotent), slip plumbing defaults to reasoning, /api/ev + Market EV tab (edge table, source health, 2-6 leg slip strip posting feed=market-ev), ledger feed filter. Per docs/superpowers/specs/2026-07-06-the-edge-market-ev-feed-design.md."
```

After review: `gh pr merge --merge`.

---

### Task 11: Final verification + env + deploy (manual gates)

- [ ] **Step 1: Green sweep on `main`**

```bash
git checkout main
git pull
python -m pytest tests/ -q
```

Then `cd dashboard`: `npx vitest run`, `npx tsc --noEmit`, `npx next build` — all clean.

- [ ] **Step 2: Set the EV Blob URL on Vercel** (value = the stable URL from Task 5's first run; re-run `gh workflow run ev.yml` + `gh run view --log` if it wasn't captured)

```bash
cd dashboard
npx vercel env add EV_BLOB_URL production
```

- [ ] **Step 3: Provision check** — `gh workflow run clv.yml`, then `gh run view --log | grep -i "Provisioned"` → `Provisioned Bets field: Feed` on first run (silent thereafter). If it failed with the PAT-scope error, create the Feed field via the Airtable MCP/UI per the error message.

- [ ] **Step 4: MANUAL — deploy (needs explicit per-session OK)**

```bash
cd dashboard
npx vercel --prod --yes
```

- [ ] **Step 5: Post-deploy smoke**

- Market EV tab renders: either edged rows (books alive from CI) or the honest "sources dark / no matches" state with red chips — both correct.
- Select 2 same-platform rows → slip strip shows win% and EV → Log slip → row appears in Ledger tagged `market-ev`; feed filter isolates it; `reasoning` filter shows old slips.
- Builder still saves with `feed: reasoning` (log one test slip or verify the POST payload).
- Record in the PR comment which book sources are alive from CI — that's the fact that decides whether the Pinnacle/DK story needs revisiting before the Live build.

---

## Out of scope (per spec)

Dashboard redesign (program §A — this section moves into the sidebar then). Live EV (program §C — reuses `edge/ev.py` verbatim). Eval per-feed panels. Paid feeds. Auto-bet placement (never). Non-MLB leagues (DK event group / Pinnacle league / FD eventType ids are parameters already). BetOnline + Bookmaker/CRIS scrapers (sharp but offshore + heavily bot-protected — attempt only after this pipeline proves out). Consensus book-weighting (Pinnacle > FanDuel > DK — implement only once health data shows which sources are reliably alive; simple mean until then).
