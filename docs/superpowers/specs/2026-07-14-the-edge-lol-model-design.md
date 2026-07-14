# The Edge — LoL Projection Model + Skill v3.4 LoL Layer (vertical slice #2)

**Status:** design — awaiting user review
**Date:** 2026-07-14
**Program:** spec 3 (projection models) + spec 2 (skill), second vertical slice (after WNBA).
**Reuses:** the Feed-1 multi-sport foundation shipped in the WNBA slice (PRs #64/#65/#66): per-league projector registry, `scan.py` per-league loop, league-scoped variance/calibration/grading, `edge/projection/count.py` + `combo.py`.
**Grounded in:** `docs/research/2026-07-11-projection-predictors.md` §4 + `docs/research/2026-07-12-projection-predictors-addendum.md` (LoL), plus two live recons (2026-07-14): integration seams + data-source access.

---

## 1. Goal

Ship LoL as the second vertical slice: a per-player kill/assist projection model feeding the-edge skill's blind reasoning, reusing the WNBA-proven foundation. Prices the live DFS LoL props (Underdog confirmed live: **Kills on Maps 1-2**, **Kills on Map 1**). MLB + WNBA output stay byte-identical.

## 2. What's genuinely new vs. WNBA (the reason this isn't a copy-paste)

- **Best-of-series structure** → a **series→map win-probability inversion** is load-bearing from day one (WNBA had no series). `TeamKillEnv` depends on the *per-map* win prob.
- **No market for the core stat** → team kill-rate (CKPM) must be built **entirely in-house** from historical data (no line to devig, unlike WNBA points).
- **Data lives in a rate-limited/quota'd external archive** (Leaguepedia Cargo / Oracle's Elixir), not a clean datacenter API → a **cache-first, local-fetch** data layer (DK/Camoufox posture), not CI-fetchable.
- **A hard, unresolved dispersion disagreement** in the research → the kills distribution ships **conservative** behind an explicit gate.

## 3. Architecture decisions (locked)

1. **Reuse the foundation unchanged.** `registry.PROJECTORS['lol']`, the `scan.py` per-league loop (gated on `get_projector` — LoL flips `enabled=True` in `leagues.py`), `count.prob_over`, `combo.simulate_over`, league-scoped `intake.VARIANCE['lol']` / `calib.REALIZED['lol']`. No foundation refactor.
2. **Build the series→map devig as a small shared module** `edge/devig_series.py` (reusable by CS2 later): `map_win_prob_from_series(series_p, best_of)` inverting Bo3 `P=p²(3−2p)` / Bo5 `P=p³(6p²−15p+10)` (both formulas independently re-derived + confirmed exact). Prefer a genuine per-map price when one exists; invert the series moneyline otherwise.
3. **Data layer is cache-first + local-fetch.** `edge/data/lol.py` fetches from **Leaguepedia Cargo primary** (CC BY-SA; `ScoreboardPlayers ⋈ ScoreboardGames` on `GameId`; residential-IP + backoff), **Oracle's Elixir CSV fallback** (deep history, quota-flaky), caches the bulk pull to disk (weekly cadence), and falls back to the last cache on fetch failure. Live fetch is **local-only** (untested in CI, the `dk_browser` precedent); the **pure parsers** are unit-tested against hand-built fixtures matching the confirmed Cargo schema + documented OE header.
4. **Kills distribution ships CONSERVATIVE (near-Poisson conditional, `c`≈1.0–1.15).** The research's heteroscedastic formula (`vm(mu)=1+0.10·max(mu−2,0)` cap 1.75) **directly contradicts** pass-1's conditional-collapse finding and is a single unreplicated computation — **HARD GATE: do NOT wire it into `calib.py` without an independent replication / held-out split** (spec §8).
5. **Assists are UNDER-dispersed — never NB.** Model as `Binomial(TeamAssists, ashare)` / quasi-binomial (bounded partition among ≤4 teammates). Using NB would overprice assist-over tails.
6. **Model carries only backtested/shrunk/clamped terms; narrative → skill layer** (division of labor, as WNBA).

## 4. Component design

### 4.1 `edge/devig_series.py` (new, shared)
`map_win_prob_from_series(series_p: float, best_of: int) -> float` — numerically invert the Bo3/Bo5 polynomials (bisection on p∈(0,1)); `best_of==1` → identity. Pure, fully unit-tested (round-trips against the forward polynomials).

