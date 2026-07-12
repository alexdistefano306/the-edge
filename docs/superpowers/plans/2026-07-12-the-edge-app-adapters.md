# Per-App Adapters + Registry Guards + Scheduled Re-Sharpness Plan (Plan 2)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn the 8-app recon verdicts into shippable adapters. Add one independently-droppable PR per reachable app — 2 GO now (**ParlayPlay**, **ProphetX**), 3 GO-local (**OnyxOdds**, **Sleeper**, **Boom**) — each emitting `edge/sources.normalize_prop` shapes with `platform` == its lowercase `edge/apps.py` registry key, wired into the shared board behind the foundation's tier machinery (PR #51). Add the final-review carry-forward guards (lowercase-key invariant + the deferred coverage tests), a scheduled sharpness re-classification piggybacking `calibrate-dispersion.yml`, and the deferred Airtable enum path. Document the 3 NO-GO apps as `leagues.py`-style exclusions.

**Architecture:** Every app adapter is a pure parser (`edge/data/<app>.py`) over a captured fixture, plus ONE `edge/apps.py` registry entry, plus a one-line append to the runner's app-fetcher list. Adapters produce the same normalized DFS-prop shape PP/UD already produce (`platform` = registry key, per-pick odds in the Underdog `odds` shape). They merge into the per-league DFS board (`dedupe_props(merge_boards(...))`) so the foundation's `ev_rows(app_markets=)` tiers see them via `edge.anchor.app_book_rows`: registry **targets** are priced against sharp/anchor/soft probabilities (`_breakevens` reads their prices), registry **anchors** feed the `anchor_app` tier and are never bet targets. The generic `app_fetchers` plumbing added in Task 1 (a one-time `build_board` change) is reused by every later adapter — cloud apps ride `ev_run_cli`, `local_only` apps ride `ev_run_local` only.

**Tech Stack:** Python 3.14 stdlib only (no scipy — `lines.py` precedent), pytest; real python at `AppData\Local\Python\pythoncore-3.14-64`. Run tests with `python -m pytest tests -q` from repo root.

