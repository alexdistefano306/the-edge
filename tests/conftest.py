"""Suite-wide fixtures.

Registry isolation: many tests mutate edge.apps.APPS in place (inject a synthetic
app, overwrite an entry, then pop it in a finally). Once an adapter lands, the key
it popped can be a PERMANENT registry entry (parlayplay, prophetx, ...), so that
pop DELETES the real entry and corrupts APPS for every later test — a collection-
order-dependent failure (proven: `pytest tests/test_ev.py tests/test_ev_run_cli.py
tests/test_apps.py` fails the baseline with APPS=={}). This autouse fixture
snapshots APPS before each test and restores it after, so any mutation (inject,
overwrite, or pop) is undone before the next test regardless of order. It makes the
existing inject/pop finally blocks redundant-but-harmless, and immunizes future
adapters (onyxodds, sleeper, boom) against the same class of bug."""
import pytest

from edge import apps


@pytest.fixture(autouse=True)
def _restore_apps_registry():
    saved = dict(apps.APPS)
    yield
    apps.APPS.clear()
    apps.APPS.update(saved)
