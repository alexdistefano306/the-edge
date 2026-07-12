# Projection Predictors — Addendum: Model Specs & Situational-Effects Catalog

*Deep-dive extension to `docs/research/2026-07-11-projection-predictors.md`. This layer adds implementable v1 mean-model specs and a vetted situational-effects catalog per sport. Every magnitude below carries its verification status; claims the adversarial pass weakened or could not reproduce are flagged inline and downgraded in the verdict. Build order is unchanged: WNBA → LoL → CS2 → Soccer → Tennis.*

---

## How situational effects enter the model

The "every time X happens, Y happens" class is where small-sample models die. Discipline, in order:

1. **Candidate** — a specific, pre-registered claim with a direction and a rough magnitude (not "X matters").
2. **Mechanism check** — is there a causal story, or only a correlation? A claim with no mechanism beyond an already-modeled Tier-1 factor (opponent strength, minutes, win probability) is presumed redundant.
3. **Pre-registered backtest vs a Tier-1-adjusted baseline** — the feature must beat the model that *already* contains opportunity, opponent, and game-state, out-of-sample. Descriptive fit on realized outcomes does not count; the test must use pre-game inputs only.
4. **Shrunk inclusion** — survivors enter with heavy shrinkage toward neutral (multipliers default to 1.0, clamped), so a noisy estimate degrades gracefully rather than swinging projections.

**Why "use every feature" hurts.** These models are fit on thin samples (13–15 WNBA teams × 44 games; 30–40 tennis matches/season). Each added feature spends degrees of freedom: variance rises faster than bias falls, so out-of-sample error grows. And catalogs like these invite multiple comparisons — enumerate 5 positions × 15 opponents and some cell always looks "hot." Most folk splits (H2H "kryptonite," night-match specialists, hot-hand streaks) are exactly this artifact.

**Where narrative belongs.** Situational and story factors that resist stable estimation — motivation, dead-rubber tanking, a lineup-news whisper, a revenge spot — are not model features. They belong in the **reasoning-skill layer at pick time**, as blind qualitative context applied *after* the model produces a calibrated line, never baked into the mean as a fitted coefficient.

---

## WNBA

### v1 mean-model spec

Architecture mirrors MLB (`mu = rate × opportunity × Π multipliers`, then `edge/lines.py` NB survival with per-prop calibrated `c`), with **minutes as the opportunity term**.

