"""Dispersion calibration (pure): fit the per-prop c in sd = c*sqrt(mu) that
edge/lines.py currently carries as hand-set priors, from archived closing
consensus vs realized box scores. Capture already exists — publish-ev-blob.mjs
archives every board to ev/archive/<stamp>.json — so this module only reads.

Closing = the last snapshot of the ET date that still contains the row (DFS apps
pull props at lock), same rationale as edge/clv.py's closing_lines over lines/*.
Only line_match rows enter: they are the book's own two-sided devigged price at
its own line — the one anchor that needs no model."""
import math
import random
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import edge.lines as lines_mod
from edge.lines import (DEFAULT_DISPERSION, DISPERSION, dispersion_c, phi_inv,
                        translate_p_over)

_ET = ZoneInfo("America/New_York")
# publish-ev-blob.mjs stamps with toISOString().replace(/[:.]/g, "-").
STAMP_RE = re.compile(
    r"ev/archive/(\d{4})-(\d{2})-(\d{2})T(\d{2})-(\d{2})-(\d{2})-(\d+)Z\.json$")


def stamp_to_et_date(pathname):
    """Archive path -> its ET calendar date, or None for non-archive paths."""
    m = STAMP_RE.search(str(pathname).replace("\\", "/"))
    if not m:
        return None
    y, mo, d, h, mi, s, _ms = (int(g) for g in m.groups())
    utc = datetime(y, mo, d, h, mi, s, tzinfo=timezone.utc)
    return utc.astimezone(_ET).date().isoformat()


def _obs_key(league, player, prop_type, line):
    return f"{league}|{str(player).lower().strip()}|{prop_type}|{line}"


def closing_consensus(boards_by_path):
    """{archive_path: board_dict} -> {et_date: {obs_key: observation}}. Later
    snapshots overwrite earlier ones per key; a row absent from later snapshots
    keeps its last-seen (closing) price. Gap/informational rows are excluded —
    their consensus_p is model output, not a market observation."""
    dated = ((stamp_to_et_date(p), p) for p in boards_by_path)
    stamped = sorted((d, p) for d, p in dated if d is not None)
    out = {}
    for date, path in stamped:   # sort order = chronological within a date
        day = out.setdefault(date, {})
        for r in boards_by_path[path].get("props", []):
            if not r.get("line_match") or r.get("consensus_p") is None:
                continue
            league = r.get("league") or "mlb"   # pre-v2 boards are MLB-only
            line = float(r["line"])   # key and obs must coerce alike: 24 == 24.0
            day[_obs_key(league, r["player"], r["prop_type"], line)] = {
                "date": date, "league": league, "player": r["player"],
                "prop_type": r["prop_type"], "line": line,
                "p_over": float(r["consensus_p"]),
            }
    return out


def _need(*keys):
    """Composite over statsapi keys; None (drop the row) when any key is absent —
    zero-filling would score a DNP as an under and bias c downward."""
    def fn(stats):
        vals = [stats.get(k) for k in keys]
        if any(v is None for v in vals):
            return None
        return float(sum(vals))
    return fn


def _singles(stats):
    vals = [stats.get(k) for k in ("hits", "doubles", "triples", "homeRuns")]
    if any(v is None for v in vals):
        return None
    return float(vals[0] - vals[1] - vals[2] - vals[3])


def _wnba(*keys):
    """WNBA composite over edge.data.wnba's four base keys (points/rebounds/
    assists/threes). Same drop-on-absent-key contract as _need: None when any key
    is missing, so a malformed stats dict drops the row instead of grading a gap
    as zero."""
    def fn(stats):
        vals = [stats.get(k) for k in keys]
        if any(v is None for v in vals):
            return None
        return float(sum(vals))
    return fn


def _lol(key):
    """LoL extractor over edge.data.lol.realized_for_date's per-player dict.
    Unlike _wnba/_need, the GameId/MatchId series resolution + maps-1-2
    summation already happened UPSTREAM in the data layer (board props carry
    no GameId to join on -- see edge/data/lol.py's realized_for_date and spec
    §4.2/MAJOR 8): this extractor just reads the one already-aggregated key.
    None when the key is absent (never zero-fill a DNP/gap)."""
    def fn(stats):
        v = stats.get(key)
        return None if v is None else float(v)
    return fn


