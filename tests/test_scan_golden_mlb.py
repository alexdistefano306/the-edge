"""MLB byte-identical gate (spec §6, plan Task F2 — the #1 foundation gate).

The Feed-1 multi-sport refactor (scan -> per-league loop, `league` threaded from
the adapters up through board/packet/sources) must leave MLB `board.json`/
`focus_set.json` output IDENTICAL to the pre-refactor baseline **except** a single
additive `league:"mlb"` key on each board entry and each reasoning packet.

This test drives the real assembly pipeline HERMETICALLY (no live network), the
same injected-enricher pattern `tests/test_board.py` uses: a fixed MLB slate of
normalized props (tagged `league="mlb"` exactly as the refactored
`scan.collect_props(league)` does — the field is created by `normalize_prop` and
the value populated by the per-league loop) flows through
`merge_boards -> dedupe_props -> build_board -> board_envelope -> _to_reasoning_packet`,
mirroring `scan.main`. mu/prob_over/cal_p are supplied by the stub so a regression
in ranking/ordering/edge/packet-shape (build_board's own logic, unchanged by F2)
is caught; the projection math itself is guarded by test_projection_registry /
test_live.

The baseline is captured PRE-refactor (no `league` key). The assertion is a deep
structural diff in both directions:
  - `_strip_additive(current) == baseline`  (nothing else added/changed/removed)
  - every board entry and reasoning packet carries `league == "mlb"`  (the key IS there)

So PRE-refactor this test FAILS on the second assertion only (league absent),
proving the harness detects exactly that one key; POST-refactor it PASSES.

Regenerate the baseline ONLY on a deliberate, reviewed pre-refactor capture:
    python -m tests.test_scan_golden_mlb
"""
import copy
import json
import os

from edge.sources import normalize_prop, merge_boards, dedupe_props
from edge.board import build_board, board_envelope
from edge.scan import _to_reasoning_packet

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "golden", "mlb_board_pre.json")

GENERATED_AT = "2026-07-13T00:00:00+00:00"   # fixed so the envelope is deterministic
SEASON = 2026
TOP_N = 2


def _prop(player, prop_type, line, platform, **kw):
    """A normalized prop tagged league='mlb' — exactly what the refactored
    scan.collect_props(league) produces (normalize_prop creates the field, the
    per-league loop populates the value). On PRE-refactor code the extra key is
    simply ignored by merge/dedupe/build_board, so the baseline carries no
    `league`; POST-refactor build_board_entry/_to_reasoning_packet read it."""
    p = normalize_prop(player, prop_type, line, platform, **kw)
    p["league"] = "mlb"
    return p


_UD_ODDS = {"over": {"american": -115, "multiplier": 0.87},
            "under": {"american": -105, "multiplier": 0.95}}

# Two "boards" (PrizePicks + Underdog) so merge_boards + dedupe_props are exercised
# with the league key present (Skubal appears on both -> collapses to one entry).
PP_BOARD = [
    _prop("Tarik Skubal", "Strikeouts", 6.5, "PrizePicks", team="Detroit Tigers", opponent="Cleveland Guardians"),
    _prop("Aaron Judge", "Hits", 1.5, "PrizePicks", team="New York Yankees", opponent="Boston Red Sox"),
    _prop("Mookie Betts", "Total Bases", 1.5, "PrizePicks", team="Los Angeles Dodgers", opponent="San Diego Padres"),
    _prop("Bench Guy", "Home Runs", 0.5, "PrizePicks", team="Miami Marlins", opponent="New York Mets"),
]
UD_BOARD = [
    _prop("Tarik Skubal", "Strikeouts", 6.5, "Underdog", team="Detroit Tigers", opponent="Cleveland Guardians", odds=_UD_ODDS),
    _prop("Gerrit Cole", "Strikeouts", 7.5, "Underdog", team="New York Yankees", opponent="Baltimore Orioles", odds=_UD_ODDS),
]