**Core assembly (per stat):**
```
mu_stat = E[minutes] · rate_stat_per_min · Π m_i         (all m_i default 1.0, clamped)
mu_pts  = 2·mu_2PM + 3·mu_3PM + mu_FTM
```
Combos / PRA / Fantasy Score are **jointly simulated on a single minutes draw** (never convolve independent marginals). PrizePicks Fantasy Score = `1·pts + 1.2·reb + 1.5·ast + 3·stl + 3·blk − 1·TO` (*confirmed on PP's NBA scoring page — no 3PM bonus, OT included; WNBA uses the identical basketball formula; a one-time in-app WNBA-board confirm before settlement-grading is still prudent*).

**Tier 1 — Expected minutes** (the single most reliable input; split-half reliability **0.978**):
```
E[min] = shrink(season-to-date mean min among played games → role prior)
         − min(3.5, 0.20 · max(0, |proj_margin| − 10))
```
`proj_margin` = pre-game Vegas spread. On starter promotion (top-rotation teammate OUT per ESPN `/injuries`), shift to the player's *starter-game* minutes distribution. Blowout slope **−0.20 min/pt above ~10** *(confirmed: independent recompute gave −0.214; observed vs-baseline bands close/mod/big/blowout ≈ +1.5/+0.7/−0.6/−3.2 min — about ⅓ of an NBA garbage-time haircut; do not import NBA values).*

**Tier 1 — Shrunk per-minute rates:**
```
rate_stat = (obs_count + prior_per_min · K_stat) / (minutes_played + K_stat)
```
League per-minute priors (minute-weighted 2023–25, *confirmed to 3–4 sig figs by independent recompute on 14,533 played player-games*): points 0.409, rebounds 0.170, assists 0.101, 3PM 0.039, steals 0.036, blocks 0.020, turnovers 0.065; average team total 82.2 pts. Shrinkage pseudo-minutes **K**: points 70, rebounds 47, assists 60, 3PM 69 (~2–3 games); use 55–70 for stl/blk/TO. Use **cumulative season-to-date** rates; if blending L5, weight season ≥ 0.80. *Note: the recency finding that season-to-date beats every recency blend (MAE 3.457 vs 65/35 → 3.487 vs pure-L5 → 3.698) is **not independently verified** and carries a look-ahead risk — if the forward test scaled rates by realized rather than projected minutes, smoother season rates would look artificially better. Audit projected-vs-realized minutes in that pipeline before hard-committing season_weight ≥ 0.80.*

**Tier 2 multipliers** (all clamped): teammate-out residual rate ×1.03/star-out capped ~1.06; game-environment `env_mult = (implied_team_total / 82.2)^α` with α≈0.8–1.0 for points, ~0.5 for reb/ast, clamped [0.85, 1.20] (do **not** add a separate raw-pace term — double-counts); opponent overall DRtg factor clamped [0.85, 1.18] (overall DRtg only — position-specific DvP refuted); shot-volume components (project FGA/3PA/FTA, then makes = attempts × shrunk %; 3PM ~ Binomial(3PA, 3P%)). Home/away folds into the Vegas total.

### Situational-effects catalog

| Effect | Claim | Mechanism | Verdict | Validation plan |
|---|---|---|---|---|
| Top-rotation teammate OUT | Regulars gain minutes/usage/counting stats | Fixed minutes+shot pool redistributes; bench promotion | **KEEP** (re-project minutes + flat ×1.03 residual, cap ~1.06) | Headline **+1.32 ppg / +2.7 min confirmed** by independent replication (+1.39 ppg / +2.89 min). **Flag:** 68/32 minutes/rate split reproduced only roughly (~75/25); the load-bearing **corr≈0.00 with departed star's usage** was **NOT re-verified** — treat "doesn't scale with star usage" as unconfirmed. Re-run 2026 with pre-registered top-2-by-minutes definition, ≥3 out / ≥5 in games per pair; test residual rate AFTER conditioning on projected minutes. |
| Blowout garbage time | Starters pulled in lopsided games | Coaches rest starters (WNBA less than NBA) | **KEEP** (key on pre-game spread) | Slope −0.20/pt **confirmed** (−0.214). Forward-test on Vegas spread, not realized margin, to confirm predictive not descriptive value; expect a gentler pre-game slope. |
| Home-court boost | Players score more at home | Crowd/officiating/rest ≈ +1.6 pts margin | **DISCARD as a player feature** (let market total carry it) | HCA **+1.64 pts, 95% CI [0.6, 2.6] confirmed** (independent recompute 1.635; the stale 2016 figure of 3.25 is discarded). Regress player residuals on home/away after the total is in — expect a null coefficient. |
| Foul trouble | Fouls → lost minutes → under | Foul-out at 6; early benching | **DISCARD as a mean feature** (dispersion only) | Foul-out rate **1.2% confirmed** (1.19%); positive fouls↔minutes correlation **confirmed** (+0.149, endogenous). **Flag:** the "−0.7 min penalty" did **not** replicate (independent recompute ~−0.25 min) — treat as soft. Not pre-game predictable; at most a live variance driver. |
| Back-to-back / rest / travel | Underperform on no rest | Fatigue — but charter flights (2024) removed travel penalty | **TEST** | Charter-flight move **confirmed** (2024, ~$25M/yr Delta program). Compute per-36 rates on 0 vs 2+ days rest from schedule gaps; pool league-wide, single test; expect ~0 after minutes/opponent adjustment. Never import NBA B2B coefficients. |
| Hot/cold streak (L5) | Ride the hot hand | Mostly regression-to-mean | **DISCARD for rate estimation** | Recency-beats-season claim is unverifiable (see spec note). Only defensible recency use is role/minutes-change detection via the minutes model (reliability 0.978). Any weight >0.20 must beat pure-season OOS first. |
| Pace-up vs fast opponent | Fast opponent inflates counting stats | More possessions | **TEST** (through the implied total only) | Include pace only via `env_mult`. Test whether a separate opponent-pace term adds OOS lift after the total — expect ~0 (double-count). |
| Defense-vs-Position (DvP) | Target exploitable positional matchups | Positionless league, 13–15 teams | **DISCARD** | Split-half reliability of team DvP splits expected low; 5 pos × 15 teams = 75-cell multiple-testing trap. Use overall DRtg. |
| Player-vs-team H2H | "Always goes over vs X" | None beyond overall opponent strength | **DISCARD** | Samples 2–4 games; must survive Bonferroni/FDR over all player-opponent cells AND beat DRtg baseline — it won't at n≤4. |
| Post-injury-return minutes cap | Minutes-capped on return → under | Load management, 1–3 games | **TEST** (apply as a minutes override, not a rate change) | **Downgraded to plausible/unvalidated** — this entry carries no measured n or effect size, unlike the data-backed entries above; do not treat as validated. Flag first 1–3 games after a multi-game absence via ESPN `/injuries`; compare minutes to baseline. |
| 2026 expansion / role churn | New teams + drafts break season-over-season rates | No prior data (Toronto/Portland); veterans redistributed | **KEEP** (calibration action, not a bet edge) | Raise shrinkage K by ~50% for first ~10 games of 2026 and all expansion-team players; recalibrate NB `c` on 2026 actuals once ~150 graded rows accrue. |
| Big-favorite → starter unders | Fade 10+ favorite's starters' overs | Same as garbage-time (expected large margin) | **KEEP** (pre-game form of blowout) | **Correction applied:** the brief's "−1 to −2 starter minutes for a 12–15pt favorite" is ~2× overstated — the brief's own −0.204 slope on 2–5 pts of excess margin gives only **−0.4 to −1.0 min**. Backtest favorite-starter realized vs minutes-adjusted projection, keyed on pre-game spread. |

### Open items

**Resolved:**
- **Home-court advantage (recent):** +1.64 pts margin, 95% CI [0.6, 2.6], home win% 53.4% (772 home games 2023–25). *Confirmed by independent recompute.* Discard 2016's 3.25.
- **Teammate-out bump size:** +1.32 ppg (68% minutes / 32% rate), +0.24 apg. Headline *confirmed*; the split and the no-scaling-with-star-usage sub-claim remain only partially verified (see catalog).
- **PP WNBA Fantasy Score:** 1/1.2/1.5/3/3/−1, no 3PM bonus, OT in. *Confirmed on PP's NBA page; no WNBA-specific scoring page is publicly fetchable — in-app confirm advised.*
- **Foul/blowout minutes patterns:** No published WNBA study exists (*confirmed*); computed directly (blowout slope, foul non-effect) — see spec/catalog.

**Still blocked (checklist):**
- [ ] Re-run teammate-out with-out split on 2026 with confirmed ESPN `/injuries` statuses to verify the **corr≈0.00-with-star-usage** sub-claim — *agent-with-web (has the mirror path + interpreter).*
- [ ] One-time confirmation of the **live WNBA PP board** scoring before settlement-grading — *needs-account (in-app).*
- [ ] Audit projected-vs-realized minutes in the recency/MAE forward test — *agent-with-web.*

---

## LoL (esports player props)

### v1 mean-model spec

Computed on Oracle's Elixir 2025+2026 complete-map data (148,970 player-map rows). The mean model is cleanly **multiplicative**: regressing player kills on team kills within role gives slope = role kill-share, intercept ≈ 0.

**Backbone:**
```
E[player_kills]   = TeamKillEnv · kshare_role
E[player_assists] = TeamKillEnv · (A/K) · ashare_role
TeamKillEnv       = p_win_map·KPW + (1−p_win_map)·KPL
```
`p_win_map` is the **per-map** win prob (not the series moneyline). **KPW = 22.2, KPL = 10.9 (ratio 2.04)** — *direction and rough magnitude confirmed; a pooled ~33 kills/game implied total is consistent with independently-pulled gol.gg averages. Treat KPW/KPL like A/K: recompute per season (2025 was 2.07 → 2026 2.04), not a fixed constant.*

2026 kill-share priors (sum 1.000): bot .286, mid .246, jng .231, top .182, sup .055. Assist-share: sup .312, jng .218, mid .171, bot .159, top .140. **A/K = 2.14 (2026)** — recompute per season; the "~7%/yr decline" rests on only two seasons, so read it as "changed ~7% between the two observed seasons," not an established trend. *Kill-share magnitudes are the researcher's own unreplicated split-half computation; no external pro dataset at comparable granularity was found to cross-check. The qualitative ordering (carries high, support low) matches well-established meta knowledge — direction credible, decimals unverified.*

**State-dependent bot share:** `kshare_bot(tk) = min(.30, .26 + .004·max(tk−10, 0))`; jungle correspondingly falls .248 → .224.

**Team kill-rate anchor (CKPM):** No market kill totals exist, so use **team-level rolling CKPM** (last ~10–15 maps, exp-decay half-life ~8 maps), split by win prob. *2026 league ordering **inverts the folk stereotype** and is confirmed by independent gol.gg spot-checks: LCS 0.78 / LEC 0.82 are the lowest majors; minor/academy regions highest (Hitpoint Masters ~1.47–1.48). Provisional — these are partial-season (Spring) figures; re-check after Summer/playoffs.*

**Player skill (shrunk share):** `kshare_player = (n·obs + K_role·prior)/(n + K_role)`, per-role K: top 29, bot 29, jng 32, mid 38, sup 66. Use **kill-SHARE** reliabilities (team-env removed: top .68, bot .66, jng .64, mid .60, sup .47), not raw.

**Kills likelihood — HETEROSCEDASTIC (flagged Tier-1-critical):** var/mean conditional on realized team kills rises 1.02 (≤7 tk) → 1.10 → 1.20 → 1.27 → 1.56 (23+). Suggested `vm(mu) = 1.0 + 0.10·max(mu−2,0)` capped 1.75. **⚠ This is the highest-stakes claim in the brief and is UNVERIFIABLE from available tooling — it rests on a single analyst's unreplicated computation over private CSVs and reverses pass-1's flat-Poisson finding. It also conditions kills on a team-kill sum that includes the player's own contribution, which can itself distort apparent dispersion. Do NOT ship the `calib.py` change on this alone; require an independent re-run or held-out split first.**

**Assists likelihood — UNDER-dispersed:** var/mean n-weighted 0.888 (support 0.45–0.88); model as `Binomial(TeamAssists, ashare)` / quasi-binomial / COM-Poisson (ν>1), **never NB**. *Magnitude unverifiable, but the direction is mechanistically sound: assist credits are a bounded partition among ≤4 teammates, structurally under-dispersed vs independent Poisson.*

**Other:** cross-map kill correlation 0.324 (map1–map2) → map1+map2-sum VIF 1.324; DFS Fantasy Points = `3·K + 2·A − 1·D + 0.02·CS + 2·[K≥10 OR A≥10]` (*DraftKings + HotStreak formula confirmed; note the cited DK bonuses come from DK Classic — DK Pick6, the actual single-player prop product, was not confirmed to use identical weights; PP/UD composite lines follow the same convention but their help pages are bot-blocked, so treat as standard-convention-needs-one-live-confirm*).

### Situational-effects catalog

| Effect | Claim | Mechanism | Verdict | Validation plan |
|---|---|---|---|---|
| Win doubles kills | Winners score ~2× a loser's kills | Objectives → gold → won skirmishes | **KEEP** | Direction/rough magnitude **confirmed** (KPW/KPL ≈ 2×). Already on 29,794 team-maps. **Flag:** apply the same per-season recompute discipline as A/K — the two data points already drift (2.07 → 2.04); do not treat as fixed. |
| Bot over-indexes in snowballs | Kills funnel to the ADC carry in blowouts | Gold funneled to primary carry; utility roles convert to assists | **KEEP** (only bot +, jng −) | kshare_bot .260 → .300; jng .248 → .224. Fit linear-in-team-kills, hold out a split, check slope sign stability; do not fit slopes for flat roles. |
| Series momentum (won map1 → win map2) | Winning previous map predicts next | Largely a skill-heterogeneity (Simpson) artifact | **DISCARD as a bet angle** | Raw corr 0.179; true within-matchup ~0.05–0.10 after skill controls. Mostly already priced as the skill gap. |
| Fearless-draft maps 2–3 hotter/wilder | Later maps: more kills, more variance | Champion-pool depletion forces higher-variance picks | **KEEP the environment bump, TEST the variance magnitude** | Fearless is real and league-wide 2025→2026 (**confirmed**). Magnitude (+2.2 kills; variance +16%/+32% map2/3) is **unverifiable** and **confounded**: map-3 games only exist in tied 1–1 series (closer matchups), which independently inflates variance. Treat +32%/×1.30 as an upper bound mixing both effects. Split by Fearless-adoption date. |
| Blue-side kill edge | Fade red-side overs | Small structural win-rate edge, assigned post-line | **DISCARD** | Kill-per-player delta ~0 after win-prob control; side unknown at line time for later maps. |
| Support assist ceiling in wins | Sup assist overs strong in wins | ~90% KP; assists ~2× in wins but bounded → soft ceiling | **KEEP the mean, model the tail as under-dispersed** | Model sup assists Binomial(team assists, ~.31). Risk is OVERPRICING sup-assist overs with an NB tail. |
| Long games → more kills | Bet kill overs when expecting a long game | CKPM already normalizes length | **DISCARD for kills** (keep length for CS only) | Regress team kills on length residual after CKPM — expect small coefficient. |
| First blood → snowball | FB team goes over | FB is post-line (unknown at line time) | **DISCARD for pre-line props** | Not actionable pre-line; even ex-post correlation with totals is modest. |
| League-pace stereotypes | "LCS/LEC are bloodbaths" → overs | Ordering has inverted; folk belief lags meta | **DISCARD** | 2026 CKPM: LCS/LEC lowest majors (**confirmed**). Use rolling team CKPM, re-estimated each split. |
| Star "pop-off" streak | Big-kill streak → due for another | Regression-to-mean around a stable share | **DISCARD** | Kill-share half-reliability 0.30–0.51; streak-weighted projection must beat exp-decay shrinkage OOS (it won't). |
| Underdog "garbage-time" kills | Aggressive losers still rack up kills | Losers get shut out (KPL 10.9) | **DISCARD** | Loss kills ~half win kills across every role; "aggressive loser" is survivorship bias. BH-FDR across ~40 teams if tested. |
| Playoff/high-stakes go under | Cautious drafts → kill unders | Plausible but confounded by team mix | **TEST** | Paired CKPM playoffs-vs-regular within the same teams/split; one pre-registered test, no per-league fishing. |

### Open items

**Resolved:**
- **Series→map win-prob inversion:** Bo3 `P = p²(3−2p)`; Bo5 `P = p³(6p²−15p+10)`. **Formulas and inversion table confirmed exactly by independent re-derivation** (the single most rigorously verifiable claim in the brief). iid inversion is an acceptable baseline; prefer a genuine per-map price (Pinnacle map-1 line) where available. *Flag: the ~0.013–0.019 bias estimate used the raw 0.18 autocorrelation; using the self-endorsed true ~0.05–0.10 would shrink it further — the practical bias is likely smaller than stated.*
- **W/L multipliers & role shares:** computed (see spec). Multiplicative mean confirmed.
- **DFS formulas:** DK/HotStreak `3/2/−1/0.02 + 2-at-10` **confirmed**.
- **Fearless variance:** environment-level bump established; magnitude confounded (see catalog).

**Still blocked (checklist):**
- [ ] **Independent replication of the heteroscedastic kill-dispersion result** (different analyst or held-out split) before any `calib.py` change ships — *agent-with-web (has the OE Drive IDs + interpreter).*
- [ ] Cross-check kill-share/assist-share priors against a second pro dataset — *agent-with-web.*
- [ ] Confirm **DK Pick6** (not just DK Classic) per-stat weights, and extract **PP/UD composite Fantasy-Score** coefficients — *needs-account (help pages bot-block 403).*
- [ ] Verify exact repo slug **`Mriganka-codes/tennis_data` vs `tennis-data`** style hyphenation before wiring the odds scraper — *agent-with-web.*

---

## CS2

### v1 mean-model spec

Architecture mirrors MLB (`mu = rate × opportunity × Π multipliers` → `edge/lines.py` NB survival with per-prop calibrated `c`), with **expected rounds as the opportunity term**. The core identity is `kills_map = KPR_adj · E[Rounds_map]`; because **no book prices rounds**, `E[Rounds]` must be modeled internally from map-win probability, and it is the dominant source of kill variance after per-round skill.

**Core assembly (single map):**
```
mu_kills_map = KPR_adj · E[Rounds_map]
KPR_adj      = KPR_base · (1 + beta_win·(W_map − 0.5)) · c_cohesion   (clamped)
mu_kills_maps12 = Σ_{m=1,2} KPR_adj,m · E[Rounds_m]
```

**Tier 1 — Player KPR baseline (recency-weighted, round-shrunk):**
```
KPR_raw  = Σ_i(w_i · kills_i) / Σ_i(w_i · rounds_i)   over last N=15–20 maps
w_i      = 0.5^(map_age_i / h)
KPR_base = (R_obs · KPR_raw + K · KPR_prior) / (R_obs + K),  R_obs = Σ_i(w_i · rounds_i)
```
Shrink in **round-space, not map-space** — kills scale with rounds, so the effective sample is weighted rounds, not maps. Half-life `h ≈ 12` maps (per-map decay λ≈0.94); shrinkage `K ≈ 150–250` rounds (~7–11 maps of prior; use the high end for volatile/AWP roles). *KPR magnitudes confirmed: league median ~0.68–0.70 — HLTV's own published Rating documentation puts the average KPR at **0.679**, squarely inside range. Role bands (stars ~0.75–0.82, entries ~0.72–0.80, primary AWP ~0.62–0.70, IGL/support ~0.58–0.66) are consistent with reported pro ranges but were not each independently reproduced — treat the ordering as solid, the decimals as priors.* Priors: 0.68 rifler / 0.63 AWP / 0.60 IGL.

**Tier 1 — Expected rounds per map `E[Rounds_map]`.** Round structure is **confirmed**: race-to-13 (MR12, max 12 rounds/half) with MR3 overtime (3 rounds/side, first-to-4 wins the OT block, chainable at 3–3) — multiple independent sources agree, and the simulation assumes exactly this. Round count is driven by the favorite's map-win probability `W`. Use the **simulated lookup table as the source of truth** (real Python, race-to-13 MR12 + MR3 chainable OT, 60k maps/point, seed 7):

```
 p_round   W_map    E[R]    SD[R]   P(OT)
  0.50     0.500    23.13   4.85    16.2%
  0.55    ~0.70    ~22.0     —       —
  0.60     0.852    21.56   4.44    10%
  0.65    ~0.94    ~20.1     —       —
  0.70     0.985    18.6      —      <2%
```
Realistic pro per-round `p` rarely exceeds 0.60, so usable `W ≈ 0.50–0.88` and `E[R]` realistically lives in **~21–23.5** for maps that get picked. **⚠ Do NOT use the brief's proposed closed forms `E[R] = 24.7 − 12.9·|W−0.5|` and `SD[R] = 5.52 − 5.07·|W−0.5|` — the adversarial pass REFUTED them as an arithmetic error.** A formula `y = a − b·|x−c|` must equal its intercept `a` exactly at the vertex, but at `W=0.5` the intercepts (24.7, 5.52) miss the simulation's own values (23.13, 4.85) by 1.57 rounds (6.8%) and 0.67 (14%); the mid-range point (`W=0.852`: formula 20.16/3.74 vs sim 21.56/4.44) is off in the opposite direction, so it is a badly-fit line, not a constant offset. Interpolate the lookup table or refit before production. *Caveat carried forward: independent-Bernoulli understates SD because economy snowball makes round outcomes positively autocorrelated — inflate modeled SD ~15–20% (to ~5.5–6) pending an empirical fit.* For maps-1-2 props use each map's own `W`; if only the match line is known, apply it to both maps (pass-1 refuted veto-based per-map totals modeling).

**Tier 1 — Kill-count variance (drives NB dispersion).** Law of total variance:
```
Var(kills_map) = E[R]·sigma2_perround  +  KPR_base^2 · Var(R)
r_disp = mu^2 / (Var − mu),   then dispersion-calibrate against realized props (edge/calib.py)
```
First term = round-level scoring noise; second = uncertainty in how many rounds are played. At an even map (`E[R]=23.1`, `Var(R)≈23.5`, `KPR=0.70`): rounds term `0.49·23.5=11.5`, per-round term `23.1·0.9=20.8`, total ≈32.3 → rounds share ≈36%. *This ~36% figure was **weakened** as a cross-validation: `sigma2_perround=0.9` is a hand-picked input from a self-stated 0.8–1.0 plausible range, and sweeping that range alone moves the share from ~33% to ~38% — a band that already brackets pass-1's "~30%." The two numbers are consistent-by-construction, not two independently-derived figures agreeing. State it as "rounds are a material (roughly one-third) share of kill variance," not as a validated cross-check.* Feed `mu` and `Var` into the same NB-survival + calibrated-`c` pipeline as MLB (`edge/lines.py`); expect kill dispersion to land richer than MLB TB — start the `r_disp` search near `mu`.

**Headshot / HS-kills props — binomial thinning:**
```
E[HS]   = mu_k · hs_share
Var(HS) = hs_share^2 · Var(kills) + mu_k · hs_share·(1 − hs_share)
```
`hs_share` is a persistent per-player rate, beta-binomial shrunk to a role prior (strength ~200–400 kills). *Direction confirmed in pass-1 (HS-share is persistent; AWPers ~25–42% vs riflers ~50%+); the specific bands (riflers/entry ~0.48–0.58, spray-heavy ~0.55–0.62, primary AWP ~0.25–0.42) are priors, not independently reproduced this pass.* The **AWP flag is the single biggest `hs_share` discriminator**.

**Series format + OT + maps-1-2 aggregation.** OT rounds **are included** in each map's `R`, so `E[R]` already carries the OT tail; use the NB (asymmetric) right tail, not a normal, because MR3-to-4 chainable OT stacks mass at `R≥25`. *Underdog rule confirmed (via two convergent cached snippets; live page 403s): "overtime stats in the maps … DO count toward a player's projection," plus partial-series grading and forfeit→void. "Maps 1-2 Kills" is a confirmed live market — PrizePicksGG posted exact lines (e.g. "oskar 33 → 26.5 Maps 1-2 Kills"). Do NOT model map 3 for maps-1-2 totals.* **P(OT) magnitude is flagged high-uncertainty:** the simulated `~16% at even / ~10% at W=0.85 / <2% at W≥0.97` has **no backtest** against realized OT rates, and external evidence conflicts by roughly an order of magnitude (one thin ~1–2%-of-maps write-up vs bookmaker "Yes OT" odds implying ~6–17%/map). Include an OT tail in the NB — but treat the specific decimals as unvalidated simulation output pending a real backtest.

**Map-win-probability tilt (WITHIN-player KPR):** `KPR_adj = KPR_base·(1 + beta_win·(W_map − 0.5))`, `beta_win ≈ 0.15–0.25`. **The load-bearing insight: as `W` rises, `KPR_adj` goes UP while `E[R]` goes DOWN, and for total kills these partially offset** — so being a big favorite is roughly kill-neutral for the *mean* (it mainly cuts variance). Never use the raw winner/loser KPR gap (~+0.164, ~+28%) as the multiplier — it is ~3–4× too large because good players are selected onto winning teams. *Pass-1 flagged the selection confound; `beta_win` must be estimated by a player fixed-effects regression of map KPR on the win indicator — not yet run, so `0.15–0.25` is a placeholder range.*

**Role (cold-start prior only), stand-in / cohesion gating:** Role is a PRIOR on `(KPR_prior, hs_share_prior, dispersion)`, weight `K/(R_obs+K)` → ~0 once a player has ≥8–10 recent maps; its live use is the AWP flag (low `hs_share`, tighter ceiling) and IGL flag (lower KPR). Stand-in gating: hard-shrink the stand-in's own KPR (`K≈400`), apply team-cohesion `c_cohesion ≈ 0.93–0.97`, widen dispersion (+15–25% variance), small positive tilt to your fraggers if the *opponent* has a stand-in. **⚠ The roster data path is UNVERIFIABLE this pass:** the claim that bo3.gg's per-match payload lists all 5 players/team/map (free stand-in detection) and that its `role` field is NULL is **carried forward from pass-1, not independently re-confirmed** — no public bo3.gg schema was retrievable. Spot-check a live bo3.gg match JSON before depending on it for production stand-in detection or role inference.

### Situational-effects catalog

| Effect | Claim | Mechanism | Verdict | Validation plan |
|---|---|---|---|---|
| dog-plays-more-rounds | Bet the underdog's fragger OVER — losing teams play more rounds | Both teams play equal `R` in a given map; the real channel is that *close* maps have ~2–3 more rounds than blowouts | **DISCARD as a dog-specific signal** (the closeness→+rounds lift is already carried by `E[R]` for *both* players) | #1 folk-split to debunk. Regress player map kills on `E[R]` with player-FE + a dog dummy; test whether the dummy survives after `E[R]` and `KPR_base`. Expect it to vanish. ~400+ player-maps/cell. |
| anti-eco farming vs weak teams | Star entries massively OVER vs much weaker opponents | Real: skill mismatch → one-sided rounds → winning side farms under-equipped opponents; offsets the fewer-rounds effect | **TEST** (direction-backed only; magnitude **downgraded**) | *Verifier weakened this: the "+5–12% KPR" is the author's unvalidated estimate — the rating-gap×role FE regression is described as not-yet-run.* Run it (player-FE, within-player KPR deltas), require the interaction to survive BH within the pre-registered family; ~300 entry-favorite maps. |
| AWPer-in-blowout under | Fade AWPers when their team is a heavy favorite | Triple hit: lower base KPR + fewer rounds + no anti-eco offset (teammates clear) | **TEST** (direction-backed only; magnitude **downgraded**) | *Verifier weakened this: "−8 to −12%" is an unvalidated estimate from the same not-yet-run regression.* Compare AWP vs entry within the same favorite-side maps (same `R`) to isolate role from rounds; ~200–300 AWP favorite-maps; correct jointly with anti-eco as one role×matchup family. |
| overtime = overs | Games that go to OT smash overs | True but ex-post; the only ex-ante form is "near-even maps fatten the right tail via OT mass" | **KEEP as a modeling requirement, NOT a bet signal** (P(OT) magnitude unvalidated) | Not a split — the NB tail must carry OT mass. *P(OT) decimals (16.2% even, 10% at W=0.85) are unvalidated sim output; external data conflicts by ~an order of magnitude.* Validate realized over-rate on near-even maps vs model in backtest; do not ship the decimals as a parameter. |
| star saves gun when losing | Stars disengage/save in clearly-lost rounds, capping kills | Mild real: economy management shades losing-side KPR beyond the rounds effect | **TEST** (low priority; likely subsumed by `beta_win`) | Check whether losing-side KPR falls faster than `beta_win` predicts at large deficits (nonlinearity); fit a piecewise/quadratic win term. Modest incremental value. |
| opponent stand-in → inflated kills | Fraggers OVER vs a team with a stand-in | Real, but overlaps anti-eco/rating-gap: weaker opponent → more one-sided rounds (and raises your `W`, rounds-down offset) | **TEST** (fold into opponent strength; likely subsumed) | Test whether a stand-in dummy adds anything beyond the opponent-KPR drop it already causes. Expect subsumed. Limited n (minority of matches). |
| LAN vs online inflation | Player X frags more on LAN / chokes online | None robust after opponent-quality + event-tier controls (LAN fields are stronger, confounding any "boost") | **DISCARD** | Player-FE regression with opponent-KPR + tier FE; test LAN indicator. Expect null; BH-correct any residual across the roster. |
| bo3 decider is low-scoring/coinflip | Fade totals on map 3 | Backwards — a decider means evenly-matched teams → *closer* map → *more* rounds | **DISCARD** (if anything +1–2 rounds) | Compare `E[R]`/mean kills on map-3 vs map-1 within the same matchups. Note maps-1-2 props exclude map 3 anyway. |
| previous-map carryover / hot hand | Popped off on map 1 → continues on map 2 | None; map-to-map KPR autocorrelation ~0 once you condition on `KPR_base` | **DISCARD** | Regress map-2 KPR residual on map-1 residual (player-FE). Expect ~0. Large n. Classic data-dredge trap — report the null. |
| map-pool / veto specialization | Players OVER on their comfort/pick map | Comfort raises team `W` (already modeled); residual per-map/player splits shrink hard | **DISCARD** | Split-half reliability of per-map/player KPR deviations; expect low → shrink. Do NOT add per-map-per-player features (combinatorial multiple-testing). |
| fatigue in back-to-back maps | Players fade in map 2/3 | None identified at pro level after win/loss control | **DISCARD** | Regress KPR residual on map-index within series (player-FE). Expect null. Cheap; report and drop. |
| home region / crowd | Home-region players frag more | None robust; confounds with event tier + opponent travel | **DISCARD** | Home-region indicator in player-FE regression with tier controls. Canonical false-positive generator; BH-correct if tested. |

### Open items

**Resolved:**
- **Does Underdog carry CS2?** Yes — it is a live product. Its esports Pick'em scoring help page covers "CS and Valorant," and RotoWire lists live Underdog CS2 picks. Pass-1's empty payload (0 esports on 2026-07-11) is best explained as a no-slate/geo/no-live-tournament artifact, not absence — coverage is event-gated. *Action: re-poll during an active CS2 slate (evening ET, tournament live) before concluding availability.*
- **OT grading for maps-1-2 props?** Underdog: **OFFICIAL and explicit** — OT stats count toward map projections (confirmed via two convergent cached snippets; the live help page 403s automated fetch). PrizePicks: OT-counts is **community-confirmed only** — and the pass-1 framing "official PP esports rules page returned 403" was **weakened**: the general PP rules page loads fine (200) but contains *no esports/CS2/OT content at all*, and no PP esports OT-rules page could be found. State it as "**no public PP esports OT-rules page appears to exist**" (worse than "blocked") — treat PP OT-counts as true in the model but flag "confirm in-app T&C at bet time."
- **"Maps 1-2 Kills" a real market?** Confirmed — PrizePicksGG posted exact lines ("oskar 33 → 26.5 Maps 1-2 Kills"), verbatim match.
- **Expected-rounds model.** Delivered as a simulated lookup table (see spec); the proposed closed-form fits were **refuted** for failing to reproduce the sim's own vertex values — use the table/refit.
- **Roster/lineup path.** Split: live lineup + stand-in detection from the bo3.gg per-match payload (claimed free, but **unverified** — spot-check needed); static role labels only from a slow cached Liquipedia crawl. *Licensing blocker confirmed:* Liquipedia LPDB free tier is **60 req/hr AND restricted to non-commercial/educational/open-source** — a betting model is commercial, so v1 should **avoid LPDB entirely** and infer AWP/IGL heuristically (AWP if `hs_share<0.42` + weapon usage; IGL from public roster notes).

**Still blocked (checklist):**
- [ ] Spot-check a live bo3.gg match JSON to confirm the per-match 5-man roster payload and NULL `role` field before relying on it for stand-in detection/role inference — *agent-with-web.*
- [ ] Run the anti-eco-farming and AWPer-in-blowout FE regressions (rating-gap × role, within-player KPR deltas, BH-corrected) to replace the placeholder magnitudes with measured ones — *agent-with-web.*
- [ ] Backtest realized OT rates by map-win-probability bucket against the simulated P(OT) before treating any P(OT) decimal as a parameter — *agent-with-web.*
- [ ] Refit `E[R]`/`SD[R]` (or interpolate the lookup table) and add the ~15–20% SD inflation for economy autocorrelation, then dispersion-calibrate kill `c` on realized props via `edge/calib.py` — *agent-with-web.*
- [ ] First-party (in-app) confirmation of PrizePicks CS2 overtime grading, since no public PP esports rules page exists — *needs-account.*
- [ ] First-party confirmation of the Underdog OT-counts rule (help page 403s automated fetch; currently cached-snippet-only) — *needs-account / needs-local-browser.*

**Changes to pass-1 conclusions (CS2):**

1. **Being a heavy map favorite is roughly kill-NEUTRAL for the mean, not positive.** Rising within-player KPR (win-tilt + anti-eco farming) is offset by falling round count; favoritism reduces *variance*, not the mean. This warns directly against naive "favorite star = over" bets and reframes rounds as a variance driver rather than a mean lever.
2. **AWP and entry roles respond OPPOSITELY to favoritism** — favorite entries can be net OVER (anti-eco offsets fewer rounds) while favorite AWPs are net UNDER (no offset + lower base KPR + fewer rounds). Model role×matchup explicitly rather than shrinking it away — but note both magnitudes are now **direction-backed only** (the supporting regressions are not yet run), a downgrade from the brief's "mechanism-backed" framing.
3. **Underdog DOES carry CS2** — pass-1's empty payload was a slate/geo artifact, not absence. Coverage is intermittent and event-gated; re-poll during a live slate.
4. **The rounds-share of kill variance does NOT independently cross-validate pass-1's ~30%.** The ~36% figure is consistent-by-construction (its `sigma2_perround` input was hand-picked from a range that spans 33–38%), so the two numbers are not independent confirmations. The qualitative conclusion — rounds are roughly one-third of kill variance and must be modeled — stands; the "cross-validation" claim is withdrawn.
5. **Liquipedia LPDB is a commercial-licensing blocker** (non-commercial/educational/open-source only, 60 req/hr) — v1 should avoid it and infer role heuristically, using the bo3.gg payload (pending the schema spot-check) for live lineup/stand-in detection.

---

## Soccer (club + international)

### v1 mean-model spec

Same repo idiom as MLB (`mu = rate × opportunity × clamped multipliers` → count survival with `c` via `edge/lines.py`), with **one structural change: opportunity is a bimodal START/SUB minutes MIXTURE**, so every count prop is a compound over that latent distribution and `P(over)` must marginalize the mixture rather than plug a point estimate.

**Minutes mixture (the structural departure):**
```
P(minutes) = p_start · f_start(m) + (1−p_start) · p_cameo · f_sub(m)
```
Discretize starters as {90:w1, 70:w2 (rotation/early hook), 30:w3 (early red/injury)}, sub ≈ {20:1}. Then `mu(m) = per90_rate · (m/90) · Π mults`; `P(over L) = Σ_bucket P(bucket)·count_survival(⌊L⌋, mu(m_bucket), c)`. Rotation-prone starter weights ≈ .62/.28/.10; nailed starter ≈ .85/.12/.03. Combos/Fantasy Score: draw `m` then draw correlated components (Monte Carlo). Re-run at lineup release (~60–75 min pre-KO); Underdog **voids** the projection if the player does not start.

**Start-probability model** (logistic on rolling start rate, rest days, congestion flag, prior full-90, rotation index, cup-vs-league, lineup-news flag). *Feasibility anchor confirmed:* Springer SN Comp Sci 2025 (Baadi et al.) — SVM/MNB >79% accuracy, XGBoost 81% precision over 51,738 subs / 9,074 games — though this is a substitution-decision model, not a transplantable start table.

**Rate model:** recency-weighted per-90 (EWMA half-life ~5 matches) shrunk to a positional/role baseline (`PSEUDO_APP ≈ 8–10 full-90 equivalents`), using **observed role**, not the app position tag. Positional shot baselines (per-90 priors, re-fit per league): forward 2.5–3.5, AM/winger 1.5–2.5, CM 0.8–1.5, FB 0.4–0.9, CB 0.3–0.6. Passes-attempted run ~10–20% above the "completed" figures in pass-1's source.

**Game-state scaler** (SHOTS/SOT/PASSES/TACKLES only — **not** goals/assists): from devigged market supremacy, `shot_volume_mult = clamp(exp(−k_gs·supremacy), 0.85, 1.15)`, k_gs ≈ 0.12–0.18. *Anchor confirmed: Syzygy "Game States II" — leading teams take ~5.1 fewer shots/90 while xG moves only ~0.2/90.* Passes move opposite for the favorite; tackles scale with expected possession deficit. Cap the combined possession+odds pass multiplier at ~1.25 (they are collinear).

**Component & duty terms:** `mu_SOT = mu_shots · shrunk_sot_rate` (league ~0.33–0.35); set-piece/penalty duty as an additive ceiling term (pen conversion **0.76 Understat** confirmed; *0.79 Opta unconfirmed*; awarded pen = +1 shot & +1 SOT); Goals via `Binomial(shots, shrunk_conversion)` (*ASA: binomial-on-shots beat Poisson by ~23% avg error — confirmed, though the source is a single 2014 blog post, not a replicated literature*); GK Saves = `opp_SOT_proj − opp_goals_proj`, NB with `c_saves ≈ 1.2–1.35`. Opponent PPDA/block-depth and home/away enter as small clamped multipliers (*COVID empty-stadium natural experiment confirms team-level home edge ≈ +1.3 shots / +0.4 SOT / +0.7 corners → ~3–5% per-attacker; keep small, do not stack on a full odds feature*).

**Dispersion:** `edge.lines._count_survival` (Poisson if c≤1, NB with `r = mu/(c²−1)` if c>1). **Because most soccer shot overdispersion IS the start/sub mixture**, compound the mixture explicitly and keep within-start `c` near Poisson (~1.1–1.2) rather than fitting one large marginal `c` — fitting both double-counts. Prior `c`: shots 1.25–1.40 marginal / ~1.05–1.15 conditional on a full start; SOT 1.10–1.20; tackles 1.10–1.25; saves 1.20–1.35; goals c=1.0. *Fresh empirical fit was blocked — Understat now serves an anti-bot stripped page from this environment (**confirmed** by live re-fetch; the "Py3.14 rejects the cert chain" sub-claim is unverified). Calibrate via `REALIZED['soccer']` extractors on ESPN `totalShots`.*

### Situational-effects catalog

| Effect | Claim | Mechanism | Verdict | Validation plan |
|---|---|---|---|---|
| Fixture congestion | "Twice in a week → star's output drops" | **Managerial rotation, not rate degradation** | **KEEP as a minutes effect only** | Congestion-does-not-degrade-technical-output is **weakened**: PMC7846542's only *pooled* effect was total distance (Hedge's g=0.12, p=.13, near-null); "technical unchanged" and the "7–14% high-intensity drop" are single-study narrative findings, and the review noted tactical performance *was* hurt in one study. Route congestion through `p_start`/early-hook; test a NULL per-90-rate coefficient. |
| Referee assignment | "Ref X gives loads of cards" | Real between-ref booking-threshold variation | **KEEP (cards/fouls only; heavy shrinkage)** | Random-effects: cards ~ referee_RE + context; shrink each ref hard (few matches/season). Report the variance component, not per-ref point estimates. Fantasy-foul input only in v1. |
| Home/away shot & SOT volume | Home players shoot more | Crowd/familiarity, isolated by COVID experiment | **KEEP (tiny, attackers only)** | Team-level +1.3 shots / +0.4 SOT / +0.7 corners **confirmed**. MUST include the odds term or you re-discover favorite status; keep the residual coefficient tiny. |
| Trailing/underdog shoots more | Behind → pile on shots | Chasing raises volume, not quality | **KEEP (basis of the game-state scaler)** | 5.1 fewer shots/90 for leaders, xG +0.2 **confirmed**. Fit on game-state-adjusted history so past script luck isn't baked in. |
| Red-card shock | "Changes everything" | Discrete personnel/game-state shock | **KEEP as a dispersion driver, not a mean feature** | Not pre-match predictable. **Flag:** base rate "1 per 4–5 matches" is **weakened** — modern PL ~1 per 7 and league-dependent; do not state as one universal constant. Fold into the calibrated `c`/left tail. |
| Returning-from-injury cap | "Only plays 60, first game back" | Reintegration minutes cap | **KEEP (Tier-1 minutes input)** | Flag from injury news; validate realized minutes vs the flag; apply as a `p_start`/minutes-cap input, not an "edge." |
| Set-piece/penalty duty change | Backup taker inherits the ceiling | Dead-ball duty → shots/SOT/goals | **KEEP (gate at lineup time)** | Duty from setpiecetakers.com/RotoWire. PL dead-ball goal share 20.6% (2024-25) → ~25% (2025-26) **confirmed**. Takers get rested — never carry a stale flag. |
| Weather (rain/wind) | Fewer shots, more long balls | Plausible but confounded with importance/style | **TEST** | Pre-register ONE hypothesis (wind → fewer SOT); require it to clear Bonferroni over the weather-prop grid — expect it to fail. |
| Post-international-break fatigue | Returnees underperform next club match | Overlaps congestion (rotation, not rate) | **TEST** | Flag int'l appearances; test minutes (<0) and rate (~0) separately; control for congestion so you don't relabel the same effect twice. |
| Player-vs-opponent H2H | "Owns this opponent" | None beyond opponent style already modeled | **DISCARD** | OOS: prior residual vs next-meeting residual ≈ 0; ≤10 games/pair; canonical data-dredge. |
| Recent hot/cold streak | "Scored in 4 straight" | Nothing beyond the EWMA blend; finishing variance | **DISCARD** | Orthogonalize a streak dummy against the EWMA; test incremental log-loss — expect ~0. |
| Promoted-team early-season inflation | "Racking up shots — back him" | Schedule-strength + small-sample artifact | **DISCARD raw; the shrink() floor already handles it** | Opponent-adjust and shrink hard early; check opponent-adjusted early residuals don't predict later output. |
| Derby / high-stakes | "More cards, cagier lower-shot games" | Aggression up (real); caginess weak/confounded | **KEEP cards, TEST shot-suppression** | Tag derbies; test cards and shots with referee+odds controls; cards likely survive, shot-suppression unproven until it clears the controls. |

### Open items

**Resolved:**
- **Underdog Tackles = ATTEMPTED** (won+lost; tackled player must be in controlled possession), matching PrizePicks. *Confirmed via two convergent cached snippets of Underdog help art. 11006231; the live page 403s automated fetch — worth one more first-party confirmation before hard-coding grading logic.*
- **Extra-time grading — DANGEROUS per-app divergence (confirmed):** PrizePicks counts ET stats toward player projections (verbatim, except Goals Allowed; shootouts never count); Underdog grades Pick'em on 90+stoppage and **excludes ET** (ET only in "To Advance" match markets). The same player in a cup tie reaching ET is graded differently across apps — encode grading as (app, competition-stage)-keyed, and inflate PP (not UD) shot/SOT/count projections for likely-ET knockouts.
- **DFS "O/U 1.5 shots" = sportsbook "2+ shots"** (both = P(X≥2)); O/U 2.5 = 3+. A devigged book 2+/3+ price is the fair DFS probability with **no distribution model** — the NB line-gap machinery is only needed for a genuine line mismatch (DFS 1.5 vs book-only 3+). Makes shots/SOT the highest-confidence v1 target on days books post those markets.
- **Minutes modeling:** established supervised problem (Springer 2025). Data a lineup model needs: rolling starts/minutes, fixture calendar, manager rotation history, a late lineup-news feed — **not** physiological data.

**Still blocked (checklist):**
- [ ] Fresh player-shot dispersion fit (`var/mean`) — blocked by Understat anti-bot (**confirmed local-only**); needs the residential **Camoufox** pattern, then `edge.calib.fit_dispersion` on ESPN actuals — *needs-local-browser.*
- [ ] First-party confirmation of the Underdog Tackles rule (help pages 403 automated fetch) — *needs-account / needs-local-browser.*
- [ ] Confirm the **0.79 Opta** penalty-conversion figure (only 0.76 Understat is primary-sourced) — *agent-with-web.*
- [ ] Verify PP's exact numeric "remaining games scheduled" phantom-count on a live retirement — *needs-account.*

---

## Tennis (ATP/WTA)

### v1 mean-model spec

Same repo idiom as MLB (`mu = rate × opportunity × clamped multipliers` → count survival with `c` via `edge/lines.py`), but the mean is not assembled additively from per-unit rates — it is **generated by a point→game→set→match Markov engine run as a Monte Carlo**, anchored to the devigged market and Elo. The one input the whole stack rests on is each player's opponent-adjusted serve-points-won probability. **Build ATP and WTA as separate models** (different tour means, different serve-stat coverage); never pool.

**Core input — opponent-adjusted serve points-won (Barnett-Clarke 2005):**
```
fij = ft + (fi − fav) − (gj − gav)      # P(i wins a point on serve vs j)
```
`fi` = player i serve-points-won skill, `gj` = player j return-points-won skill, `fav/gav` = tour averages, `ft` = tournament/surface serve term. Since `gav = 1 − fav`, this collapses to `fij = fi − (gj − gav) + (ft − fav)`. **The opponent adjustment is additive on the points-won scale** — each server is docked by how far the returner's skill exceeds field average, plus a surface/tournament shift. Clamp `fij ∈ [0.35, 0.85]`. *Formula confirmed verbatim against the Barnett & Clarke 2005 IMA paper by the adversarial pass.* Parameters: ATP `fav ≈ 0.62`, `gav ≈ 0.38` (*`fav≈0.62` and the individual spread — Raonic ~0.75, Coria ~0.65 — confirmed against Ingram's blog; `gav=0.38` and "elite returners win ~50%" could NOT be located in the fetched source and rest only on the `gav=1−fav` identity*); WTA `fav ≈ 0.55–0.57` (**compute on the recovered mirror — do not assume; WTA hold rates are structurally lower**). Plausible player SD: serve ~0.035–0.045, return ~0.030–0.040 (*Ingram-derived, approximate*).

