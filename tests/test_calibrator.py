import math

from edge.calibrator import (
    featurize, train, predict, log_loss, split_holdout, gate, expected_weight_count,
)


def _row(p, prop="Hits", lean="OVER", outcome="over", date="2026-07-01"):
    return {"prob_over": p, "prop_type": prop, "lean": lean, "outcome": outcome, "date": date}


def test_featurize_shape_and_clamps():
    f = featurize(_row(0.62, prop="Total Bases", lean="UNDER"))
    assert len(f) == 5
    assert abs(f[0] - math.log(0.62 / 0.38)) < 1e-9
    assert f[1:] == [0.0, 1.0, 0.0, 0.0]          # is_hits, is_tb, is_ks, lean_over
    assert featurize(_row(1.0))[0] == featurize(_row(0.9999))[0]   # clamped


def test_train_learns_the_backtest_pathology():
    # Synthetic version of the measured problem: model says 0.65, reality is a coin flip.
    rows = [_row(0.65, outcome="over") for _ in range(60)] + \
           [_row(0.65, outcome="under") for _ in range(60)]
    w = train(rows)
    p = predict(w, _row(0.65))
    assert abs(p - 0.5) < 0.05                     # calibrated toward reality
    assert log_loss(rows, lambda r: predict(w, r)) < log_loss(rows, lambda r: r["prob_over"])


def test_train_preserves_real_signal():
    # When the raw prob IS informative, calibration must not destroy it.
    rows = ([_row(0.70, outcome="over") for _ in range(70)]
            + [_row(0.70, outcome="under") for _ in range(30)]
            + [_row(0.35, outcome="under", lean="UNDER") for _ in range(65)]
            + [_row(0.35, outcome="over", lean="UNDER") for _ in range(35)])
    w = train(rows)
    assert predict(w, _row(0.70)) > 0.6
    assert predict(w, _row(0.35, lean="UNDER")) < 0.45


def test_split_holdout_takes_last_dates():
    rows = [_row(0.6, date=d) for d in
            ("2026-07-01", "2026-07-02", "2026-07-03", "2026-07-04", "2026-07-05")]
    tr, ho = split_holdout(rows, holdout_dates=2)
    assert {r["date"] for r in ho} == {"2026-07-04", "2026-07-05"}
    assert {r["date"] for r in tr} == {"2026-07-01", "2026-07-02", "2026-07-03"}


def test_gate_ships_only_when_beating_raw():
    # Miscalibrated world -> challenger should beat raw and ship.
    biased = [_row(0.65, outcome=("over" if i % 2 else "under"), date=f"2026-07-{1 + i % 9:02d}")
              for i in range(180)]
    out = gate(*split_holdout(biased))
    assert out["ship"] is True
    assert out["losses"]["challenger"] < out["losses"]["raw"] - 0.001

    # Perfectly-calibrated world -> nothing to gain -> refuse to ship.
    import random
    rng = random.Random(7)
    fair = [_row(0.6, outcome=("over" if rng.random() < 0.6 else "under"),
                 date=f"2026-07-{1 + i % 9:02d}") for i in range(400)]
    out2 = gate(*split_holdout(fair))
    assert out2["ship"] is False


def test_gate_respects_champion():
    biased = [_row(0.65, outcome=("over" if i % 2 else "under"), date=f"2026-07-{1 + i % 9:02d}")
              for i in range(180)]
    tr, ho = split_holdout(biased)
    champ = gate(tr, ho)["weights"]
    again = gate(tr, ho, champion_weights=champ)   # identical challenger can't beat champ by margin
    assert again["ship"] is False


def test_expected_weight_count_mlb_default_and_explicit():
    # today's model: 5 features + 1 bias = 6 -- the length scan.load_calibration
    # used to hardcode.
    assert expected_weight_count() == 6
    assert expected_weight_count("mlb") == 6


def test_expected_weight_count_unregistered_league_is_none():
    # No calibrator model defined yet -> None, not a made-up length. WNBA has no
    # calibrator this slice.
    assert expected_weight_count("wnba") is None
    assert expected_weight_count("lol") is None


def test_gate_never_ships_from_empty_train():
    # Exactly 3 distinct dates with default holdout_dates=3 -> everything falls
    # into holdout, train_rows is empty. Badly miscalibrated outcomes would
    # otherwise make raw loss high enough that a zero-weight (0.5 flat) model
    # could look like it "beats" raw and ship -- that must never happen.
    rows = [_row(0.65, outcome="under", date=d)
            for d in ("2026-07-01", "2026-07-02", "2026-07-03") for _ in range(30)]
    tr, ho = split_holdout(rows)
    assert tr == []
    assert gate(tr, ho)["ship"] is False
