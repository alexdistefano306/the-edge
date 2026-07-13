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

# Rebet flipped GO on a later 2026-07-12 recon (feat/rebet-adapter): the earlier
# verdict below only probed the native-app-only api.rebet.app host (blanket 403);
# a follow-up live-slate capture found Rebet's actual odds ride a public, unauthed
# CloudFront CDN (d18egz9kdmewpc.cloudfront.net/sportsbook/v3/events) -- see
# edge/data/rebet.py. It is registered as a cloud target below.
#
# HotStreak and Fliff are still deliberately ABSENT, not overlooked (recon
# 2026-07-12, docs/recon/2026-07-12-app-recon.md). Both are NO-GO -- a harder
# bar than the GO-local-only apps (OnyxOdds/Sleeper/Boom, also recon'd
# 2026-07-12 but not yet registered here): those just need a user-captured
# logged-in browser session (the DK/Camoufox pattern); these two hit a
# structural wall recon deliberately did NOT try to clear:
#   - HotStreak: every non-marketing host (app./api./hs3.hotstreak.gg) sits
#     behind a Cloudflare WAF/bot-check (hard block or a "Just a moment..."
#     JS challenge). Clearing it needs bot-detection bypass, which recon
#     explicitly did NOT attempt (out of scope, per the no-bot-bypass safety
#     rule) -- unlike the other two NO-GOs, this wall was never even probed.
#     Closest reopener: the DK/Camoufox local residential-browser pattern
#     against hs3.hotstreak.gg -- a user decision, not automated.
#   - Fliff: the web client redirects every route to a #/verify-location
#     gate; catalog/config codes are readable unauthenticated but carry NO
#     priced markets. Real prices flow over a 'herald' WebSocket whose
#     handshake only loads behind that gate. Reopens only via capturing the
#     herald WS handshake from a live logged-in MOBILE session (+ possibly a
#     Radar location_token) -- mobile traffic interception, not just a
#     browser session -- or a paid aggregator (OpticOdds/SportsGameOdds).
# Re-add an entry here the day a public or user-session path to two-sided
# prices opens up for either of the two.

APPS = {
    "parlayplay": {"kind": "sportsbook", "role": "target", "enabled": True,
                   "local_only": False},
    # Rebet: public CloudFront CDN, no auth (recon 2026-07-12, feat/rebet-adapter).
    # A bet TARGET like ParlayPlay/ProphetX -- cloud (rides CI), not local_only.
    "rebet": {"kind": "sportsbook", "role": "target", "enabled": True,
              "local_only": False},
    # ProphetX is a public P2P exchange (two-sided American + order-book depth) and
    # the EXPECTED anchor-grade source. Role is provisionally "target": the anchor
    # verdict is EARNED, not assumed. Flip to "anchor" ONLY after a human runs
    #   python -m edge.recon_sharpness_cli <fresh-live-rows>.json
    # on a fresh live >=50-prop capture and it reports anchor_grade:true (median gap
    # < 0.015 over >= 50 two-sided props). The staged 44-row fixture is below that
    # bar (schema/plumbing only) — see docs/recon/2026-07-12-app-recon.md.
    "prophetx": {"kind": "sportsbook", "role": "target", "enabled": True,
                 "local_only": False},   # role -> "anchor" ONLY after sharpness run passes
    # OnyxOdds is a bet TARGET (two-sided American player props). local_only: its
    # live board needs the user's logged-in browser session — OnyxOdds authenticates
    # with an in-memory bearer token (JS closure, not cookies), so a plain HTTP GET
    # 401s; edge/data/onyxodds.fetch_onyxodds_board pulls it via Camoufox exactly
    # like DK. That live fetch is UNVERIFIED until a local ev_run_local smoke test
    # confirms it (same as DK/local sources); it NEVER runs in ev_run_cli (CI). The
    # PURE parser (parse_mainlines) is fully tested against the recon fixture.
    "onyxodds": {"kind": "sportsbook", "role": "target", "enabled": True,
                 "local_only": True},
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
