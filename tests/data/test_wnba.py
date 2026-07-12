"""WNBA box scores for dispersion calibration. Parser is pure and fixture-tested;
the fixture is a trimmed real payload saved by the Task-3 recon (ESPN WNBA summary
for game 401857054, GS @ CON, 2026-07-10)."""
import json
from pathlib import Path

from edge.data.wnba import parse_boxscore_stats

FIXTURE = Path(__file__).parent / "fixtures" / "wnba_boxscore.json"


def _stats():
    return parse_boxscore_stats(json.loads(FIXTURE.read_text(encoding="utf-8")))


def test_parse_boxscore_stats_yields_name_keyed_counting_stats():
    stats = _stats()
    assert stats, "fixture must yield at least one player"
    one = next(iter(stats.values()))
    assert set(one) == {"points", "rebounds", "assists", "threes"}
    assert all(k == k.lower().strip() for k in stats)


def test_parse_boxscore_stats_skips_dnp_players():
    # ESPN summary marks a scratch with didNotPlay:true and an empty stats:[].
    # (`reason` is NOT the marker -- it reads "COACH'S DECISION" even for players
    # who logged minutes, so we key off didNotPlay/empty-stats.) Gabby Williams is
    # the fixture's DNP (BACK INJURY); grading her as a 0 would bias the c fit down.
    stats = _stats()
    assert "gabby williams" not in stats


def test_parse_boxscore_stats_reads_both_teams_and_splits_threes():
    # Both team blocks parse; 3PT is "made-attempted", so threes = made only.
    stats = _stats()
    assert stats["kayla thornton"] == {"points": 2, "rebounds": 4, "assists": 0, "threes": 0}
    assert stats["aaliyah edwards"] == {"points": 11, "rebounds": 2, "assists": 0, "threes": 1}
    assert stats["diamond miller"]["threes"] == 1   # "1-3" -> 1 made
    assert len(stats) == 4   # 2 played per team, DNP dropped
