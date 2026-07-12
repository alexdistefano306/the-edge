"""Registry of soft/DFS prop apps beyond PrizePicks/Underdog (Rebet, ParlayPlay,
OnyxOdds, Fliff, Boom Fantasy, Sleeper, ProphetX, HotStreak). Empty until recon
(docs/recon/) delivers per-app go/no-go; each per-app PR then adds ONE entry here
plus its edge/data/<app>.py adapter.

Entry schema:
  kind: 'pickem' (slip-multiplier payout -> breakeven via odds.dfs_breakeven with
        base_decimal + per-pick multiplier or flat_multiplier) |
        'sportsbook' (per-pick American prices -> breakeven via american_to_implied)
  role: 'target' (bettable; its prices NEVER feed its own anchor) |
        'anchor' (failed the spec's not-sharp test, e.g. an exchange: probability
        source only, never a bet target)
  enabled: master switch; disabled entries are invisible to the engine
  local_only: True when lines need a logged-in browser (DK/Camoufox pattern)
  base_decimal / flat_multiplier: pickem payout shape (see edge/odds.py)

The registry key IS the canonical platform string used in props ('fliff' etc.)."""


APPS = {
    "parlayplay": {"kind": "sportsbook", "role": "target", "enabled": True,
                   "local_only": False},
}


def target_apps(registry=None):
    r = APPS if registry is None else registry
    return {k: v for k, v in r.items() if v.get("enabled") and v.get("role") == "target"}


def anchor_apps(registry=None):
    r = APPS if registry is None else registry
    return {k: v for k, v in r.items() if v.get("enabled") and v.get("role") == "anchor"}


def _assert_lowercase_keys(registry=None):
    r = APPS if registry is None else registry
    bad = [k for k in r if k != k.lower()]
    assert not bad, (f"edge/apps.py registry keys must be lowercase (the canonical "
                     f"platform string ev._breakevens compares against); offenders: {bad}")


_assert_lowercase_keys()   # import-time invariant: a mixed-case key is a loud failure