def _tennis(key):
    """Tennis extractor over edge.data.tennis.realized_for_date's per-player
    dict. Same thin-key-read contract as _lol: the split-cadence resolution
    (games/sets SAME-DAY from ESPN, aces/DFs/Break-Points-Won LAGGED off the
    Sackmann mirror -- Break Points Won via the DERIVED opp_bpFaced - opp_bpSaved,
    spec M6) already happened UPSTREAM in the data layer. None when the key is
    absent -- critically, a still-lagged serve stat is ABSENT, not zero, so the
    prop stays ungraded until the mirror backfills (never zero-fill a pending
    value into a spurious under)."""
    def fn(stats):
        v = stats.get(key)
        return None if v is None else float(v)
    return fn


# Realized-value extractors per league/prop. Only prop types the translation
# layer actually prices are listed — calibrating a prop nobody translates is noise.
REALIZED = {
    "mlb": {
        "Hits+Runs+RBIs": _need("hits", "runs", "rbi"),
        "Total Bases": _need("totalBases"),
        "Hits": _need("hits"),
        "Singles": _singles,
        "Strikeouts": _need("strikeOuts"),
        "Stolen Bases": _need("stolenBases"),
    },
    "wnba": {
        "Points": _wnba("points"),
        "Rebounds": _wnba("rebounds"),
        "Assists": _wnba("assists"),
        "3-Pointers Made": _wnba("threes"),
        "Pts+Rebs+Asts": _wnba("points", "rebounds", "assists"),
        "Pts+Rebs": _wnba("points", "rebounds"),
        "Pts+Asts": _wnba("points", "assists"),
        "Rebs+Asts": _wnba("rebounds", "assists"),
    },
    "lol": {
        "Kills (Map 1)": _lol("kills_map_1"),
        "Kills (Maps 1-2)": _lol("kills_maps_1_2"),
        "Assists (Maps 1-2)": _lol("assists_maps_1_2"),
    },
    # CS2 reuses the LoL extractor pattern: the match/map resolution + maps-1-2
    # summation already happened UPSTREAM in edge.data.cs2.realized_for_date
    # (board props carry no bo3 match id to join on), so these extractors just
    # read the one already-aggregated key. None on a missing key (never
    # zero-fill a forfeit/unplayed-map-2 gap -- see the STRICT maps-1-2 sum in
    # edge/data/cs2.py). Keyed separately from 'lol' so the two leagues' shared
    # 'Kills (Maps 1-2)' string calibrates independently (calib.fit_all).
    "cs2": {
        "Kills (Map 1)": _lol("kills_map_1"),
        "Kills (Maps 1-2)": _lol("kills_maps_1_2"),
        "Headshots (Maps 1-2)": _lol("headshots_maps_1_2"),
    },
    # Split cadence (spec §6): games/sets settle SAME-DAY from ESPN; aces/DFs/
    # Break-Points-Won are LAG-graded off the Sackmann mirror backfill. The keys
    # come from edge.data.tennis.realized_for_date; canonical prop strings match
    # what edge/sources.py emits (Aces, Double Faults, Total Games, Games Won,
    # Break Points Won, Total Sets, Sets Won).
    "tennis": {
        "Total Games": _tennis("total_games"),
        "Games Won": _tennis("games_won"),
        "Total Sets": _tennis("total_sets"),
        "Sets Won": _tennis("sets_won"),
        "Aces": _tennis("aces"),
        "Double Faults": _tennis("double_faults"),
        "Break Points Won": _tennis("break_points_won"),
    },
}


def grade_observations(consensus_by_date, stats_by_date):
    """Join closing observations to realized values. Returns (graded, misses):
    graded rows gain "actual"; misses tallies why rows dropped (a high
    player_missing count means the box-score source broke — surface it)."""
    graded, misses = [], {}
    for date, day in consensus_by_date.items():
        day_stats = stats_by_date.get(date) or {}
        for obs in day.values():
            fn = REALIZED.get(obs["league"], {}).get(obs["prop_type"])
            if fn is None:
                misses["prop_unmapped"] = misses.get("prop_unmapped", 0) + 1
                continue
            stats = day_stats.get(str(obs["player"]).lower().strip())
            if stats is None:
                misses["player_missing"] = misses.get("player_missing", 0) + 1
                continue
            actual = fn(stats)
            if actual is None:
                misses["stat_missing"] = misses.get("stat_missing", 0) + 1
                continue
            graded.append({**obs, "actual": actual})
    return graded, misses


