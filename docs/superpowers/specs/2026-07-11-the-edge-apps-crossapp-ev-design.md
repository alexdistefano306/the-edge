# The Edge — New DFS Apps + Cross-App EV (Slice 1) Design

**Date:** 2026-07-11
**Status:** Draft — pending user review
**Workstream:** 1 of 3 (see "Program decomposition" below)

## Context

User request (2026-07-11): (a) add CS2, LoL, and tennis props to all applicable
sections of the app; (b) integrate eight new prop apps — Rebet, ParlayPlay,
OnyxOdds, Fliff, Boom Fantasy, Sleeper Fantasy, ProphetX, HotStreak — as
soft/DFS-side sources ("as long as their odds aren't sharp"); (c) build out
CS2, LoL, tennis, WNBA, and any other added sports under the-edge skill.

### Program decomposition

The request spans three subsystems; each gets its own spec → plan → build:

1. **This spec:** new apps + cross-app EV in Feed 2, plus new league entries
   (CS2, LoL, soccer) with grading sources.
2. **Spec 2 — the-edge skill v3.4 multi-sport build-out.** Brainstormed
   immediately after this spec is approved. Buildable in parallel with the
   app-adapter PRs (disjoint files). This slice deliberately provides its
   prerequisites: league registry entries, alias vocabulary, Airtable
   league/book enum values, and grading sources so skill picks settle.
3. **Spec 3 — per-sport algorithmic projection models** (the focus-tab layer,
   "like baseball"). A multi-agent research pass into per-sport predictors ran
   2026-07-11 to seed this spec. Until spec 3 lands, new-sport focus lists are
   assembled from stats + matchup context and the skill's verdicts are
   reasoning-weighted — same trajectory MLB followed.

### Decisions from the brainstorm

- **Edge basis without a sharp anchor:** cross-app price discrepancy. Example:
  one app prices the one-way "2+ shots" at −150 (P ≈ 60% pre-devig) while
  another offers O/U 1.5 with the over at +120 (breakeven 45.5%) → real edge,
  no Pinnacle required. Sharp anchors remain preferred where they exist.
- **Sequencing:** apps first; projection models and skill build-out follow.
- **Access:** user has accounts on all 8 apps; login-gated apps may run
  local-only (the DK/Camoufox pattern).
- **Sport scope (this slice):** existing MLB/WNBA/tennis + **CS2, LoL, soccer**.
  Soccer joins because the cross-app basis removes the no-sharp-anchor blocker
  that excluded it. Golf/UFC stay deferred.
- **Execution:** implementation phases delegated to Opus or Sonnet subagents by
  task weight (Sonnet for mechanical adapter/fixture work, Opus for EV math and
  load-bearing pieces).

## Architecture

Four layers, all extending existing structures:

1. **Phase 0 recon** — doc-only deliverable, run from the user's machine with
   accounts logged in.
2. **Adapters** — one `edge/data/<app>.py` per feasible app, emitting the
   existing canonical Prop shape from `edge/sources.py`. Public-API apps join
   the cloud loop (PP/UD pattern); login-gated apps run local-only (DK pattern).
3. **League registry** — `cs2`, `lol`, `soccer` entries in `edge/leagues.py`,
   plus new per-app id fields on all leagues. Soccer scoped to competitions
   with a wired grading source (ESPN site.api covers the majors — the proven
   WNBA pattern).
4. **EV extension** — a probability-source hierarchy in `edge/ev.py` /
   `edge/lines.py` so props without a sharp anchor price off cross-app
   discrepancies.

## Phase 0: Recon

Per app, captured live and written to `docs/recon/<run-date>-app-recon.md`
(dated the day recon executes) with a go/no-go per app:

- **API type.** Public JSON / authenticated / mobile-only. Check for an
  FD-style public web API first (FanDuel looks login-gated but ships a public
  key in its own web client) before classifying anything as local-only —
  public API ⇒ cloud loop eligibility.
- **Sports carried** (which of MLB, WNBA, tennis, CS2, LoL, soccer, others).
- **Pricing model.** Per-pick odds vs fixed multipliers; one-sided vs
  two-sided markets.
- **Live-line availability** (answers the open Feed-3 question; Feed 3 work
  itself is out of scope here).
