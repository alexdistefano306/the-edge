"""Board assembly: turn sourced props + per-prop enrichment into the board.json
data structure. Pure — timestamps and source counts are injected by the caller.

`enrich(prop)` (supplied by the scan, stubbed in tests) returns either:
  {projection, inputs, recent_form, splits, context, data_gaps}   # projectable
  {skip_reason: "..."}                                            # not projectable
"""
import math
import re
from collections import Counter

from edge.prerank import prerank_score, VARIANCE_WEIGHT
from edge.odds import UD_BASE, PP_BASE, dfs_breakeven, compute_edge, american_to_implied
from edge.apps import APPS
from edge.projection.registry import PROJECTORS

# prop_type -> the per-game gamelog stat key it maps to (sourced from the MLB
# entry of the per-league projector registry — see edge.projection.registry)
PROP_STAT_KEY = PROJECTORS["mlb"].stat_key

# Rank with prob_over clamped to 0.5 +/- this. The model's most extreme outputs are
# disproportionately its biggest errors (winner's curse); capping what extremity can buy
# in the ranking keeps them from monopolizing the focus set. Displayed edge stays true.
RANK_PROB_CLAMP = 0.20


def _kebab(s):
    return re.sub(r"[^a-z0-9]+", "-", str(s).lower()).strip("-")


def slug(prop):
    """Stable id for a prop: player-proptype-line-platform."""
    return "-".join((_kebab(prop["player"]), _kebab(prop["prop_type"]),
                     str(prop["line"]), _kebab(prop.get("platform"))))


def _lean(prob_over):
    if prob_over >= 0.55:
        return "OVER"
    if prob_over <= 0.45:
        return "UNDER"
    return "lean"


def _platform_kind(platform):
    name = str(platform or "").lower()
    if "underdog" in name or name == "ud":
        return "ud"
    if "prizepicks" in name or name == "pp":
        return "pp"
    return None


def _side_and_p(prob_over, lean):
    """The side we'd bet and our probability for it (OVER/neutral -> over side)."""
    if lean == "UNDER":
        return "under", 1.0 - prob_over
    return "over", prob_over


def edge_block(prop, prob_over):
    """Per-platform breakeven + edge for the model's leaned side, plus the best.
    PrizePicks is flat (1.0x); Underdog uses the leaned side's payout_multiplier.
    Registry bet-target apps (edge.apps: parlayplay/rebet/onyxodds/...) price the
    leaned side too — 'sportsbook' kind off its per-side American, 'pickem' off
    its multiplier — so an app carrying the best predicted EV wins `best` and the
    prop competes for the focus set on that app's price (mirrors ev._breakevens'
    app branch; anchor-role apps are probability sources, never bet targets).
    Returns {my_p, side, best: {platform, breakeven, edge}|None, by_platform}."""
    side, my_p = _side_and_p(prob_over, _lean(prob_over))
    platforms = prop.get("platforms") or ([prop["platform"]] if prop.get("platform") else [])
    obp = prop.get("odds_by_platform")
    if obp is None:
        obp = {prop["platform"]: prop.get("odds")} if prop.get("platform") else {}

    by_platform = {}
    for platform in platforms:
        kind = _platform_kind(platform)
        name = str(platform or "").lower()
        if kind == "pp":
            be = dfs_breakeven(PP_BASE, 1.0)
            source, american, mult = "prizepicks_assumed", None, 1.0
        elif kind == "ud":
            side_odds = (obp.get(platform) or {}).get(side) or {}
            mult = side_odds.get("multiplier")
            if mult is None:
                continue
            be = dfs_breakeven(UD_BASE, mult)
            source, american = "underdog_real", side_odds.get("american")
        elif name in APPS and APPS[name].get("enabled") and APPS[name].get("role") == "target":
            cfg = APPS[name]
            side_odds = (obp.get(platform) or {}).get(side) or {}
            if cfg["kind"] == "sportsbook":
                american = side_odds.get("american")
                if american is None:
                    continue        # leaned side not priced (one-sided market)
                be = american_to_implied(american)
                source, mult = f"{name}_real", None
            elif cfg["kind"] == "pickem":
                mult = side_odds.get("multiplier") or cfg.get("flat_multiplier")
                if not mult:
                    continue
                be = dfs_breakeven(cfg["base_decimal"], mult)
                source, american = f"{name}_real", side_odds.get("american")
            else:
                continue
        else:
            continue
        by_platform[platform] = {"breakeven": round(be, 4),
                                 "edge": round(compute_edge(my_p, be), 4),
                                 "source": source, "american": american, "multiplier": mult}

    best = None
    if by_platform:
        bp = max(by_platform, key=lambda k: by_platform[k]["edge"])
        best = {"platform": bp, **by_platform[bp]}
    return {"my_p": round(my_p, 4), "side": side, "best": best, "by_platform": by_platform}


