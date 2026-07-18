"""Concurrency + per-league budget guards for the shared board pipeline.

Covers the fix for the daytime scan.yml 20-min timeout (build_board enriched every
prop sequentially): concurrent enrichment must produce byte-identical output to the
sequential path, a wall-clock budget must fail-soft skip the un-enriched tail (never
silently drop), the single-flight cache must fetch once under concurrent access, and
the envelope health flag must be omitted-when-clean (the MLB golden gate)."""
import copy
import json
import threading
import time

from edge.board import build_board, board_envelope
from edge.scan import _SingleFlight, _memoize_once


# A slate with deliberate rank_score TIES (identical projection + identical PP
# price -> identical edge) so the test proves stable-sort order is preserved
# regardless of which thread finishes first, plus distinct-strength props so real
# ordering is exercised too.
def _prop(player, line, prob):
    return {"player": player, "player_id": None, "team": "T", "opponent": "O",
            "venue": "V", "prop_type": "Hits", "line": line, "platform": "PrizePicks"}


_SLATE = [
    ("Alpha", 1.5, 0.70), ("Bravo", 1.5, 0.70), ("Charlie", 1.5, 0.70),  # 3-way tie
    ("Delta", 2.5, 0.62), ("Echo", 0.5, 0.55), ("Foxtrot", 1.5, 0.48),
    ("Golf", 1.5, 0.70), ("Hotel", 3.5, 0.66),                            # more ties
]
_PROPS = [_prop(name, line, prob) for name, line, prob in _SLATE]
_PROBS = {name: prob for name, line, prob in _SLATE}


def _stub_enrich(prop):
    prob = _PROBS[prop["player"]]
    return copy.deepcopy({
        "projection": {"mu": 1.5, "prob_over": prob, "variance_class": "stable"},
        "inputs": {"model": "hitter_per_pa"},
        "recent_form": None, "splits": None, "opponent_context": None,
        "conditions": None, "matchup": None, "data_gaps": [],
    })


def test_concurrent_output_is_byte_identical_to_sequential():
    """max_workers>1 must yield exactly the sequential board — ranking, ordering
    (incl. ties resolved by stable sort in input order), ids, edges."""
    seq = build_board(_PROPS, _stub_enrich, top_n=3, max_workers=1)
    con = build_board(_PROPS, _stub_enrich, top_n=3, max_workers=8)
    assert (json.dumps(seq, sort_keys=True, default=str)
            == json.dumps(con, sort_keys=True, default=str))
    # And the tie block keeps input order among equally-ranked props.
    con_ids = [e["id"] for e in con]
    assert con_ids == [e["id"] for e in seq]


def test_budget_skips_tail_fail_soft_not_dropped():
    """A budget that trips mid-run marks un-enriched props budget_exceeded (kept on
    the board, unprojectable), fires on_skip, and never drops a prop."""
    def slow_enrich(prop):
        time.sleep(0.05)
        return _stub_enrich(prop)

    seen = []
    entries = build_board(_PROPS, slow_enrich, top_n=3,
                          max_workers=1, budget_s=0.01, on_skip=seen.append)

    assert len(entries) == len(_PROPS)          # nothing dropped
    assert seen and seen[-1] > 0                # on_skip fired with a count
    budget = [e for e in entries if e["skip_reason"] == "budget_exceeded"]
    assert len(budget) == seen[-1]
    for e in budget:
        assert e["projectable"] is False and e["projection"] is None


def test_budget_is_a_hard_wall_even_when_an_enrich_hangs():
    """The budget must fire even when a single enrich is wedged inside a stuck bulk
    fetch (the esports bo3.gg/Leaguepedia case). _enrich_all returns within ~budget
    and the wedged prop is budget_exceeded — it must NOT block for the full hang."""
    started = threading.Event()

    def hang_enrich(prop):
        started.set()
        time.sleep(30)          # simulate a hung/very-slow bulk fetch
        return _stub_enrich(prop)

    t0 = time.monotonic()
    entries = build_board(_PROPS[:1], hang_enrich, top_n=3,
                          max_workers=1, budget_s=0.2)
    elapsed = time.monotonic() - t0

    assert started.wait(2)                         # the enrich did start
    assert elapsed < 5                             # returned on budget, not after 30s
    assert len(entries) == 1
    assert entries[0]["skip_reason"] == "budget_exceeded"


def test_single_flight_fetches_once_per_key_under_concurrency():
    sf = _SingleFlight()
    calls = {"a": 0, "b": 0}
    lock = threading.Lock()

    def make_fetch(key):
        def _f():
            with lock:
                calls[key] += 1
            time.sleep(0.02)          # widen the window for a duplicate fetch
            return f"val-{key}"
        return _f

    results = []
    rlock = threading.Lock()

    def worker(key):
        v = sf.get(key, make_fetch(key), default=None)
        with rlock:
            results.append((key, v))

    threads = [threading.Thread(target=worker, args=(k,))
               for k in ("a", "b") for _ in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert calls == {"a": 1, "b": 1}            # one fetch per unique key
    assert set(results) == {("a", "val-a"), ("b", "val-b")}
    assert len(results) == 24


def test_single_flight_caches_default_on_fetch_failure():
    sf = _SingleFlight()
    n = {"v": 0}

    def boom():
        n["v"] += 1
        raise RuntimeError("nope")

    assert sf.get("k", boom, default={}) == {}
    assert sf.get("k", boom, default={}) == {}   # cached, not re-fetched
    assert n["v"] == 1


def test_memoize_once_runs_fetch_a_single_time():
    n = {"v": 0}

    def fetch():
        n["v"] += 1
        return [1, 2, 3]

    once = _memoize_once(fetch)
    threads = [threading.Thread(target=once) for _ in range(16)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert once() == [1, 2, 3]
    assert n["v"] == 1


def test_envelope_health_omitted_when_clean_included_when_set():
    clean = board_envelope([], source_counts={}, season=2026,
                           generated_at="2026-07-17T00:00:00+00:00")
    assert "health" not in clean                 # byte-identical to pre-change

    degraded = board_envelope([], source_counts={}, season=2026,
                              generated_at="2026-07-17T00:00:00+00:00",
                              health={"cs2": {"budget_exceeded": 12}})
    assert degraded["health"] == {"cs2": {"budget_exceeded": 12}}
