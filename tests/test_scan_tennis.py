"""Tennis wired into the Feed-1 scan loop (spec 2026-07-14 §7 / Task T5 -- the
tennis analogue of tests/test_scan_cs2.py, but structurally novel: a tennis prop
is priced off a TWO-player point-process simulation run ONCE PER MATCH, spec
§4.1/M4).

Hermetic: `edge.data.tennis`'s LOCAL-ONLY live fetchers (`fetch_scoreboard`,
`fetch_sackmann`) are monkeypatched to canned fixtures -- ZERO network. `edge/
scan.py` imports the SUBMODULE (`from edge.data import tennis as tennis_data`),
not a bare name, so patching attributes on `edge.data.tennis` is exactly what the
real `make_tennis_enricher` closures resolve at call time. The MC replicate count
and the GATE #7 Elo-history threshold are module constants monkeypatched down so
a full 20k-replicate build doesn't dominate the test.

This drives the REAL tennis enricher (`scan._enricher_for('tennis', ...)` /
`make_tennis_enricher`) against `PROJECTORS['tennis']` -- not a stub -- so the
numeric output, the once-per-match sim caching, the A/B side assignment, the
GATE #7 (no anchor) / GATE #8 (opponent resolution) skips, and the doubles filter
all come out of the wiring this task adds."""
from datetime import date

import edge.data.tennis as tennis_data
import edge.projection.tennis as tennis_proj
import edge.scan as scan
from edge.board import build_board
from edge.sources import dedupe_props, normalize_prop


# ---- fixtures ---------------------------------------------------------------

_STAT_COLS = ("ace", "df", "svpt", "1stIn", "1stWon", "2ndWon", "SvGms",
              "bpSaved", "bpFaced")


def _match_row(winner, loser, surface="Hard", best_of=3, date_str="2026-06-01",
               retirement=False, round_="R32", tour="atp"):
    """A normalized Sackmann-mirror match row (parse_sackmann_csv shape) with
    realistic serve stats for both sides."""
    w = {"ace": 8, "df": 2, "svpt": 80, "1stIn": 50, "1stWon": 38, "2ndWon": 15,
         "SvGms": 12, "bpSaved": 4, "bpFaced": 6}
    l = {"ace": 5, "df": 3, "svpt": 82, "1stIn": 48, "1stWon": 34, "2ndWon": 13,
         "SvGms": 12, "bpSaved": 5, "bpFaced": 9}
    row = {"tour": tour, "winner_name": winner, "loser_name": loser,
           "winner_hand": "R", "loser_hand": "R", "winner_rank": 1,
           "loser_rank": 20, "surface": surface, "best_of": best_of,
           "round": round_, "minutes": 100, "score": "6-4 6-3",
           "date": date_str, "retirement": retirement}
    for c in _STAT_COLS:
        row[f"w_{c}"] = w[c]
        row[f"l_{c}"] = l[c]
    return row


def _sb(player_a, player_b, surface="Hard", best_of=3, tour="atp"):
    """A parsed ESPN scoreboard match (parse_scoreboard shape) for a SCHEDULED
    match (completed=False -- pricing happens before the match)."""
    return {"tour": tour, "player_a": player_a, "player_b": player_b,
            "winner": None, "linescore": "", "sets": [], "games_a": 0,
            "games_b": 0, "total_games": 0, "sets_a": 0, "sets_b": 0,
            "total_sets": 0, "completed": False, "retired": False,
            "walkover": False, "surface": surface, "best_of": best_of,
            "date": "2026-07-15"}


# Alcaraz + Sinner each play 3 completed matches vs fillers (Elo history +
# surface-gated profiles). normalize_name: alcaraz < sinner, so ALCARAZ IS 'A'.
MIRROR = [
    _match_row("Carlos Alcaraz", "Filler One", date_str="2026-05-01"),
    _match_row("Carlos Alcaraz", "Filler Two", date_str="2026-05-08"),
    _match_row("Filler Three", "Carlos Alcaraz", date_str="2026-05-15"),
    _match_row("Jannik Sinner", "Filler Four", date_str="2026-05-02"),
    _match_row("Jannik Sinner", "Filler Five", date_str="2026-05-09"),
    _match_row("Filler Six", "Jannik Sinner", date_str="2026-05-16"),
]