**Shrinkage — empirical-Bayes on serve% and return% (done separately):**
```
f_i_hat = k_i·f_i_raw + (1−k_i)·f_target
k_i     = sigma_pop^2 / (sigma_pop^2 + sigma_sample_i^2)
sigma_sample_i^2 = p(1−p)/n_eff_i          # binomial SE on effective service points
```
where `f_target` is the surface tour mean (or the seed below for thin data). **The headline "~500–600 service points / 8–9 matches for 80% reliability" is illustrative, NOT a pinned constant** — the arithmetic is internally correct (`k = 0.0016/(0.0016+0.00337) ≈ 0.32` after one match; `k=0.8 → n≈590`), but *its load-bearing input `sigma_pop(serve)≈0.04` is an unsourced guess (self-labelled "MY COMPUTATION"), which the verifier downgraded to weakened.* **Action: re-estimate `sigma_pop` per tour and per surface as the between-player variance of true serve skill on the mirror's populated `w_svpt`/`w_1stWon`/`w_2ndWon` columns before trusting any reliability threshold.** WTA needs *more* matches for the same reliability because serve-stat coverage is sparser outside main-tour draws.

**Cold-start seed (surface-relevant service points < ~150):** replace the flat mean in the shrinkage target with a rank/Elo→skill regression:
```
f_seed = f_av + b_f·(logElo_i − logElo_median)     # + optional height/hand priors
```
Fit `b_f`, `b_g` by OLS on the mirror (`ht`, `hand`, `rank`, `rank_points` columns present). *Coefficients unfitted — magnitudes (`b_f ~ +0.01–0.02` serve-% per Elo decile; height ~+0.3–0.5pp per 5cm over 185cm) are qualitative priors to compute, not measured.* This is the **only** robust path for WTA qualifiers/ITF graduates with missing serve counts.

