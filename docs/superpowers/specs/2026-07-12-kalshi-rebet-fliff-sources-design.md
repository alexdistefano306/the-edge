# Kalshi (sharp source) + Rebet + Fliff (local DFS apps) — Design

**Date:** 2026-07-12
**Status:** Draft — pending user review
**Program:** Cross-app EV expansion, follow-on to the app-adapters program
(`docs/superpowers/plans/2026-07-12-the-edge-app-adapters.md`).

## Context

Live-capture recon (2026-07-12, driving the user's logged-in Chrome) plus
public-API digs resolved every remaining source. Decisions this design encodes:

- **Build all three:** Kalshi, Rebet, Fliff. Player-props **only** — no
  game-level EV expansion yet (Kalshi/Polymarket game-outcome markets deferred).
- **Kalshi is a SHARP probability source, not a DFS bet target.** A regulated
  exchange with real money on player-prop contracts yields a genuine
  market-implied probability, so Kalshi slots in beside Pinnacle/FanDuel/DK on
  the *consensus* side — the sharp anchor DFS lines are measured against —
  especially valuable where traditional books are thin (WNBA, niche stats).
- **Kalshi ToS:** the AI/valuation/scraping prohibitions live in the *website*
  Data Terms; the *API* Developer Agreement (which governs API use) has none of
  them and permits caching for the user's own trading. The user will place
  trades on Kalshi, putting usage squarely inside the permitted "own trading on
  the Exchange" purpose. Posture: read via the API only (never scrape the site),
  non-redistributive, ~10 req/s.
- **Sleeper is a confirmed dead-end** (exhausted four ways: no GraphQL Line-
  returning query, `Line` nested only in user-scoped `ParlayLeg`/reward objects,
  REST `/lines` returns empty for all params, web `/picks` is marketing-only,
  and a full network trace of the logged-in web app shows only GraphQL +
  monitoring). Reachable only via mobile-app device capture or a paid
  aggregator — out of scope.
- **Polymarket** is out: real per-game WNBA props exist but with ~$436 lifetime
  volume and 35–58¢ spreads — no tradeable market to devig.

### Execution
Opus subagents for the Kalshi ladder math + consensus integration (touches the
proven sharp path); Sonnet for the Rebet/Fliff adapters (mirror the DK/Camoufox
precedent) and fixtures.

## Architecture

Two shapes, both player-props-only:

1. **Kalshi — cloud sharp source.** New book source `edge/data/kalshi.py`
   (peer of `pinnacle.py`/`fanduel.py`) + pure math module
   `edge/kalshi_ladder.py`. Produces a devigged **P(over)** per (player, stat,
   line) and feeds `edge/ev.py`'s `consensus()` as a sharp contributor.
2. **Rebet + Fliff — local WebSocket-intercept adapters.** A new shared
   mechanism (Camoufox + a `document_start` init-script hooking
   `window.WebSocket`) captures the page-load odds stream; per-app parsers
   (`edge/data/rebet.py`, `edge/data/fliff.py`) normalize it. `local_only`,
   never in CI.

## 1. Kalshi adapter (cloud, sharp)

### Source
`https://api.elections.kalshi.com/trade-api/v2` (public, unauthenticated reads;
`external-api.kalshi.com` is an alias). Read-only, ~10 req/s with backoff,
non-redistributive. Player-prop event series: `KXNBAPTS`/`AST`/`REB`/`BLK`/
`STL`/`FTM`/`PRA`/`PR`/`PA`, `KXNBASUMMER*`, `KXWNBA*`, `KXNFLPASSYDS`/`RSHYDS`/
`PASSTDS`/etc. Fetch `/events/{ticker}?with_nested_markets=true` to get a
series' per-player threshold markets; each market's devigged yes-price = the
market-implied probability.

### Ladder → line (`edge/kalshi_ladder.py`, pure)
Each stat is a ladder of "X+" threshold contracts: yes-price of the "k+" market
= P(X ≥ k). To price a DFS line `L`, let `m = ⌊L⌋ + 1` (over `L` means X > L,
i.e. X ≥ `m`; for the usual half-integer lines `m = ⌈L⌉`, e.g. 24.5 → 25, and
this stays correct for integer lines too, e.g. 24 → 25):
- If `m` is exactly a ladder rung → **direct read** (P(over) = that rung's
  P(X ≥ m)).
- Else interpolate the **survival function** P(X ≥ k) — which is monotone
  non-increasing in k — between the two bracketing rungs and evaluate at `m`.
  Interpolation must be **stdlib-only (no scipy — `edge/lines.py` precedent)**:
  default to log-linear interpolation on the survival values (monotone-
  preserving and trivial); a Fritsch–Carlson monotone-cubic pass is an optional
  refinement if the plan finds log-linear too coarse.
- Guard: refuse extrapolation beyond the outer rungs by more than one ladder
  step; return `None` (no Kalshi contribution) when `m` sits outside the
  ladder's usable range.
- Each rung's P(X ≥ k) is devigged from that contract's yes/no prices (strip the
  yes+no overround), not the raw yes-price.

### Liquidity gate
Skip any Kalshi contract whose two-sided spread exceeds a tunable threshold
(initial: yes/no bid-ask spread > ~0.10 on the rungs used) — the same lesson as
the dead Polymarket books. A ladder is usable only if the rungs bracketing the
line pass the gate. Gate constants live in `edge/data/kalshi.py`, tunable.

### Consensus integration — and Kalshi is NOT assumed sharp
`consensus()` today devigs two-sided American prices. Kalshi supplies a
**pre-computed devigged P(over)** instead. Extend `consensus()` (or a thin
adapter into it) to accept a "direct-probability" contributor keyed by the same
`(pick_key, line)` as book rows. This must be **purely additive**: with no
Kalshi rows present, `consensus()` output is byte-identical (golden guard).
Kalshi is never a bet target — it is not registered in `edge/apps.py`.

**Kalshi must EARN sharp status; it is not sharp by fiat.** Being a regulated
real-money exchange is a point in its favor over a soft book, but sharpness is
price efficiency, and a thin market is not efficient (the Polymarket lesson:
real market, dead liquidity, meaningless price). Many player-prop ladders are
thin. So Kalshi is treated as a *candidate* sharp source, validated exactly like
ProphetX was:
- **Liquidity/spread gate** (per §"Liquidity gate") drops thin/wide markets
  before they contribute anything.
- **Sharpness test** (`edge/anchor.py::sharpness_report`, the existing
  machinery): devig Kalshi's prices against the Pinnacle/FD sharp consensus over
  overlapping props; Kalshi feeds the sharp consensus tier only where it passes
  the median-gap bar, else it is held out (or contributes at a lower-trust tier).
  This runs through the same scheduled re-classification as the apps
  (`edge/resharpen_run_cli.py`), so Kalshi's status tracks its real liquidity
  over time rather than being asserted once.

### Grading / leagues
Kalshi player props map to existing canonical stats via `edge/sources.py`
aliases (add Kalshi's stat labels). Only sports already enabled in
`edge/leagues.py` consume Kalshi; new leagues stay gated on their own grading
source as before.

## 2. Rebet + Fliff (REST-first — pre-game snapshot; WS only as fallback)

**Corrected from an earlier WS-only assumption.** Testing a *pre-game*
(PREMATCH) Rebet event showed the board loads over **public REST** — the
WebSocket is only for *live* in-play updates (the earlier WS conclusion came
from testing one live game). So the primary path for both apps is their
pre-game REST snapshot; the Camoufox WebSocket-intercept is a **fallback** kept
only for whatever markets prove REST-inaccessible (e.g. if player props for some
sports turn out to be WS-pushed).

### Rebet (`edge/data/rebet.py`) — public REST, cloud-capable
- Odds via the **public** CDN `d18egz9kdmewpc.cloudfront.net/sportsbook/v3`
  (no auth, `credentials:'omit'` → 200). Structure: `/all-sports`,
  `/tabs/sports/{sr:sport:N}[/leagues]`; per-event markets:
  `GET /events/{sr:match:ID}` returns `data.market_data[]`, each market with
  `outcome[]` carrying `odds` (American) **and** `probabilities` (implied) —
  Sportradar-backed.
- **Build-time confirmation (first task):** the tested pre-game event
  (Summer League) returned only game lines (Winner/Handicap/Total). Fetch an
  in-season **WNBA/MLB** pre-game event and confirm whether player-prop markets
  appear in `market_data` (or via a market-group/category call) over REST. If
  yes → Rebet is a **cloud** adapter (no browser). If player props are WS-only →
  use the WS-intercept fallback for props only. Resolve this before writing the
  parser, so we don't generalize from one no-props example again.
- The `/events?sport_id=...` list needs a filter param not yet cracked; event
  ids come from `/tabs`/league browse — the build nails the exact events-list
  query. Parse → normalized props (`platform="rebet"`, role target). Register
  `"rebet"` in `edge/apps.py` (cloud if REST-confirmed, else `local_only`).

### Fliff (`edge/data/fliff.py`)
- Real web app `https://sports.getfliff.com/sports` (**not** `getfliff.com` —
  marketing splash; **not** `fliff.com` — an unrelated film festival). REST at
  `app.getfliff.com` (`fc_mobile_api_public/private`); a **"Herald"** WebSocket
  (`herald-1/2.app.getfliff.com`) for live updates. Client-side
  `navigator.geolocation` + Radar location gate runs in-browser; the user's
  session is location-verified. Fliff needs the **logged-in session** (unlike
  Rebet's fully public CDN), so it is `local_only` regardless of transport.
- **Build-time confirmation:** probe the `fc_mobile_api_public` pre-game
  endpoints for a REST board+props snapshot first (mirroring the Rebet finding);
  fall back to the Herald WS-intercept only for markets REST doesn't carry.
  Parse → normalized props (`platform="fliff"`, role target, `local_only: True`,
  `enabled` gated on a live smoke test).

### Shared fallback mechanism (`edge/data/ws_capture.py`, new — only if needed)
If a build-time check shows player props are WS-pushed, add this: Camoufox +
`add_init_script` hooking `window.WebSocket` **before** the SPA loads (post-load
hooks miss the page-load socket), capturing odds/diff frames → board. Extends
the DK/Camoufox precedent. Only built if the REST-first path leaves props
uncovered.

### Honest confidence caveat
Rebet's REST board is verified reachable and CI-testable if props are REST-borne.
Fliff needs the logged-in session (local). Any WS-fallback parser is developed
against live frames and verified on the user's machine (medium confidence, like
Onyx's fetch). All paths are fail-soft: a capture failure marks the lane dead,
never crashes a run.

## Error handling
- Kalshi: rate-limit backoff; a blocked/5xx response marks the Kalshi source
  dead in the envelope (fail-soft, FD/DK convention), never fatal. The liquidity
  gate silently drops thin markets rather than emitting a bad probability.
- Rebet/Fliff: capture/parse failures ride the local runner's per-source
  fail-soft; local-only, so a cloud/CI run never touches them (the import-time
  `CLOUD_APP_FETCHERS` assert already enforces this for target apps; Kalshi is a
  cloud book source and CI-safe).

## Testing
- **Kalshi:** unit tests for `kalshi_ladder` (direct-rung read, interpolation
  between rungs, out-of-range → None, devig of each rung) against a **real
  captured ladder fixture** from recon; a `consensus()` integration test proving
  Kalshi contributes a sharp p_over; and a **golden regression test** that
  `consensus()`/`ev_rows` output is byte-identical with no Kalshi rows present.
- **Rebet:** if props are REST-borne (build-time check), parser tests against a
  captured `/events/{id}` fixture, CI-testable like ParlayPlay. Any WS-fallback
  parser is tested against captured frame samples (best-effort, local-only).
- **Fliff:** parser tests against a captured REST/WS sample; local-only, smoke-
  tested on the user's machine end-to-end.
- Full suite + existing golden guard stay green.

## Phasing (reversible-by-default, PR per component)
1. **Kalshi** — `kalshi_ladder.py` + `kalshi.py` + consensus integration +
   sharpness/liquidity gating + aliases + tests. Cloud, fixture exists — ships
   first.
2. **Rebet** — first task confirms player-props-over-REST against an in-season
   game; then `edge/data/rebet.py` (cloud if REST-confirmed). Builds
   `edge/data/ws_capture.py` only if the check shows props are WS-only.
3. **Fliff** — REST-first probe, then adapter (local-only); reuses
   `ws_capture.py` if it exists.
Each is an independently-droppable PR.

## Out of scope
- Game-level EV (moneyline/spread/total/futures from Kalshi/Polymarket).
- Sleeper, HotStreak, Boom, Polymarket (documented dead-ends / walls / illiquid).
- Kalshi trading automation (the user trades manually; The Edge only reads).
- Any website-scraping path for Kalshi (API only, per the ToS posture).