# Deterministic per-player enrichment, keyed by player — the injected-enricher
# pattern (test_board._mk_enrich). Rich enough to exercise blind stripping
# (recent_form over-flags dropped, projection prob_over/lean/cal_p dropped) and
# every reserved board slot.
_ENRICH = {
    "Tarik Skubal": {
        "projection": {"mu": 7.1, "prob_over": 0.63, "cal_p": 0.61, "variance_class": "stable"},
        "inputs": {"model": "pitcher_k", "season": SEASON, "k_pct": 0.34, "expected_ip": 6.2,
                   "expected_ip_source": "starts_avg", "starter_confirmed": True,
                   "games_sampled": 18, "opp_k_factor": 1.05},
        "recent_form": {"stat_key": "strikeOuts", "sample": 3, "over_count": 2,
                        "over_rate_vs_current_line": 0.667, "l5_avg": 7.4, "l15_avg": 7.0,
                        "games": [{"date": "2026-07-08", "opp": "CWS", "value": 9, "over": True},
                                  {"date": "2026-07-03", "opp": "KC", "value": 6, "over": False},
                                  {"date": "2026-06-28", "opp": "CLE", "value": 8, "over": True}]},
        "splits": {"home": {"games": 9, "avg": 7.2}, "away": {"games": 9, "avg": 6.8}},
        "opponent_context": {"opp_team": "Cleveland Guardians", "opp_k_pct": 0.243, "opp_obp": 0.311, "k_factor": 1.05},
        "conditions": {"venue": "Comerica Park", "park_factor": 0.97, "weather": None},
        "matchup": {"workload": {"days_rest": 5}, "platoon": {"k_pct_vs_lhb": 0.31, "k_pct_vs_rhb": 0.36, "opp_lineup_hand_mix": {"L": 3, "R": 6, "S": 0}}},
        "data_gaps": [],
    },
    "Gerrit Cole": {
        "projection": {"mu": 7.8, "prob_over": 0.60, "cal_p": 0.58, "variance_class": "stable"},
        "inputs": {"model": "pitcher_k", "season": SEASON, "k_pct": 0.30, "expected_ip": 6.0,
                   "expected_ip_source": "starter_baseline", "starter_confirmed": True,
                   "games_sampled": 15, "opp_k_factor": 0.98},
        "recent_form": {"stat_key": "strikeOuts", "sample": 2, "over_count": 1,
                        "over_rate_vs_current_line": 0.5, "l5_avg": 7.6, "l15_avg": 7.9,
                        "games": [{"date": "2026-07-07", "opp": "TOR", "value": 8, "over": True},
                                  {"date": "2026-07-02", "opp": "TB", "value": 7, "over": False}]},
        "splits": {"home": {"games": 8, "avg": 8.1}, "away": {"games": 7, "avg": 7.4}},
        "opponent_context": {"opp_team": "Baltimore Orioles", "opp_k_pct": 0.229, "opp_obp": 0.318, "k_factor": 0.98},
        "conditions": {"venue": "Yankee Stadium", "park_factor": 1.03, "weather": None},
        "matchup": {"workload": {"days_rest": 6}, "platoon": {"k_pct_vs_lhb": 0.28, "k_pct_vs_rhb": 0.32, "opp_lineup_hand_mix": {"L": 4, "R": 5, "S": 0}}},
        "data_gaps": ["weather"],
    },
    "Aaron Judge": {
        "projection": {"mu": 1.05, "prob_over": 0.57, "cal_p": 0.55, "variance_class": "medium"},
        "inputs": {"model": "hitter_per_pa", "season": SEASON, "per_pa_rate": 0.245, "expected_pa": 4.4,
                   "expected_pa_source": "lineup_slot", "platoon_mult": 1.08, "park_factor": 1.02,
                   "games_sampled": 20, "opp_pitcher_factor": 1.04},
        "recent_form": {"stat_key": "hits", "sample": 3, "over_count": 1,
                        "over_rate_vs_current_line": 0.333, "l5_avg": 1.2, "l15_avg": 1.0,
                        "games": [{"date": "2026-07-08", "opp": "BOS", "value": 2, "over": True},
                                  {"date": "2026-07-07", "opp": "BOS", "value": 1, "over": False},
                                  {"date": "2026-07-06", "opp": "TB", "value": 0, "over": False}]},
        "splits": {"home": {"games": 10, "avg": 1.1}, "away": {"games": 10, "avg": 0.9}},
        "opponent_context": {"opp_starter": "Brayan Bello", "opp_starter_baa": 0.262, "pitcher_factor": 1.04},
        "conditions": {"venue": "Fenway Park", "park_factor": 1.02, "weather": None},
        "matchup": {"lineup": {"slot": 2, "posted": True}, "opp_bullpen": {"k_pct": 0.24, "era": 4.1}},
        "data_gaps": [],
    },
    "Mookie Betts": {
        "projection": {"mu": 1.42, "prob_over": 0.52, "cal_p": 0.50, "variance_class": "volatile"},
        "inputs": {"model": "hitter_per_pa", "season": SEASON, "per_pa_rate": 0.33, "expected_pa": 4.5,
                   "expected_pa_source": "lineup_slot", "platoon_mult": 1.0, "park_factor": 0.98,
                   "games_sampled": 22, "opp_pitcher_factor": 0.99},
        "recent_form": {"stat_key": "totalBases", "sample": 3, "over_count": 2,
                        "over_rate_vs_current_line": 0.667, "l5_avg": 1.8, "l15_avg": 1.5,
                        "games": [{"date": "2026-07-08", "opp": "SD", "value": 3, "over": True},
                                  {"date": "2026-07-07", "opp": "SD", "value": 1, "over": False},
                                  {"date": "2026-07-06", "opp": "COL", "value": 2, "over": True}]},
        "splits": {"home": {"games": 11, "avg": 1.6}, "away": {"games": 11, "avg": 1.4}},
        "opponent_context": {"opp_starter": "Dylan Cease", "opp_starter_baa": 0.228, "pitcher_factor": 0.99},
        "conditions": {"venue": "Petco Park", "park_factor": 0.98, "weather": None},
        "matchup": {"lineup": {"slot": 1, "posted": True}, "opp_bullpen": {"k_pct": 0.26, "era": 3.6}},
        "data_gaps": [],
    },
    "Bench Guy": {"skip_reason": "player_id_unresolved"},
}


