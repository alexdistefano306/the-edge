"""edge/apps.py registry tests."""
import pytest

from edge import apps


def test_registry_baseline_is_parlayplay_only():
    # Was test_registry_starts_empty (foundation, pre-adapter). Plan-2 Task 1 lands
    # the first adapter: ParlayPlay is now the sole permanent registry entry (a cloud
    # sportsbook bet target). anchor_apps() stays empty until an app earns it via the
    # sharpness run.
    assert apps.APPS == {"parlayplay": {"kind": "sportsbook", "role": "target",
                                        "enabled": True, "local_only": False}}
    assert set(apps.target_apps()) == {"parlayplay"}
    assert apps.anchor_apps() == {}


def test_helpers_filter_by_role_and_enabled():
    fake = {
        "fliff": {"kind": "sportsbook", "role": "target", "enabled": True, "local_only": True},
        "prophetx": {"kind": "sportsbook", "role": "anchor", "enabled": True, "local_only": True},
        "rebet": {"kind": "sportsbook", "role": "target", "enabled": False, "local_only": True},
    }
    assert set(apps.target_apps(fake)) == {"fliff"}
    assert set(apps.anchor_apps(fake)) == {"prophetx"}


def test_every_registry_key_is_lowercase():
    from edge import apps
    assert all(k == k.lower() for k in apps.APPS), (
        "edge/apps.py keys must be lowercase — they are compared against the "
        "lowercased platform string in ev._breakevens; a mixed-case key silently never prices")


def test_mixed_case_key_trips_the_import_guard():
    import importlib
    from edge import apps
    apps.APPS["ParlayPlay"] = {"kind": "sportsbook", "role": "target",
                               "enabled": True, "local_only": False}
    try:
        with pytest.raises(AssertionError):
            apps._assert_lowercase_keys()
    finally:
        apps.APPS.pop("ParlayPlay", None)