MIN_FIT = 50          # below this, don't even report a number
MIN_TRUSTED = 150     # 50..149 -> provisional (report, don't ship)
P_BAND = (0.08, 0.92)  # tail inversions are unstable, same reasoning as lines.py
COUNT_LINE_MAX = 4.0  # lines below this invert through the count model


def _mu_from_price(line, p_over, c):
    """Invert the market's own (line, p) to the model's mu under dispersion c —
    the same distributional assumptions the translation layer prices with."""
    z = phi_inv(1.0 - p_over)
    if line >= COUNT_LINE_MAX:
        s = (-c * z + math.sqrt(c * c * z * z + 4.0 * line)) / 2.0
        return s * s
    # Count-model bisection on mu: survival at floor(line) equals p_over.
    from edge.lines import _count_survival   # NB when c>1, Poisson when c==1
    lo, hi = 0.0, 1.0
    while _count_survival(int(math.floor(line)), hi, c) < p_over:
        hi *= 2.0
        if hi > 1e6:
            return None
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if _count_survival(int(math.floor(line)), mid, c) < p_over:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def _c_hat(rows, c):
    ratios = []
    for r in rows:
        mu = _mu_from_price(r["line"], r["p_over"], c)
        if mu is None or mu <= 0:
            continue
        ratios.append((r["actual"] - mu) ** 2 / mu)
    return math.sqrt(sum(ratios) / len(ratios)) if ratios else None


def _seed_c(prop_type, league):
    """Starting c for the estimator. An explicit `league` -> its league-scoped
    prior (dispersion_c). `league is None` (a back-compat prop-type-only fit) ->
    search every bucket, reproducing the old flat prior lookup."""
    if league is not None:
        return dispersion_c(prop_type, league)
    for bucket in DISPERSION.values():
        if prop_type in bucket:
            return bucket[prop_type]
    return DEFAULT_DISPERSION