### 4.2 `edge/data/lol.py` (new)
- **Historical pull** (priors + rolling CKPM + player kill-share): `fetch_matches(since) -> list[game_player_row]` from Leaguepedia Cargo (`action=cargoquery`, `ScoreboardPlayers` fields `Name, Team, TeamVs, Role/IngameRole, Side, Kills, Deaths, Assists, CS, TeamKills, GameId, MatchId, DateTime_UTC, Tournament` ⋈ `ScoreboardGames` `Gamelength_Number, Team1Kills, Team2Kills, Winner, Patch`), with backoff + a disk cache; OE-CSV parser as fallback (documented header `gameid, league, date, patch, side, position, playername, teamname, kills, deaths, assists, teamkills, total cs, gamelength, game, …` — **confirm the literal header on first successful live pull before trusting the parser**).
- **Format gate**: `fetch_schedule()` from lolesports persisted API (`x-api-key` confirmed live) → `{match_id: (best_of, is_bestof)}`; gate on `strategy.type == "bestOf"` **and** `strategy.count` (a `playAll` count=2 minor-league format exists and must not be treated as Bo-anything — recon finding).
- **`REALIZED['lol']` grading extractor** (added to `calib.py`): actual per-player Kills / Assists / Kills-on-Maps-1-2 (sum maps 1–2) keyed off `GameId`/`MatchId` — Leaguepedia primary (near-real-time), OE fallback.
- **League inference for Underdog** (UD `games` rows carry no league field — recon): a team-name → league lookup built from the Leaguepedia/OE data (fail-soft: unknown league → still priced with league-agnostic priors + a `data_gap`).
- DNP/roster: stand-in handling deferred to a later pass (flagged); v1 uses the rostered player's own history.