**Point→game→set→match engine (emits hold prob, win prob, AND the full games distribution):**
```
D(p) = p^2 / (p^2 + q^2)                                  # q = 1−p, from deuce
G(p) = p^4 + 4p^4·q + 10p^4·q^2 + 20p^3·q^3·D(p)          # P(hold)
```
Build a set as a DP over `(games_i, games_j)` with alternating server (each game won w.p. `G(p_server)`); at 6–6 play a 7-point win-by-2 tiebreak DP; match = best-of-3 (bo5 slams) DP over set states. For the **games projection**, run the full match as Monte Carlo (~20–50k sims) to emit the whole distribution of total games and each player's games-won — not just the mean — so the engine natively produces the dispersion the NB layer would otherwise estimate.

**⚠ The hold-probability worked example in the brief is wrong and must be corrected before wiring the engine.** The brief claims "`fij≈0.62 → G≈0.80`", but *`G(0.62) = 0.776` by the brief's own formula above — a 2–3pp overstatement (verifier CONFIRMED the recompute).* Worse, real ATP tour hold rates run **~81% (top-100) to ~86% (top-10)**, so 0.80 sits near reality but is a *different quantity* than `G(0.62)`. **The i.i.d.-point model systematically under-produces holds vs empirical tour rates; reconcile that gap (a serve-point-correlation / pressure-point correction, or an empirical hold calibration) BEFORE feeding `G(p)` into the Markov engine** — using an uncorrected value shifts every downstream win-prob and total-games output. Feed the MC games distribution directly into `edge/lines.py`; keep the neg-binomial line-gap translation only as the thin-data fallback.