def build_board_entry(prop, enriched, rank=None, in_focus=False, prerank=None, edge=None,
                      cal_edge=None):
    """One board.json prop entry. Projectable entries carry the rating + inputs;
    others carry only a skip_reason. Reserves slots for later-phase data.

    `cal_edge` (additive, nullable) is `edge_block(prop, cal_p)` computed with the
    UNCLAMPED calibrated probability — the model's calibrated betting edge, which the
    dashboard shows as the headline where calibration exists. It is `None` when the
    projection has no `cal_p` (uncalibrated leagues) and on skipped entries. Ranking
    and the raw `edge` field are unchanged; this only adds a display field."""
    base = {
        "id": slug(prop),
        "league": prop.get("league"),
        "player": prop["player"],
        "player_id": prop.get("player_id"),
        "team": prop.get("team"),
        "opponent": prop.get("opponent"),
        "venue": prop.get("venue"),
        "prop_type": prop["prop_type"],
        "line": prop["line"],
        "book": prop.get("platform"),
    }
    if "projection" not in enriched:
        base.update({
            "projectable": False, "in_focus": False, "rank": None, "prerank_score": None,
            "projection": None, "edge": None, "cal_edge": None, "inputs": None,
            "recent_form": None, "splits": None,
            "opponent_context": None, "conditions": None, "matchup": None, "line_history": [],
            "data_gaps": [], "skip_reason": enriched.get("skip_reason", "not_projectable"),
        })
        return base
    proj = dict(enriched["projection"])
    proj["lean"] = _lean(proj["prob_over"])
    base.update({
        "projectable": True, "in_focus": in_focus, "rank": rank, "prerank_score": prerank,
        "projection": proj,
        "edge": edge,
        "cal_edge": cal_edge,
        "inputs": enriched["inputs"],
        "recent_form": enriched.get("recent_form"),
        "splits": enriched.get("splits"),
        "opponent_context": enriched.get("opponent_context"),   # None until Phase D
        "conditions": enriched.get("conditions"),               # None until Phase D
        "matchup": enriched.get("matchup"),
        "line_history": enriched.get("line_history", []),       # grows from archive
        "data_gaps": enriched.get("data_gaps", []),
        "skip_reason": None,
    })
    return base


def _score_prop(prop, e):
    """Turn one prop + its enrich result into a scored tuple for ranking, or
    None if the prop is unprojectable (belongs in `skipped`). Pure — no ordering
    dependence on other props — so it produces the identical result whether the
    enrich results were gathered sequentially or on a thread pool."""
    if "projection" not in e:
        return None
    prob_over = e["projection"]["prob_over"]
    # cal_p (learned calibration) is the ranking brain when present; raw prob_over
    # remains the model's displayed statement. Missing/null cal_p => rank on raw.
    cal_p = e["projection"].get("cal_p")
    rank_p = cal_p if cal_p is not None else prob_over
    eb = edge_block(prop, prob_over)
    # Calibrated betting edge for display: UNCLAMPED cal_p (unlike ranking, which
    # clamps) through the same edge_block, so re-lean + off-side breakeven are correct
    # when cal_p flips the lean. None when uncalibrated. Never touches ranking.
    cal_eb = edge_block(prop, cal_p) if cal_p is not None else None
    prerank = prerank_score(rank_p, e["projection"]["variance_class"])
    clamped = min(max(rank_p, 0.5 - RANK_PROB_CLAMP), 0.5 + RANK_PROB_CLAMP)
    rank_eb = edge_block(prop, clamped)
    rank_edge = rank_eb["best"]["edge"] if rank_eb["best"] else -999.0
    weight = VARIANCE_WEIGHT.get(e["projection"]["variance_class"], 0.85)
    rank_score = rank_edge * weight if rank_edge > -999.0 else -999.0
    return (rank_score, prerank, prop, e, eb, cal_eb)