### 4.3 `edge/projection/lol.py` + `lol_context.py` (new)
Per the research v1 spec (values are **v1 constants**, recompute-from-data when the pull lands, marked provisional):
```
E[kills]   = TeamKillEnv · kshare_role_player
E[assists] = TeamKillEnv · (A/K) · ashare_role_player
TeamKillEnv = p_win_map·KPW + (1−p_win_map)·KPL
```
- `p_win_map` via `devig_series.map_win_prob_from_series` (or a real per-map price).
- **KPW=22.2, KPL=10.9** (ratio 2.04; recompute per season — provisional). **A/K=2.14** (provisional).
- **2026 kill-share priors**: bot .286, mid .246, jng .231, top .182, sup .055. **Assist-share**: sup .312, jng .218, mid .171, bot .159, top .140. (Researcher's unreplicated split-half computation — direction credible, decimals provisional; used as v1 priors, shrinkage target.)
- **State-dependent bot share**: `kshare_bot(tk)=min(.30, .26+.004·max(tk−10,0))`, jungle correspondingly .248→.224.
- **Player kill-share shrinkage**: `kshare_player=(n·obs+K_role·prior)/(n+K_role)`, per-role K: top 29, bot 29, jng 32, mid 38, sup 66; use kill-SHARE (team-env removed), never raw kills; reliabilities top .68/bot .66/jng .64/mid .60/sup .47.
- **CKPM anchor**: rolling team CKPM (~10–15 maps, exp half-life ~8), split by win/loss — the team kill-rate that scales KPW/KPL when a team's history diverges from league average; built in-house from the historical pull. `TeamKillEnv` uses the team-specific CKPM when available, else the KPW/KPL league constants.
- **Distributions** (via `count.prob_over`): **Kills = near-Poisson conditional**, `c` from `lines.DISPERSION['lol']` (conservative prior ≈1.05–1.15; §4/§8 gate — NOT heteroscedastic). **Assists = Binomial/quasi-binomial** (under-dispersed; a small dedicated survival path or `count` with `c<1` semantics — implement the bounded-partition survival, do not route through NB). **Kills on Maps 1-2** = the two-map sum with cross-map correlation `ρ≈0.26–0.32` (VIF ~1.26–1.32) — simulate via `combo.simulate_over` with a shared per-map-environment latent (never convolve independent maps), or an analytic NB with inflated variance as a documented fallback. **Kills on Map 1** = single-map `count.prob_over`.
- **DFS/Fantasy** (if/when those props go live): DK Classic/HotStreak formula `3K+2A−1D+0.02CS+2·[K≥10 OR A≥10]` via `combo`; DK Pick6 / PP / UD composite weights need a first-party confirm before settlement (gate, like WNBA Fantasy Score).
- Register `PROJECTORS['lol']` (`classify`, `project`, `projectable` = {Kills, Assists, Kills (Maps 1-2), Kills (Map 1)}, `stat_key`), `intake.VARIANCE['lol']`, `lines.DISPERSION['lol']` conservative priors.

### 4.4 Registry / wiring
`edge/leagues.py` `lol` entry: `enabled=True`, `ud_sport_id="LOL"` (confirmed live), others (`pinnacle_league`, `pp_league_id`, `fd`, `dk_browser`) stay `None`/recon-gated. `edge/sources.py`: add the **`kills_on_map_1` → "Kills (Map 1)"** alias (the Maps-1-2 alias already exists); confirm the canonical strings match `PROJECTABLE`. `scan.py`'s WNBA-style enricher gets a LoL branch (props from the UD board + historical rates/CKPM + schedule format-gate + series→map devig → `project`).

### 4.5 Skill v3.4 → LoL layer
`### LoL` under SPORT-SPECIFIC REASONING NOTES (mirror MLB/WNBA template): highest-confidence (Kills — the modeled core; Kills Maps 1-2), lower-confidence (Assists — under-dispersed, thinner; single-map variance), LoL situational factors mapped to packet fields (per-map win prob from series devig; team CKPM environment; role kill-share; Bo-format) with the model/narrative division enforced; Tier-3 rows; DATA SOURCES (Leaguepedia Cargo / OE / lolesports / Underdog); WHAT-THE-EDGE-KNOWS seeds from the research DISCARD list (blue/red side refuted; series momentum is a Simpson artifact; league-pace stereotypes inverted in 2026 — use rolling CKPM; underdog-garbage-time kills = survivorship bias). Step-1c `mu`-absent fallback already exists. Rebuild + human re-upload the `.skill`.

## 5. Verification gates (LoL)

- **⚠ Kills dispersion (HARD GATE):** ship conservative near-Poisson conditional `c`. Do NOT implement the heteroscedastic `vm(mu)` formula in `calib.py` until an independent replication / held-out split resolves it against pass-1's contradicting near-Poisson finding. Flag in-code.
- **Priors are provisional:** KPW/KPL, A/K, kill/assist-share decimals are the researcher's unreplicated computation — recompute from the first successful historical pull and diff against these v1 constants before trusting tight lines.
- **OE header unverified this session:** confirm the literal CSV header on first successful live download before wiring the OE parser (Leaguepedia Cargo schema was confirmed live; OE was quota-blocked).
- **Format gate:** must check `strategy.type=="bestOf"` (not `count` alone).
- **DFS/Fantasy weights** (DK Pick6/PP/UD) need first-party confirm before settlement-grading those props.

## 6. Testing

- `devig_series` — round-trip + known-value unit tests (pure).
- `data/lol.py` parsers — hand-built Cargo + OE fixtures (schema-accurate); live fetch local-only (dk_browser precedent).
- `projection/lol.py` — hand-computed `E[kills]`/`E[assists]` for a known (role, team-env, win-prob) case; clamps; series→map devig integration; conservative-dispersion assertion; assists-not-NB assertion; missing-data fail-soft + `data_gaps`.
- **MLB + WNBA goldens stay green** (`test_scan_golden_mlb.py` + the WNBA scan test) — registering LoL must not perturb them.

## 7. Human steps

- (Data) The live LoL fetch runs from your residential machine (like DK). If Leaguepedia Cargo throttles, a free Fandom account unlocks the bulk export endpoint (optional — the JSON API should work from your IP with backoff).
- (Skill) Re-upload the v3.4/v3.5 `.skill` after the `### LoL` section lands.
- (DFS rules) One-time confirm of DK Pick6 / PP / UD LoL scoring before Fantasy-Points settlement.

## 8. Out of scope (this slice)

CS2/Soccer/Tennis; stand-in/roster-churn detection (flagged, later); the heteroscedastic dispersion formula (gated); Fantasy-Points settlement until DFS weights confirmed; any Feed 2 / Airtable-migration work (parallel track).