**Match-length structure:** E[total games] bo3 ATP ≈ 22–23, **bimodal** (2-set finishes cluster ~18–20, 3-set ~28–32); WTA higher variance (more breaks). *Bimodality is a mechanical property of set-count, not an estimated effect — a unimodal count model on total games is structurally wrong; the MC engine captures it for free.*

**Market-anchored, surface-blended Elo (win-prob prior + sanity anchor):**
```
Elo_blend = alpha·Elo_surface + (1−alpha)·Elo_overall
p_elo     = 1 / (1 + 10^((EloB − EloA)/400))
p_market  = q_A/(q_A+q_B),  q = 1/decimal_odds            # proportional two-way devig
logit(p)  = w_m·logit(p_market) + w_e·logit(p_elo) + w_bc·logit(p_bc)
```
Start `alpha ≈ 0.5–0.7`, `w_m≈0.55 / w_e≈0.25 / w_bc≈0.20`, K-factor ~25–32. **But make `w_m` adaptive by ranking tier, do NOT hard-code a dominant fixed market weight.** *The 72% (bookmaker consensus) vs 70% (Elo) figure from Kovalchik 2016 is accurately quoted but was downgraded to weakened: it is one specific BCM vs one specific Elo, and the same literature reports FiveThirtyEight's Elo reaching ~75% for top-ranked players (matching/beating books), with all methods collapsing to ~59–64% for low-ranked players.* So: lean market for lower-ranked/data-thin matches; allow Elo/point-model more weight for top players. Treat `>4–5%` model-vs-market divergence as a **flag**, not automatically a bet — but the threshold itself should widen for top-tier matchups where the model has genuine signal.

