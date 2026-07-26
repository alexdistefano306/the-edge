"""edge.scan — the daily front-half, one command.

Sources tonight's MLB props from the DFS boards, pulls verified stats from MLB
StatsAPI, projects and enriches the props we model numerically (opponent- and
weather-aware), and writes a full annotated `board.json` (every prop) plus a focus
subset `focus_set.json` (line withheld) for The Edge v3.0 to reason over.

Run:  python -m edge.scan            # writes board.json + focus_set.json
      python -m edge.scan --publish  # also uploads board.json to Vercel Blob
Requires live network. Behind a TLS proxy? Set REQUESTS_CA_BUNDLE (see README).
"""
import json
import os
import sys
import threading
import zlib
from collections import Counter
from datetime import datetime, timedelta, timezone

import requests

from edge.data import prizepicks, underdog
from edge.data import lol as lol_data
from edge.data import cs2 as cs2_data
from edge.data import tennis as tennis_data
from edge.data import thunderpick as tp
from edge.projection import tennis as tennis_proj
from edge.data.mlb import (
    fetch_player_id, fetch_pitcher_gamelog, fetch_hitter_gamelog,
    aggregate_pitcher_gamelog, aggregate_hitter_gamelog,
    recent_form, splits_summary,
    fetch_schedule, fetch_team_id, fetch_team_hitting, fetch_pitcher_season_baa, fetch_game_weather,
    fetch_person_hand, fetch_platoon_splits, fetch_lineup_slots, fetch_lineup_sides,
    fetch_team_relief, pitcher_workload, hitter_workload,
)
from edge.data.parks import park_factor
from edge.data.wnba import season_to_date_rates, fetch_game_lines, fetch_injuries
from edge.sources import merge_boards, dedupe_props
from edge.live import classify_prop, project_prop
from edge.board import build_board, board_envelope, PROP_STAT_KEY
from edge.leagues import LEAGUES, in_season
from edge.projection.registry import get_projector
from edge.projection import lol_context as lol_ctx
from edge.projection.context import (
    opp_k_factor, opp_pitcher_factor, shrink,
    LEAGUE_K_PCT, LEAGUE_HITS_PER_PA, LEAGUE_TB_PER_PA, PSEUDO_PA, PSEUDO_BF,
    platoon_factor, expected_pa_for_slot, DEFAULT_EXPECTED_PA,
)

def _current_season():
    """MLB seasons live inside one calendar year; ET guards the late-night UTC edge."""
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("America/New_York")).year
    except Exception:
        return datetime.now(timezone.utc).year


SEASON = _current_season()

# Feed-1 board is enriched concurrently (build_board thread-pools the per-prop
# fetches). Every per-prop cost is network I/O, so threads overlap cleanly; the
# cap stays modest so we don't hammer statsapi/ESPN. Override with EDGE_SCAN_WORKERS.
#
# NOTE: cpu_count() is the wrong basis for an I/O-bound pool and is only kept here
# as a local-run default. A GitHub-hosted private-repo runner is 2 vCPU, so CI
# resolved this to 2 and enriched a ~1,450-prop MLB slate two-at-a-time: measured
# 2.1 props/s vs 6.4 props/s at 24 workers (3x), which burned the whole SCAN_BUDGET_S
# every run and starved every league after MLB down to the 30s floor. The cloud
# workflows therefore set EDGE_SCAN_WORKERS explicitly — don't rely on this default
# in CI. Effective concurrency is capped well below the worker count anyway, since
# _SingleFlight collapses a slate's props to its distinct players (~154 for 1,450).
SCAN_MAX_WORKERS = int(os.environ.get("EDGE_SCAN_WORKERS")
                       or min(16, (os.cpu_count() or 4)))
# Global wall-clock budget for the whole scan (seconds). The real guard against
# the cloud workflow's 20-min timeout — leaves ~6 min headroom for checkout / pip /
# node / blob-publish. Each league gets whatever time is left before this deadline,
# so one slow/flaky source (esports via bo3.gg/Leaguepedia) can't sink the board.
SCAN_BUDGET_S = float(os.environ.get("EDGE_SCAN_BUDGET_S") or 840)


class _SingleFlight:
    """Thread-safe memoize for per-entity fetches shared across concurrently
    enriched props. Same key -> the fetch runs ONCE and every caller gets that
    result; different keys -> their fetches run concurrently (the fetch runs
    OUTSIDE the lock, so independent lookups never serialize). Fail-soft: if the
    fetch raises, `default` is cached and returned (mirrors the enrichers' existing
    try/except-to-neutral contract). Under the sequential path (max_workers=1) a
    single thread never contends, so behavior is identical to the old dict cache."""

    def __init__(self):
        self._lock = threading.Lock()
        self._cache = {}
        self._events = {}

    def get(self, key, fetch, default=None):
        with self._lock:
            if key in self._cache:
                return self._cache[key]
            ev = self._events.get(key)
            owner = ev is None
            if owner:
                ev = self._events[key] = threading.Event()
        if not owner:
            ev.wait()
            with self._lock:
                return self._cache.get(key, default)
        try:
            val = fetch()
        except Exception:
            val = default
        with self._lock:
            self._cache[key] = val
        ev.set()
        return val


def _memoize_once(fetch):
    """Return a zero-arg callable that runs `fetch` at most once (first call),
    caches its result, and returns it to every caller — concurrent callers block
    until the first completes. For a run's one-time bulk loads (schedule, injury
    report, historical match pulls) so a thread pool can't double-fetch a slow
    source or read a half-populated dict. `fetch` owns its own fail-soft/logging;
    it runs under the lock (a single bulk load, not a per-entity fan-out)."""
    state = {"done": False, "val": None}
    lock = threading.Lock()

    def get():
        if not state["done"]:
            with lock:
                if not state["done"]:
                    state["val"] = fetch()
                    state["done"] = True
        return state["val"]

    return get


DEFAULT_EXPECTED_IP = 5.5
# Canonical props we can numerically project today (others are sourced + gradeable
# but not auto-ranked until a projector exists for them).
PROJECTABLE = {"Strikeouts", "Hits", "Total Bases"}
HERE = os.path.dirname(os.path.abspath(__file__))


def fetch_app_payloads(app_fetchers=None):
    """One whole-board pull per registry bet-target app, fetched ONCE per run and
    shared by every league's collect_props (ParlayPlay's board is one ~6MB GET
    behind a Cloudflare wall — per-league refetches would re-pay both). Reuses
    Feed 2's fetcher registry verbatim (edge.ev_run_cli.CLOUD_APP_FETCHERS is the
    canonical list; apps with no shared payload carry a truthy sentinel and fetch
    per league inside parse_fn). Set EDGE_SCAN_LOCAL_APPS=1 on a LOCAL run to use
    the superset with browser-session apps (onyxodds) — never in CI, which has no
    browser/session. A dead payload is loud + skipped: the returned list only
    carries sources whose payload arrived."""
    if app_fetchers is None:
        if os.environ.get("EDGE_SCAN_LOCAL_APPS") == "1":
            from edge.ev_run_local import LOCAL_APP_FETCHERS as app_fetchers
        else:
            from edge.ev_run_cli import CLOUD_APP_FETCHERS as app_fetchers
    sources = []
    for af in app_fetchers:
        try:
            payload = af["payload_fn"]()
        except Exception as e:
            print(f"{af['name']}: FAILED ({type(e).__name__}: {str(e)[:90]}) — skipping")
            continue
        sources.append({"name": af["name"], "payload": payload, "parse_fn": af["parse_fn"]})
    return sources


def collect_props(league, cfg, app_sources=None):
    """Pull and merge the DFS boards for one league, sourcing each book with
    THIS league's own ids from `cfg` (an `edge.leagues.LEAGUES` row): PrizePicks
    by `pp_league_id`, Underdog by `ud_sport_id`, both honoring `mlb_team_names`
    (False off-MLB so the MLB full_name abbreviation table can't mangle e.g. WNBA
    'ATL'). A book is called ONLY when its id for this league is truthy — LoL has
    `pp_league_id=None`, so it's Underdog-only. MLB keeps both books with its
    current ids, so its sourced props are unchanged (byte-identical guard:
    tests/test_scan_golden_mlb.py). A board that fails is skipped loudly, not
    silently. Every sourced prop is tagged with `league` BEFORE the merge so the
    (league, player, prop_type, line, platform) dedupe key is populated —
    normalize_prop creates the field, this loop fills its value.

    `app_sources` (fetch_app_payloads() output, default none) adds the registry
    bet-target apps' boards: each source's parse_fn slices ITS one pre-fetched
    payload for this league (per-league fetch for sentinel-payload apps),
    fail-soft per app. PP/UD stay FIRST in the merge so a shared prop keeps the
    primary boards' richer team/opponent fields as its base — apps then ride the
    same dedupe (odds_by_platform keeps every app's price) and app-only lines
    become their own candidates."""
    fetchers = []
    if cfg.get("pp_league_id"):
        fetchers.append(("PrizePicks", lambda: prizepicks.fetch_board(
            league_id=cfg["pp_league_id"], standard_only=True,
            mlb_team_names=cfg["mlb_team_names"])))
    if cfg.get("ud_sport_id"):
        fetchers.append(("Underdog", lambda: underdog.fetch_board(
            sport_id=cfg["ud_sport_id"], mlb_team_names=cfg["mlb_team_names"])))
    for src in (app_sources or []):
        fetchers.append((src["name"], lambda src=src: src["parse_fn"](
            src["payload"], league, cfg)))
    boards = []
    for name, fn in fetchers:
        try:
            b = fn()
            for p in b:
                p["league"] = league
            print(f"{name}: {len(b)} props")
            boards.append(b)
        except Exception as e:
            print(f"{name}: FAILED ({type(e).__name__}: {str(e)[:90]}) — skipping")
    return merge_boards(*boards)


