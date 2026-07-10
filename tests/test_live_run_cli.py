"""Cadence-gating test for live_run_cli's DK browser refresh. DK's fetch is a
~15-20s Camoufox launch, so it must run far slower than the 12s tick (every
DK_REFRESH_TICKS ticks), caching rows between refreshes exactly like `book_rows`.
NO real browser is launched here -- fetch_dk_props_browser is always
monkeypatched, and only the pure `_refresh_dk_rows` helper is exercised (never
`main`'s infinite loop)."""
import edge.live_run_cli as live_run_cli


def _dk_row(player="P"):
    return [{"book": "dk", "player": player, "prop_type": "Strikeouts", "line": 5.5,
              "over_american": -110, "under_american": -110}]


def test_dk_refresh_only_fires_on_the_configured_cadence(monkeypatch):
    calls = []

    def _fake_dk():
        calls.append(1)
        return _dk_row()

    monkeypatch.setattr(live_run_cli, "fetch_dk_props_browser", _fake_dk)

    dk_rows, health = [], {}
    cadence = live_run_cli.DK_REFRESH_TICKS
    for tick in range(cadence * 3 + 1):
        dk_rows = live_run_cli._refresh_dk_rows(tick, dk_rows, health)

    # tick 0 and every `cadence` ticks after -> 4 calls across 3*cadence+1 ticks.
    assert len(calls) == 4
    assert dk_rows and dk_rows[0]["player"] == "P"


def test_dk_refresh_caches_rows_between_refreshes(monkeypatch):
    monkeypatch.setattr(live_run_cli, "fetch_dk_props_browser", _dk_row)
    health = {}

    rows_at_0 = live_run_cli._refresh_dk_rows(0, [], health)
    assert rows_at_0  # fetched on the due tick (0)

    def _boom():
        raise AssertionError("must not be called off-cadence")

    monkeypatch.setattr(live_run_cli, "fetch_dk_props_browser", _boom)
    rows_at_1 = live_run_cli._refresh_dk_rows(1, rows_at_0, health)
    assert rows_at_1 == rows_at_0  # off-cadence tick: cached rows returned untouched


def test_dk_refresh_is_fail_soft_and_keeps_cache_on_dead_fetch(monkeypatch):
    cached = _dk_row(player="Cached")

    def _dead_dk():
        raise RuntimeError("camoufox launch failed")

    monkeypatch.setattr(live_run_cli, "fetch_dk_props_browser", _dead_dk)
    health = {}
    out = live_run_cli._refresh_dk_rows(live_run_cli.DK_REFRESH_TICKS, cached, health)
    assert out == cached                       # dead fetch on a due tick keeps last good cache
    assert health["dk"]["ok"] is False
    assert "camoufox launch failed" in health["dk"]["error"]
