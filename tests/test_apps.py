"""edge/apps.py registry tests."""
import pytest

from edge import apps


def test_registry_baseline_is_parlayplay_prophetx_onyxodds_and_rebet():
    # Was test_registry_starts_empty (foundation) -> _is_parlayplay_only (Task 1)
    # -> _and_prophetx (Task 2). Plan-2 Task 5 lands the OnyxOdds adapter, the first
    # local_only app: its live board needs the user's logged-in browser (in-memory
    # bearer token), so local_only=True (the DK/Camoufox pattern). It's a cloud-
    # unbettable but locally-priced sportsbook bet target. Rebet flipped from the
    # NO-GO recon verdict to GO on a later 2026-07-12 live capture (a public,
    # unauthed CloudFront CDN carries its player props) and lands as a cloud
    # target, local_only=False, alongside parlayplay/prophetx. anchor_apps() stays
    # empty until an app passes the sharpness bar and its role flips to "anchor".
    assert apps.APPS == {
        "parlayplay": {"kind": "sportsbook", "role": "target",
                       "enabled": True, "local_only": False},
        "prophetx": {"kind": "sportsbook", "role": "target",
                     "enabled": True, "local_only": False},
        "onyxodds": {"kind": "sportsbook", "role": "target",
                     "enabled": True, "local_only": True},
        "rebet": {"kind": "sportsbook", "role": "target",
                  "enabled": True, "local_only": False},
    }
    assert set(apps.target_apps()) == {"parlayplay", "prophetx", "onyxodds", "rebet"}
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