def _enrich_all(props, enrich, max_workers, budget_s, on_skip):
    """Return a list of enrich() results aligned 1:1 with `props` (same order).

    `max_workers <= 1` and no budget => a plain in-order sequential map: the exact
    pre-concurrency code path, byte-identical for the golden gate. Otherwise enrich
    runs on a pool of DAEMON worker threads (threads are correct here: every
    per-prop cost is network I/O that releases the GIL). Results are placed BY
    ORIGINAL INDEX, never completion order, so downstream ranking/ordering is
    independent of which thread finished first.

    `budget_s` is a HARD wall-clock wall on the whole enrichment: the caller waits
    at most `budget_s` for completions, then STOPS — including when a single enrich
    is wedged inside a slow/hung bulk fetch (the esports bo3.gg/Leaguepedia case a
    per-future timeout would miss). Un-enriched props are recorded as
    {'skip_reason': 'budget_exceeded'} (never silently dropped) with a loud log and
    an `on_skip(count)` callback, so one slow league can't sink the whole board. The
    workers are daemons, so any fetch still running when we walk away is abandoned
    and reaped at interpreter exit — the process never hangs joining a stuck
    socket, which is what keeps the cloud run from blowing its 20-min timeout."""
    import queue
    import threading
    import time

    props = list(props)
    n = len(props)
    if max_workers <= 1 and budget_s is None:
        return [enrich(p) for p in props]

    results = [None] * n
    work = queue.Queue()
    for i in range(n):
        work.put(i)
    done = threading.Semaphore(0)
    stop = threading.Event()
    lock = threading.Lock()   # guards the results-write / budget-freeze boundary

    def _worker():
        while not stop.is_set():
            try:
                i = work.get_nowait()
            except queue.Empty:
                return
            try:
                r = enrich(props[i])
            except Exception:
                # Enrichers catch internally and return a skip_reason; this guards an
                # unexpected raise (strictly safer than the sequential path).
                r = {"skip_reason": "enrich_error"}
            with lock:
                if stop.is_set():      # budget tripped while we fetched — drop it
                    return
                results[i] = r
            done.release()

    threads = [threading.Thread(target=_worker, daemon=True, name=f"enrich-{k}")
               for k in range(min(max(1, int(max_workers)), n))]
    for t in threads:
        t.start()

    deadline = (time.monotonic() + budget_s) if budget_s is not None else None
    got = 0
    while got < n:
        if deadline is None:
            done.acquire()
            got += 1
        else:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not done.acquire(timeout=remaining):
                break
            got += 1

    # Freeze under the lock so no worker writes a late result while we fill the
    # budget_exceeded skips — after this, any in-flight worker sees stop and drops.
    skipped_n = 0
    with lock:
        stop.set()
        for i in range(n):
            if results[i] is None:
                results[i] = {"skip_reason": "budget_exceeded"}
                skipped_n += 1
    if skipped_n:
        print(f"[build_board] budget {budget_s}s exceeded: "
              f"{skipped_n}/{n} props skipped (budget_exceeded)")
        if on_skip is not None:
            on_skip(skipped_n)
    return results


def _default_prop_type_cap(top_n):
    """Per-prop-type focus cap: at most this many focus slots may share one prop
    type, so a slate of low, plus-money lines (MLB Total Bases 1.5 / Hits 0.5) can't
    take the whole board. ceil(top_n/3) guarantees room for >=3 prop types, floored
    at 3 so a small top_n (e.g. the golden's top_n=2) never binds."""
    return max(3, math.ceil(top_n / 3))