**Surface-adjusted ace projection (Aces prop, ATP only):**
```
lambda_ace_ij = svpt_expected_i · a_i · (rr_j / rr_av) · surf_mult_s
```
Poisson (NB if overdispersed); aces interact **multiplicatively** with surface and opponent return. `surf_mult` vs hard=1.00: clay ~0.75–0.85, grass ~1.20–1.30, fast indoor ~1.10–1.20; baseline `a_i` ~0.05 (baseliner) to ~0.20 (Isner/Raonic tier) of service points; `svpt_expected` ~70–95 bo3. *Multipliers approximate — recompute `a_i`/`surf_mult` on the mirror's `w_ace`/`w_svpt` (present both tours). **No WTA ace-rate surface report exists** — WTA ace multipliers must be computed, not borrowed.* NB dispersion via the existing `calibrate-dispersion` pipeline.

**Surface-gated recency + fatigue:** weight past matches `w = surface_kernel · exp(−ln2·days_ago/H)` (`surface_kernel`: 1.0 same surface, ~0.5–0.6 hard↔grass, ~0.3 hard↔clay, ~0.2 clay↔grass; skill half-life `H≈365d`, form overlay ~120–180d), and compute effective sample `n_eff = (Σw)^2/Σw^2` to feed the shrinkage `k`. *Kernel values approximate — the cross-surface serve% correlation is directly computable on the mirror.* Fatigue is a small, conditional serve penalty: `delta_fatigue = c1·1[prev_minutes>180 AND rest<2d] + c2·(sets_last_7d)`, `c1 ≈ 0.005–0.010` (~0.5–1.0pp), `c2` negligible outside slams. *Deliberately bounded small (pass-1 flagged fatigue as small); over-fitting fatigue is a classic trap.*

