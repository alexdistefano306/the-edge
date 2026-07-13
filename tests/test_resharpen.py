"""Weekly re-sharpen: pure classification over per-app book rows vs a live sharp
consensus, plus the pure advisory-line formatting. The registry role flip is
human-reviewed -- this only measures and RECOMMENDS. No network is tested here.

Note on the fixtures: consensus() keys a row as (pick_key(player, prop_type), line)
where pick_key lowercases to "player|prop_type", so the sharp dict below is keyed
"k<i>|x" to overlap. The app prices devig to ~0.5236 (devig_pair(-122, 100)); the
sharp p_over sits at 0.52 so the median gap (~0.0036) clears the 0.015 anchor bar.
"""
from edge.ev import consensus
from edge.anchor import sharpness_report
from edge.resharpen_run_cli import (
    kalshi_report_line, recommend_role, report_line, resharpen)


def test_resharpen_flags_a_target_that_now_prices_sharp():
    sharp = {("k%d|x" % i, 1.5): {"p_over": 0.52, "books": ["pinnacle"]} for i in range(60)}
    close_rows = [{"book": "parlayplay", "player": "k%d" % i, "prop_type": "x", "line": 1.5,
                   "over_american": -122, "under_american": 100} for i in range(60)]
    reg = {"parlayplay": {"kind": "sportsbook", "role": "target", "enabled": True, "local_only": False}}
    out = resharpen(reg, {"parlayplay": close_rows}, sharp)
    assert out["parlayplay"]["report"]["n"] >= 50
    assert out["parlayplay"]["report"]["anchor_grade"] is True
    # a target now measuring anchor-grade -> recommend a review flip to anchor
    assert recommend_role("target", out["parlayplay"]["report"]) == "anchor"


def test_resharpen_skips_disabled_and_empty_apps():
    reg = {"on": {"role": "target", "enabled": True, "local_only": False},
           "off": {"role": "target", "enabled": False, "local_only": False}}
    out = resharpen(reg, {"on": [], "off": [{"book": "off", "player": "p", "prop_type": "x",
                                             "line": 1.5, "over_american": -110, "under_american": -110}]}, {})
    assert out == {}   # 'on' has no rows, 'off' is disabled -> neither measured


def test_recommend_role_keeps_target_when_not_sharp():
    far = {"n": 60, "median_gap": 0.05, "anchor_grade": False}
    assert recommend_role("target", far) == "target"
    # an anchor that DEGRADES (confidently no longer sharp) is flagged back to target
    assert recommend_role("anchor", far) == "target"


def test_recommend_role_leaves_role_unchanged_on_thin_sample():
    thin = {"n": 12, "median_gap": 0.004, "anchor_grade": False}
    # too few overlaps to trust either verdict -> no recommendation either way
    assert recommend_role("target", thin) == "target"
    assert recommend_role("anchor", thin) == "anchor"


def test_report_line_recommends_flip_for_a_sharpened_target():
    line = report_line("prophetx", "target", {"n": 63, "median_gap": 0.011, "anchor_grade": True})
    assert "RECOMMEND role:anchor" in line
    assert "currently target" in line


def test_report_line_reports_stable_when_recommendation_matches_role():
    line = report_line("parlayplay", "target", {"n": 80, "median_gap": 0.04, "anchor_grade": False})
    assert "stable" in line
    assert "RECOMMEND" not in line


def test_report_line_reports_insufficient_data_for_blocked_or_thin_apps():
    assert "insufficient live data" in report_line("parlayplay", "target", None)
    assert "insufficient live data" in report_line(
        "prophetx", "target", {"n": 12, "median_gap": 0.004, "anchor_grade": False})


# --- Kalshi arm: advisory sharpness validation (probability SOURCE, no role to flip)


def test_kalshi_report_line_recommends_trust_when_sharp():
    line = kalshi_report_line({"n": 63, "median_gap": 0.008, "anchor_grade": True})
    assert line.startswith("kalshi: n=63, median_gap=0.008")
    assert "RECOMMEND trust" in line
    # advisory only: it never recommends a role flip -- Kalshi isn't in the registry
    assert "role" not in line


def test_kalshi_report_line_recommends_hold_when_not_sharp():
    line = kalshi_report_line({"n": 70, "median_gap": 0.04, "anchor_grade": False})
    assert "RECOMMEND hold" in line
    assert "trust" not in line


def test_kalshi_report_line_insufficient_on_thin_or_missing():
    assert "insufficient live data" in kalshi_report_line(None)
    assert "insufficient live data" in kalshi_report_line(
        {"n": 12, "median_gap": 0.004, "anchor_grade": False})


def test_kalshi_sharpness_over_synthetic_board_recommends_trust():
    # Kalshi priced ~identically to the sharp consensus over 60 overlapping props
    # (gap 0.005 < 0.015 with n=60) -> anchor-grade -> RECOMMEND trust. No network.
    sharp = {("k%d|x" % i, 1.5): {"p_over": 0.52} for i in range(60)}
    krows = [{"book": "kalshi", "player": "k%d" % i, "prop_type": "x",
              "line": 1.5, "p_over": 0.525} for i in range(60)]
    report = sharpness_report(consensus([], prob_rows=krows), sharp)
    assert report["n"] >= 50 and report["anchor_grade"] is True
    assert "RECOMMEND trust" in kalshi_report_line(report)


def test_kalshi_sharpness_over_synthetic_board_recommends_hold():
    # same overlap size but Kalshi prices FAR from sharp (gap 0.10) -> hold, not trust
    sharp = {("k%d|x" % i, 1.5): {"p_over": 0.52} for i in range(60)}
    krows = [{"book": "kalshi", "player": "k%d" % i, "prop_type": "x",
              "line": 1.5, "p_over": 0.62} for i in range(60)]
    report = sharpness_report(consensus([], prob_rows=krows), sharp)
    assert report["n"] >= 50 and report["anchor_grade"] is False
    assert "RECOMMEND hold" in kalshi_report_line(report)