def make_enricher(season=SEASON, cal_weights=None):
    """Return enrich(prop): fetch the player's log once, project (opponent- and
    weather-aware), and enrich. Returns the projectable dict or {'skip_reason': ...}.
    Opponent/weather lookups are cached and fail soft — a miss leaves the matchup
    factor neutral (1.0) and records a data gap rather than breaking the run.
    `cal_weights` (learned calibration, or None) attaches cal_p to each projection."""
    # Per-entity fetch caches (thread-safe single-flight so concurrently enriched
    # props share one fetch per unique player/team/game, while distinct entities
    # fetch in parallel). team_ids is shared by _team_k_obp and _relief.
    ids = _SingleFlight()          # (player, team)  -> player id or None
    team_ids = _SingleFlight()     # team_key        -> team id or None
    team_hits = _SingleFlight()    # team_key        -> team hitting dict
    baas = _SingleFlight()         # pid             -> season BAA or None
    weathers = _SingleFlight()     # game_pk         -> weather dict
    platoons = _SingleFlight()     # (pid, group)    -> platoon splits dict
    hands = _SingleFlight()        # pid             -> hand dict
    lineups = _SingleFlight()      # game_pk         -> lineup slots dict
    sides = _SingleFlight()        # game_pk         -> lineup sides dict
    reliefs = _SingleFlight()      # team_key        -> relief dict

    def _build_schedule():
        try:
            from zoneinfo import ZoneInfo
            date_str = datetime.now(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")
        except Exception:
            date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        by_team = {}
        try:
            for g in fetch_schedule(date_str):
                for team, opp, own_pitcher, opp_pitcher in (
                    (g.get("home_team"), g.get("away_team"), g.get("home_pitcher"), g.get("away_pitcher")),
                    (g.get("away_team"), g.get("home_team"), g.get("away_pitcher"), g.get("home_pitcher")),
                ):
                    if team:
                        by_team[team.lower()] = {
                            "game_pk": g.get("game_pk"), "venue": g.get("venue"), "opponent": opp,
                            "own_pitcher": own_pitcher or {}, "opp_pitcher": opp_pitcher or {},
                        }
        except Exception as e:
            print(f"  schedule fetch failed: {type(e).__name__} — opponent/weather skipped this run")
        return by_team

    _schedule = _memoize_once(_build_schedule)   # by_team dict, loaded once per run

    def _team_id(team_name):
        return team_ids.get(team_name.lower(),
                            lambda: fetch_team_id(team_name), default=None)

    def _team_k_obp(team_name):
        if not team_name:
            return {}
        def _fetch():
            tid = _team_id(team_name)
            return fetch_team_hitting(tid, season) if tid else {}
        return team_hits.get(team_name.lower(), _fetch, default={})

    def _starter_baa(pid):
        if not pid:
            return None
        return baas.get(pid, lambda: fetch_pitcher_season_baa(pid, season), default=None)

    def _weather(game_pk):
        if not game_pk:
            return {}
        return weathers.get(game_pk, lambda: fetch_game_weather(game_pk), default={})

    def _platoon(pid, group):
        return platoons.get((pid, group),
                            lambda: fetch_platoon_splits(pid, season, group=group), default={})

    def _hand(pid):
        if not pid:
            return {}
        return hands.get(pid, lambda: fetch_person_hand(pid), default={})

    def _lineup(game_pk):
        if not game_pk:
            return {}
        return lineups.get(game_pk, lambda: fetch_lineup_slots(game_pk), default={})

    def _lineup_sides(game_pk):
        if not game_pk:
            return {}
        return sides.get(game_pk, lambda: fetch_lineup_sides(game_pk), default={})

    def _relief(team_name):
        if not team_name:
            return {}
        def _fetch():
            tid = _team_id(team_name)
            return fetch_team_relief(tid, season) if tid else {}
        return reliefs.get(team_name.lower(), _fetch, default={})

    def _today_et():
        try:
            from zoneinfo import ZoneInfo
            return datetime.now(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")
        except Exception:
            return datetime.now(timezone.utc).strftime("%Y-%m-%d")

    def enrich(prop):
        prop_type = prop["prop_type"]
        if prop_type not in PROJECTABLE:
            return {"skip_reason": "not_projectable"}
        stat_key = PROP_STAT_KEY[prop_type]
        pid = ids.get((prop["player"], prop.get("team")),
                      lambda: fetch_player_id(prop["player"], team=prop.get("team")),
                      default=None)
        if not pid:
            return {"skip_reason": "player_id_unresolved"}
        try:
            team_info = _schedule().get(str(prop.get("team") or "").lower(), {})
            venue = prop.get("venue") or team_info.get("venue")
            park = park_factor(venue)
            gaps, opponent_context = [], None
            matchup = {}
            role = classify_prop(prop_type)

            if role == "pitcher":
                data = fetch_pitcher_gamelog(pid, season)
                splits = (data.get("stats") or [{}])[0].get("splits", [])
                agg = aggregate_pitcher_gamelog(data)
                if not agg.get("k_pct"):
                    return {"skip_reason": "insufficient_history"}

                # Gate K props to the confirmed probable starter. If the schedule
                # names a starter for this team and it isn't this player, it's a
                # reliever / not starting today — a K prop on them is noise.
                own = team_info.get("own_pitcher") or {}
                own_name = str(own.get("fullName") or "").strip().lower()
                confirmed_starter = (bool(own.get("id")) and own.get("id") == pid) \
                    or (own_name and own_name == prop["player"].strip().lower())
                if own.get("id") and not confirmed_starter:
                    return {"skip_reason": "not_probable_starter"}

                # Expected innings: starts-only average (never relief-diluted),
                # floored so one short start can't tank it; baseline if unconfirmed.
                if agg.get("starts") and agg.get("avg_ip_starts"):
                    expected_ip, ip_source = max(agg["avg_ip_starts"], 4.0), "starts_avg"
                elif confirmed_starter:
                    expected_ip, ip_source = DEFAULT_EXPECTED_IP, "starter_baseline"
                else:
                    expected_ip, ip_source = (agg.get("avg_ip") or DEFAULT_EXPECTED_IP), "naive_avg"
                    gaps.append("starter_unconfirmed")

                k_pct = shrink(agg["k_pct"], agg.get("bf"), LEAGUE_K_PCT, PSEUDO_BF)
                stats = {"k_pct": k_pct, "expected_ip": expected_ip}
                opp_team = prop.get("opponent") or team_info.get("opponent")
                th = _team_k_obp(opp_team)
                if th.get("k_pct"):
                    stats["opp_k_factor"] = opp_k_factor(th["k_pct"])
                    if th.get("obp"):
                        stats["opp_obp"] = th["obp"]
                    opponent_context = {"opp_team": opp_team, "opp_k_pct": round(th["k_pct"], 4),
                                        "opp_obp": th.get("obp"), "k_factor": round(stats["opp_k_factor"], 3)}
                else:
                    gaps.append("opponent")
                inputs = {"model": "pitcher_k", "season": season,
                          "k_pct": round(k_pct, 4), "k_pct_raw": round(agg["k_pct"], 4),
                          "expected_ip": round(expected_ip, 2), "expected_ip_source": ip_source,
                          "starter_confirmed": confirmed_starter, "games_sampled": agg["games"],
                          "opp_k_factor": round(stats.get("opp_k_factor", 1.0), 3)}

                matchup["workload"] = pitcher_workload(splits, _today_et())
                p_platoon = _platoon(pid, "pitching")
                if p_platoon:
                    mix = None
                    opp_team_name = prop.get("opponent") or team_info.get("opponent") or ""
                    order = _lineup_sides(team_info.get("game_pk")).get(str(opp_team_name).lower())
                    if order:
                        mix = {"L": 0, "R": 0, "S": 0}
                        for opid in order[:9]:
                            b = (_hand(opid) or {}).get("bat")
                            if b in mix:
                                mix[b] += 1
                    matchup["platoon"] = {
                        "k_pct_vs_lhb": round((p_platoon.get("vl") or {}).get("k_pct", 0.0), 4),
                        "k_pct_vs_rhb": round((p_platoon.get("vr") or {}).get("k_pct", 0.0), 4),
                        "opp_lineup_hand_mix": mix,
                    }
                else:
                    gaps.append("platoon")
            else:
                data = fetch_hitter_gamelog(pid, season)
                splits = (data.get("stats") or [{}])[0].get("splits", [])
                agg = aggregate_hitter_gamelog(data)
                rate_raw = agg["hits_per_pa"] if prop_type == "Hits" else agg["tb_per_pa"]
                if not rate_raw:
                    return {"skip_reason": "insufficient_history"}
                prior = LEAGUE_HITS_PER_PA if prop_type == "Hits" else LEAGUE_TB_PER_PA
                rate = shrink(rate_raw, agg.get("pa"), prior, PSEUDO_PA)

                rate_key = "hits_per_pa" if prop_type == "Hits" else "tb_per_pa"
                matchup["workload"] = hitter_workload(splits, _today_et())
                starter = team_info.get("opp_pitcher") or {}
                pmult, pblock = hitter_platoon(
                    _platoon(pid, "hitting"), (_hand(starter.get("id")) or {}).get("pitch"),
                    rate_key, rate)
                if pblock:
                    pblock["overall"]["pa"] = agg.get("pa")
                    matchup["platoon"] = pblock
                else:
                    gaps.append("platoon")

                slot = _lineup(team_info.get("game_pk")).get(pid)
                expected_pa = expected_pa_for_slot(slot)
                matchup["lineup"] = {"slot": slot, "posted": slot is not None}
                if slot is None:
                    gaps.append("lineup_unposted")

                relief = _relief(prop.get("opponent") or team_info.get("opponent"))
                if relief:
                    matchup["opp_bullpen"] = {k: (round(v, 4) if isinstance(v, float) else v)
                                              for k, v in relief.items()}
                else:
                    gaps.append("bullpen")

                stats = {"per_pa_rate": rate, "park_factor": park,
                         "platoon_mult": pmult, "expected_pa": expected_pa}
                baa = _starter_baa(starter.get("id"))
                if baa:
                    stats["opp_pitcher_factor"] = opp_pitcher_factor(baa)
                    opponent_context = {"opp_starter": starter.get("fullName"), "opp_starter_baa": baa,
                                        "pitcher_factor": round(stats["opp_pitcher_factor"], 3)}
                else:
                    gaps.append("opponent")
                inputs = {"model": "hitter_per_pa", "season": season,
                          "per_pa_rate": round(rate, 4), "per_pa_rate_raw": round(rate_raw, 4),
                          "expected_pa": round(expected_pa, 2),
                          "expected_pa_source": "lineup_slot" if slot is not None else "default",
                          "platoon_mult": round(pmult, 3),
                          "park_factor": park, "games_sampled": agg["games"],
                          "opp_pitcher_factor": round(stats.get("opp_pitcher_factor", 1.0), 3)}

            projection = project_prop(prop, stats)
            if projection is None:
                return {"skip_reason": "no_projector"}

            # Calibrated P(over): the ranking brain (fail-soft to None). Raw prob_over
            # is left untouched — it stays the model's displayed statement.
            apply_calibration(projection, prop_type, cal_weights)

            weather = _weather(team_info.get("game_pk"))
            if not weather:
                gaps.append("weather")
            conditions = {"venue": venue, "park_factor": park, "weather": weather or None}

            return {
                "projection": projection,
                "inputs": inputs,
                "recent_form": recent_form(splits, stat_key, prop["line"]),
                "splits": splits_summary(splits, stat_key),
                "opponent_context": opponent_context,
                "conditions": conditions,
                "matchup": matchup,
                "data_gaps": gaps,
            }
        except Exception as e:
            print(f"  enrich failed for {prop['player']} {prop_type}: {type(e).__name__}")
            return {"skip_reason": "insufficient_history"}

    return enrich


def _today_et():
    """Today's date in US Eastern as 'YYYY-MM-DD' (UTC fallback on tz-data
    issues) — the WNBA enricher's default as-of-date for season-to-date rates /
    game lines / injuries. Mirrors the identical nested helper inside
    make_enricher; kept module-level (rather than duplicated as another nested
    closure) since the WNBA enricher below is the only other caller."""
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")
    except Exception:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def make_wnba_enricher(cal_weights=None):
    """Return enrich(prop) for WNBA — parallel to make_enricher (MLB): resolve
    the player's season-to-date per-minute rates (`edge.data.wnba.
    season_to_date_rates`), the player's team's game-line odds (`fetch_game_lines`
    -> implied_team_total/proj_margin), and the league injury report
    (`fetch_injuries` -> teammates_out/starter_promotion), assemble the `stats`
    dict `PROJECTORS['wnba'].project(prop, stats)` expects (see
    edge/projection/wnba.py's docstring for the exact shape), and merge the
    projector's own returned `data_gaps` into this enricher's. Every lookup
    fails soft to a neutral value (never raises) — the same contract as
    make_enricher: a missing game line leaves implied_team_total/proj_margin
    None (the projector then runs env_mult/the blowout haircut neutral and logs
    its own data_gap), a missing/failed rates fetch degrades to
    `skip_reason: insufficient_history` via the projector's own `games <= 0`
    guard (no separate pre-check needed here — season_to_date_rates always
    returns a fully-keyed dict, even for zero games, so a naive truthiness
    check on it would never fire; the projector's own denominator check is the
    real gate).

    `cal_weights` exists for signature symmetry with make_enricher; WNBA has no
    calibrator (Task F3 — load_calibration('wnba') always returns None without
    a network fetch), so apply_calibration always leaves cal_p=None regardless
    of what's passed in here.

    JUDGMENT CALLS (the spec leaves the exact algorithm to this wiring task —
    W3's projector only consumes teammates_out/starter_promotion/
    starter_mean_min, it doesn't compute them):
      - teammates_out counts the player's OWN team's injury rows (excluding the
        player being projected) whose status starts with "out" — Day-To-Day /
        Questionable / Probable / Doubtful are NOT counted. This is not further
        filtered to a minutes-based "top-rotation" tier: doing so precisely
        would need a live season-rate fetch per injured teammate (this data
        layer has no roster-minutes index), and ESPN's injury report already
        skews toward rotation-relevant players in practice.
      - starter_promotion is set True whenever teammates_out > 0 (a rotation
        opportunity exists); starter_mean_min is left None (no starter-only
        game log is exposed at this layer). Per wnba_context.expected_minutes,
        starter_promotion is a no-op on E[min] when starter_mean_min is None —
        so an imprecise promotion flag is inert, not a guess dressed up as
        signal. The PRIMARY role signal instead comes from the recent-minutes
        window (recent_min_mean/recent_games out of season_to_date_rates): a
        mid-season bench->starter riser's higher recent minutes re-project E[min]
        even while the whole-season average still lags (defeats phantom unders),
        with no per-teammate roster-minutes index needed.
      - opp_drtg is always None — no defensive-rating feed exists yet (spec
        Sec 4.2.2); the projector already runs that multiplier neutral and logs
        its own data_gap for it.
    """
    projector = get_projector("wnba")
    rates = _SingleFlight()          # player -> season-to-date rates dict
    injuries_ok = {"v": True}        # cleared if the one-time injury fetch fails

    def _rates(player):
        def _fetch():
            try:
                return season_to_date_rates(player, _today_et())
            except Exception as e:
                print(f"  wnba season_to_date_rates failed for {player}: {type(e).__name__}")
                return {}
        return rates.get(player, _fetch, default={})

    def _fetch_lines():
        try:
            return fetch_game_lines(_today_et()) or {}
        except Exception as e:
            print(f"  wnba fetch_game_lines failed: {type(e).__name__} — env/blowout neutral this run")
            return {}
    _lines = _memoize_once(_fetch_lines)

    def _fetch_injuries():
        try:
            return fetch_injuries(_today_et()) or {}
        except Exception as e:
            print(f"  wnba fetch_injuries failed: {type(e).__name__} — teammates_out neutral this run")
            injuries_ok["v"] = False
            return {}
    _injuries = _memoize_once(_fetch_injuries)

    def enrich(prop):
        prop_type = prop["prop_type"]
        if prop_type not in projector.projectable:
            return {"skip_reason": "not_projectable"}

        player = prop["player"]
        team = prop.get("team")
        gaps = []

        # season_to_date_rates now returns a richer dict: the reduced per-minute
        # `rates` plus a recent-minutes summary (recent_min_mean/recent_games)
        # so the projector can re-project a role-riser's E[min]. Fail-soft: a
        # failed fetch is {} -> rates_dict {} -> the projector's games<=0 guard
        # neutralizes it (skip_reason: insufficient_history), unchanged.
        rates_out = _rates(player)
        rates_dict = rates_out.get("rates") or {}

        team_line = _lines().get(team) if team else None
        implied_team_total = (team_line or {}).get("implied_team_total")
        proj_margin = (team_line or {}).get("proj_margin")

        team_injuries = _injuries().get(team, []) if team else []
        if not injuries_ok["v"]:
            gaps.append("injuries")
        own_name = str(player).strip().lower()
        teammates_out = sum(
            1 for row in team_injuries
            if str(row.get("player", "")).strip().lower() != own_name
            and str(row.get("status", "")).strip().lower().startswith("out")
        )
        starter_promotion = teammates_out > 0

        stats = {
            "rates": rates_dict,
            "recent_min_mean": rates_out.get("recent_min_mean"),
            "recent_games": rates_out.get("recent_games") or 0,
            "implied_team_total": implied_team_total,
            "proj_margin": proj_margin,
            "opp_drtg": None,
            "teammates_out": teammates_out,
            "starter_promotion": starter_promotion,
            "starter_mean_min": None,
        }

        projection = projector.project(prop, stats)
        if projection is None:
            return {"skip_reason": "insufficient_history"}

        gaps = projection.pop("data_gaps", []) + gaps

        # Calibrated P(over): fail-soft to None (WNBA has no calibrator this
        # slice — see apply_calibration/load_calibration). Raw prob_over stays
        # untouched, exactly as MLB.
        apply_calibration(projection, prop_type, cal_weights)

        games_sampled = next((sub.get("games") for sub in rates_dict.values() if sub), None)
        inputs = {"model": "wnba_v1", "season": SEASON, "games_sampled": games_sampled,
                 "team_line_available": team_line is not None,
                 "teammates_out": teammates_out, "starter_promotion": starter_promotion}

        opponent_context = {"opponent": prop.get("opponent")} if prop.get("opponent") else None
        conditions = {"implied_team_total": implied_team_total, "proj_margin": proj_margin}
        matchup = {"teammates_out": teammates_out, "starter_promotion": starter_promotion}

        return {
            "projection": projection,
            "inputs": inputs,
            "recent_form": None,   # no per-game gamelog surfaced to scan yet — the
                                    # season-to-date aggregate IS the model's input
                                    # (spec: no recency blend in v1)
            "splits": None,        # no home/away split fetcher for WNBA this slice
            "opponent_context": opponent_context,
            "conditions": conditions,
            "matchup": matchup,
            "data_gaps": gaps,
        }

    return enrich


def _lol_since(days=90):
    """`edge.data.lol.matches`'s lookback start date, 'YYYY-MM-DD' (ET today
    minus `days`). 90 days comfortably covers a full split/tournament stretch;
    the projector's own team/share shrinkage windows are much shorter (~10-15
    maps, spec §4.3), so a wider historical pull only offers MORE candidate
    maps to shrink from, never fewer."""
    try:
        from zoneinfo import ZoneInfo
        today = datetime.now(ZoneInfo("America/New_York")).date()
    except Exception:
        today = datetime.now(timezone.utc).date()
    return (today - timedelta(days=days)).isoformat()


def _cs2_since(days=90):
    """`edge.data.cs2.matches`'s lookback start date, 'YYYY-MM-DD' (ET today
    minus `days`) -- mirrors `_lol_since` exactly. 90 days is generous; the
    projector's own shrinkage strengths (K_KPR 150-250 rounds, HS_STRENGTH 300
    kills -- edge.projection.cs2_context) do the real recency-vs-prior
    balancing, so a wider historical pull only offers more candidate maps to
    shrink from, never fewer."""
    try:
        from zoneinfo import ZoneInfo
        today = datetime.now(ZoneInfo("America/New_York")).date()
    except Exception:
        today = datetime.now(timezone.utc).date()
    return (today - timedelta(days=days)).isoformat()


def _mode_team(player_rows):
    """The most common `team` value across a player's historical rows -- used
    when a sourced prop doesn't carry a `team` field (recon-era boards may
    omit it for a new/renamed org)."""
    counts = Counter(str(r["team"]) for r in player_rows if r.get("team"))
    return counts.most_common(1)[0][0] if counts else None


def make_lol_enricher(cal_weights=None):
    """Return enrich(prop) for LoL -- parallel to make_wnba_enricher: pulls the
    cached historical per-player-per-map rows (`edge.data.lol.matches`,
    LOCAL-ONLY/cached, same posture as `edge/data/dk_browser.py`), derives this
    player's role / kill-share / assist-share and this player's TEAM's per-map
    KPW/KPL from those rows, resolves `best_of` via the lolesports format gate
    (`edge.data.lol.fetch_schedule`), and assembles the `stats` dict
    `PROJECTORS['lol'].project(prop, stats)` expects (see edge/projection/
    lol.py's docstring for the exact shape). This module holds the SUBMODULE
    reference (`from edge.data import lol as lol_data`), not a `from ... import
    matches` bare-name binding, so a hermetic test's
    `monkeypatch.setattr(edge.data.lol, "matches", ...)` (or `fetch_schedule`)
    is exactly what `lol_data.matches(...)` resolves at call time — no live
    network in tests.

    v1 LIMITATION -- `series_p` is ALWAYS None: no series-moneyline source is
    wired into scan yet (spec §4.4's Feed-1 wiring note only covers the UD
    board + format gate, not an odds feed for the SERIES price). With
    `series_p=None` and no real per-map price, the projector's own
    `_resolve_p_win_map` always falls back to its neutral 0.5 per-map win
    probability (a flat, favorite-blind kill environment) and appends its own
    "no series_p / per-map price" data_gap -- merged straight through below.
    Favorite/underdog differentiation needs a future series-moneyline feed;
    the projector already consumes `series_p`/`p_win_map` the moment one is
    supplied, so this is a scan-wiring gap, not a modeling one.

    JUDGMENT CALLS (the spec leaves the exact algorithm to this wiring task):
      - Role is the MODE of `lol_context.normalize_role` across the player's
        historical rows (not just the most recent row) -- sturdier against an
        occasional miscoded/blank role field on one map. A player with NO row
        normalizing to a known role is skipped (`skip_reason: "unknown_role"`)
        -- the projector has no share prior to select without one.
      - Kill-share / assist-share are the MEAN of each map's own
        kills/team_kills (resp. assists/(team_kills*lol_context.AK), the A/K
        team-assists approximation the task spec names) across the player's
        available historical maps -- never a pooled sum/sum ratio, matching
        the spec's "use kill-SHARE... never raw kills" discipline applied
        per-map before averaging.
      - team_KPW/team_KPL are the mean team_kills across the player's TEAM's
        own historical maps, deduped to ONE row per (team, game_id): Cargo/OE
        rows are per-PLAYER, so naively scanning every player-row would
        recount the same team-map once per rostered player and inflate
        `team_maps` (and silently double/quintuple-weight the mean).
      - best_of: `edge.data.lol.fetch_schedule()`'s return is keyed by
        lolesports match_id with NO team-name index, and Underdog's sourced
        props (`edge.sources.normalize_prop`) carry no match/game id to join
        against that key -- a real v1 data-layer gap, documented rather than
        papered over. It's resolvable only when EXACTLY ONE match is
        currently scheduled (that sole entry is unambiguously "this" match);
        2+ (or zero) scheduled matches leave `best_of=None` + a gap, never a
        guess. Since `series_p` is always None this slice (above), this is
        currently wiring-readiness only -- it activates the moment a real
        series/per-map price is sourced.
      - `team_kills_est` (the OPTIONAL state-dependent bot/jungle kill-share
        input) is left None: the spec applies it "only when a per-map
        team-kills estimate is available" and computing one robustly is out
        of this task's explicit scope -- absent it, the projector uses the
        flat 2026 role priors (still fully projectable, just without the
        bot/jungle high-kill-game tweak).
    """
    projector = get_projector("lol")

    def _fetch_rows():
        try:
            return lol_data.matches(_lol_since()) or []
        except Exception as e:
            print(f"  lol matches() failed: {type(e).__name__} — no player history this run")
            return []
    _rows = _memoize_once(_fetch_rows)     # loaded once per run (one slow bulk pull)

    def _fetch_schedule():
        try:
            return lol_data.fetch_schedule() or {}
        except Exception as e:
            print(f"  lol fetch_schedule() failed: {type(e).__name__} — best_of unresolved this run")
            return {}
    _schedule = _memoize_once(_fetch_schedule)

    def _fetch_thunderpick():
        # LOCAL-ONLY series-moneyline source (Cloudflare-blocked from CI/datacenter,
        # same posture as edge/data/dk_browser.py). ANY failure -> {} -> the enricher
        # keeps today's neutral-favorite path (series_p=None), byte-identical. Never
        # raises into the scan loop.
        try:
            return tp.matches_by_team(tp.parse_thunderpick_matches(tp.fetch_thunderpick_lol()))
        except Exception as e:
            print(f"  lol thunderpick fetch failed: {type(e).__name__} — neutral favorite this run")
            return {}
    _thunderpick = _memoize_once(_fetch_thunderpick)

    def _resolve_best_of(gaps):
        schedule = _schedule()
        if len(schedule) == 1:
            only = next(iter(schedule.values()))
            return only.get("best_of") if only.get("is_bestof") else None
        if not schedule:
            gaps.append("lol schedule unavailable: best_of unresolved")
        else:
            gaps.append("lol schedule has multiple concurrent matches: best_of "
                        "unresolved (sourced props carry no match id to join)")
        return None

    def enrich(prop):
        prop_type = prop["prop_type"]
        if prop_type not in projector.projectable:
            return {"skip_reason": "not_projectable"}

        try:
            player_key = str(prop["player"]).strip().lower()
            rows = _rows()
            player_rows = [r for r in rows
                           if str(r.get("player") or "").strip().lower() == player_key]
            if not player_rows:
                return {"skip_reason": "insufficient_history"}

            role_counts = Counter(
                r for r in (lol_ctx.normalize_role(pr.get("role")) for pr in player_rows) if r
            )
            if not role_counts:
                return {"skip_reason": "unknown_role"}
            role = role_counts.most_common(1)[0][0]

            gaps = []

            kshares = [r["kills"] / r["team_kills"] for r in player_rows
                      if r.get("team_kills") and r.get("kills") is not None]
            ashares = [r["assists"] / (r["team_kills"] * lol_ctx.AK) for r in player_rows
                      if r.get("team_kills") and r.get("assists") is not None]
            player_kshare_obs = (sum(kshares) / len(kshares)) if kshares else None
            player_ashare_obs = (sum(ashares) / len(ashares)) if ashares else None
            family = projector.classify(prop_type)
            n_maps = len(kshares) if family == "kills" else len(ashares)

            team_key = str(prop.get("team") or _mode_team(player_rows) or "").strip().lower()
            team_maps_seen = {}
            if team_key:
                for r in rows:
                    if str(r.get("team") or "").strip().lower() != team_key:
                        continue
                    gid = r.get("game_id")
                    if gid is None or gid in team_maps_seen or r.get("team_kills") is None:
                        continue
                    is_win = str(r.get("winner") or "").strip().lower() == team_key
                    team_maps_seen[gid] = (r["team_kills"], is_win)
            won = [tk for tk, is_win in team_maps_seen.values() if is_win]
            lost = [tk for tk, is_win in team_maps_seen.values() if not is_win]
            team_kpw = (sum(won) / len(won)) if won else None
            team_kpl = (sum(lost) / len(lost)) if lost else None
            team_maps = len(team_maps_seen)

            # Thunderpick series moneyline (LOCAL-ONLY; {} in CI/cloud). When this
            # team is found, use its devigged series win prob as series_p and its
            # explicit bestOf as best_of (overriding the flaky schedule join). When
            # absent/empty/failed, fall back UNCHANGED to today's neutral path
            # (series_p=None + _resolve_best_of) -> byte-identical stats.
            # Look up through tp._normalize_team so BOTH sides of the join use the
            # SAME normalization (whitespace-collapse + alias) — team_key here is only
            # .strip().lower(), so a double-spaced org name would otherwise miss the
            # tp-normalized map keys. team_key's other uses (player-row/winner joins vs
            # Cargo data, above) keep their own normalization unchanged.
            tp_entry = _thunderpick().get(tp._normalize_team(team_key)) if team_key else None
            if tp_entry:
                series_p = tp_entry["series_p"]
                best_of = tp_entry["best_of"]
                if best_of is None:
                    best_of = _resolve_best_of(gaps)
            else:
                series_p = None
                best_of = _resolve_best_of(gaps)

            stats = {
                "role": role,
                "player_kshare_obs": player_kshare_obs,
                "player_ashare_obs": player_ashare_obs,
                "n_maps": n_maps,
                "team_KPW": team_kpw,
                "team_KPL": team_kpl,
                "team_maps": team_maps,
                "series_p": series_p,   # Thunderpick devigged series price, else None (neutral)
                "best_of": best_of,
                "p_win_map": None,
                "team_kills_est": None,
            }

            projection = projector.project(prop, stats)
            if projection is None:
                return {"skip_reason": "insufficient_history"}

            gaps = gaps + projection.pop("data_gaps", [])

            # Calibrated P(over): fail-soft to None (LoL has no calibrator this
            # slice). Raw prob_over stays untouched, exactly as MLB/WNBA.
            apply_calibration(projection, prop_type, cal_weights)

            inputs = {
                "model": "lol_v1", "role": role, "n_maps": n_maps, "team_maps": team_maps,
                "best_of": best_of,
                "kill_share": round(player_kshare_obs, 4) if player_kshare_obs is not None else None,
                "assist_share": round(player_ashare_obs, 4) if player_ashare_obs is not None else None,
            }
            opponent_context = {"opponent": prop.get("opponent")} if prop.get("opponent") else None
            conditions = {"team_KPW": team_kpw, "team_KPL": team_kpl}
            matchup = {"team_maps": team_maps, "best_of": best_of}

            return {
                "projection": projection,
                "inputs": inputs,
                "recent_form": None,   # no per-game recency blend surfaced yet (v1)
                "splits": None,        # no home/away (Blue/Red side) split fetcher yet
                "opponent_context": opponent_context,
                "conditions": conditions,
                "matchup": matchup,
                "data_gaps": gaps,
            }
        except Exception as e:
            print(f"  lol enrich failed for {prop['player']} {prop_type}: {type(e).__name__}")
            return {"skip_reason": "insufficient_history"}

    return enrich


def _resolve_cs2_best_of(player_rows):
    """CS2's `bo_type` (best-of format), the MODE across the player's own
    historical maps -- bo3.gg's per-match summary carries `bo_type` directly
    (unlike LoL's Cargo/OE rows, which have no such field, forcing LoL to join
    a separate schedule fetch). Falls back to 3 (the "maps-1-2 default": a
    "Maps 1-2" market implies at least a Bo3) when no historical row carries a
    bo_type. Currently INERT: `series_p` is always None this slice (below), so
    the projector's own `_resolve_w_map` never reaches its best_of branch --
    exactly the same wiring-readiness-only posture as LoL's best_of."""
    bo_counts = Counter(r["bo_type"] for r in player_rows if r.get("bo_type"))
    return bo_counts.most_common(1)[0][0] if bo_counts else 3


def make_cs2_enricher(cal_weights=None):
    """Return enrich(prop) for CS2 -- parallel to make_lol_enricher: pulls the
    cached historical per-player-per-map rows (`edge.data.cs2.matches`,
    LOCAL-ONLY/cached, same posture as `edge/data/lol.py`/`edge/data/
    dk_browser.py`), computes this player's POOLED (never per-map-averaged)
    KPR = Sum(kills)/Sum(rounds) and hs_share = Sum(headshots)/Sum(kills) over
    the recent window, and assembles the `stats` dict `PROJECTORS['cs2'].
    project(prop, stats)` expects (see edge/projection/cs2.py's docstring for
    the exact shape). This module holds the SUBMODULE reference (`from
    edge.data import cs2 as cs2_data`), not a bare-name import, so a hermetic
    test's `monkeypatch.setattr(edge.data.cs2, "matches", ...)` is exactly what
    `cs2_data.matches(...)` resolves at call time -- no live network in tests.

    Pooled (not per-map-mean) rates, unlike LoL's kill-share: KPR and hs_share
    are per-ROUND / per-KILL rates, not per-map shares, so summing the raw
    counts across maps before dividing is the correct rate (a weighted-by-
    exposure average), whereas LoL's kill-SHARE is deliberately a mean of
    per-map ratios (spec's "use kill-SHARE... never raw kills" discipline). The
    projector's own `shrink_kpr`/`shrink_hs` (edge.projection.cs2_context) do
    the small-sample regression toward the role prior using the SAME pooled
    sample sizes (`player_rounds`, `player_kills_sample`) handed in here -- this
    enricher hands raw observed rate + raw sample size, never pre-shrinks.

    ROLE -- bo3.gg's players_stats payload carries no role field (research-
    confirmed; unlike LoL's Cargo/OE role column), so `role` is ALWAYS None
    here. The projector's own NEUTRAL_KPR/NEUTRAL_HS fallback then applies
    (edge.projection.cs2_context), and this enricher flags its own explicit
    data_gap for it (folded together with whatever generic gap the projector
    itself also appends for a None role) -- CS2 KEEPS every row rather than
    dropping it (unlike LoL's unknown-role skip): the projector is designed to
    always be projectable off role/neutral priors.

    v1 LIMITATION -- `series_p` is ALWAYS None: no series-moneyline source is
    wired into scan yet, identical to LoL's v1 gap. With `series_p=None` and no
    real per-map price, the projector's own `_resolve_w_map` always falls back
    to its neutral 0.5 per-map/round win probability (a flat round environment)
    and appends its own data_gap; this enricher ALSO flags its own explicit gap
    for the same limitation, mirroring the role gap above.

    Fail-soft: a player with NO historical maps at all skips outright
    (`skip_reason: "insufficient_history"`) rather than handing the projector
    an all-None observation set and letting it manufacture a fully-neutral,
    zero-grounding projection -- the enricher-level "never emit a garbage prop"
    guard the task calls for. Any other failure (a bad row, a matches() fetch
    exception) is caught by the outer try/except and skips the same way,
    exactly like MLB/WNBA/LoL.

    JUDGMENT CALLS:
      - `best_of` resolves from the data layer (the MODE of `bo_type` across
        the player's own historical bo3.gg maps) rather than a live schedule
        fetch -- `edge/data/cs2.py` (C3) exposes no schedule accessor the way
        LoL's `fetch_schedule()` does, only the historical/grading `matches()`
        pull. See `_resolve_cs2_best_of` -- currently inert either way, since
        `series_p` is always None this slice.
      - `team` resolves from the prop's own `team` field, falling back to the
        MODE of `team` across the player's historical rows (`_mode_team`,
        shared with the LoL enricher) when the sourced prop omits it.
    """
    projector = get_projector("cs2")

    def _fetch_rows():
        try:
            return cs2_data.matches(_cs2_since()) or []
        except Exception as e:
            print(f"  cs2 matches() failed: {type(e).__name__} — no player history this run")
            return []
    _rows = _memoize_once(_fetch_rows)     # loaded once per run (one slow bulk pull)

    def enrich(prop):
        prop_type = prop["prop_type"]
        if prop_type not in projector.projectable:
            return {"skip_reason": "not_projectable"}

        try:
            player_key = str(prop["player"]).strip().lower()
            rows = _rows()
            player_rows = [r for r in rows
                           if str(r.get("player") or "").strip().lower() == player_key]
            if not player_rows:
                return {"skip_reason": "insufficient_history"}

            gaps = ["role unavailable (bo3.gg has no role field): neutral KPR/HS prior",
                    "no series moneyline: neutral round environment (W_map 0.5)"]

            # KPR = Sum(kills)/Sum(rounds) over a SINGLE consistent row-set: a
            # map contributes to BOTH sums, or neither. A finished map with
            # kills present but rounds_count None/0 (a provisional bo3 case the
            # data layer tolerates) must not add to the numerator alone --
            # that would inflate player_kpr_obs with no data_gap to flag it
            # (pre-merge audit FIX C).
            kpr_rows = [r for r in player_rows
                        if r.get("kills") is not None and r.get("rounds_count")]
            total_kills = sum(r["kills"] for r in kpr_rows)
            total_rounds = sum(r["rounds_count"] for r in kpr_rows)

            # hs_share = Sum(headshots)/Sum(kills) has the identical row-set
            # hazard: only count a map's headshots+kills when BOTH are present
            # (a map with a genuine headshots gap -- see edge/data/cs2.py FIX
            # B -- must not still contribute its kills to this ratio's
            # denominator).
            hs_rows = [r for r in player_rows
                       if r.get("kills") is not None and r.get("headshots") is not None]
            total_hs = sum(r["headshots"] for r in hs_rows)
            hs_kills = sum(r["kills"] for r in hs_rows)

            player_kpr_obs = (total_kills / total_rounds) if total_rounds else None
            player_hs_obs = (total_hs / hs_kills) if hs_kills else None

            team = prop.get("team") or _mode_team(player_rows) or None
            best_of = _resolve_cs2_best_of(player_rows)
            n_maps = len(player_rows)

            stats = {
                "role": None,
                "player_kpr_obs": player_kpr_obs,
                "player_rounds": total_rounds,
                "player_hs_obs": player_hs_obs,
                "player_kills_sample": hs_kills,
                "series_p": None,   # v1: no series-moneyline source wired into scan
                "best_of": best_of,
                "p_win_map": None,
            }

            projection = projector.project(prop, stats)
            if projection is None:
                return {"skip_reason": "insufficient_history"}

            gaps = gaps + projection.pop("data_gaps", [])

            # Calibrated P(over): fail-soft to None (CS2 has no calibrator this
            # slice). Raw prob_over stays untouched, exactly as MLB/WNBA/LoL.
            apply_calibration(projection, prop_type, cal_weights)

            inputs = {
                "model": "cs2_v1", "n_maps": n_maps, "player_rounds": total_rounds,
                "best_of": best_of,
                "kpr_obs": round(player_kpr_obs, 4) if player_kpr_obs is not None else None,
                "hs_obs": round(player_hs_obs, 4) if player_hs_obs is not None else None,
            }
            opponent_context = {"opponent": prop.get("opponent")} if prop.get("opponent") else None
            conditions = {"team": team}
            matchup = {"n_maps": n_maps, "best_of": best_of}

            return {
                "projection": projection,
                "inputs": inputs,
                "recent_form": None,   # no per-game recency blend surfaced yet (v1)
                "splits": None,        # no side/map-veto split fetcher yet
                "opponent_context": opponent_context,
                "conditions": conditions,
                "matchup": matchup,
                "data_gaps": gaps,
            }
        except Exception as e:
            print(f"  cs2 enrich failed for {prop['player']} {prop_type}: {type(e).__name__}")
            return {"skip_reason": "insufficient_history"}

    return enrich


# --- tennis enricher tunables (spec §4.1/§4.2/§5.1/§5.2; module constants so a
# hermetic test can monkeypatch them without a live-scale sim) ----------------

# MC replicate count -- pinned at the spec §4.2 production value ("~1% MC noise
# at p~0.5"). A full 20k-replicate build is ~1s; tests monkeypatch it down.
_TENNIS_SIM_N = 20000
# GATE #7 (spec §5.1/M2): the minimum rated-match history BOTH players need for
# the offline-mirror Elo to serve as the match-win anchor. Below it the match is
# WITHHELD from live pricing (un-anchored point models are the worst raw
# match-outcome predictors, Kovalchik 2016). JUDGMENT CALL -- 10 matches gives a
# stable-ish Elo while admitting most main-draw regulars; thin-history
# qualifiers/wildcards are the exact lopsided case the anchor exists for, so
# withholding them is the intended conservative behavior.
_ELO_MIN_HISTORY = 10
# Surface-gated rolling window for the serve/return/ace/df profile (spec §5.2 --
# recency windows MUST be surface-gated; clay<->grass flips ace rates 2-3x). 40
# on-surface matches (~1.5-2 seasons on one surface) balances recency vs
# small-sample noise; the projector's Efron-Morris shrink does the rest.
_TENNIS_ROLLING_WINDOW = 40


def make_tennis_enricher(cal_weights=None):
    """Return enrich(prop) for tennis -- the biggest wiring lift (spec §7 item 2),
    structurally novel: a tennis prop is priced off a TWO-player point-process
    simulation run ONCE PER MATCH (spec §4.1/M4), not once per prop. Per prop it:

      1. RESOLVES THE OPPONENT via the ESPN scoreboard (spec §5.3/M3 -- PP props
         carry no opponent, so it is NEVER read off `prop['opponent']`).
         `tennis_data.resolve_opponent` searches BOTH tours' day schedules and
         GATE #8-gates on a unique match; doubles pairs / ambiguous / no-match ->
         skip. Module-ref `tennis_data` (not a bare import) so a hermetic test's
         `monkeypatch.setattr(edge.data.tennis, 'fetch_scoreboard', ...)` is what
         resolves at call time -- ZERO network in tests; live fetch fails soft.
      2. BUILDS EACH PLAYER'S PROFILE (`rolling_rates`, surface-gated + windowed)
         off the cached Sackmann-mirror rows, matched by `names_match`
         (DFS/ESPN<->Sackmann spellings differ). The mirror spelling is also the
         key the Elo model is rated under.
      3. ANCHORS TO OFFLINE-MIRROR ELO (spec §5.1/M2 -- there is NO live
         moneyline). One `EloModel` is built per run (cached), and the anchor is
         used ONLY when BOTH players clear `_ELO_MIN_HISTORY` rated matches;
         otherwise `elo_anchor=None`. After the build, GATE #7: if
         `built.anchored` is False the sim still exists (for backtest) but MUST
         NOT price live -> skip. This post-build check is the gate's entire
         enforcement.
      4. RUNS `build_match_sim` ONCE PER MATCH (spec §4.1/M4): a CANONICAL player
         order derived from FORMAT-INDEPENDENT normalized names (so BOTH players'
         props compute the SAME match key despite DFS-vs-ESPN spelling), a SEED
         `zlib.crc32` of that key (deterministic -- no Date.now/random), and the
         `BuiltMatchSim` cached in the closure. Both players' props read the SAME
         sim; `stats['player']` is 'A' for the first-sorted name else 'B' (EXACT
         strings -- `project()` raises otherwise, by design).

    JUDGMENT CALLS (documented, spec leaves these to this wiring task):
      - Profile name-matching reuses `names_match` (surname + initial, the
        resolution normalizer). Looser than a full identity check, but the
        GATE #8 resolution uniqueness already fixed the DFS name to one match and
        the Efron-Morris shrink + the GATE #7 anchor contain a rare same-surname
        mis-pool; the Sackmann spelling is taken as the modal `player` across the
        matched rows.
      - best_of: from the resolved scoreboard record when 3/5, else default 3
        (most matches). `super_tiebreak_final = (best_of == 5)` -- slams are the
        only Bo5 events and their final set carries the 10-point tiebreak.
      - The match-key date component is the enricher's as-of ET date (the
        scoreboard record's own date isn't threaded through `resolve_opponent`);
        stable across a run, so both props share one sim.

    Fail-soft throughout: any missing piece skips the prop with a `skip_reason`
    (never emits an un-enriched/garbage prop); the projector's returned
    `data_gaps` (incl. the build-time gaps) are folded in like lol/cs2.
    `cal_weights` exists for signature symmetry -- tennis has no calibrator this
    slice, so apply_calibration always leaves cal_p=None.
    """
    projector = get_projector("tennis")
    sims = _SingleFlight()   # match_key -> BuiltMatchSim (spec §4.1/M4: one sim per match)

    def _fetch_scoreboard():
        as_of = _today_et()
        matches = []
        for tour in ("atp", "wta"):
            try:
                matches += tennis_data.fetch_scoreboard(as_of, tour) or []
            except Exception as e:
                print(f"  tennis fetch_scoreboard({tour}) failed: "
                      f"{type(e).__name__} -- cache/empty this run")
        return matches
    _scoreboard = _memoize_once(_fetch_scoreboard)

    def _fetch_mirror():
        rows = []
        for tour in ("atp", "wta"):
            try:
                rows += tennis_data.fetch_sackmann(SEASON, tour) or []
            except Exception as e:
                print(f"  tennis fetch_sackmann({tour}) failed: "
                      f"{type(e).__name__} -- no mirror this run")
        try:
            player_rows = tennis_data.explode_player_rows(rows)
        except Exception:
            player_rows = []
        return {"match_rows": rows, "player_rows": player_rows}
    _mirror = _memoize_once(_fetch_mirror)

    def _fetch_elo():
        try:
            return tennis_data.build_elo(_mirror()["match_rows"])
        except Exception as e:
            print(f"  tennis build_elo failed: {type(e).__name__} -- no anchor this run")
            return None
    _elo = _memoize_once(_fetch_elo)

    def _profile(name, surface):
        """(rolling_rates dict | None, sackmann_name | None) for `name`. Matches
        the mirror's exploded player rows via `names_match`, surface-gated +
        windowed. `sackmann_name` is the modal mirror spelling (the key the Elo
        model is rated under)."""
        prows = [r for r in _mirror()["player_rows"]
                 if tennis_data.names_match(r.get("player"), name)]
        if not prows:
            return None, None
        sack_name = Counter(r["player"] for r in prows).most_common(1)[0][0]
        rates = tennis_data.rolling_rates(prows, surface=surface,
                                          window=_TENNIS_ROLLING_WINDOW)
        return rates, sack_name

    def enrich(prop):
        prop_type = prop["prop_type"]
        if prop_type not in projector.projectable:
            return {"skip_reason": "not_projectable"}
        try:
            player = prop["player"]
            # Doubles filter (spec §5.3/M3): UD ships doubles pairs PP drops;
            # normalize_name -> None for a ' / ' pair (also caught downstream by
            # resolve_opponent) -- skip explicitly for a clean reason.
            norm_p = tennis_data.normalize_name(player)
            if norm_p is None:
                return {"skip_reason": "doubles_or_unparseable_name"}

            resolution = tennis_data.resolve_opponent(player, _scoreboard())
            if resolution is tennis_data.NOT_RESOLVED:
                return {"skip_reason": "opponent_unresolved_gate8"}
            opponent = resolution["opponent"]
            surface = resolution.get("surface")
            tour = resolution.get("tour")
            best_of = resolution.get("best_of")
            if best_of not in (3, 5):
                best_of = 3
            super_tb = best_of == 5   # slams (the only Bo5) carry the 10-pt final TB

            # Canonical player order (spec §4.1/M4) from FORMAT-INDEPENDENT
            # normalized names, so BOTH players' props derive the SAME key
            # regardless of DFS vs ESPN spelling -> one shared sim per match. A
            # ' / '-free opponent from a real scoreboard entry always normalizes.
            norm_o = tennis_data.normalize_name(opponent)
            subject_is_a = norm_o is None or norm_p <= norm_o
            name_a, name_b = ((player, opponent) if subject_is_a
                              else (opponent, player))
            subject_side = "A" if subject_is_a else "B"
            key_lo, key_hi = ((norm_p, norm_o) if subject_is_a
                              else (norm_o, norm_p))
            match_key = (key_lo, key_hi, _today_et())

            gaps = []

            def _build_sim():
                prof_a, sack_a = _profile(name_a, surface)
                prof_b, sack_b = _profile(name_b, surface)
                elo = _elo()
                elo_anchor = None
                if elo is not None and sack_a and sack_b \
                        and elo.games.get(sack_a, 0) >= _ELO_MIN_HISTORY \
                        and elo.games.get(sack_b, 0) >= _ELO_MIN_HISTORY:
                    elo_anchor = elo.win_prob(sack_a, sack_b, surface)
                seed = zlib.crc32("|".join(str(x) for x in match_key).encode("utf-8"))
                return tennis_proj.build_match_sim(
                    prof_a, prof_b, surface, best_of, elo_anchor,
                    tour=tour or "atp", seed=seed, n=_TENNIS_SIM_N,
                    super_tiebreak_final=super_tb)

            # One sim per match, shared by both players' props (single-flight so a
            # concurrent second prop for the same match waits rather than rebuilding
            # the 20k-replicate MC). A build failure caches None -> skip.
            built = sims.get(match_key, _build_sim, default=None)
            if built is None:
                return {"skip_reason": "insufficient_history"}

            # GATE #8: no resolvable profile -> build_match_sim returns sim=None.
            if built.sim is None:
                return {"skip_reason": "no_profile_gate8"}
            # GATE #7 (spec §5.1/M2): the sim exists (for backtest) but MUST NOT
            # price live without an Elo anchor -- this post-build check is the
            # gate's entire enforcement.
            if not built.anchored:
                return {"skip_reason": "no_elo_anchor_gate7"}

            stats = {"sim": built.sim, "player": subject_side,
                     "data_gaps": built.data_gaps}
            projection = projector.project(prop, stats)
            if projection is None:
                return {"skip_reason": "insufficient_history"}

            gaps = gaps + projection.pop("data_gaps", [])

            # Calibrated P(over): fail-soft to None (tennis has no calibrator this
            # slice). Raw prob_over stays untouched, exactly as MLB/WNBA/LoL/CS2.
            apply_calibration(projection, prop_type, cal_weights)

            match_win = (round(built.match_win, 4)
                         if built.match_win is not None else None)
            inputs = {
                "model": "tennis_v1", "tour": built.tour, "surface": surface,
                "best_of": built.best_of, "super_tiebreak_final": super_tb,
                "player_side": subject_side, "match_win_A": match_win,
                "anchored": built.anchored,
            }
            opponent_context = {"opponent": opponent, "surface": surface,
                                "tour": built.tour}
            conditions = {"surface": surface, "best_of": built.best_of}
            matchup = {"opponent": opponent, "match_win_A": match_win}

            return {
                "projection": projection,
                "inputs": inputs,
                "recent_form": None,   # no per-game recency blend surfaced (v1)
                "splits": None,        # no home/away split for tennis
                "opponent_context": opponent_context,
                "conditions": conditions,
                "matchup": matchup,
                "data_gaps": gaps,
            }
        except Exception as e:
            print(f"  tennis enrich failed for {prop['player']} {prop_type}: "
                  f"{type(e).__name__}")
            return {"skip_reason": "insufficient_history"}

    return enrich


def _enricher_for(league, cal_weights):
    """The per-league enrich(prop) callable. A league that has a projector
    registered but no enricher here is skipped by the caller (fail-soft), so
    registering a projector alone can't silently emit un-enriched props."""
    if league == "mlb":
        return make_enricher(cal_weights=cal_weights)
    if league == "wnba":
        return make_wnba_enricher(cal_weights=cal_weights)
    if league == "lol":
        return make_lol_enricher(cal_weights=cal_weights)
    if league == "cs2":
        return make_cs2_enricher(cal_weights=cal_weights)
    if league == "tennis":
        return make_tennis_enricher(cal_weights=cal_weights)
    return None


def _envelope_season(seasons):
    """The `season=` value main() hands to board_envelope, given `{league:
    season_value}` for the leagues actually processed this run.

    With 0-1 leagues this returns the bare scalar SEASON — today's exact shape,
    matching the golden MLB fixture (which calls board_envelope directly with
    an int and never goes through main()) and any real MLB-only run (e.g. WNBA
    out of season). With 2+ leagues it returns the `{league: season}` dict
    itself — the minimal fix for the "which league does this number belong to"
    ambiguity a merged multi-league board introduces: every currently-active
    league (mlb, wnba) numbers its season by the same calendar year, so a bare
    int would still be numerically correct today, but it leaves that
    shared-year coincidence implicit rather than stated. `board_envelope`
    itself needs NO change either way — it stores `season` verbatim — so this
    is entirely a scan.py-side decision."""
    return SEASON if len(seasons) <= 1 else seasons


def _feed1_leagues(today=None):
    """Feed-1's league selection. Unlike Feed 2 (which loops `active_leagues()` —
    gated on `enabled` AND `in_season`), Feed 1 runs every league that has a
    registered NUMERIC projector and is in-season, INDEPENDENT of the Feed-2
    `enabled` flag (spec §3a P2). This lets a league (e.g. LoL) run its Feed-1
    projection while `leagues.<key>.enabled` stays False, so it never leaks into
    Feed 2's shipped `ev_board.json` / `ev_run_cli` / `resharpen` (all of which
    still key off `active_leagues()`, untouched here). Gating on
    get_projector(key) excludes an enabled-but-projector-less league (tennis);
    MLB + WNBA (enabled + in-season + projector) are selected exactly as before.
    Leagues are returned in LEAGUES' declared order, matching `active_leagues()`."""
    return [(key, cfg) for key, cfg in LEAGUES.items()
            if get_projector(key) is not None and in_season(cfg, today)]


def main(top_n=15, publish=False):
    # Per-league loop, mirroring Feed 2's ev_run_cli `for key, cfg in leagues:`.
    # Feed-1 selection (see _feed1_leagues) runs leagues with a numeric projector
    # that are in season, INDEPENDENT of leagues.enabled — so LoL can run here with
    # a projector while staying enabled=False for Feed 2. tennis (enabled, no
    # projector) is skipped; a league with a projector but no enricher below is
    # still skipped fail-soft rather than emitting un-enriched props.
    import time
    leagues = _feed1_leagues()
    # Global wall-clock deadline for the whole scan. Each league gets whatever time
    # is left before it (30s floor), so a slow/flaky source (esports via bo3.gg/
    # Leaguepedia) consumes its share but can never push the total past the cloud
    # workflow's 20-min timeout — the board still publishes with what completed.
    # Set BEFORE the app-payload pull: that pull is serial and one of its boards is
    # a ~6MB GET behind a Cloudflare wall, so leaving it outside the deadline made
    # the "whole scan" budget a league-loop-only budget (total = fetch + BUDGET_S).
    deadline = time.monotonic() + SCAN_BUDGET_S
    # Registry bet-target app boards (parlayplay/rebet/prophetx; + onyxodds when
    # EDGE_SCAN_LOCAL_APPS=1 on a local run): whole-board payloads pulled once,
    # sliced per league below. Their prices feed edge_block, so an app carrying
    # the best predicted EV can put its prop in the focus set.
    app_sources = fetch_app_payloads()

    all_entries = []
    counts = {"merged_deduped": 0, "projectable": 0, "in_focus": 0}
    seasons = {}
    health = {}
    for key, cfg in leagues:
        cal_weights = load_calibration(key)   # per-league; None => rank on raw prob_over
        enrich = _enricher_for(key, cal_weights)
        if enrich is None:
            print(f"[{key}] projector registered but no scan enricher — skipping")
            continue
        props = dedupe_props(collect_props(key, cfg, app_sources))
        print(f"[{key}] merged + deduped: {len(props)} props")
        # build_board ranks + marks in_focus WITHIN this call only (its `scored`/
        # `ranked` lists are local), so calling it once per league already gives
        # each active league its own top_n slice (spec §5 N2's per-league focus
        # quota) — concatenating the results below never lets one league's
        # ranking signal (cal_p for MLB, raw prob_over for WNBA) compete against
        # another's for a shared pool. No board.py change needed for this.
        # Enrichment is concurrent (network-bound) and bounded by the time left
        # before the global deadline; props that miss the budget are kept on the
        # board as skip_reason=budget_exceeded and recorded in `health`.
        budget_s = max(30.0, deadline - time.monotonic())
        skip_counts = []
        entries = build_board(props, enrich, top_n=top_n,
                              max_workers=SCAN_MAX_WORKERS, budget_s=budget_s,
                              on_skip=skip_counts.append)
        if skip_counts:
            health[key] = {"budget_exceeded": skip_counts[-1]}
        all_entries += entries
        counts["merged_deduped"] += len(props)
        counts["projectable"] += sum(1 for e in entries if e["projectable"])
        counts["in_focus"] += sum(1 for e in entries if e["in_focus"])
        seasons[key] = SEASON

    env = board_envelope(all_entries, source_counts=counts, season=_envelope_season(seasons),
                         generated_at=datetime.now(timezone.utc).isoformat(),
                         health=health or None)

    board_path = os.path.join(HERE, "..", "board.json")
    with open(board_path, "w", encoding="utf-8") as fh:
        json.dump(env, fh, indent=2, default=str)

    # back-compat: derive focus_set.json (reasoning_view/meta, line withheld) from focus entries
    focus = [_to_reasoning_packet(e) for e in all_entries if e["in_focus"]]
    focus_path = os.path.join(HERE, "..", "focus_set.json")
    with open(focus_path, "w", encoding="utf-8") as fh:
        json.dump(focus, fh, indent=2, default=str)

    print(f"\nboard: {len(all_entries)} props ({counts['projectable']} rated, {counts['in_focus']} in focus) -> board.json")
    for e in all_entries:
        if e["in_focus"]:
            p = e["projection"]
            print(f"  {e['player']:24s} {e['prop_type']:14s} P(over)={p['prob_over']:.2f} {p['lean']}")

    if publish:
        from edge.publish import publish_board
        url = publish_board(env)
        print(f"published -> {url}")
    else:
        print("\nNext: open the dashboard, or run with --publish to upload board.json.")


def _blind_projection(proj):
    """mu is the Step-1 anchor; prob_over/lean are computed vs the line and would let
    the skill reconstruct it."""
    if not proj:
        return None
    return {"mu": proj["mu"], "variance_class": proj["variance_class"]}


def _blind_recent_form(rf):
    """Raw per-game values only — the over flags / over-rate are vs the current line."""
    if not rf:
        return None
    return {
        "stat_key": rf["stat_key"],
        "games": [{"date": g.get("date"), "opp": g.get("opp"), "value": g.get("value")}
                  for g in rf.get("games", [])],
        "sample": rf.get("sample"), "l5_avg": rf.get("l5_avg"), "l15_avg": rf.get("l15_avg"),
    }


def apply_calibration(proj, prop_type, weights):
    """Attach the learned calibrated probability (or None, fail-soft). Raw prob_over
    stays untouched — cal_p is the ranking brain, raw remains the model's statement."""
    if weights is None:
        proj["cal_p"] = None
        return proj
    from edge.calibrator import predict
    row = {"prob_over": proj["prob_over"], "prop_type": prop_type,
           "lean": _lean_for_cal(proj["prob_over"])}
    proj["cal_p"] = round(predict(weights, row), 4)
    return proj


def _lean_for_cal(prob_over):
    # Mirrors edge.board._lean exactly (>=0.55 OVER, <=0.45 UNDER, else "lean"); the
    # calibrator's featurize only flags "OVER", so this stays byte-aligned with display.
    if prob_over >= 0.55:
        return "OVER"
    if prob_over <= 0.45:
        return "UNDER"
    return "lean"


def load_calibration(league="mlb"):
    """`league`'s ml/calibration.json weights, or None (no calibrator model defined
    for this league, missing env, fetch failure, bad shape). Fetched once per
    league per run; NEVER a crash path — any failure prints and returns None.

    Per-league (spec §4.1.6): each league resolves its own expected weight-vector
    length via `calibrator.expected_weight_count`, replacing the old hardcoded
    `len(w) == 6`. MLB is unchanged byte-for-byte (same env var, same length-6
    check). A league absent from that registry — WNBA, this slice — returns None
    immediately with no network fetch attempted, so it always ranks on raw
    prob_over (apply_calibration(proj, prop_type, None) -> cal_p=None)."""
    from edge.calibrator import expected_weight_count
    league = str(league).strip().lower()
    n = expected_weight_count(league)
    if n is None:
        return None
    url = os.environ.get("ML_CALIBRATION_URL") if league == "mlb" else \
        os.environ.get(f"ML_CALIBRATION_URL_{league.upper()}")
    if not url:
        return None
    try:
        r = requests.get(url, timeout=30)
        r.raise_for_status()
        w = r.json().get("weights")
        return w if isinstance(w, list) and len(w) == n else None
    except Exception as e:
        print(f"calibration unavailable ({e}); ranking on raw prob_over")
        return None


def hitter_platoon(platoon, opp_hand, rate_key, base_rate):
    """(vl/vr splits, opposing starter hand, rate key, base rate) -> (multiplier,
    matchup block). Neutral (1.0, None) when the hand or split is unknown."""
    if opp_hand not in ("L", "R") or not platoon:
        return 1.0, None
    side = platoon.get("vl" if opp_hand == "L" else "vr") or {}
    mult = platoon_factor(side.get(rate_key), side.get("pa"), base_rate)
    block = {"opp_starter_hand": opp_hand,
             "vs_hand": {"pa": side.get("pa"), "rate": round(side.get(rate_key) or 0.0, 4)},
             "overall": {"rate": round(base_rate, 4)},
             "factor_applied": round(mult, 3)}
    return mult, block


def _to_reasoning_packet(entry):
    """A focus entry -> the v3.0 skill's reasoning_view/meta shape. The reasoning view is
    BLIND: the line and every line-derived field are withheld; meta carries the line for
    the reveal step only."""
    return {
        "reasoning_view": {
            "league": entry.get("league"),
            "player": entry["player"], "team": entry["team"], "opponent": entry["opponent"],
            "prop_type": entry["prop_type"],
            "projection": _blind_projection(entry["projection"]),
            "recent_form": _blind_recent_form(entry["recent_form"]),
            "splits": entry["splits"],
            "opponent_context": entry["opponent_context"], "conditions": entry["conditions"],
            "matchup": entry["matchup"],
            "inputs": entry["inputs"], "data_gaps": entry["data_gaps"],
        },
        "meta": {"line": entry["line"], "platform": entry["book"],
                 "player_id": entry["player_id"], "edge": entry.get("edge")},
    }


if __name__ == "__main__":
    main(publish="--publish" in sys.argv)