### Situational-effects catalog

| Effect | Claim | Mechanism | Verdict | Validation plan |
|---|---|---|---|---|
| PrizePicks retirement games-credit | On mid-match retirement PP credits the winner ALL remaining scheduled games; games OVERs on a heavy favorite gain phantom value, UNDERs are exposed | Rules-guaranteed settlement asymmetry, not statistical — PP has no tennis Reboots; Underdog voids undetermined markets | **KEEP** (EV-layer adjustment, not a predictive feature — no multiple-testing risk) | *PP rule and UD void-rule both CONFIRMED by verifier.* **Correction: use retirement base rate ~3–5%, NOT the brief's 4–7%** (literature ~3.3% large ATP sample → ~5.5% Slam peak) — this rate is the direct EV multiplier, so the overstatement inflates the edge. EV shift ≈ `P(retire) × (credited − live-at-stoppage games)` on the OVER side. Estimate `P(retire)` by tour/surface/round/heat from the mirror's `RET`/`W/O` score fields; simulate settlement per app. **Flag when implementing: PP's own language calls a mid-match retirement a "walkover," conflicting with standard usage** (a walkover never starts) — cross-check against PP's other walkover rules. PP's exact phantom-game count is not in public docs — verify live. |
| Two big servers → tiebreak skew | Two high-hold players produce more tiebreaks and higher total games than an additive model implies | Structural: total games is a nonlinear function of both hold probs; both holding easily forces 6–6 | **KEEP** (captured automatically by the MC engine — the *only* mechanism-backed-in-the-strong-sense entry besides the PP rule) | Simulate; validate the simulated total-games distribution and tiebreak-set frequency vs realized in high-hold matchups on the mirror. A naive additive games model underestimates this. |
| Surface transition (clay↔grass swing) | First 1–2 matches on a new surface underperform, esp. the sharp clay→grass jump | Movement/footing/timing are surface-specific; short grass season = few reps | **TEST** (mostly already absorbed by surface-gated recency) | *Direction is plausible but the brief supplies zero citation or measured magnitude — "mechanism-backed" here means direction-plausible, NOT magnitude-validated.* Regress residual (actual − model) on a transition flag, controlling for surface Elo; must survive adjustment for surface-specific serve% or it is double-counting. |
| Altitude / fast-ball venues (Bogota, Gstaad) | Thin air inflates serve dominance, aces, tiebreaks | Real physics: less drag → faster ball/higher bounce, favors big servers | **TEST** (per-tournament `ft`/ace `surf_mult` override, not a fitted coefficient) | *Direction physically sound but magnitude asserted ("materially"), not measured.* Tiny n (few events/yr) — compare event-level hold%/aces vs each player's baseline; hard-override per venue to avoid over-fitting a tiny sample. |
| Fatigue after long 3-setter, short turnaround | Won a 3h+ match yesterday → more break-prone today | Physical depletion, partly offset by in-form selection | **TEST (small, capped)** | *Downgraded to weakly-evidenced.* ~0.5–1.0pp serve efficiency, concentrated in bo5/heat, easily overstated. Regress residual serve%/games on prior-minutes × rest, controlling for Elo/surface AND survivorship (only winners advance); cap the coefficient, report CI. |
| Motivation / dead-rubber / tune-up tanking | Nothing to play for → underperform or retire early | Real behavioral: load management, precautionary retirements | **TEST → reasoning-layer** (manual override flag, not an auto feature) | *Weakly-evidenced; hard to encode at scale.* Test retirement rate in pre-slam tune-ups vs baseline by `tourney_date` proximity; capture via news/status flags at pick time, not a fitted coefficient. |
| Recent-injury return / rust | First 1–3 matches back from a long layoff underperform and retire more | Match sharpness/physical readiness lag | **TEST** (fold into recency `n_eff` as a sample reset, not a coefficient) | *Weakly-evidenced; limited n (few dozen clean returns/yr).* Compute days since last match; flag gaps >~90d; a layoff should widen shrinkage / reset effective sample rather than carry a precise magnitude. |
| Lefty advantage on clay | Lefties overperform on clay (Nadal archetype) | Plausible stylistic (ad-court slice serve to backhand) | **DISCARD** (unless it survives leave-one-player-out) | *Weakly-evidenced and heavily contaminated by one dominant player.* Compare lefty vs righty clay residuals excluding top-2 outliers; expect it to shrink toward zero. High artifact risk. |
| New-balls / ball-brand effects | Fresh/faster balls shift serve dominance and total games | Real but subtle | **DISCARD as a separate feature** (let per-tournament `ft` absorb it) | *Weakly-evidenced.* No separate feature — the tournament serve term `ft` soaks it up. Only investigate a year-over-year ball-supplier change as a small-n natural experiment. |
| Head-to-head "kryptonite" | Player A always beats B beyond ratings | Mostly none; rare stylistic edge (extreme-spin lefty vs one-hander) | **DISCARD** (pass-1 already refuted) | *Likely-artifact.* Coefficient ~0 after Elo + Barnett-Clarke; n<10/pair guarantees noise; vanishes under Bonferroni. At most a separately-validated extreme-spin-vs-one-hander dummy. |
| Time-of-day / night-session splits | "Night specialists" / day-heat faders | Mostly none; heat is real but "night specialist" is noise | **DISCARD** | *Likely-artifact.* Per-player day/night n is tiny and fails multiple testing. Only a tour-wide heat-index effect (temp >~32C on serve%/retirement) is worth one pre-registered test with a weather join. |
| Break-point "clutch" as a skill | Some players repeatably over-convert/save BPs → bet games accordingly | Largely none — BP is the same serve/return skill on high-leverage points; regresses hard | **DISCARD** (the canonical tennis data-dredge trap) | *Likely-artifact.* Split-half reliability of (BP-save% − expected) ≈ 0; `w_bpSaved`/`w_bpFaced` in the mirror allow a direct test. If r≈0, drop it; use underlying Tier-1 serve/return skill. |

