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

### Consensus integration
`consensus()` today devigs two-sided American prices. Kalshi supplies a
**pre-computed devigged P(over)** instead. Extend `consensus()` (or a thin
adapter into it) to accept a "direct-probability" sharp contributor keyed by the
same `(pick_key, line)` as book rows, averaged into the two-sided consensus as an
additional sharp source. This must be **purely additive**: with no Kalshi rows
present, `consensus()` output is byte-identical (golden guard). Kalshi is a
sharp-tier source (like Pinnacle), never a bet target — it is not registered in
`edge/apps.py`.

### Grading / leagues
Kalshi player props map to existing canonical stats via `edge/sources.py`
aliases (add Kalshi's stat labels). Only sports already enabled in
`edge/leagues.py` consume Kalshi; new leagues stay gated on their own grading
source as before.

## 2. Rebet + Fliff (local, shared WebSocket capture)

### Shared mechanism (`edge/data/ws_capture.py`, new)
Extends the DK/Camoufox precedent (`edge/data/dk_browser.py`). Launch Camoufox
with the user's logged-in session; `add_init_script` installs a
`window.WebSocket` hook **before** the SPA loads (this is why post-load
interception failed during recon — the odds WebSocket opens at page load). The
hook records odds/diff frames into a page-global; after the board settles, the
mechanism reads the accumulated frames and returns them. Parameterized per app:
entry URL, expected WebSocket host(s), and a per-app frame→board reducer.
`local_only`; the shared fetch/health conventions match the existing local
runner.

### Rebet (`edge/data/rebet.py`)
- Entry `https://play.rebet.app/sportsbook`; odds over a page-load WebSocket.
  Public CDN (`d18egz9kdmewpc.cloudfront.net/sportsbook/v3`) supplies
  sports/leagues/events **structure** (used for player/team/event context);
  the WebSocket supplies **prices**. Sportradar-backed (`sr:sport:*`,
  `sr:match:*` ids).
- Parse captured frames → normalized player-prop props (`platform="rebet"`,
  role target, per-pick odds in the Underdog `odds` shape). Register `"rebet"`
  in `edge/apps.py` (`local_only: True`, `enabled` gated on a live smoke test).

### Fliff (`edge/data/fliff.py`)
- Entry `https://sports.getfliff.com/sports` (the real web app — **not**
  `getfliff.com`, which is the marketing splash, and **not** `fliff.com`, an
  unrelated film festival). REST at `app.getfliff.com`
  (`fc_mobile_api_public/private`), odds over the **"Herald"** WebSocket
  (`herald-1/2.app.getfliff.com`). Client-side `navigator.geolocation` + Radar
  location gate runs in-browser (no native app needed); the user's session is
  already location-verified.
- Parse captured Herald frames → normalized props (`platform="fliff"`, role
  target). Register `"fliff"` (`local_only: True`, `enabled` gated on smoke test).

### Honest confidence caveat
Neither Rebet nor Fliff yields a clean fixture in advance — the odds WebSocket
opens before any hook placeable from outside the adapter's own browser. Their
parsers are therefore developed against the live frames and verified on the
user's machine (medium confidence, exactly like Onyx's in-memory-bearer fetch).
Both are fail-soft: a capture failure marks the lane dead, never crashes a run.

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
- **Rebet/Fliff:** parser tests against captured frame samples (best-effort;
  built iteratively). The WebSocket-capture mechanism itself is local-only and
  not CI-tested; a smoke test on the user's machine confirms each end-to-end.
- Full suite + existing golden guard stay green.

## Phasing (reversible-by-default, PR per component)
1. **Kalshi** — `kalshi_ladder.py` + `kalshi.py` + consensus integration +
   aliases + tests. Cloud, fixture exists, cleanest — ships first.
2. **Shared `ws_capture.py`** + **Rebet** adapter (first consumer).
3. **Fliff** adapter (reuses `ws_capture.py`).
Each is an independently-droppable PR.

## Out of scope
- Game-level EV (moneyline/spread/total/futures from Kalshi/Polymarket).
- Sleeper, HotStreak, Boom, Polymarket (documented dead-ends / walls / illiquid).
- Kalshi trading automation (the user trades manually; The Edge only reads).
- Any website-scraping path for Kalshi (API only, per the ToS posture).