def _select_focus(scored, top_n, per_player, prop_type_cap):
    """The set of 1-based ranks that get in_focus, diversity-aware. `scored` is the
    score-sorted list (best first); ranking/order is NOT changed, only which props
    are flagged in_focus.

    Pass 1 walks best-first and grants focus under BOTH caps: at most `per_player`
    picks share a player (kills correlated same-player legs — a star with 7 props no
    longer floods focus) and at most `prop_type_cap` share a prop type. Passes 2-3
    then fill any slots the caps left empty from the best remaining props — relaxing
    the prop-type cap first, then the player cap — so focus still reaches top_n when
    enough priced props exist (diversity is preferred, never forced past the point of
    under-filling the board or displacing a real pick for a worse one)."""
    top_n = min(top_n, len(scored))
    chosen, player_ct, type_ct = [], Counter(), Counter()

    def _pt(t):
        return str((t[2].get("prop_type") or "")).lower()

    def _pl(t):
        return str((t[2].get("player") or "")).lower()

    for rank, t in enumerate(scored, start=1):
        if len(chosen) >= top_n:
            break
        if player_ct[_pl(t)] >= per_player:
            continue
        if prop_type_cap is not None and type_ct[_pt(t)] >= prop_type_cap:
            continue
        chosen.append(rank); player_ct[_pl(t)] += 1; type_ct[_pt(t)] += 1

    taken = set(chosen)
    for relax_player in (False, True):        # fill: relax prop-type cap, then player cap
        if len(chosen) >= top_n:
            break
        for rank, t in enumerate(scored, start=1):
            if len(chosen) >= top_n:
                break
            if rank in taken:
                continue
            if not relax_player and player_ct[_pl(t)] >= per_player:
                continue
            chosen.append(rank); taken.add(rank); player_ct[_pl(t)] += 1
    return set(chosen)


def build_board(props, enrich, top_n=15, max_workers=1, budget_s=None, on_skip=None,
                per_player=1, prop_type_cap=None):
    """Build all board entries. Every prop is kept. Projectable props are ranked by
    best available edge (prerank score breaks ties). in_focus goes to a
    DIVERSITY-AWARE top_n (see `_select_focus`): capped at `per_player` picks per
    player and `prop_type_cap` per prop type (default `_default_prop_type_cap`), with
    fill passes so it still reaches top_n. Ranking/ordering is unchanged — only which
    ranked props are flagged in_focus. Props whose leaned side has no price sort below
    priced ones, above unprojectable.

    `max_workers`/`budget_s`/`on_skip` are gathering knobs handled entirely by
    `_enrich_all`. With the defaults (per_player=1, cap>=3) and a slate carrying no
    same-player/same-type over-concentration, the selected set is exactly the old
    top_n-by-rank, so the MLB golden gate stays byte-identical."""
    props = list(props)
    results = _enrich_all(props, enrich, max_workers, budget_s, on_skip)
    scored, skipped = [], []
    for prop, e in zip(props, results):
        s = _score_prop(prop, e)
        if s is None:
            skipped.append(build_board_entry(prop, e))
        else:
            scored.append(s)
    scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
    if prop_type_cap is None:
        prop_type_cap = _default_prop_type_cap(top_n)
    focus_ranks = _select_focus(scored, top_n, per_player, prop_type_cap)
    ranked = [build_board_entry(prop, e, rank=i, in_focus=(i in focus_ranks),
                                prerank=round(pr, 4), edge=eb, cal_edge=cal_eb)
              for i, (be, pr, prop, e, eb, cal_eb) in enumerate(scored, start=1)]
    return ranked + skipped


def board_envelope(entries, source_counts, season, generated_at, slate=None, health=None):
    """Top-level board.json document. `generated_at` is injected (ISO-8601 string)
    so this stays pure and testable.

    `health` (optional) records per-league degradation this run, e.g.
    `{"cs2": {"budget_exceeded": 12}}`, so the dashboard can show a partial/stale
    indicator. It is OMITTED entirely when falsy, keeping a clean run's envelope
    byte-identical to before (the MLB golden gate)."""
    env = {
        "schema_version": 2,
        "generated_at": generated_at,
        "season": season,
        "slate": slate or {},
        "source_counts": source_counts,
        "props": entries,
    }
    if health:
        env["health"] = health
    return env