def _enrich(prop):
    return copy.deepcopy(_ENRICH[prop["player"]])


def _generate():
    """Mirror scan.main's assembly on the fixed MLB slate (hermetic)."""
    props = dedupe_props(merge_boards(PP_BOARD, UD_BOARD))
    entries = build_board(props, _enrich, top_n=TOP_N)
    counts = {"merged_deduped": len(props),
              "projectable": sum(1 for e in entries if e["projectable"]),
              "in_focus": sum(1 for e in entries if e["in_focus"])}
    env = board_envelope(entries, source_counts=counts, season=SEASON, generated_at=GENERATED_AT)
    focus = [_to_reasoning_packet(e) for e in entries if e["in_focus"]]
    return {"board": env, "focus": focus}


def _strip_additive(doc):
    """Return a deep copy with the ADDITIVE keys removed everywhere they are allowed
    to appear, so the remainder can be compared byte-for-byte to the pre-refactor
    baseline. Two additive keys exist today:
      - `league` on each board entry AND each reasoning packet's reasoning_view
      - `cal_edge` on each board entry (display-only calibrated edge; never in the
        reasoning packet — the blind skill input stays unchanged)."""
    d = copy.deepcopy(doc)
    for entry in d["board"]["props"]:
        entry.pop("league", None)
        entry.pop("cal_edge", None)
    for pkt in d["focus"]:
        pkt["reasoning_view"].pop("league", None)
    return d


def test_mlb_output_is_baseline_plus_exactly_the_league_key():
    with open(FIXTURE, encoding="utf-8") as f:
        baseline = json.load(f)
    current = _generate()

    # Direction 1: with the additive keys (`league`, `cal_edge`) stripped, output is
    # byte-identical to the pre-refactor baseline — NOTHING else changed
    # (mu/prob_over/cal_p/edge/ranking/ordering/packet shape all intact).
    assert (json.dumps(_strip_additive(current), sort_keys=True)
            == json.dumps(baseline, sort_keys=True))

    # Direction 2: the additive key IS present and equals "mlb" on every board
    # entry AND every reasoning packet. (PRE-refactor this fails — league absent.)
    entries = current["board"]["props"]
    assert entries, "expected board entries"
    for entry in entries:
        assert entry.get("league") == "mlb", f"board entry {entry.get('id')} missing league"
    focus = current["focus"]
    assert focus, "expected focus packets"
    for pkt in focus:
        assert pkt["reasoning_view"].get("league") == "mlb", "reasoning packet missing league"

    # Direction 3 (additive cal_edge): every projectable entry that has a cal_p
    # carries a non-null cal_edge; where cal_p re-leans/re-prices vs raw prob_over and
    # the raw edge has a priced side, the calibrated edge is a DIFFERENT number than
    # the displayed raw edge (Skubal/Cole/Judge/Betts all differ). Entries with no
    # cal_p (or no projection) carry cal_edge = None. cal_edge lives on board entries
    # only — it is NEVER in a reasoning packet (blindness).
    for entry in entries:
        proj = entry["projection"]
        if proj is not None and proj.get("cal_p") is not None:
            assert entry["cal_edge"] is not None, f"{entry['id']} missing cal_edge for cal_p"
            raw_best = entry["edge"] and entry["edge"]["best"]
            if proj["cal_p"] != proj["prob_over"] and raw_best:
                cal_best = entry["cal_edge"]["best"]
                assert cal_best is not None, f"{entry['id']} cal_edge has no priced side"
                assert cal_best["edge"] != raw_best["edge"], \
                    f"{entry['id']} cal_edge equals raw edge despite cal_p != prob_over"
        else:
            assert entry["cal_edge"] is None, f"{entry['id']} has cal_edge without cal_p"
    for pkt in focus:
        assert "cal_edge" not in pkt["reasoning_view"], "cal_edge leaked into reasoning packet"


if __name__ == "__main__":   # regeneration entry point (run PRE-refactor)
    os.makedirs(os.path.dirname(FIXTURE), exist_ok=True)
    with open(FIXTURE, "w", encoding="utf-8") as f:
        json.dump(_generate(), f, indent=1, sort_keys=True)
    print("regenerated", FIXTURE)