**Spec:** `docs/superpowers/specs/2026-07-11-the-edge-apps-crossapp-ev-design.md`
**Recon:** `docs/recon/2026-07-12-app-recon.md`
**Foundation (prereq, PR #51):** `docs/superpowers/plans/2026-07-12-the-edge-crossapp-ev-foundation.md` — provides `edge/apps.py` (empty `APPS`, `target_apps()`/`anchor_apps()`), `edge/anchor.py` (`sharpness_report`, `exclude_book`, `app_book_rows`, `SHARPNESS_*`/`SOFT_MIN_BOOKS`), `edge/ev.py` (`consensus(keep_by_book=)`, registry-driven `_breakevens`, tiered `ev_rows(app_markets=)`, `TIER_HIGHLIGHT`), `edge/ev_run_cli.py` `build_board` tier wiring, `edge/recon_sharpness_cli.py`, and the `cs2`/`lol`/`soccer` disabled league entries + esports/soccer aliases.

## Global Constraints

- **Foundation-first.** This plan assumes `feat/crossapp-ev-foundation` (PR #51) is merged to `main`. Every task branches off `main`. Do not re-implement foundation symbols; import them.
- **MLB/WNBA/tennis sharp-anchored `ev_rows` stays byte-identical.** After each task run `python -m pytest tests/test_ev_regression.py -q`; if `test_ev_rows_golden_unchanged` fails, the change perturbed the sharp path — fix the change, never the fixture.
- **Platform string is canonical and lowercase.** An app's `platform` value on its props, the `book` value `app_book_rows` derives, and its `edge/apps.py` registry key are the **same lowercase string** (`"parlayplay"`, `"prophetx"`, `"onyxodds"`, `"sleeper"`, `"boom"`). Task 3's invariant guard makes a mixed-case key a loud failure.
- **Registry entry schema (foundation `edge/apps.py` docstring):** `{"kind": "pickem"|"sportsbook", "role": "target"|"anchor", "enabled": bool, "local_only": bool}` plus, for `kind == "pickem"` only, `"base_decimal": float` and `"flat_multiplier": float|None`. `sportsbook` apps price per-pick American; `pickem` apps price via `edge.odds.dfs_breakeven(base_decimal, multiplier)`.
- **Anchor vs target is earned, not assumed.** An app registers `role: "anchor"` ONLY after `edge/recon_sharpness_cli.py` passes the spec bar on a **fresh live** capture (median `|p_app − p_sharp| < 0.015` over ≥ 50 overlapping two-sided props). Until then it registers `role: "target"`. ProphetX is the expected anchor (exchange) but must pass the test in Task 2.
- **Adapters are never fatal.** Every fetch rides `_pull_into` (or the shared-payload fail-soft) so a blocked/rotated/auth-expired app marks its lane `ok:false` in the envelope and the run continues (FD/DK convention).
- **`local_only` apps never touch CI.** They append only to `ev_run_local`'s fetcher list and require the user's own logged-in session; `ev_run_cli` (CI) never fetches them. A cloud run reports them as absent (skipped), exactly like DK's CI behavior.
- **Reversible-by-default.** One branch → PR → merge-commit per task; each app PR is independently droppable and never blocks another. Commit after every task (message given per task). **Never push** from the plan-authoring session.
- **Deferred per spec (do NOT do inside adapter PRs):** the actual `role` flip from a re-sharpen result (human-reviewed one-line registry edit, mirroring how `DISPERSION` constants are updated by hand); Airtable enum writes (Task 10, per-enable); projection models / skill content / Feed 3 extension / golf / UFC.

## File Structure

| File | Task | Responsibility |
|---|---|---|
| `edge/data/parlayplay.py` (new) | 1 | ParlayPlay `crossgame/offering` parser + fetch; `app_fetchers` plumbing lives in the same PR |
| `edge/ev_run_cli.py` (modify) | 1 | `build_board(app_fetchers=)` merges registry-app boards into the DFS board; dynamic source lanes |
| `edge/data/prophetx.py` (new) | 2 | ProphetX exchange `events/{id}/markets` parser + fetch; anchor-candidate |
| `edge/ev_run_local.py` (modify) | 5–7 | local-only app fetchers appended here only |
| `edge/data/onyxodds.py`, `edge/data/sleeper.py`, `edge/data/boom.py` (new) | 5,6,7 | GO-local adapters (user-session payloads) |
| `edge/apps.py` (modify) | 1,2,5,6,7,8 | one registry entry per adapter; NO-GO exclusion note block (Task 8) |
| `edge/apps.py` guard (modify) | 3 | import-time lowercase-key assert |
| `tests/test_apps.py` (append) | 3 | key-invariant test |
| `tests/test_ev.py` (append) | 4 | pickem `_breakevens`, anchor-skip `_breakevens` |
| `tests/test_ev_run_cli.py` (append) | 4 | keep_by_book soft-survival, `fd: None` no-crash |
| `edge/resharpen_run_cli.py` (new) | 9 | weekly sharpness re-run over enabled cloud apps → report |
| `.github/workflows/calibrate-dispersion.yml` (modify) | 9 | one extra step invoking the re-sharpen CLI |
| `edge/app_enums.py` (new) | 10 | idempotent Airtable book/league singleSelect provisioning (deferred, per-enable) |
| `tests/data/test_parlayplay.py`, `test_prophetx.py`, `test_onyxodds.py`, `test_sleeper.py`, `test_boom.py` (new) | 1,2,5,6,7 | fixture-driven parser tests |
| `tests/fixtures/recon/<app>_sample.json` | 1,2,5,6,7 | captured payloads (PP/PX staged already; locals captured in-task) |
| `docs/recon/2026-07-12-app-recon.md` (modify) | 2,8 | ProphetX verdict finalized; NO-GO exclusion cross-reference |

---

### Task 1: ParlayPlay adapter (GO, cloud target) + generic app-fetcher plumbing

Easiest first: a public JSON board captured live, staged fixtures in hand, clean two-sided prices. This PR also lands the one-time `build_board` change every later adapter reuses.

**Files:**
- Create: `edge/data/parlayplay.py`
- Create: `tests/data/test_parlayplay.py`
- Modify: `edge/apps.py` (one entry), `edge/ev_run_cli.py` (`app_fetchers`)
- Fixture (already staged): `tests/fixtures/recon/parlayplay_sample.json`, `tests/fixtures/recon/parlayplay_rows.json`

**Interfaces:**
- Produces: `parse_offering(payload, league_key, mlb_team_names=True) -> list[normalize_prop]` (platform `"parlayplay"`, per-pick American odds in the UD `odds` shape), `fetch_offering() -> payload`, `LEAGUE_SHORT` map.
- Consumes: `edge.sources.normalize_prop`/`canonical_stat`, `edge.data.teams.full_name`.
- `build_board` gains `app_fetchers=()`; `ev_run_cli.CLOUD_APP_FETCHERS` gets the ParlayPlay entry.

- [ ] **Step 1: Write the failing parser test (`tests/data/test_parlayplay.py`)**

```python
"""ParlayPlay adapter: parses the staged crossgame/offering capture into the
canonical DFS-prop shape. Numbers asserted against tests/fixtures/recon/
parlayplay_rows.json (the same live capture, normalized to book-row form)."""
import json
from pathlib import Path

from edge.data.parlayplay import parse_offering, _decimal_to_american

FIX = Path(__file__).parents[1] / "fixtures" / "recon"


def _sample():
    return json.loads((FIX / "parlayplay_sample.json").read_text(encoding="utf-8"))


def test_decimal_to_american_matches_captured_conversions():
    assert _decimal_to_american(2.44) == 144      # >= 2.0 -> (d-1)*100
    assert _decimal_to_american(1.34) == -294     # < 2.0  -> -100/(d-1)
    assert _decimal_to_american(1.6) == -167
    assert _decimal_to_american(0.0) is None       # 0.0 == side not offered
    assert _decimal_to_american(None) is None


def test_parses_mlb_main_lines_with_two_sided_and_one_sided():
    props = parse_offering(_sample(), "mlb", mlb_team_names=True)
    by = {(p["player"], p["prop_type"]): p for p in props}
    assert all(p["platform"] == "parlayplay" for p in props)

    hits = by[("Gunnar Henderson", "Hits")]           # main line 1.5, both sides
    assert hits["line"] == 1.5
    assert hits["odds"]["over"]["american"] == 144
    assert hits["odds"]["under"]["american"] == -294
    assert hits["team"] == "Baltimore Orioles"         # full_name (mlb_team_names=True)

    hrr = by[("Gunnar Henderson", "Hits + Runs + RBIs")]  # main line one-sided
    assert hrr["odds"]["over"]["american"] == -167
    assert hrr["odds"]["under"]["american"] is None

    singles = by[("Gunnar Henderson", "Singles")]
    assert (singles["odds"]["over"]["american"], singles["odds"]["under"]["american"]) == (-156, -106)


def test_parses_wnba_and_keeps_raw_abbr_when_not_mlb():
    props = parse_offering(_sample(), "wnba", mlb_team_names=False)
    stew = {p["prop_type"]: p for p in props if p["player"] == "Breanna Stewart"}
    assert stew["Points"]["odds"]["over"]["american"] == -115
    assert stew["Points"]["odds"]["under"]["american"] == -132
    assert stew["Rebounds"]["odds"]["under"]["american"] is None   # main line one-sided
    assert stew["Assists"]["odds"]["under"]["american"] == 113
    assert stew["Points"]["team"] == "NYL"             # raw abbr, NOT full_name


def test_wrong_league_key_yields_nothing():
    assert parse_offering(_sample(), "nhl") == []      # PP short not carried here
    assert parse_offering(_sample(), "unknown-key") == []
```

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/data/test_parlayplay.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'edge.data.parlayplay'`

- [ ] **Step 3: Implement `edge/data/parlayplay.py`**

```python
"""ParlayPlay board adapter (GO, cloud — recon 2026-07-12). One public GET returns
the whole board; we emit each stat's MAIN line as a canonical DFS prop priced from
its two-sided decimal alt-line (ParlayPlay is a bet TARGET, registry kind
'sportsbook'). decimalPrice 0.0 means "side not offered" -> None (one-sided).

Header gotcha (load-bearing, recon): the JSON API is Cloudflare-fronted and needs
ALL THREE of User-Agent + X-Requested-With:XMLHttpRequest + X-Parlay-Request:1
together; a bare or partial header set gets the JS-challenge page or a flat 403.
Same-origin only — there is NO api.parlayplay.io."""
import requests

from edge.sources import normalize_prop, canonical_stat
from edge.data.teams import full_name

OFFERING_URL = "https://parlayplay.io/api/v1/crossgame/offering/"
HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "application/json",
           "X-Requested-With": "XMLHttpRequest", "X-Parlay-Request": "1"}

# league registry key -> ParlayPlay match.league.leagueNameShort (uppercased at
# compare time). cs2/soccer shorts are recon-gated: verify the raw label on a live
# slate before that league enables (esports sport-id 171 labeled CS2 "CSGO").
LEAGUE_SHORT = {"mlb": "MLB", "wnba": "WNBA", "tennis": "TENNIS",
                "cs2": "CS2", "soccer": "SOCCER"}


def _decimal_to_american(d):
    """ParlayPlay decimal price -> American int. 0.0/None/<=1.0 == not offered."""
    if d in (None, 0, 0.0):
        return None
    d = float(d)
    if d <= 1.0:
        return None
    return int(round((d - 1.0) * 100.0)) if d >= 2.0 else int(round(-100.0 / (d - 1.0)))


def parse_offering(payload, league_key, mlb_team_names=True):
    """crossgame/offering payload -> normalized props for ONE league. Emits the
    isMainLine value per stat (the standard displayed line the user bets); returns
    [] for a league ParlayPlay does not carry."""
    short = LEAGUE_SHORT.get(league_key)
    if short is None:
        return []
    props = []
    for off in (payload or {}).get("offerings", []):
        match = off.get("match") or {}
        if str((match.get("league") or {}).get("leagueNameShort") or "").upper() != short:
            continue
        player = (off.get("player") or {}).get("fullName")
        if not player:
            continue
        team = ((off.get("player") or {}).get("team") or {}).get("teamAbbreviation")
        for stat in off.get("stats", []):
            values = ((stat.get("altLines") or {}).get("values")) or []
            main = next((v for v in values if v.get("isMainLine")), None)
            if main is None or main.get("selectionPoints") is None:
                continue
            oa = _decimal_to_american(main.get("decimalPriceOver"))
            ua = _decimal_to_american(main.get("decimalPriceUnder"))
            if oa is None and ua is None:
                continue
            props.append(normalize_prop(
                player=player,
                prop_type=canonical_stat(stat.get("challengeName")),
                line=main.get("selectionPoints"),
                platform="parlayplay",
                team=full_name(team) if (mlb_team_names and team) else team,
                odds={"over": {"american": oa, "multiplier": None},
                      "under": {"american": ua, "multiplier": None}}))
    return props


def fetch_offering():
    """One GET returns the entire board (~6MB, no pagination). Callers slice it via
    parse_offering(league_key=...). Raises on hard failure (caller is fail-soft)."""
    r = requests.get(OFFERING_URL, headers=HEADERS, timeout=25)
    r.raise_for_status()
    return r.json()
```

- [ ] **Step 4: Register ParlayPlay in `edge/apps.py`**

Add ONE entry inside `APPS`:

```python
APPS = {
    "parlayplay": {"kind": "sportsbook", "role": "target", "enabled": True,
                   "local_only": False},
}
```

- [ ] **Step 5: Add the generic `app_fetchers` plumbing to `edge/ev_run_cli.py`**

Import the adapter and declare the cloud fetcher list (each later cloud adapter appends one dict):

```python
from edge.data import parlayplay as _parlayplay

# Registry apps with local_only False. Each: one shared-payload GET (fetched ONCE,
# like Underdog) + a parse_fn(payload, league_key, cfg) -> props. Fail-soft: a dead
# payload marks every league dead for that app. ev_run_local extends this list with
# the local_only apps.
CLOUD_APP_FETCHERS = [
    {"name": "parlayplay", "payload_fn": _parlayplay.fetch_offering,
     "parse_fn": lambda payload, key, cfg: _parlayplay.parse_offering(
         payload, key, mlb_team_names=cfg["mlb_team_names"])},
]
```

Extend `build_board`'s signature with `app_fetchers=()` and, at the top (beside the Underdog shared fetch), pre-fetch each app payload ONCE:

```python
    # Registry-app boards: each fetched once (whole-board GET), parsed per league.
    app_payloads = {}
    for af in app_fetchers:
        try:
            app_payloads[af["name"]] = (af["payload_fn"](), None)
        except Exception as e:
            print(f"{af['name']}: DEAD ({e})")
            app_payloads[af["name"]] = (None, str(e)[:200])
```

Inside the league loop, build `app_props` and fold them into the DFS board (the `market =` / `dfs =` / `priced =` / `tiers =` block is the foundation's Task 6 code — only the two lines marked below change):

```python
        market = consensus(book_rows)
        app_props = []
        for af in app_fetchers:                                   # <- new loop
            payload, err = app_payloads[af["name"]]
            lane = src.setdefault(af["name"], {"leagues": {}})
            if payload is None:
                lane["leagues"][key] = {"ok": False, "props": 0,
                                        "error": err or "payload unavailable"}
                continue
            app_props += _pull_into(lane, af["name"], key,
                                    lambda af=af, payload=payload: af["parse_fn"](payload, key, cfg))
        dfs = dedupe_props(merge_boards(pp_props, ud_props, app_props))   # <- app_props added
        priced = app_book_rows(dfs)
        tiers = []
        anchor_names = set(anchor_apps())
        anchor_rows = [r for r in priced if r["book"] in anchor_names]
        if anchor_rows:
            tiers.append(("anchor_app", consensus(anchor_rows, keep_by_book=True)))
        if priced:
            tiers.append(("soft", consensus(priced, keep_by_book=True)))
        rows_k, unmatched_k = ev_rows(dfs, market, app_markets=tiers or None)
```

Generalize the source finalization so dynamic app lanes appear in the envelope (replace the fixed 4-name loop):

```python
    sources = {"dk": _finalize({"leagues": dk_leagues_health}, now)}
    for name in src:                                              # was: for name in (fixed 4)
        sources[name] = _finalize(src[name], now)
```

Pass the list from `main`:

```python
    env, failing = build_board(
        leagues, dk_rows, dk_health,
        pinnacle_fn=fetch_pinnacle_props, fanduel_fn=fetch_fd_props, pp_fn=fetch_pp,
        ud_payload_fn=fetch_ud_payload, ud_parse_fn=parse_ud, pacing_s=PP_PACING_S,
        app_fetchers=CLOUD_APP_FETCHERS)
```

- [ ] **Step 6: Run the adapter, ev, runner and regression suites**

Run: `python -m pytest tests/data/test_parlayplay.py tests/test_apps.py tests/test_ev_run_cli.py tests/test_ev_run_local.py tests/test_ev_regression.py -v`
Expected: all PASS. The golden guard proves the sharp path is untouched; the existing `build_board` tests still pass because `app_fetchers` defaults to `()`.

- [ ] **Step 7: Commit + PR**

```bash
git checkout main && git pull && git checkout -b feat/app-parlayplay
git add edge/data/parlayplay.py tests/data/test_parlayplay.py edge/apps.py edge/ev_run_cli.py
git commit -m "feat(apps): ParlayPlay adapter (cloud target) + generic app-fetcher plumbing"
```

---

### Task 2: ProphetX adapter (GO, cloud) — anchor candidate, role finalized by sharpness run

Public P2P exchange, two-sided American with order-book depth. Expected `role: "anchor"` but the verdict is *earned* by running the sharpness test on a fresh live capture.

**Files:**
- Create: `edge/data/prophetx.py`
- Create: `tests/data/test_prophetx.py`
- Modify: `edge/apps.py` (one entry), `edge/ev_run_cli.py` (`CLOUD_APP_FETCHERS` append), `docs/recon/2026-07-12-app-recon.md` (finalize verdict)
- Fixture (already staged): `tests/fixtures/recon/prophetx_sample.json`, `tests/fixtures/recon/prophetx_rows.json`

**Interfaces:**
- Produces: `parse_markets(markets, league_key=None, mlb_team_names=False) -> list[normalize_prop]` (platform `"prophetx"`, one prop per marketLine so multi-line depth feeds `anchor_app` line-gap translation), `fetch_prophetx_board(league_key)`.
- Consumes: `edge.sources.normalize_prop`/`canonical_stat`.

- [ ] **Step 1: Write the failing parser test (`tests/data/test_prophetx.py`)**

```python
"""ProphetX exchange adapter: parses the staged events/{id}/markets capture. The
player name is the market 'name' minus its stat-label suffix; prop_type is
categoryName; each marketLine is one fixed line, top-of-book best price per side.
Numbers asserted against tests/fixtures/recon/prophetx_rows.json."""
import json
from pathlib import Path

from edge.data.prophetx import parse_markets, _player_from

FIX = Path(__file__).parents[1] / "fixtures" / "recon"


def _sample():
    return json.loads((FIX / "prophetx_sample.json").read_text(encoding="utf-8"))


def test_player_from_strips_stat_label_suffix():
    assert _player_from("Robert Gasser Total Pitching Strikeouts", "Strikeouts") == "Robert Gasser"
    assert _player_from("Breanna Stewart Total Rebounds", "Rebounds") == "Breanna Stewart"
    assert _player_from("Paul Skenes Runs Allowed", "Runs Allowed") == "Paul Skenes"


def test_parses_mlb_two_sided_and_one_sided_lines():
    props = parse_markets(_sample()["mlb_event_markets"], league_key="mlb")
    assert all(p["platform"] == "prophetx" for p in props)
    by = {(p["player"], p["line"]): p for p in props if p["prop_type"] == "Strikeouts"}

    gasser = by[("Robert Gasser", 4.5)]                # two-sided
    assert gasser["odds"]["over"]["american"] == -172
    assert gasser["odds"]["under"]["american"] == 136

    mis = by[("Jacob Misiorowski", 8.5)]               # under-only (over levels empty)
    assert mis["odds"]["over"]["american"] is None
    assert mis["odds"]["under"]["american"] == 111


def test_parses_wnba_market():
    props = parse_markets(_sample()["wnba_event_markets"], league_key="wnba")
    stew = next(p for p in props if p["player"] == "Breanna Stewart" and p["prop_type"] == "Rebounds")
    assert stew["line"] == 7.5
    assert stew["odds"]["over"]["american"] == -178
    assert stew["odds"]["under"]["american"] == -355


def test_market_with_no_priced_level_is_dropped():
    empty = [{"name": "Nobody Total Hits", "categoryName": "Hits",
              "subType": "player_total_hits",
              "marketLines": [{"selections": [[], []]}]}]
    assert parse_markets(empty) == []
```

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/data/test_prophetx.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'edge.data.prophetx'`

- [ ] **Step 3: Implement `edge/data/prophetx.py`**

```python
"""ProphetX adapter (GO, cloud, anchor CANDIDATE — recon 2026-07-12). A public P2P
betting exchange: unauthenticated /trade/public/api/v2/events/{id}/markets returns
two-sided American prices with real order-book depth. We take top-of-book (best
resting price) per side. One prop per marketLine (a market carries several fixed
lines) so the anchor_app tier has multiple points to translate across.

Registry role is decided by edge/recon_sharpness_cli.py on a fresh live capture
(Task 2 Step 5), NOT here. Player name is not its own field: it's the market 'name'
minus its stat-label suffix (categoryName words + generic qualifiers), which
extracts UTF-8 names ('Gary Sánchez', 'María Conde') correctly."""
from edge.sources import normalize_prop, canonical_stat

BASE = "https://www.prophetx.co/trade/public/api"
# league registry key -> ProphetX tournament 'type'/sport filter used by
# fetch_prophetx_board's discovery call (recon: MLB/WNBA/tennis/soccer carried;
# NO esports). Opaque eventId ranges differ per sport; discovery yields them.
_SPORTS = {"mlb": "baseball", "wnba": "basketball", "tennis": "tennis", "soccer": "soccer"}
_QUALIFIERS = {"total", "pitching", "batting", "made", "player", "allowed"}


def _player_from(name, category):
    """Market 'name' minus its trailing stat-label words. Deterministic: strip
    trailing tokens that are in the categoryName OR a generic qualifier set."""
    stop = _QUALIFIERS | {t.lower() for t in (category or "").split()}
    words = (name or "").split()
    while words and words[-1].lower() in stop:
        words.pop()
    return " ".join(words)


def _top(levels):
    """Best (top-of-book) (american, line) from a side's best-first level list."""
    for lvl in levels or []:
        odds = lvl.get("odds")
        if odds is not None:
            return int(odds), lvl.get("line")
    return None, None


def parse_markets(markets, league_key=None, mlb_team_names=False):
    """A list of ProphetX market dicts -> normalized props (platform 'prophetx').
    league_key is informational only (rows join by player/prop/line)."""
    props = []
    for m in markets or []:
        category = m.get("categoryName")
        player = _player_from(m.get("name"), category)
        if not player:
            continue
        prop_type = canonical_stat(category)
        for ml in m.get("marketLines", []):
            sels = ml.get("selections") or [[], []]
            over_odds, over_line = _top(sels[0] if len(sels) > 0 else [])
            under_odds, under_line = _top(sels[1] if len(sels) > 1 else [])
            line = over_line if over_line is not None else under_line
            if line is None:
                continue
            props.append(normalize_prop(
                player=player, prop_type=prop_type, line=line, platform="prophetx",
                odds={"over": {"american": over_odds, "multiplier": None},
                      "under": {"american": under_odds, "multiplier": None}}))
    return props


def fetch_prophetx_board(league_key):
    """Discover the league's live events, then pull + parse each event's markets.
    Network only (untested); parse_markets is the pure, tested core. Returns [] for
    an unsupported league. Brotli responses auto-decompress under requests/httpx."""
    import requests
    sport = _SPORTS.get(league_key)
    if sport is None:
        return []
    hdr = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
    tours = requests.get(f"{BASE}/v1/tournaments",
                         params={"expand": "events", "type": "highlight", "limit": 150},
                         headers=hdr, timeout=25)
    tours.raise_for_status()
    event_ids = _event_ids_for_sport(tours.json(), sport)
    out = []
    for eid in event_ids:
        try:
            r = requests.get(f"{BASE}/v2/events/{eid}/markets", headers=hdr, timeout=25)
            r.raise_for_status()
            out += parse_markets((r.json() or {}).get("markets") or r.json(), league_key)
        except Exception as exc:  # noqa: BLE001 - one dead event must not kill the pull
            print(f"[prophetx] event {eid} failed: {exc}")
    return out


def _event_ids_for_sport(tournaments_json, sport):
    """Numeric eventIds under tournaments matching `sport` (shape verified live at
    wire time; recon captured tournaments?expand=events). Best-effort/defensive."""
    ids = []
    for t in (tournaments_json or {}).get("tournaments", []) or []:
        if sport not in str(t.get("sport") or t.get("name") or "").lower():
            continue
        for ev in t.get("events", []) or []:
            eid = ev.get("eventId") or ev.get("id")
            if eid is not None:
                ids.append(eid)
    return ids
```

- [ ] **Step 4: Register ProphetX (provisional `role: "target"`) + wire the cloud fetcher**

In `edge/apps.py`, add the entry — start conservative until Step 5 passes:

```python
    "prophetx": {"kind": "sportsbook", "role": "target", "enabled": True,
                 "local_only": False},   # role -> "anchor" ONLY after Step 5 passes
```

In `edge/ev_run_cli.py`, append to `CLOUD_APP_FETCHERS`:

```python
    {"name": "prophetx", "payload_fn": lambda: True,   # truthy sentinel: no shared payload
     "parse_fn": lambda payload, key, cfg: _prophetx.fetch_prophetx_board(key)},
```

with `from edge.data import prophetx as _prophetx` at the top. ProphetX has no single whole-board GET — it discovers per league — so `payload_fn` returns the truthy sentinel `True` (NOT `None`, which `build_board`'s payload-fail-soft branch would treat as a dead payload and skip). `parse_fn` ignores `payload` and calls `fetch_prophetx_board(key)`, whose own per-event try/except keeps it fail-soft.

- [ ] **Step 5: RUN the sharpness test on a FRESH live capture and finalize the role**

The staged `prophetx_rows.json` is 44 rows (35 two-sided) — below the ≥ 50 bar, for schema only. Capture a fresh live board and run the foundation CLI:

```bash
# On a live MLB+WNBA slate, capture normalized book rows to a rows file:
python -m edge.data.prophetx_capture > tests/fixtures/recon/prophetx_live_rows.json   # or hand-capture
python -m edge.recon_sharpness_cli tests/fixtures/recon/prophetx_live_rows.json
```

Read the printed `{"n", "median_gap", "anchor_grade"}`:
- If `anchor_grade` is `true` (n ≥ 50 and median_gap < 0.015): change the registry `role` to `"anchor"`. ProphetX now feeds the `anchor_app` tier and `_breakevens` will never treat it as a bet target.
- If `anchor_grade` is `false`: leave `role: "target"`. Record the measured `median_gap`/`n` either way in `docs/recon/2026-07-12-app-recon.md` under the ProphetX section (turning the recon's "anchor candidate" into a dated verdict).

> The capture helper (`prophetx_capture`) is a thin local script that calls `fetch_prophetx_board("mlb")`+`("wnba")` and prints `edge.anchor.app_book_rows(...)` — book-row shape the CLI's `sys.argv[1]` consumes. It is not unit-tested (network).

- [ ] **Step 6: Run suites**

Run: `python -m pytest tests/data/test_prophetx.py tests/test_apps.py tests/test_ev_run_cli.py tests/test_ev_regression.py -v`
Expected: all PASS.

- [ ] **Step 7: Commit + PR**

```bash
git checkout main && git pull && git checkout -b feat/app-prophetx
git add edge/data/prophetx.py tests/data/test_prophetx.py edge/apps.py edge/ev_run_cli.py docs/recon/
git commit -m "feat(apps): ProphetX exchange adapter + sharpness-run role verdict"
```

---

### Task 3: Registry lowercase-key invariant guard (final-review carry-forward)

Turn the silent "a mixed-case registry key never prices (because `_breakevens` lowercases `platform` and compares to `APPS` keys) " footgun into a loud import-time failure.

**Files:**
- Modify: `edge/apps.py`
- Append: `tests/test_apps.py`

**Interfaces:**
- Produces: an import-time assertion; `edge.apps` raises `AssertionError` if any key is not `== key.lower()`.

- [ ] **Step 1: Append the failing test to `tests/test_apps.py`**

```python
def test_every_registry_key_is_lowercase():
    from edge import apps
    assert all(k == k.lower() for k in apps.APPS), \
        "edge/apps.py keys must be lowercase — they are compared against the "
        "lowercased platform string in ev._breakevens; a mixed-case key silently never prices"


def test_mixed_case_key_trips_the_import_guard():
    import importlib
    from edge import apps
    apps.APPS["ParlayPlay"] = {"kind": "sportsbook", "role": "target",
                               "enabled": True, "local_only": False}
    try:
        with pytest.raises(AssertionError):
            apps._assert_lowercase_keys()
    finally:
        apps.APPS.pop("ParlayPlay", None)
```

(Add `import pytest` to the test file's imports if absent.)

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/test_apps.py -k "lowercase or import_guard" -v`
Expected: FAIL — `AttributeError: module 'edge.apps' has no attribute '_assert_lowercase_keys'`

- [ ] **Step 3: Implement the guard in `edge/apps.py`**

At the bottom of the module, after `APPS` is fully populated:

```python
def _assert_lowercase_keys(registry=None):
    r = APPS if registry is None else registry
    bad = [k for k in r if k != k.lower()]
    assert not bad, (f"edge/apps.py registry keys must be lowercase (the canonical "
                     f"platform string ev._breakevens compares against); offenders: {bad}")


_assert_lowercase_keys()   # import-time invariant: a mixed-case key is a loud failure
```

- [ ] **Step 4: Run tests**

Run: `python -m pytest tests/test_apps.py -v`
Expected: PASS.

- [ ] **Step 5: Commit + PR**

```bash
git checkout main && git pull && git checkout -b feat/apps-key-guard
git add edge/apps.py tests/test_apps.py
git commit -m "feat(apps): import-time lowercase-key invariant guard"
```

---

### Task 4: Deferred coverage tests (final-review carry-forward)

Four tests the foundation deferred, each guarding a specific regression in the proven join.

**Files:**
- Append: `tests/test_ev.py` (pickem `_breakevens`, anchor-skip `_breakevens`)
- Append: `tests/test_ev_run_cli.py` (keep_by_book soft-survival in `build_board`, `fd: None` no-crash)

**Interfaces:**
- Consumes: `edge.ev._breakevens`, `edge.ev.ev_rows`, `edge.ev_run_cli.build_board`, `edge.apps.APPS`, `edge.anchor.SOFT_MIN_BOOKS`.

- [ ] **Step 1: Append the two `_breakevens` tests to `tests/test_ev.py`**

```python
def test_breakevens_pickem_kind_uses_base_decimal_and_multiplier():
    from edge.ev import _breakevens
    from edge.odds import dfs_breakeven
    import edge.apps as apps
    apps.APPS["boom"] = {"kind": "pickem", "role": "target", "enabled": True,
                         "local_only": True, "base_decimal": 1.87, "flat_multiplier": 2.0}
    try:
        bes = _breakevens({"platforms": ["boom"],
                           "odds_by_platform": {"boom": {"over": {"multiplier": 1.5},
                                                         "under": {}}}})
    finally:
        apps.APPS.pop("boom", None)
    # over: uses the per-pick multiplier 1.5; under: falls back to flat_multiplier 2.0
    assert any(p == "boom" and s == "over" and abs(b - dfs_breakeven(1.87, 1.5)) < 1e-12 for p, s, b in bes)
    assert any(p == "boom" and s == "under" and abs(b - dfs_breakeven(1.87, 2.0)) < 1e-12 for p, s, b in bes)


def test_breakevens_anchor_role_is_never_a_bet_target():
    from edge.ev import _breakevens
    import edge.apps as apps
    apps.APPS["prophetx"] = {"kind": "sportsbook", "role": "anchor", "enabled": True,
                             "local_only": False}
    try:
        bes = _breakevens({"platforms": ["prophetx"],
                           "odds_by_platform": {"prophetx": {"over": {"american": -150},
                                                             "under": {"american": 120}}}})
    finally:
        apps.APPS.pop("prophetx", None)
    assert all(p != "prophetx" for p, _s, _b in bes)   # anchor emits NO breakeven
```

- [ ] **Step 2: Append the two `build_board` tests to `tests/test_ev_run_cli.py`**

```python
def test_build_board_soft_tier_survives_self_exclusion_needs_keep_by_book():
    """A prop priced by THREE registry apps (no sharp book) must yield a 'soft'
    tier row after excluding the bet target's own price — which is only possible
    because build_board builds the soft consensus with keep_by_book=True. If that
    flag were dropped, exclude_book returns None and this row vanishes."""
    from edge import ev_run_cli as cli
    import edge.apps as apps
    from edge.sources import normalize_prop
    leagues = [("mlb", dict(LEAGUES["mlb"]))]
    # three apps price A/Shots 1.5 two-sided; parlayplay is the bet target.
    def _mk(book, oa, ua):
        return normalize_prop("A", "Shots", 1.5, book,
                              odds={"over": {"american": oa}, "under": {"american": ua}})
    fetchers = [
        {"name": "parlayplay", "payload_fn": lambda: True,
         "parse_fn": lambda p, k, c: [_mk("parlayplay", 120, -150)] if k == "mlb" else []},
        {"name": "prophetx", "payload_fn": lambda: True,
         "parse_fn": lambda p, k, c: [_mk("prophetx", 110, -140)] if k == "mlb" else []},
        {"name": "onyxodds", "payload_fn": lambda: True,
         "parse_fn": lambda p, k, c: [_mk("onyxodds", 115, -145)] if k == "mlb" else []},
    ]
    for name in ("parlayplay", "prophetx", "onyxodds"):
        apps.APPS[name] = {"kind": "sportsbook", "role": "target", "enabled": True, "local_only": False}
    try:
        env, failing = cli.build_board(
            leagues, {}, {},
            pinnacle_fn=lambda _lg: [], fanduel_fn=lambda **k: [],
            pp_fn=lambda **k: [], ud_payload_fn=lambda: {}, ud_parse_fn=lambda *a, **k: [],
            pacing_s=0, now_fn=lambda: "T", app_fetchers=fetchers)
    finally:
        for name in ("parlayplay", "prophetx", "onyxodds"):
            apps.APPS.pop(name, None)
    soft = [r for r in env["props"] if r.get("anchor_tier") == "soft"]
    assert soft, "soft-tier row disappeared — keep_by_book/self-exclusion regressed in build_board"
    # whichever candidate platform won, ITS own price is excluded from ITS consensus books
    assert soft[0]["dfs_platform"] not in soft[0]["books"]
    assert len(soft[0]["books"]) >= 2                  # SOFT_MIN_BOOKS met by the other two


def test_build_board_survives_fd_none_league():
    """A cross-app league (cs2/lol/soccer) carries fd: None. build_board must not
    crash reading it (foundation Task 7 fd guard)."""
    from edge import ev_run_cli as cli
    cs2 = {"label": "CS2", "enabled": True, "season": ((1, 1), (12, 31)),
           "pinnacle_league": None, "pp_league_id": None, "ud_sport_id": None,
           "mlb_team_names": False, "fd": None, "dk_browser": None}
    env, failing = cli.build_board(
        [("cs2", cs2)], {}, {},
        pinnacle_fn=lambda _lg: [], fanduel_fn=lambda **k: [],
        pp_fn=lambda **k: [], ud_payload_fn=lambda: {}, ud_parse_fn=lambda *a, **k: [],
        pacing_s=0, now_fn=lambda: "T")
    assert failing == [] and env["props"] == []
```

- [ ] **Step 3: Run**

Run: `python -m pytest tests/test_ev.py tests/test_ev_run_cli.py tests/test_ev_regression.py -q`
Expected: all PASS. If `test_build_board_survives_fd_none_league` errors with `TypeError: 'NoneType' object is not subscriptable`, the foundation `fd = cfg.get("fd"); if fd:` guard is missing — add it (it belongs to the foundation, land it here if PR #51 dropped it).

- [ ] **Step 4: Commit + PR**

```bash
git checkout main && git pull && git checkout -b test/crossapp-coverage
git add tests/test_ev.py tests/test_ev_run_cli.py
git commit -m "test(ev): keep_by_book soft-survival, fd:None board, pickem + anchor breakevens"
```

---

### Task 5: OnyxOdds adapter (GO-local) — user-session board

Login-gated Next.js `(protected)` app; the board is unknowable without a logged-in session. This PR is the local-only DK/Camoufox precedent: it runs in `ev_run_local` only and needs the user's own session.

**Files:**
- Create: `edge/data/onyxodds.py`, `tests/data/test_onyxodds.py`
- Create: `tests/fixtures/recon/onyxodds_sample.json` (captured in Step 1)
- Modify: `edge/apps.py` (one entry), `edge/ev_run_local.py` (local fetcher append)

**Interfaces:**
- Produces: `parse_board(payload, league_key, mlb_team_names=False) -> list[normalize_prop]` (platform `"onyxodds"`), a local session-driven `fetch_board(league_key)`.

- [ ] **Step 1 (human-in-the-loop): Capture a representative payload.** The user logs into `app.onyxodds.com` in their own browser and hands off the authenticated board XHR response for a read-only replay (the DK residential pattern). Save the raw JSON to `tests/fixtures/recon/onyxodds_sample.json`. The agent NEVER enters credentials. Record the observed pricing model (per-pick American vs multiplier), two-sidedness, and id/line fields in the fixture's `_note`.

- [ ] **Step 2: Write the fixture-driven parser test (`tests/data/test_onyxodds.py`).** Model it on `tests/data/test_parlayplay.py`: load `onyxodds_sample.json`, assert `parse_board` yields `platform == "onyxodds"` props with the players/lines/prices visible in the capture. Write the assertions from the REAL captured values (the parser below is a scaffold — finalize both against the fixture).

- [ ] **Step 3: Implement `edge/data/onyxodds.py`** (scaffold; the field paths are filled from the Step-1 capture):

```python
"""OnyxOdds adapter (GO-LOCAL — recon 2026-07-12). The whole product sits behind a
Next.js (protected) auth middleware; the board is only reachable with the user's
own logged-in session (DK/Camoufox residential pattern). LOCAL-ONLY: wired into
ev_run_local, never ev_run_cli. parse_board is pure over a captured payload and is
what tests exercise; fetch_board drives the user's session and is never tested.

Pricing model (fill from tests/fixtures/recon/onyxodds_sample.json): if per-pick
American, registry kind 'sportsbook' (odds carry 'american'); if multiplier/pickem,
kind 'pickem' (add base_decimal + flat_multiplier to the registry and emit
'multiplier')."""
from edge.sources import normalize_prop, canonical_stat

_LEAGUE_FIELD = {"mlb": "MLB", "wnba": "WNBA"}   # extend from the capture


def parse_board(payload, league_key, mlb_team_names=False):
    want = _LEAGUE_FIELD.get(league_key)
    if want is None:
        return []
    props = []
    for row in (payload or {}).get("markets", []):          # <- confirm key from capture
        if str(row.get("league") or "").upper() != want:
            continue
        player, prop_raw, line = row.get("player"), row.get("stat"), row.get("line")
        if not player or line is None:
            continue
        oa = row.get("over_american")                        # <- confirm from capture
        ua = row.get("under_american")
        props.append(normalize_prop(
            player=player, prop_type=canonical_stat(prop_raw), line=line,
            platform="onyxodds",
            odds={"over": {"american": oa, "multiplier": None},
                  "under": {"american": ua, "multiplier": None}}))
    return props


def fetch_board(league_key):
    """LOCAL-ONLY: replay the board XHR from the user's authenticated session.
    Raises on hard failure / auth-expiry (surfaced as a distinct dead lane so the
    user knows to re-login). Implementation mirrors dk_browser's Camoufox session."""
    raise NotImplementedError("wire to the user's logged-in app.onyxodds.com session")
```

- [ ] **Step 4: Register (local) in `edge/apps.py`** — `kind` set from the capture:

```python
    "onyxodds": {"kind": "sportsbook", "role": "target", "enabled": True,
                 "local_only": True},   # kind -> "pickem" (+base_decimal/flat_multiplier) if multiplier-priced
```

- [ ] **Step 5: Wire into `edge/ev_run_local.py` ONLY.** Build a `LOCAL_APP_FETCHERS` list = `CLOUD_APP_FETCHERS + [local ones]` and pass it to `build_board(app_fetchers=LOCAL_APP_FETCHERS)`:

```python
from edge.ev_run_cli import build_board, _publish, PP_PACING_S, CLOUD_APP_FETCHERS
from edge.data import onyxodds as _onyxodds

LOCAL_APP_FETCHERS = CLOUD_APP_FETCHERS + [
    {"name": "onyxodds", "payload_fn": lambda: True,
     "parse_fn": lambda payload, key, cfg: _onyxodds.fetch_board(key)},
]
```

- [ ] **Step 6: Run** `python -m pytest tests/data/test_onyxodds.py tests/test_apps.py tests/test_ev_run_local.py tests/test_ev_regression.py -v` — all PASS.

- [ ] **Step 7: Commit + PR**

```bash
git checkout main && git pull && git checkout -b feat/app-onyxodds
git add edge/data/onyxodds.py tests/data/test_onyxodds.py tests/fixtures/recon/onyxodds_sample.json edge/apps.py edge/ev_run_local.py
git commit -m "feat(apps): OnyxOdds adapter (local-only, user session)"
```

---

### Task 6: Sleeper adapter (GO-local) — GraphQL board, mobile session

Undocumented GraphQL (`api.sleeper.app/graphql`, introspection open) but the `my_picks_init` board query is session-gated; pricing is parlay-multiplier (Player Picks) / Kalshi event-contract (Team Picks) — **pickem**, one-sided. Needs a captured logged-in mobile session.

**Files:**
- Create: `edge/data/sleeper.py`, `tests/data/test_sleeper.py`, `tests/fixtures/recon/sleeper_sample.json`
- Modify: `edge/apps.py`, `edge/ev_run_local.py`, `edge/odds.py` (add `SLEEPER_STANDARD` slip table + `SLEEPER_BASE`)

**Interfaces:**
- Produces: `parse_picks(payload, league_key, mlb_team_names=False) -> list[normalize_prop]` (platform `"sleeper"`, `odds` carries per-pick `multiplier`, `american: None`).

- [ ] **Step 1 (human-in-the-loop): Capture the `my_picks_init` response** from the user's logged-in Sleeper mobile session (JWT/cookie via mitmproxy/Charles on the user's device — explicit user sign-off; the agent never handles credentials). Save to `tests/fixtures/recon/sleeper_sample.json`. Note the multiplier fields and `min_parlay_multiplier` from `app_info`.

- [ ] **Step 2: Add Sleeper's efficient-slip table to `edge/odds.py`** (mirrors `UNDERDOG_STANDARD`/`PRIZEPICKS_POWER`), filled from the capture, e.g.:

```python
SLEEPER_STANDARD = {2: ..., 3: ..., 4: ..., 5: ...}   # from app_info multiplier tables
SLEEPER_BASE = efficient_base_decimal(SLEEPER_STANDARD)
```

- [ ] **Step 3: Write the fixture-driven parser test** (`tests/data/test_sleeper.py`), asserting `platform == "sleeper"`, `odds["over"]["multiplier"]` present, `american is None`, players/lines from the capture.

- [ ] **Step 4: Implement `edge/data/sleeper.py`** — pure `parse_picks` over the captured `Map`; `fetch_board` replays the user's session `Authorization` header (local-only, untested). Docstring records: introspection meta-fields are snake_case; Player Picks = parlay multiplier (two_sided false); Team Picks Kalshi-style (skip — not an O/U prop).

- [ ] **Step 5: Register (local, pickem) in `edge/apps.py`:**

```python
    "sleeper": {"kind": "pickem", "role": "target", "enabled": True, "local_only": True,
                "base_decimal": SLEEPER_BASE, "flat_multiplier": None},   # import SLEEPER_BASE
```

- [ ] **Step 6: Append to `ev_run_local.LOCAL_APP_FETCHERS`** (a Sleeper entry), same pattern as Task 5.

- [ ] **Step 7: Run** `python -m pytest tests/data/test_sleeper.py tests/test_apps.py tests/test_odds.py tests/test_ev_run_local.py tests/test_ev_regression.py -v` — all PASS.

- [ ] **Step 8: Commit + PR** (`feat/app-sleeper`), message `feat(apps): Sleeper GraphQL adapter (local-only pickem)`.

---

### Task 7: Boom Fantasy adapter (GO-local) — native-app-only, pickem

No web client; native mobile API only (`api.boomfantasy.com` is NXDOMAIN — the real host comes from the app). PrizePicks-style multiplier pickem. Needs the user's on-device mobile capture.

**Files:**
- Create: `edge/data/boom.py`, `tests/data/test_boom.py`, `tests/fixtures/recon/boom_sample.json`
- Modify: `edge/apps.py`, `edge/ev_run_local.py`, `edge/odds.py` (`BOOM_STANDARD` + `BOOM_BASE`)

- [ ] **Step 1 (human-in-the-loop): Capture the board** from the user's logged-in Boom app via their own device proxy (explicit sign-off; TLS-pinning workaround is the user's decision). Save to `tests/fixtures/recon/boom_sample.json`.
- [ ] **Step 2:** Add `BOOM_STANDARD`/`BOOM_BASE` to `edge/odds.py` from the capture's multiplier table.
- [ ] **Step 3:** Fixture-driven parser test (`platform == "boom"`, multiplier present, `american is None`).
- [ ] **Step 4:** Implement `edge/data/boom.py` (pure `parse_board`; local-only `fetch_board`). Pickem, one-sided.
- [ ] **Step 5:** Register:

```python
    "boom": {"kind": "pickem", "role": "target", "enabled": True, "local_only": True,
             "base_decimal": BOOM_BASE, "flat_multiplier": None},
```

- [ ] **Step 6:** Append to `ev_run_local.LOCAL_APP_FETCHERS`.
- [ ] **Step 7:** Run `python -m pytest tests/data/test_boom.py tests/test_apps.py tests/test_odds.py tests/test_ev_run_local.py tests/test_ev_regression.py -v` — all PASS.
- [ ] **Step 8:** Commit + PR (`feat/app-boom`), `feat(apps): Boom Fantasy adapter (local-only pickem)`.

---

### Task 8: Documented exclusion for the NO-GO apps (Rebet, HotStreak, Fliff)

Mirror the `leagues.py` MLS/golf/UFC precedent: record WHY each is excluded and WHAT would reopen it, next to the registry, so a future author does not re-probe a known wall.

**Files:**
- Modify: `edge/apps.py` (exclusion note block), `docs/recon/2026-07-12-app-recon.md` (cross-reference)

- [ ] **Step 1:** Add a module-level comment block in `edge/apps.py` above `APPS`, matching the tone of `leagues.py`'s exclusion note:

```python
# Rebet, HotStreak, and Fliff are deliberately ABSENT, not overlooked (recon
# 2026-07-12, docs/recon/2026-07-12-app-recon.md):
#   - Rebet: native-app-only; api.rebet.app returns a blanket 403 (WAF/gateway) on
#     every path/UA. Reopens only via the user's own on-device signed-API capture,
#     or a paid aggregator (OpticOdds/Betstamp resell Rebet).
#   - HotStreak: every non-marketing host is behind a Cloudflare WAF/bot-check;
#     clearing it needs bot-detection bypass (out of scope). Closest reopener: the
#     DK/Camoufox local residential-browser pattern against hs3.hotstreak.gg — a
#     user decision, not automated.
#   - Fliff: web client is geo-gated to #/verify-location; real prices flow over a
#     'herald' WebSocket behind a Radar geofence token. Reopens only via a live
#     logged-in mobile-session WS capture (+ possibly a location_token), or a paid
#     aggregator. Config/catalog codes are readable but carry NO priced markets.
# Re-add an entry here the day a public/local-session path to two-sided prices exists.
```

- [ ] **Step 2:** In `docs/recon/2026-07-12-app-recon.md`, add a one-line pointer under each NO-GO section: "Exclusion recorded in `edge/apps.py`."
- [ ] **Step 3:** Commit + PR (`docs/apps-exclusions`), `docs(apps): record Rebet/HotStreak/Fliff exclusions + reopen conditions`. (No test — comment + doc only.)

---

### Task 9: Scheduled sharpness re-classification (piggyback `calibrate-dispersion.yml`)

Per spec: recompute each enabled cloud app's sharpness weekly so an app that sharpens over time gets flagged for target→anchor reclassification instead of silently leaking EV. Like `DISPERSION`, the actual `role` flip stays a human-reviewed one-line registry edit — the CLI only measures and reports.

**Files:**
- Create: `edge/resharpen_run_cli.py`
- Modify: `.github/workflows/calibrate-dispersion.yml`
- Create: `tests/test_resharpen.py`

**Interfaces:**
- Consumes: `edge.anchor.sharpness_report`, `edge.ev.consensus`, `edge.apps.APPS`, the cloud app fetchers, `edge.recon_sharpness_cli.sharp_rows`.
- Produces: `resharpen(apps_registry, app_rows_by_app, sharp_market) -> {app: report}` (pure) + a `main()` that fetches live, writes a report, and prints a `role` recommendation per app.

- [ ] **Step 1: Write the failing pure-core test (`tests/test_resharpen.py`)**

```python
"""Weekly re-sharpen: pure classification over per-app book rows vs a live sharp
consensus. The registry role flip is human-reviewed — this only measures."""
from edge.resharpen_run_cli import resharpen, recommend_role


def test_resharpen_flags_a_target_that_now_prices_sharp():
    sharp = {("k%d" % i, 1.5): {"p_over": 0.55, "books": ["pinnacle"]} for i in range(60)}
    close_rows = [{"book": "parlayplay", "player": "k%d" % i, "prop_type": "x", "line": 1.5,
                   "over_american": -122, "under_american": 100} for i in range(60)]  # ~p .556
    reg = {"parlayplay": {"kind": "sportsbook", "role": "target", "enabled": True, "local_only": False}}
    out = resharpen(reg, {"parlayplay": close_rows}, sharp)
    assert out["parlayplay"]["report"]["n"] >= 50
    # a target now measuring anchor-grade -> recommend a review flip to anchor
    assert recommend_role("target", out["parlayplay"]["report"]) == "anchor"


def test_recommend_role_keeps_target_when_not_sharp():
    far = {"n": 60, "median_gap": 0.05, "anchor_grade": False}
    assert recommend_role("target", far) == "target"
    # an anchor that DEGRADES (no longer sharp) is flagged back down to target
    assert recommend_role("anchor", far) == "target"
```

- [ ] **Step 2: Run to verify failure** — `python -m pytest tests/test_resharpen.py -v` → `ModuleNotFoundError`.

- [ ] **Step 3: Implement `edge/resharpen_run_cli.py`**

```python
"""CLI: weekly re-sharpen enabled CLOUD apps against a live sharp consensus, so an
app that sharpens over time is flagged for target->anchor (or a degraded anchor
back to target). Piggybacks calibrate-dispersion.yml. Writes a report to
docs/calibration/; the actual edge/apps.py role flip is a human-reviewed one-line
edit (same policy as the DISPERSION constants).

Run:  python -m edge.resharpen_run_cli
Local-only apps are skipped in CI (no session) and listed as such in the report."""
import json
import sys

from edge.anchor import sharpness_report
from edge.apps import APPS
from edge.ev import consensus
from edge.recon_sharpness_cli import sharp_rows


def resharpen(apps_registry, app_rows_by_app, sharp_market):
    """Pure: {app: {"role", "report"}} for each enabled app with captured rows."""
    out = {}
    for app, cfg in apps_registry.items():
        if not cfg.get("enabled"):
            continue
        rows = app_rows_by_app.get(app)
        if not rows:
            continue
        report = sharpness_report(consensus(rows, keep_by_book=True), sharp_market)
        out[app] = {"role": cfg.get("role"), "report": report}
    return out


def recommend_role(current_role, report):
    """target -> anchor when it now passes; anchor -> target when it no longer does.
    Otherwise unchanged. The registry edit stays human-reviewed."""
    if report.get("anchor_grade"):
        return "anchor"
    if report.get("n", 0) >= 50:      # a confident non-sharp verdict can demote
        return "target"
    return current_role


def main():
    sharp_market = consensus(sharp_rows())
    app_rows = {}
    skipped = []
    for app, cfg in APPS.items():
        if not cfg.get("enabled"):
            continue
        if cfg.get("local_only"):
            skipped.append(app)       # no session in CI
            continue
        try:
            from edge.data import prophetx, parlayplay   # cloud fetchers
            fetch = {"prophetx": lambda: _px_rows(prophetx),
                     "parlayplay": lambda: _pp_rows(parlayplay)}.get(app)
            app_rows[app] = fetch() if fetch else []
        except Exception as e:         # fail-soft: one dead app never stops the run
            print(f"resharpen[{app}]: DEAD ({e})")
    result = resharpen(APPS, app_rows, sharp_market)
    for app, r in result.items():
        rec = recommend_role(r["role"], r["report"])
        flag = "" if rec == r["role"] else f"  <-- REVIEW: {r['role']} -> {rec}"
        print(f"{app}: role={r['role']} {r['report']}{flag}")
    with open("docs/calibration/resharpen.json", "w", encoding="utf-8") as f:
        json.dump({"skipped_local_only": skipped, "apps": result}, f, indent=1, sort_keys=True)


def _px_rows(prophetx):
    from edge.anchor import app_book_rows
    return app_book_rows(prophetx.fetch_prophetx_board("mlb") + prophetx.fetch_prophetx_board("wnba"))


def _pp_rows(parlayplay):
    from edge.anchor import app_book_rows
    board = parlayplay.fetch_offering()
    return app_book_rows(parlayplay.parse_offering(board, "mlb") + parlayplay.parse_offering(board, "wnba"))


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Add one step to `.github/workflows/calibrate-dispersion.yml`** (after "Fit dispersion priors", before "Commit report" so its output rides the same commit):

```yaml
      - name: Re-sharpen enabled cloud apps
        env:
          BLOB_READ_WRITE_TOKEN: ${{ secrets.BLOB_READ_WRITE_TOKEN }}
        continue-on-error: true      # advisory; never fails the calibration run
        run: python -m edge.resharpen_run_cli
```

and extend the commit step's `git add docs/calibration` (already covers `resharpen.json`).

- [ ] **Step 5: Run** `python -m pytest tests/test_resharpen.py -v` — PASS. Confirm the workflow YAML parses (`python -c "import yaml,io; yaml.safe_load(open('.github/workflows/calibrate-dispersion.yml'))"`).

- [ ] **Step 6: Commit + PR** (`feat/resharpen-schedule`), `feat(calib): weekly app sharpness re-classification (target<->anchor advisory)`.

---

### Task 10: Airtable book/league enum additions (deferred, per-enable)

The spec defers Airtable enum writes to the per-app enable moment. This task ships the idempotent HELPER (mirroring `bets_fields.ensure_feed_field`) but does NOT run it in an adapter PR — it is invoked per app+league when that combination first becomes bettable.

**Files:**
- Create: `edge/app_enums.py`, `tests/test_app_enums.py`

**Interfaces:**
- Produces: `ensure_options(api_key, base_id, table_id, field, options, http=requests) -> list[str]` — adds missing singleSelect choices to an existing field (new app names → the Book/Platform field; `cs2`/`lol`/`soccer` → the Sport field), idempotently, and returns the names it added.

- [ ] **Step 1: Write the failing test (`tests/test_app_enums.py`)** — model on `tests/test_bets_fields.py`: a fake `http` whose GET returns a table schema with an existing singleSelect field carrying two choices; assert `ensure_options` PATCHes only the missing choices and is a no-op on re-run.

```python
def test_ensure_options_adds_only_missing_choices():
    calls = {"patch": []}

    class _Resp:
        def __init__(self, code, body=None): self.status_code, self._b = code, body or {}
        def json(self): return self._b

    schema = {"tables": [{"id": "tbl1", "fields": [
        {"id": "f1", "name": "Book", "type": "singleSelect",
         "options": {"choices": [{"name": "PrizePicks"}, {"name": "Underdog"}]}}]}]}

    class _Http:
        def get(self, url, headers=None, timeout=30): return _Resp(200, schema)
        def patch(self, url, headers=None, json=None, timeout=30):
            calls["patch"].append(json); return _Resp(200)

    from edge.app_enums import ensure_options
    added = ensure_options("k", "base", "tbl1", "Book", ["Underdog", "parlayplay", "prophetx"], http=_Http())
    assert added == ["parlayplay", "prophetx"]                # Underdog already present
    assert len(calls["patch"]) == 1                            # single PATCH with the merged set
```

- [ ] **Step 2: Run to verify failure** — `ModuleNotFoundError`.

- [ ] **Step 3: Implement `edge/app_enums.py`** — GET the table schema, locate `field` by name, compute missing choices, PATCH the field's `options.choices` with the union (Airtable requires the full choice list on update). Raise the same `schema.bases:write`-lacking guidance as `bets_fields` on 403.

- [ ] **Step 4: Run** `python -m pytest tests/test_app_enums.py -v` — PASS.

- [ ] **Step 5: Commit + PR** (`feat/app-enums`), `feat(airtable): idempotent book/league enum helper (deferred, per-enable)`.

> **Per-enable usage (NOT part of any adapter PR):** when app X first becomes bettable on league Y, run `ensure_options(..., "Book", ["X"])` and (for new sports) `ensure_options(..., "Sport", ["CS2"|"LoL"|"Soccer"])` once, then note it in that enable PR — Bet Status flow unchanged.

---

## Execution notes

- **Sequencing.** Task 1 (ParlayPlay) is first because it also lands the `app_fetchers` plumbing every later cloud adapter reuses; Task 2 (ProphetX) depends on it. Tasks 3 and 4 (guards/coverage) depend only on the foundation and can land any time after PR #51 — do them early so the loud lowercase guard and the keep_by_book coverage exist before more entries pile in. Tasks 5–7 (GO-local) each depend on Task 1's plumbing and a human-in-the-loop capture; they are mutually independent. Task 8 (exclusions) is standalone. Task 9 (re-sharpen) depends on ≥ 1 cloud adapter (Task 1 or 2). Task 10 (enums) is standalone and deferred.
- **Cloud vs local-only.** Cloud (ride `ev_run_cli`, run in CI): ParlayPlay, ProphetX. Local-only (ride `ev_run_local` only, need the user's logged-in session, invisible to CI): OnyxOdds, Sleeper, Boom. NO-GO (no adapter): Rebet, HotStreak, Fliff.
- **Model tiering (user directive).** Sonnet for the mechanical adapter/fixture/test tasks and the exclusion/enum tasks (1 parser-only, 5, 6, 7, 8, 10). Opus for anything touching the proven join or EV math: Task 1's `build_board` change, Task 2's anchor role decision, Task 4's coverage tests, Task 9's classification logic. The Step-1 captures in Tasks 5–7 are human-in-the-loop, not model work.
- **Each app PR is independently droppable.** A hard app never blocks an easy one; dropping any adapter PR leaves the registry with one fewer entry and the runner with one fewer fetcher — no other task breaks. The foundation's tiers degrade gracefully to "sharp-only" when no app prices a prop.
- **Out of scope (spec):** projection models (spec 3), skill content (spec 2), Feed 3 live extension to apps, golf/UFC, bet-placement automation, and the actual human-reviewed `role` flips the Task 9 report recommends.

## Plan self-review (spec coverage)

| Requirement (task brief / spec) | Covered by |
|---|---|
| One adapter per GO app, easiest-first, real fixture parse | Task 1 (ParlayPlay), Task 2 (ProphetX) |
| ProphetX `role:"anchor"` only if the live sharpness test passes; else `role:"target"` | Task 2 Step 5 (explicit run + conditional registry role) |
| One task per GO-local app, `local_only:true`, local runner only, needs user session | Tasks 5, 6, 7 (`ev_run_local` only; Step-1 human capture) |
| Documented exclusion for NO-GO apps mirroring `leagues.py`, with reopen conditions | Task 8 |
| Registry-invariant guard: lowercase-key loud failure | Task 3 (import-time assert + tests) |
| Deferred coverage: keep_by_book multi-app, `fd:None` board, pickem `_breakevens`, anchor skip | Task 4 |
| Scheduled re-classification piggybacking `calibrate-dispersion.yml` | Task 9 |
| Airtable enum per app+league, deferred per-enable | Task 10 |
| Adapter contract (normalize_prop; platform==key; register one entry; wire behind `_pull_into`; fixture+tests; health lane) | Task 1 (plumbing + all four), reused Tasks 2, 5–7 |
| Reversible-by-default (branch→PR per task) | every task's commit step |

**Placeholder scan:** no `TODO`/`FIXME`/`XXX`/`<...>` tokens remain in committed code blocks. The GO-local parsers (Tasks 5–7) are explicitly labeled scaffolds whose field paths are finalized against the Step-1 capture — that is the honest state (no fixture exists until the user captures one), not an unfilled placeholder.

**Type consistency:** adapters emit `normalize_prop` dicts (`platform` = lowercase registry key; `odds` = `{"over": {"american": int|None, "multiplier": float|None}, "under": {...}}` — sportsbook apps set `american`, pickem apps set `multiplier`). Registry entries match the foundation schema (`kind`/`role`/`enabled`/`local_only`, plus `base_decimal`/`flat_multiplier` for pickem only). `app_fetchers` records are uniform `{"name", "payload_fn", "parse_fn"}`. Book-row shape (`{book, player, prop_type, line, over_american, under_american}`) appears only where `edge.anchor.app_book_rows` / the sharpness CLI consume it (Tasks 2 Step 5, 9), never as adapter output.