### Open items

**Resolved:**
- **WTA historical data source:** RESOLVED — **Aneeshers/tennis-sackmann-archive** (CC BY-NC-SA 4.0) carries `wta_matches_1968–2026` and `atp/` equivalents plus `slam_pointbypoint/`, with the full 47-column serve-stat schema (`w_ace`/`w_df`/`w_svpt`/`w_1stIn`/`w_1stWon`/`w_2ndWon`/`w_SvGms`/`w_bpSaved`/`w_bpFaced` + `l_` + `rank`/`rank_points`/`ht`/`hand`). *Verifier CONFIRMED by direct fetch — 47 columns present and populated on a real 2024 WTA row. Sackmann's own `tennis_atp`/`tennis_wta` repos are dead — 404 doubly confirmed (authenticated `gh` + independent unauthenticated WebFetch).* Caveat: WTA serve-stat coverage is thinner outside main-tour draws (empty `w_svpt` on many ITF/qualifying rows) — this is *why* WTA shrinkage needs more matches.
- **Live/odds paths:** `Mriganka-codes/tennis_data` scrapes ATP+WTA+Challenger with tennisexplorer odds every 6h; `Tennismylife/TML-Database` gives live ATP year files through 2026 — both alongside pass-1-verified tennis-data.co.uk for the devig layer.
- **Barnett-Clarke combining formula + thin-data seeding:** pinned (see spec). `fij = ft + (fi−fav) − (gj−gav)`, additive on the points-won scale. *Confirmed.*
- **Games/tiebreak definition:** a tiebreak counts as ONE game; a 7–6 set = 13 games; `7–6 7–6` = 26 total games, winner's games-won = 14. *Both PP and UD settle off the official scoreline — the games arithmetic is identical across apps; the only cross-app difference is retirement handling.*
- **PrizePicks retirement rule + Underdog void rule:** both CONFIRMED (see catalog) — with the ~3–5% base-rate correction and the "walkover" terminology flag.

**Still blocked (checklist):**
- [ ] Recompute `sigma_pop(serve)` and `sigma_pop(return)` per tour/surface on the mirror to replace the unsourced ~0.04 guess, then re-derive the real reliability threshold — *agent-with-web (has the mirror path + interpreter).*
- [ ] Fit the Elo→serve/return seed coefficients (`b_f`, `b_g`) and the height/hand priors on the mirror's `ht`/`hand`/`rank` columns — *agent-with-web.*
- [ ] Reconcile the i.i.d.-point `G(p)` output against empirical tour hold rates (~81–86%) — implement a serve-correlation/pressure correction or an empirical hold calibration before feeding the Markov engine — *agent-with-web.*
- [ ] Compute WTA `fav`/`gav`, ace `a_i`/`surf_mult`, and cross-surface serve% correlation matrix on the mirror (all currently borrowed or ATP-only) — *agent-with-web.*
- [ ] Verify the exact repo slug **`Mriganka-codes/tennis_data` vs `tennis-data`** hyphenation before wiring the odds scraper — *agent-with-web.*
- [ ] Verify PP's exact numeric "remaining games scheduled" phantom-count on a live retirement — *needs-account.*

**Changes to pass-1 conclusions (Tennis):**
- **Point-model output must be reconciled against empirical holds before it ships.** The brief's own formula gives `G(0.62)=0.776` (not 0.80), and real tour holds run ~81–86% — the i.i.d.-point model under-produces holds, so the Markov engine needs a hold-rate correction, not the raw `G(p)`. New, load-bearing refinement not in pass-1.
- **Market weight is adaptive by ranking tier, not a fixed dominant constant.** Kovalchik's 72%-vs-70% is an average; Elo variants match/beat books for top players and everything degrades for low-ranked players — lean market only where the model is data-thin.
- **The "8–9 matches for 80% reliability" constant is illustrative, not calibrated** — it rests on an unsourced `sigma_pop≈0.04`; recompute per tour/surface.
- **ATP and WTA are separate models throughout** — WTA `fav`/`gav`, ace multipliers, and shrinkage thresholds must be computed, never borrowed from ATP, and WTA needs more matches for reliability due to sparser serve-stat coverage.

*(WTA buildability and the PrizePicks retirement edge with its ~3–5% correction are stated in the global "Changes to pass-1 conclusions" section above and are not repeated here.)*

---

## Changes to pass-1 conclusions

**Overturned / materially refined:**

1. **WNBA home-court advantage: discard 3.25.** Modern HCA is **+1.6 pts** (95% CI [0.6, 2.6]) — roughly half the stale 2016 figure, *confirmed by independent recompute (1.635)*. Per-player effect is negligible; let the Vegas total carry it. The 2016 number should be removed from any model or checklist.

2. **WNBA teammate-out bump is mostly a minutes effect.** +1.32 ppg total, ~⅔ via minutes — a model that projects minutes well captures most of it for free. Headline *confirmed*; the "doesn't scale with the departed star's usage" sub-claim is **not yet independently verified** and should not be treated as resolved.

3. **LoL: dispersion is heteroscedastic, not flat-Poisson** — *if it replicates.* This reverses pass-1's conditionally-Poisson finding and would change high-line OVER pricing, but it is **unverifiable from the current pass and rests on one unreplicated computation**; it must not ship to `calib.py` without an independent re-run.

4. **LoL: assists are under-dispersed** (model Binomial/quasi-binomial, never NB) — a systematic mispricing correction, worst for support. Direction is mechanistically sound; magnitude unverified.

5. **LoL league-pace stereotypes are wrong-signed now.** LCS/LEC are the *lowest*-kill majors in 2026 (*confirmed*); bet rolling team CKPM, never static league priors. Figures are provisional (Spring-only).

6. **WTA is buildable again.** Sackmann's own repos are dead (*404 confirmed*), but the **Aneeshers/tennis-sackmann-archive** mirror carries `wta_matches` through 2026 *with the full serve-stat schema, confirmed by direct fetch* — reversing pass-1's "WTA unbuildable free" conclusion.

7. **Tennis: a real, sourced PrizePicks games-market edge exists.** On mid-match retirement PP credits the winner all remaining scheduled games (no tennis Reboots — *confirmed*), while Underdog voids undetermined markets — an OVER-favoring asymmetry on PP worth ~P(retire)×phantom-games. *Correction: use a retirement base rate of ~3–5%, not the brief's 4–7% (literature: ~3.3% large ATP sample to ~5.5% Slam peak); this rate is the direct EV multiplier. Note PP calls a mid-match retirement a "walkover," which conflicts with standard usage — flag when implementing against PP's other walkover rules.*

8. **Soccer congestion is a minutes effect, not a rate haircut** — route it through `p_start`, never a per-90 rate cut. *Refined: the supporting congestion meta-analysis is weaker than stated (its only pooled effect was near-null total distance; "technical unchanged" is single-study narrative, and tactical performance was hurt in one study) — the structural conclusion holds but the evidentiary weight is softer.*

9. **Soccer: the "O/U 1.5 shots = 2+ shots" identity** removes the need for any distribution model on the most liquid shot markets — devig the book price directly. Highest-confidence v1 target.

**Cross-cutting refinements to flag:**

- Two magnitude constants did not survive replication and should be treated as soft, not calibrated: the WNBA foul-out penalty (**−0.7 min → ~−0.25 min**) and the LoL Fearless map-3 variance (**+32%/×1.30 is an upper bound confounded with map-3 selection**).
- One arithmetic error is corrected: the WNBA big-favorite starter-minutes haircut is **−0.4 to −1.0 min**, not −1 to −2 (the brief's own slope, ~2× overstated).
- Two evidence-taxonomy fixes: the tennis/soccer "mechanism-backed" tag conflates *direction-plausible* with *magnitude-measured* — reserve it, or split into "directly-measured" vs "mechanism-inferred." The WNBA post-injury-return and LoL/soccer inferred entries carry no measured n and should read as **plausible/unvalidated**, distinct from the genuinely data-backed entries (HCA, teammate-out, blowout haircut, KPW/KPL) that were independently reproduced.
- Two shrinkage/blend headline numbers should carry their own caveats consistently: the tennis **"8–9 matches for 80% reliability"** rests on an unsourced `sigma_pop≈0.04` guess (recompute per tour/surface), and the tennis **market-weight prescription** overgeneralizes Kovalchik's 72%-vs-70% — make market weight adaptive by player-ranking tier (Elo variants match/beat books for top players). The tennis hold-probability example is also off: `G(0.62)` from the brief's own formula is **0.776, not 0.80**, and real tour hold rates run ~81–86% — reconcile the i.i.d.-point model against empirical holds before feeding the Markov engine.