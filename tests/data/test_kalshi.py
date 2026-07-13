"""Kalshi event -> per-(player,stat) devigged, liquidity-gated ladders, then
prob_rows for a DFS board. Fixture is a trimmed real KXNBAPTS capture (a
FINALIZED/settled game snapshot, KXNBAPTS-26JUN13NYKSAS) -- see
tests/fixtures/kalshi/event_nba_pts.json for full provenance.

Real-data gotcha: Kalshi's finalized markets report yes_bid/yes_ask/no_bid/
no_ask as the degenerate post-settlement extremes (0.0000/1.0000) regardless of
which side won, not the last live two-sided quote -- every rung in this real
capture therefore has a 1.00 yes-spread, which is exactly what the liquidity
gate's default max_spread=0.10 is supposed to reject (test_liquidity_gate_...).
Tests that need a *priced* ladder widen max_spread to admit these degenerate
(but real, unmodified) rows; the devig then correctly resolves yes_mid==
no_mid==0.5 for every rung -- real arithmetic on real, if degenerate, inputs.
The dedupe test below uses a small synthetic event (not the real fixture) to
exercise the repeated-k edge case the real capture doesn't happen to contain."""
import json
from pathlib import Path

from edge.data.kalshi import parse_event_ladders, kalshi_prob_rows
from edge.clv import pick_key

FIX = Path(__file__).parents[1] / "fixtures" / "kalshi" / "event_nba_pts.json"


def _event():
    return json.loads(FIX.read_text(encoding="utf-8"))["event"]


def test_parse_builds_player_stat_ladders_with_survival_probs():
    # default max_spread would drop every rung here (see the gate test below);
    # widen it to exercise parse+devig against this fixture's real numbers.
    lad = parse_event_ladders(_event(), max_spread=1.0)
    key = pick_key("Keldon Johnson", "Points")
    assert key in lad
    rungs = dict(lad[key])
    assert set(rungs) == {10, 15, 20}
    # yes_bid=0/yes_ask=1/no_bid=0/no_ask=1 -> yes_mid=no_mid=0.5 -> devig 0.5
    assert all(0.0 <= p <= 1.0 for p in rungs.values())
    assert all(p == 0.5 for p in rungs.values())
    ks = sorted(rungs)
    assert all(rungs[a] >= rungs[b] for a, b in zip(ks, ks[1:]))  # survival monotone

    wemby_key = pick_key("Victor Wembanyama", "Points")
    assert wemby_key in lad
    assert sorted(dict(lad[wemby_key])) == [25, 30, 35, 40]


def test_liquidity_gate_drops_wide_spread_rungs():
    # real capture: every rung's yes spread is |1.00 - 0.00| = 1.00 (a
    # finalized-market artifact) -> the default 0.10 gate drops all of them.
    lad = parse_event_ladders(_event(), max_spread=0.10)
    assert lad == {}
    for rungs in lad.values():
        assert isinstance(rungs, list)


def test_prob_rows_prices_only_matchable_lines():
    lad = parse_event_ladders(_event(), max_spread=1.0)
    dfs = [{"player": "Keldon Johnson", "prop_type": "Points", "line": 14.5},
           {"player": "Nobody Here", "prop_type": "Points", "line": 9.5}]
    rows = kalshi_prob_rows(lad, dfs)
    assert all(r["book"] == "kalshi" for r in rows)
    assert any(r["player"] == "Keldon Johnson" and r["line"] == 14.5 for r in rows)
    assert not any(r["player"] == "Nobody Here" for r in rows)  # no ladder
    for r in rows:
        assert 0.0 <= r["p_over"] <= 1.0


def test_no_duplicate_k_rungs_in_any_ladder():
    # reviewer note (A1): parse_event_ladders must never emit two rungs for the
    # same k within a (player, stat) ladder.
    lad = parse_event_ladders(_event(), max_spread=1.0)
    assert lad  # sanity: the widened-spread ladders above actually built
    for rungs in lad.values():
        ks = [k for k, _ in rungs]
        assert len(ks) == len(set(ks))


def test_dedupe_keeps_first_liquid_rung_when_k_repeats():
    # synthetic (not the real fixture): three markets all claim "Test Player:
    # 20+"; the first is illiquid (dropped by the gate before dedupe even
    # sees it), the second and third are both liquid -- dedupe must keep the
    # SECOND market's price (the first *liquid* one), not the third's.
    event = {
        "event_ticker": "TEST-DEDUPE",
        "markets": [
            {"no_sub_title": "Test Player: 20+", "floor_strike": 19.5,
             "expiration_value": "points",
             "yes_bid_dollars": "0.0000", "yes_ask_dollars": "1.0000",
             "no_bid_dollars": "0.0000", "no_ask_dollars": "1.0000"},
            {"no_sub_title": "Test Player: 20+", "floor_strike": 19.5,
             "expiration_value": "points",
             "yes_bid_dollars": "0.58", "yes_ask_dollars": "0.62",
             "no_bid_dollars": "0.38", "no_ask_dollars": "0.42"},
            {"no_sub_title": "Test Player: 20+", "floor_strike": 19.5,
             "expiration_value": "points",
             "yes_bid_dollars": "0.88", "yes_ask_dollars": "0.92",
             "no_bid_dollars": "0.08", "no_ask_dollars": "0.12"},
        ],
    }
    lad = parse_event_ladders(event, max_spread=0.10)
    rungs = dict(lad[pick_key("Test Player", "Points")])
    assert list(rungs) == [20]
    # first liquid rung's devig: yes_mid=0.60, no_mid=0.40, total=1.00 -> 0.60
    assert abs(rungs[20] - 0.60) < 1e-9