SCOREBOARD = {"atp": [_sb("Carlos Alcaraz", "Jannik Sinner")], "wta": []}


def _patch(monkeypatch, sim_n=2000, elo_min=2, scoreboard=None, mirror=None):
    sb = SCOREBOARD if scoreboard is None else scoreboard
    mr = MIRROR if mirror is None else mirror
    monkeypatch.setattr(tennis_data, "fetch_scoreboard",
                        lambda d, tour: list(sb.get(tour, [])))
    monkeypatch.setattr(tennis_data, "fetch_sackmann",
                        lambda year, tour: [r for r in mr if r["tour"] == tour])
    monkeypatch.setattr(scan, "_TENNIS_SIM_N", sim_n)
    monkeypatch.setattr(scan, "_ELO_MIN_HISTORY", elo_min)


def _prop(player, prop_type, line, **kw):
    p = normalize_prop(player, prop_type, line, "PrizePicks", **kw)
    p["league"] = "tennis"
    return p


# ---- scan.py wiring: enricher dispatch + Feed-1 selection -------------------


def test_feed1_selection_includes_tennis():
    selected = {key for key, _ in scan._feed1_leagues(today=date(2026, 7, 15))}
    assert "tennis" in selected
    from edge.leagues import LEAGUES
    # tennis is enabled for Feed 2 AND now has a Feed-1 projector (spec §7 item 1).
    assert LEAGUES["tennis"]["enabled"] is True


def test_enricher_for_tennis_returns_a_callable(monkeypatch):
    _patch(monkeypatch)
    assert callable(scan._enricher_for("tennis", None))


# ---- the real tennis enricher, exercised directly ---------------------------


def test_tennis_enrich_returns_real_projection_with_no_calibrator(monkeypatch):
    _patch(monkeypatch)
    enrich = scan._enricher_for("tennis", None)
    result = enrich(_prop("Carlos Alcaraz", "Total Games", 22.5))
    assert "projection" in result
    proj = result["projection"]
    assert isinstance(proj["mu"], float) and proj["mu"] > 0.0
    assert 0.0 <= proj["prob_over"] <= 1.0
    assert proj["variance_class"] == "stable"   # games/sets family
    assert proj["cal_p"] is None                # no tennis calibrator this slice
    assert result["inputs"]["player_side"] == "A"
    assert result["inputs"]["anchored"] is True


def test_tennis_enrich_prices_aces_serve_stat(monkeypatch):
    _patch(monkeypatch)
    enrich = scan._enricher_for("tennis", None)
    result = enrich(_prop("Carlos Alcaraz", "Aces", 6.5))
    assert "projection" in result
    assert result["projection"]["mu"] > 0.0
    assert result["projection"]["variance_class"] == "volatile"


def test_tennis_player_b_prop_reads_the_b_side(monkeypatch):
    # normalize_name: alcaraz < sinner, so Sinner is the SECOND-sorted name ->
    # stats['player'] must be 'B' (the projector reads the B-side arrays).
    _patch(monkeypatch)
    enrich = scan._enricher_for("tennis", None)
    result = enrich(_prop("Jannik Sinner", "Total Games", 22.5))
    assert "projection" in result
    assert result["inputs"]["player_side"] == "B"


def test_tennis_sim_built_once_per_match_for_both_players(monkeypatch):
    # spec §4.1/M4: BOTH players' props must read the SAME once-per-match sim,
    # NOT two independent draws -- so build_match_sim is called EXACTLY once even
    # across both players' props (canonical order + match-key seed + closure
    # cache). Assert the real build is invoked a single time.
    _patch(monkeypatch)
    calls = {"n": 0}
    real_build = tennis_proj.build_match_sim

    def counting_build(*args, **kwargs):
        calls["n"] += 1
        return real_build(*args, **kwargs)

    monkeypatch.setattr(scan.tennis_proj, "build_match_sim", counting_build)
    enrich = scan._enricher_for("tennis", None)

    r_a = enrich(_prop("Carlos Alcaraz", "Total Games", 22.5))
    r_b = enrich(_prop("Jannik Sinner", "Aces", 6.5))
    r_a2 = enrich(_prop("Carlos Alcaraz", "Games Won", 11.5))  # a 3rd prop, same match
    assert "projection" in r_a and "projection" in r_b and "projection" in r_a2
    assert calls["n"] == 1   # one sim for the whole match, shared across props