- **Sharpness test.** Devig each app's MLB + WNBA prices against Pinnacle's
  devig on overlapping props. Median absolute gap under 1.5 pts (initial
  value; tunable config) across ≥50 props ⇒ classified **anchor-grade**:
  usable as a probability source, not a bet target. This operationalizes "as long as their odds aren't sharp."
  ProphetX (an exchange; peer-to-peer prices converge toward sharp) is the
  expected anchor-grade candidate.
- **Expected attrition.** Realistically 5–7 of 8 apps survive recon; app-only
  or infeasible ones get a documented exclusion note in `leagues.py` style
  (like today's MLS/golf/UFC note).

## Cross-app EV

Probability source hierarchy, evaluated per prop:

1. **Sharp devig** (Pinnacle/FD/DK) — unchanged, always preferred.
2. **Anchor-grade app** (per the sharpness test) — devig its two-sided price;
   mid-price for exchange-style books.
3. **Soft consensus** — if ≥2 apps *other than the bet target* price the prop
   two-sided, median of their devigs, flagged as a lower-confidence tier.

Hard rules:

- A target app's own price never feeds its anchor (no self-referential edge).
- Line gaps between apps translate through the existing sigma-gated /
  negative-binomial machinery in `edge/lines.py`.
- One-sided lines ("2+ at −150") go through the existing one-sided devig.
- Soft-anchored edges carry a **higher alert threshold** than sharp-anchored
  ones. Exact thresholds are set in the implementation plan and are tunable
  config, not constants; the working assumption is sharp-anchor threshold <
  anchor-grade-app threshold < soft-consensus threshold.
- The EV board displays the anchor tier on every row so bets can be sized
  accordingly.
- Pick'em-only props (no priced source anywhere) get **no EV** — they wait for
  the focus-tab model (spec 3).

## Grading and new sports

No league entry flips `enabled: True` until its grading source is wired:

- **Soccer** → ESPN site.api (same pattern as WNBA).
- **LoL** → Leaguepedia / Oracle's-Elixir-style public data (recon confirms).
- **CS2** → recon decides; HLTV is scrape-hostile, bo3.gg-style APIs preferred.
- **Tennis** → recon verifies existing tennis EV picks actually settle today
  (they predate this slice); close the gap if not.

New prop types enter the dispersion calibrator's vocabulary but start on
default dispersion until enough graded history accumulates — the same path
WNBA is on now.

## Dashboard, Airtable, health

- **Dashboard:** new app names in the existing book column, new leagues in the
  league filter, one anchor-tier badge on EV rows. No layout changes
  (restrained-terminal design taste stands).
- **Airtable:** new book/league enum values on the picks table; Bet Status
  flow unchanged.
- **Health:** envelope v2 gains one lane per new app per league. Local-only
  apps report "local" status in cloud runs exactly as DK does. A dead scraper
  is visible, never silent.

## Error handling

- Adapters are never fatal: blocked/rotated-key/auth-expired responses mark
  the source dead in the envelope and the run continues (existing FD/DK
  convention).
- Auth-expiry on login-gated apps surfaces as a distinct health status so the
  user knows to re-login, not debug code.
- The sharpness classification is recomputed on a schedule (piggybacks the
  weekly calibration workflow), so an app that sharpens over time gets
  reclassified from bet-target to anchor-grade instead of silently leaking EV.

## Testing

- **Per app:** captured real payloads as fixtures + adapter unit tests (the
  `pp_sample.json` / `ud_sample.json` pattern).
- **EV math:** unit tests for hierarchy selection, self-reference exclusion,
  soft-consensus median, threshold tiers, and one-sided translation through
  the new path.
- **Regression:** MLB sharp-anchor output must be byte-identical before/after
  the EV extension — the new code must not perturb the proven path.
- **Dashboard:** vitest for badge/filter changes.

## Phasing (PR chain, reversible-by-default)

1. Recon report (doc-only PR).
2. League entries + alias vocab + EV hierarchy with tests — no new apps yet;
   validates immediately against PP/UD's existing CS2/LoL/soccer lines.
3. One PR per feasible app, easiest-first (a hard app never blocks an easy one).
4. Dashboard + Airtable touches.
5. Hand off: spec 2 (skill v3.4) brainstorm begins; spec 3 (projection models)
   uses the 2026-07-11 predictor research.

## Out of scope

- Feed 3 (live EV) extension to new apps/sports — recon captures live-line
  availability, but the build is its own effort.
- Projection models (spec 3) and skill content (spec 2).
- Golf and UFC.
- Bet placement automation of any kind — the system surfaces edges; the user
  places bets.
