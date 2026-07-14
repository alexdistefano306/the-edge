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

1. **Reuse the foundation where it fits — but two shared gaps must be fixed first (see §3a).** Reused as-is: `registry.PROJECTORS['lol']`, `count.prob_over` (Kills only), league-scoped `intake.VARIANCE['lol']` / `calib.REALIZED['lol']`. NOT reusable as-is: (a) `_count_survival` cannot express under-dispersed assists (floors `c≤1` to Poisson) → assists need a **new** survival function; (b) `scan.collect_props` is MLB-hardcoded → Feed-1 sources no LoL (or WNBA) props until it's made league-aware. So this is not a zero-refactor slice.
2. **Build the series→map devig as a small shared module** `edge/devig_series.py` (reusable by CS2 later): `map_win_prob_from_series(series_p, best_of)` inverting Bo3 `P=p²(3−2p)` / Bo5 `P=p³(6p²−15p+10)` (both formulas independently re-derived + confirmed exact). Prefer a genuine per-map price when one exists; invert the series moneyline otherwise.
3. **Data layer is cache-first + local-fetch.** `edge/data/lol.py` fetches from **Leaguepedia Cargo primary** (CC BY-SA; `ScoreboardPlayers ⋈ ScoreboardGames` on `GameId`; residential-IP + backoff), **Oracle's Elixir CSV fallback** (deep history, quota-flaky), caches the bulk pull to disk (weekly cadence), and falls back to the last cache on fetch failure. Live fetch is **local-only** (untested in CI, the `dk_browser` precedent); the **pure parsers** are unit-tested against hand-built fixtures matching the confirmed Cargo schema + documented OE header.
4. **Kills distribution ships CONSERVATIVE (near-Poisson conditional, `c`≈1.0–1.15).** The research's heteroscedastic formula (`vm(mu)=1+0.10·max(mu−2,0)` cap 1.75) **directly contradicts** pass-1's conditional-collapse finding and is a single unreplicated computation — **HARD GATE: do NOT wire it into `calib.py` without an independent replication / held-out split** (spec §8).
5. **Assists are UNDER-dispersed (var/mean ≈0.888) — need a NEW survival function, not `count`/`c<1`.** `_count_survival` floors `c≤1` to equidispersed Poisson (documented for "Singles"), so an under-dispersed law is unrepresentable there and `calib.fit_dispersion` can't apply it either. Build a bounded quasi-binomial (or COM-Poisson ν>1) survival as a new `edge/projection/` component; **exclude Assists from `calib.fit_dispersion`** (grade for accuracy tracking only, like WNBA Fantasy Score). Never route assists through NB.
6. **Model carries only backtested/shrunk/clamped terms; narrative → skill layer** (division of labor, as WNBA).

## 3a. Foundation prerequisites (shared, must land before/with LoL)

- **P1 — league-aware `scan.collect_props`.** Today it calls `underdog.fetch_board()` / `prizepicks.fetch_board()` with MLB defaults, so `collect_props("wnba"|"lol")` returns MLB props mis-tagged. Thread the league cfg: `underdog.fetch_board(sport_id=cfg['ud_sport_id'], mlb_team_names=cfg['mlb_team_names'])` and PP with `cfg['pp_league_id']` (LoL `pp_league_id` is `None` → UD-only), plus esports display-stat/team parsing. **This also retroactively fixes WNBA's production sourcing** (the WNBA slice's tests hand-built props and never exercised `collect_props`). A golden/regression test must keep MLB `collect_props` output unchanged.
- **P2 — decouple Feed-1 from the Feed-2 `enabled` flag.** `active_leagues()` (gated on `enabled AND in_season`) drives Feed 2 (`ev_run_cli`), `ev_run_local`, `resharpen`. Flipping `leagues.lol.enabled=True` would emit LoL rows into Feed 2's shipped `ev_board.json` (out of scope). Fix: **`scan.py` selects Feed-1 leagues by *projector presence* + `in_season`, independent of `enabled`.** LoL then runs Feed-1 with a projector while `leagues.lol.enabled` stays `False` (Feed 2 untouched). Verify MLB/WNBA Feed-1 still run and the Feed-2 golden is unperturbed.

## 4. Component design

### 4.1 `edge/devig_series.py` (new, shared)
`map_win_prob_from_series(series_p: float, best_of: int) -> float` — invert the Bo3/Bo5 polynomials by bisection on the OPEN interval p∈(0,1) (both are strictly increasing → unique root; verified). `best_of==1` → identity. **Clamp `series_p` away from {0,1}** (Bo5 dP/dp→0 at the extremes → ill-conditioned). **State the iid-maps assumption** in the docstring (the inversion assumes independent maps; the research flags a small resulting bias). **`playAll` (count=2, both maps always played) is NOT a best-of** → no inversion: `p_win_map` comes from a per-map moneyline or a match-line passthrough. Pure, unit-tested (forward-polynomial round-trip + edge-clamp behavior).