def test_tennis_total_games_is_symmetric_across_players(monkeypatch):
    # Total Games is a symmetric family -- reading it off the SAME shared sim for
    # A and for B must give the identical mu (proof the joint is mutually
    # consistent, not two independent sims).
    _patch(monkeypatch)
    enrich = scan._enricher_for("tennis", None)
    a = enrich(_prop("Carlos Alcaraz", "Total Games", 22.5))
    b = enrich(_prop("Jannik Sinner", "Total Games", 22.5))
    assert a["projection"]["mu"] == b["projection"]["mu"]


# ---- GATE #8: opponent resolution + doubles filter --------------------------


def test_tennis_doubles_pair_skips(monkeypatch):
    _patch(monkeypatch)
    enrich = scan._enricher_for("tennis", None)
    result = enrich(_prop("Arevalo M / Pavic M", "Total Games", 22.5))
    assert result == {"skip_reason": "doubles_or_unparseable_name"}


def test_tennis_unresolved_opponent_skips(monkeypatch):
    # A player NOT on any scoreboard match -> resolve_opponent NOT_RESOLVED
    # (GATE #8: mis-resolution silently misprices, so refuse to guess).
    _patch(monkeypatch)
    enrich = scan._enricher_for("tennis", None)
    result = enrich(_prop("Nobody On Tour", "Total Games", 22.5))
    assert result == {"skip_reason": "opponent_unresolved_gate8"}


def test_tennis_ambiguous_opponent_skips(monkeypatch):
    # Two scoreboard matches both containing a same-surname player -> ambiguous
    # -> NOT_RESOLVED (resolve_opponent uniqueness gate).
    sb = {"atp": [_sb("Carlos Alcaraz", "Jannik Sinner"),
                  _sb("Carlos Alcaraz", "Novak Djokovic")], "wta": []}
    _patch(monkeypatch, scoreboard=sb)
    enrich = scan._enricher_for("tennis", None)
    result = enrich(_prop("Carlos Alcaraz", "Total Games", 22.5))
    assert result == {"skip_reason": "opponent_unresolved_gate8"}


# ---- GATE #7: withhold live pricing when un-anchored ------------------------


def test_tennis_unanchored_match_skips_gate7(monkeypatch):
    # Both players HAVE profiles (mirror rows) but neither clears the Elo-history
    # threshold -> elo_anchor None -> build anchored=False -> the sim exists (for
    # backtest) but MUST NOT price live: skip. Threshold set impossibly high so
    # the 3-match fixtures fail it while still building real profiles + sim.
    _patch(monkeypatch, elo_min=1000)
    enrich = scan._enricher_for("tennis", None)
    result = enrich(_prop("Carlos Alcaraz", "Total Games", 22.5))
    assert result == {"skip_reason": "no_elo_anchor_gate7"}


# ---- prop gating ------------------------------------------------------------


def test_tennis_not_projectable_prop_skips(monkeypatch):
    _patch(monkeypatch)
    enrich = scan._enricher_for("tennis", None)
    result = enrich(_prop("Carlos Alcaraz", "First Set Winner", 0.5))
    assert result == {"skip_reason": "not_projectable"}


# ---- board assembly: league tag + clean projection shape --------------------


def test_tennis_board_entries_carry_league_and_popped_data_gaps(monkeypatch):
    _patch(monkeypatch)
    enrich = scan._enricher_for("tennis", None)
    props = dedupe_props([
        _prop("Carlos Alcaraz", "Total Games", 22.5),
        _prop("Carlos Alcaraz", "Aces", 6.5),
        _prop("Jannik Sinner", "Total Games", 22.5),
    ])
    entries = build_board(props, enrich, top_n=5)
    projectable = [e for e in entries if e["projectable"]]
    assert len(projectable) == 3
    for e in projectable:
        assert e["league"] == "tennis"
        assert e["projection"]["cal_p"] is None
        assert "data_gaps" not in e["projection"]   # popped before storing
        assert isinstance(e["data_gaps"], list)