def fit_dispersion(graded, prop_type, league=None, c0=None):
    """Fit c for (prop_type[, league]). `league` is back-compat-optional: None fits
    every row of prop_type regardless of league (the pre-scope behavior); an
    explicit league fits only that league's rows, so LoL and CS2 'Kills (Maps 1-2)'
    calibrate SEPARATELY."""
    rows = [r for r in graded if r["prop_type"] == prop_type
            and (league is None or r.get("league", "mlb") == league)
            and P_BAND[0] <= r["p_over"] <= P_BAND[1]]
    if len(rows) < MIN_FIT:
        return None
    c = c0 or _seed_c(prop_type, league)
    iterations = 0
    for iterations in range(1, 21):
        nxt = _c_hat(rows, c)
        if nxt is None:
            return None
        if abs(nxt - c) < 1e-3:
            c = nxt
            break
        c = nxt
    rng = random.Random(20260711)   # fixed seed: reports must be reproducible
    boots = []
    for _ in range(1000):
        sample = [rows[rng.randrange(len(rows))] for _ in rows]
        b = _c_hat(sample, c)
        if b is not None:
            boots.append(b)
    boots.sort()
    out = {"c": round(c, 3), "n": len(rows), "iterations": iterations,
           "ci90": (round(boots[len(boots) // 20], 3),
                    round(boots[len(boots) - 1 - len(boots) // 20], 3))}
    if len(rows) < MIN_TRUSTED:
        out["provisional"] = True
    return out


def fit_all(graded):
    """Fit c per (league, prop_type). Keying by league as well as prop_type is the
    cross-contamination fix: two leagues that share a canonical prop string (LoL and
    CS2 'Kills (Maps 1-2)') get INDEPENDENT fits, never one pooled c."""
    out = {}
    for league, prop in sorted({(r.get("league", "mlb"), r["prop_type"])
                                for r in graded}):
        fit = fit_dispersion(graded, prop, league)
        if fit is not None:
            out[(league, prop)] = fit
    return out


def cross_line_log_loss(graded, dispersion):
    """Score A->B translations against realized indicators, keyed by (league,
    prop_type). Fitting c on the same rows that judge it would be circular, so this
    scores the fitted table against a DIFFERENT operation: for every (date, league,
    player, prop) with two or more distinct closing lines, translate the price from
    line A to line B with translate_p_over (the league threaded so each league reads
    its own scoped dispersion) — exactly the production line-gap operation, with
    no DFS involvement — and score the predicted P(X > B) against the realized
    indicator at B. The dispersion table is swapped in by monkeypatching
    lines_mod.DISPERSION for the call; translate_p_over reads it at call time via
    its own module globals, so this affects it regardless of how it was imported
    here."""
    by_group = {}
    for r in graded:
        by_group.setdefault(
            (r["date"], r["league"], str(r["player"]).lower(), r["prop_type"]),
            []).append(r)
    out = {}
    saved = lines_mod.DISPERSION
    lines_mod.DISPERSION = dispersion
    try:
        for (_, league, _, prop), rows in by_group.items():
            if len({r["line"] for r in rows}) < 2:
                continue
            for target in rows:
                points = [(r["line"], r["p_over"]) for r in rows
                          if r["line"] != target["line"]]
                got = translate_p_over(points, target["line"], prop_type=prop,
                                       league=league)
                if got is None:
                    continue
                p, _method = got
                p = min(max(p, 1e-6), 1.0 - 1e-6)
                hit = 1.0 if target["actual"] > target["line"] else 0.0
                ll = -(hit * math.log(p) + (1.0 - hit) * math.log(1.0 - p))
                agg = out.setdefault((league, prop), {"n": 0, "log_loss": 0.0})
                agg["n"] += 1
                agg["log_loss"] += ll
    finally:
        lines_mod.DISPERSION = saved
    for _key, agg in out.items():
        agg["log_loss"] = round(agg["log_loss"] / agg["n"], 4)
    return out


def render_report(fits, val_old, val_new, misses, window):
    """Paste-ready markdown: fitted table (trusted vs provisional), cross-line
    validation (prior c vs fitted c, lower log-loss wins), and a league-scoped
    DISPERSION dict literal restricted to TRUSTED rows only — provisional fits are
    reported but never offered for paste-in. fits/val_* are keyed by (league,
    prop_type)."""
    lines = [f"# Dispersion calibration — {window[0]} .. {window[1]}", "",
             "| league | prop | fitted c | 90% CI | n | status |",
             "|---|---|---|---|---|---|"]
    for (league, prop), f in sorted(fits.items()):
        status = "PROVISIONAL (n < 150)" if f.get("provisional") else "trusted"
        lines.append(f"| {league} | {prop} | {f['c']} | {f['ci90'][0]}–{f['ci90'][1]} "
                     f"| {f['n']} | {status} |")
    lines += ["", "## Cross-line validation (mean log-loss, lower is better)", "",
              "| league | prop | prior c | fitted c | n |", "|---|---|---|---|---|"]
    for (league, prop) in sorted(set(val_old) | set(val_new)):
        o, nw = val_old.get((league, prop)), val_new.get((league, prop))
        lines.append(f"| {league} | {prop} | {o['log_loss'] if o else '—'} "
                     f"| {nw['log_loss'] if nw else '—'} | {nw['n'] if nw else 0} |")
    lines += ["", "## Paste-ready DISPERSION (trusted rows only)", "", "```python",
              "DISPERSION = {"]
    trusted = {}
    for (league, prop), f in sorted(fits.items()):
        if not f.get("provisional"):
            trusted.setdefault(league, []).append((prop, f["c"]))
    for league in sorted(trusted):
        lines.append(f'    "{league}": {{')
        for prop, c in trusted[league]:
            lines.append(f'        "{prop}": {c},')
        lines.append("    },")
    lines += ["}", "```", "", f"Join misses: {misses}", ""]
    return "\n".join(lines)