### 4.2 `edge/data/lol.py` (new)
- **Historical pull** (priors + rolling CKPM + player kill-share): `fetch_matches(since) -> list[game_player_row]` from Leaguepedia Cargo (`action=cargoquery`, `ScoreboardPlayers` fields `Name, Team, TeamVs, Role/IngameRole, Side, Kills, Deaths, Assists, CS, TeamKills, GameId, MatchId, DateTime_UTC, Tournament` ⋈ `ScoreboardGames` `Gamelength_Number, Team1Kills, Team2Kills, Winner, Patch`), with backoff + a disk cache; OE-CSV parser as fallback (documented header `gameid, league, date, patch, side, position, playername, teamname, kills, deaths, assists, teamkills, total cs, gamelength, game, …` — **confirm the literal header on first successful live pull before trusting the parser**).
- **Format gate**: `fetch_schedule()` from lolesports persisted API (`x-api-key` confirmed live) → `{match_id: (best_of, is_bestof)}`; gate on `strategy.type == "bestOf"` **and** `strategy.count` (a `playAll` count=2 minor-league format exists and must not be treated as Bo-anything — recon finding).
- **Grading (`REALIZED['lol']` + upstream match resolution).** `calib.grade_observations` joins by **(ET-date, lowercased player)** only, and board props carry **no GameId** — so the GameId/MatchId resolution CANNOT live in the `REALIZED` extractor (which only sums a per-player `stats` dict). The **data layer** must, per (date, player), resolve the specific series and pre-aggregate maps 1–2, exposing the summed value under the exact prop-type key (`"Kills (Maps 1-2)"` etc.) that the extractor reads. Add: (i) a **multi-series-same-day disambiguation** rule (a player with two series on one ET date — pick by scheduled time / opponent, else drop with a logged gap), and (ii) a decision on **date bucketing for a globally-scheduled esport** (a KR/EU match can cross the ET-day boundary — bucket by the match's own local date or the board snapshot's date, documented, not naive ET).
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
- **Team kill environment = REPLACE, not scale (avoids double-counting).** `TeamKillEnv = p_win_map·team_KPW + (1−p_win_map)·team_KPL`, where `team_KPW`/`team_KPL` are the team's own **kills-per-WON-map / kills-per-LOST-map** (per-MAP, same units as the league constants), each shrunk toward the league KPW=22.2 / KPL=10.9 by sample size (rolling ~10–15 maps, exp half-life ~8). Do **not** multiply by a per-minute CKPM: KPW/KPL already encode the win/loss kill split, so a win/loss-split CKPM would double-apply it, and CKPM is per-minute (wrong units) — reintroducing map length is exactly what the research says to avoid for kills. (A team with too few maps falls back to the league constants.)
- **Distributions:**
  - **Kills (single map) = near-Poisson conditional** via `count.prob_over`, `c` from `lines.DISPERSION["Kills (Map 1)"]` (conservative prior ≈1.05–1.15; §3.4/§8 gate — NOT heteroscedastic).
  - **Kills on Maps 1-2 = ANALYTIC NB (primary, reuses `count` unchanged):** `mu_sum = mu1 + mu2`; `Var_sum = Var1 + Var2 + 2ρ·√(Var1·Var2)`; `c = √(Var_sum / mu_sum)` → `count.prob_over(line, mu_sum, c)`. `ρ` is a **calibrated range 0.26–0.32** (the two research docs give 0.264 vs 0.324 — fit from data, don't hard-pick). A `combo.simulate_over` Monte-Carlo with a shared multiplicative environment latent `L` (where `Var(L)=ρ/((1−ρ)·mu)` per projection) is an OPTIONAL later refinement, not v1 — the analytic path needs no new code.
  - **Assists = the NEW under-dispersed survival function** (§3.5): bounded quasi-binomial / COM-Poisson(ν>1) — NOT `count.prob_over` (which floors `c≤1` to Poisson) and NOT NB. Graded for accuracy only, excluded from `calib.fit_dispersion`.
- **DFS/Fantasy** (if/when those props go live): DK Classic/HotStreak formula `3K+2A−1D+0.02CS+2·[K≥10 OR A≥10]` via `combo`; DK Pick6 / PP / UD composite weights need a first-party confirm before settlement (gate, like WNBA Fantasy Score).
- Register `PROJECTORS['lol']`: `projectable` = the exact **canonical market strings** `sources.py` emits — `{"Kills (Maps 1-2)", "Kills (Map 1)", "Assists (Maps 1-2)"}` (the enricher gate is `prop_type in projectable`, so bare `"Kills"`/`"Assists"` would silently drop the live markets); `stat_key` holds the internal stat names (`kills`/`assists`). `intake.VARIANCE['lol']` per prop. **`lines.DISPERSION` is a FLAT prop-type dict (global, NOT league-scoped)** → add conservative Kills priors under `"Kills (Map 1)"` / `"Kills (Maps 1-2)"`. **Do NOT read `DISPERSION["Assists"]`** — it already exists at `1.25` (an NB `c>1`, added for WNBA); LoL assists use the new under-dispersed survival fn and touch no `DISPERSION` key. (Flag: CS2's future `"Kills"` will collide in this flat namespace — a league-scoped `DISPERSION` is the eventual real fix, deferred.)

### 4.4 Registry / wiring
`edge/leagues.py` `lol` entry: keep **`enabled=False`** (Feed 2 stays off — §3a P2); set `ud_sport_id="LOL"` (confirmed live in the 2026-07-14 recon) for the Feed-1 sourcing path; `pinnacle_league`/`pp_league_id`/`fd`/`dk_browser` stay `None`. `edge/sources.py`: add the **`kills_on_map_1` → "Kills (Map 1)"** alias (the Maps-1-2 alias already exists); the canonical strings must equal `projectable`. Feed-1 wiring: **P1** (league-aware `collect_props`) sources the UD LoL board; **P2** (projector-gated Feed-1 selection) routes it; a LoL enricher branch in `scan.py` assembles `stats` (historical rates + team_KPW/KPL + schedule format-gate + series→map devig) and calls `get_projector('lol').project`.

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

CS2/Soccer/Tennis; stand-in/roster-churn detection (flagged, later); the heteroscedastic dispersion formula (gated); Fantasy-Points settlement until DFS weights confirmed; the combo-latent Monte-Carlo for Maps-1-2 (analytic NB is v1); a league-scoped `DISPERSION` dict (deferred; flagged for CS2); any Feed 2 / Airtable-migration work (parallel track).

## 9. Red-team resolutions (Opus pre-mortem, 2026-07-14)

Revised after an adversarial review against the live code. Resolutions:
- **BLOCKER 1** (under-dispersed assists unrepresentable in `_count_survival`): §3.5/§4.3 — build a NEW bounded quasi-binomial / COM-Poisson survival component; assists never use `count`/`c<1` (a no-op) or NB; excluded from `calib.fit_dispersion` (grade-only).
- **BLOCKER 2** (Feed-1 sources no LoL props — `collect_props` MLB-hardcoded, and WNBA has the same latent gap): §3a P1 — make `collect_props` league-aware (threads `cfg` into UD/PP fetch); a golden test keeps MLB output unchanged; this also fixes WNBA production sourcing.
- **MAJOR 3** (`DISPERSION` is prop-type-keyed not league-keyed; `"Assists"` already =1.25 NB): §4.3 — use prop-type keys `"Kills (Map 1)"`/`"Kills (Maps 1-2)"`; LoL assists read no `DISPERSION` key; league-scoped `DISPERSION` deferred (CS2 collision flagged).
- **MAJOR 4** (projectable strings ≠ canonical market strings → live markets silently dropped): §4.3 — `projectable = {"Kills (Maps 1-2)", "Kills (Map 1)", "Assists (Maps 1-2)"}`; internal names in `stat_key`.
- **MAJOR 5** (`enabled=True` leaks LoL into Feed 2): §3a P2 — Feed-1 selection gates on projector presence, not `enabled`; `leagues.lol.enabled` stays `False`.
- **MAJOR 6** (TeamKillEnv × CKPM double-counts win/loss + wrong units): §4.3 — REPLACE formulation `p·team_KPW+(1−p)·team_KPL`, per-map units, shrunk to league constants; no per-minute CKPM scaling.
- **MAJOR 7** (combo latent not turnkey): §4.3 — analytic NB (`mu_sum`, `Var_sum` with ρ, `c`→`count.prob_over`) is v1; combo-MC deferred.
- **MAJOR 8** (grading join has no GameId from props side): §4.2 — the data layer resolves the specific series per (date, player) upstream and exposes the summed maps-1-2 value under the prop-type key; multi-series disambiguation + non-naive date bucketing added.
- **MINORs:** series→map inversion clamps `series_p` off {0,1} + states the iid-maps assumption (§4.1); `playAll count=2` uses a per-map/match-line passthrough, no Bo inversion (§4.1); ρ is a data-calibrated range (§4.3); `ud_sport_id="LOL"` sourced from the 2026-07-14 recon (§4.4).
- **Confirmed sound (unchanged):** the Bo3/Bo5 inversion math (verified), the conservative near-Poisson kills gate (faithful + structurally un-bypassable since `calib` fits a single scalar `c`), all transcribed constants (KPW/KPL, A/K, kill/assist shares, K, reliabilities), and the MLB-golden hermeticity.
