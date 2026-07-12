# The Edge — Projection-Predictors Research Brief (Five New Sports)

**Scope:** WNBA, Tennis (ATP/WTA), CS2, League of Legends, Soccer — pre-game player-prop projection (mean + calibrated dispersion → P(over)), built against the shipped MLB architecture (edge/scan.py → edge/projection/*, edge/lines.py + edge/calib.py).
**Evidence policy:** Every claim below survived an adversarial verification pass (source re-fetches, live API probes, citation checks) dated 2026-07-11/12. Where the verifier refuted or weakened a claim it is either excluded or explicitly flagged inline. Verifier corrections are incorporated into access paths, prices, and magnitudes.

---

## 1. WNBA

### 1a. Prop types to cover

Points, Rebounds, Assists, 3-Pointers Made, Pts+Rebs+Asts, Pts+Rebs, Pts+Asts, Rebs+Asts, Blks+Stls, Blocks, Steals, Turnovers, Fantasy Score (PrizePicks: 1·pts + 1.2·reb + 1.5·ast + 3·stl + 3·blk − 1·TO — formula verified verbatim on PrizePicks' **NBA** scoring page; confirm the WNBA board uses identical multipliers in-app before settlement-grading), Underdog Fantasy Points, Personal Fouls (Underdog; technicals excluded per help article 11487111). **Exclude from v1:** Double-Double, Game/Team High Scorer, First-5-Minutes (12:00–7:00 of Q1 per Underdog) — exotic joint/order-statistic props that don't fit the mean+dispersion template.

### 1b. Predictor hierarchy

**Tier 1 — load-bearing, verified**

| Predictor | Evidence | Notes |
|---|---|---|
| Minutes projection (rotation depth, injury/lineup news, starter flag) | RotoGrinders "Projected Minutes" + "Key Inputs in an NBA Projections System" (MPG weighted 20–25%); BoydsBets WNBA props guide (smaller rosters, less load management — verified to say exactly this); ESPN /injuries endpoint live-verified 2026-07-11 with per-player status + return dates | The "WNBA minutes are MORE projectable than NBA" argument is a steady-state claim — **weakest in 2026 specifically** (two expansion teams with zero rotation history + expansion-draft churn). No quantitative WNBA minutes-error study exists; BoydsBets is recreational content, not a validated study. |
| Per-minute production rates, season-weighted with modest recency blend | RotoGrinders "Key Inputs" (explicit 65/35 season/recent split for FPPG and MPG; FPPG 50–55% of projection) — article verified | **Flag:** the 65/35 figure traces to ONE RotoAcademy lesson by one author; the verifier found no second independent system publishing those weights. Use 65/35 as a tunable prior, not a constant; a 44-game season makes "season-long" itself a small sample. |

**Tier 2 — meaningful, add second**

| Predictor | Evidence | Notes |
|---|---|---|
| Teammate availability / usage redistribution (who is OUT) | betstamp WNBA Betting Strategy Guide (line-lag on role changes — verified); mechanism corroborated across multiple sites | **Weakened by verifier:** the flagship Kelsey Mitchell case is overstated — StatMuse full-2025 splits show without-Clark (31 games) 20.7 ppg / 3.9 apg vs 20.2 / 3.4 season average (~+0.5/+0.5, not the claimed +3.3 ppg / 2.9→4.3 ast; the baseline is also circular since Clark missed 31 of 44). Mechanism real; magnitude must be validated on wehoop with/without splits before hard-coding. |
| Usage rate (turnover-adjusted) as role-size measure | RotoGrinders "Key Inputs" (article verified; the exact 15–20% weight was not spot-checked) | Collinear with per-minute scoring for points props — marginal value is role-change detection and pricing teammate-out spots. Derivable from box scores (wehoop) or sportsdataverse-data `wnba_stats_leaguedash_player_stats` releases (updated 2026-07-12) despite the stats.wnba.com block. |
| Team + opponent pace / projected game total | RotoGrinders "Key Inputs" (pace 5–10%, team totals 10–14%); BoydsBets; Dimers WNBA methodology page | Vegas totals already aggregate pace × efficiency — don't double-count raw pace with a totals feature. |
| Opponent OVERALL defensive rating + stat-allowed environment (opp FG%/shot profile for rebounds; perimeter pressure for assists/TO) | Dimers WNBA projections methodology; BoydsBets | Overall DRtg only — see DvP refutation below. |
| Vegas spread as blowout-risk multiplier on minutes tails | RotoGrinders "Key Inputs" (Vegas line as blowout multiplier); BoydsBets (WNBA coaches leave starters in longer); ESPN blowout reporting (Liberty 100–52 over Sun, June 1 2025 — verified 2nd-largest margin ever; record 59) | Apply a **gentler** haircut than NBA-calibrated values. |
| Shot-volume components (FGA/min, 3PA/min, FT rate) modeled separately from efficiency | Excelladz "How I Built an NBA Player Prop Model" Pt 3 (Monte Carlo over binomial 2P/3P/FT components); Squared2020 negative-binomial 3P work | Attempts are more stable than makes; gives 3PM props for free; matches the MLB component philosophy. |
| Market prior from prop lines + cross-book dispersion signal | betstamp guide (verified: "all over the place", 19.5→16.5 pregame swings) | **Flag:** the "WNBA is easy to beat right now" quote is dated podcast commentary from one bettor, pre-mid-2026; WNBA handle has grown. Treat market softness as a hypothesis to re-measure on the project's own Feed 2 PP/UD/DK boards, not a standing fact. Use the line as a soft prior only. |
| Home/away | inpredictable "Betting Market Rankings for the WNBA" (HCA = 3.25 pts) | **Flag:** that figure is from a July 2016 blog post — a decade stale. Re-derive HCA from recent seasons (trivial from wehoop schedules + scores) before using. |

**Tier 3 — marginal or unverified (named reason)**

- **Position-specific Defense-vs-Position (DvP) — REFUTED.** Even NBA systems weight it 5–10% (RotoGrinders); at 13–15 teams × 44 games with positionless lineups the splits are noise and redundant with overall DRtg + pace. No WNBA-validated DvP study exists despite aggressive search.
- **Rest / back-to-backs / travel — insufficient data.** inpredictable explicitly declined to fit WNBA no-rest adjustments (2016 — which is itself evidence nobody has since); The IX: B2B games are 4.2% of games but only 3.3% of injuries (19/582, verified verbatim); charter flights since 2024 killed the commercial-travel penalty. Tiny modifier or omit in v1; never import NBA coefficients.
- **Recent-form / last-5 streak chasing as a standalone signal — partially refuted.** Recency deserves only a minority blend share; a 5-game window can span a road trip, a B2B, and a lineup change.
- **NBA-scale injury-redistribution magnitudes ("step-change to 26–27% usage", "4–8 pts / 3–5 ast") — unverified.** Sources (nbastatsforbetting.com, nba-prop-bets.com) are anonymous SEO content; the numbers are 48-minute-game scale. Direction only.

### 1c. Minimal viable feature set (v1)

1. **Expected minutes** — ESPN starter flags + /injuries endpoint + rolling minutes distribution; gentle spread-based blowout haircut.
2. **Shrunk per-minute rates** per stat (season/recent blend, ~65/35 as starting prior, hierarchical shrinkage to league/position priors for thin samples — mandatory in the expansion year).
3. **Teammate-out adjustment** — flag when a top-usage teammate is OUT (ESPN injuries), bump sized from wehoop with/without splits, not from the refuted headline numbers.
4. **Game environment** — Vegas total (or derived team pace × opponent DRtg where totals are missing).
5. **Per-prop NB dispersion calibrated on WNBA actuals** via the existing edge/calib.py loop (REALIZED["wnba"] already exists in-repo).

This is exactly the MLB mu = rate × opportunity pattern with minutes as opportunity; the market is plausibly beatable at this feature depth because minutes/role news is the documented lag (betstamp), while everything above Tier 2 adds single points of R².

### 1d. Data sources

| Name | What | Access | Cost | Verified status |
|---|---|---|---|---|
| ESPN hidden JSON API (site.api.espn.com) | Scoreboard, box scores (per-player min/pts/reb/ast/3PM/stl/blk/TO/PF, starter + DNP flags), teams, news, per-player injuries with return dates; athlete gamelogs | REST, no auth, browser UA. Already wrapped in edge/data/wnba.py. Gamelog endpoint (site.web.api.espn.com …/athletes/{id}/gamelog) returns valid JSON but rows must be parsed out of seasonTypes/categories, not read flat | Free; unofficial | **OK — live-verified 2026-07-11** (scoreboard incl. Toronto Tempo & Portland Fire; /injuries with statuses+dates). Strips diacritics (Juste Jocyte join-miss known in repo); datacenter-OK per project CI |
| sportsdataverse-data GitHub releases (corrected wehoop path) | Bulk history: `espn_wnba_player_boxscores` (149 csv/parquet/rds assets, updated 2026-07-11), team boxscores, pbp, schedules; also `wnba_stats_*` releases (official leaguedash player stats, lineups, bios, standings — updated 2026-07-12) | HTTPS download from github.com/sportsdataverse/**sportsdataverse-data**/releases; alternatively raw in-repo files at wehoop-wnba-data under `wnba/{player_box,team_box,pbp,schedules}/...` | Free | **MISDESCRIBED in research, corrected:** the brief's original URL (wehoop-wnba-data releases) 404s — that repo has ZERO releases/tags. Use sportsdataverse-data releases. The `wnba_stats_*` releases are the working conduit for official advanced stats |
| stats.wnba.com (nba_api / py_ball, LeagueID='10') | Official usage%, pace, on/off, tracking, lineups | REST with spoofed headers | Free when reachable | **BLOCKED from this machine** (verified: TCP :443 connects, HTTPS request then stalls/times out — Akamai-style hang, not a TCP reset). Treat as unavailable; derive usage/pace from box scores or the wnba_stats_* releases above |
| Basketball-Reference WNBA | Advanced stats, pace, logs to 1997 | HTML scrape; 20 req/min limit (10/min FBref/Stathead), violators jailed up to a day; TOS bans AI-training and product use; bot-policy page itself 403s automation | Free | **OK (hostile):** LOCAL-ONLY manual reference. The previously-cited "$5,000 bulk-export floor" could NOT be verified — pages say "minimum fee, contact us"; number dropped |
| Her Hoop Stats | Women's-basketball stats site, subscription-gated | Web; PyPI wrapper `herhoopstats` is v0.0.1 from May 2022 — abandoned, credential-gated, do not plan around it | **$49.99/yr** stats plans (premium newsletter $199.99/yr) — the earlier "$20/yr" was stale | **MISDESCRIBED (price), corrected.** Everything it offers is derivable free from wehoop box scores |
| PrizePicks / Underdog boards (Feed 2) | Lines + grading definitions. PP official scoring partners: Sportradar, Genius Sports, Stats Perform **and Grid** | Existing Feed 2 scrapers (credentials:'omit', "<Stat> O/U" aliases; DK LOCAL-ONLY Camoufox). Underdog help center 301s to help.underdogsports.com and Intercom 403s automation — capture scoring definitions manually | Free | **OK** with the manual-capture caveat; PP WNBA Fantasy Score multipliers need in-app confirmation (only the NBA page was fetchable) |
| SportsDataIO / Sportradar WNBA | Commercial schedules/boxscores/injuries with SLAs; Sportradar is a PP grader | REST with keys; contact-sales pricing (no public figures — the "hundreds-to-thousands/mo" lore is unverifiable) | Paid | **OK — not needed**; listed for completeness |
| TeamRankings WNBA + inpredictable | Pre-computed team context stats; market analytics | HTML scrape | Free | **MISDESCRIBED, corrected:** TeamRankings 403s datacenter IPs but returned 200 locally — **LOCAL-ONLY**, same class as DK. inpredictable's WNBA numbers are from 2016 — validation reference only |

### 1e. Distribution choice per prop type

| Prop | Distribution | Basis |
|---|---|---|
| Points | Negative binomial, ideally via component simulation (2PA/3PA/FTA × binomial makes) | Poisson under-covers scorer tails (Binomial Basketball pt3: 4,000 Poisson sims never reproduced a real 50-pt game; ScienceDirect "The Poisson model limits in NBA basketball"; Squared2020 NB work). 40-min games → low lambdas → discreteness + calibrated c matter more than NBA |
| Rebounds | Poisson baseline; NB with modest calibrated c preferred | Steady per-minute count (Excelladz used Poisson); extra variance from minutes + opponent shot volume |
| Assists | NB (Poisson acceptable at low lines) | Depends on teammates making shots — shared-efficiency variance; expect c above rebounds' |
| 3PM | Binomial(projected 3PA, 3P%) compounded over attempt variability (~NB at small mean); never a normal | Lines 1.5–2.5 live on the mass at 0/1/2; attempts far more stable than makes |
| Stl / Blk / TO / PF | Poisson (means ~0.5–3); Blks+Stls ≈ sum of Poissons | Low counts; fouls truncated at 6 (foul-out) |
| Combos (PRA, P+R, P+A, R+A) + Fantasy Score | Jointly simulated correlated counts (shared minutes draw → conditional NB/Poisson) or normal with covariance — never convolve independent marginals | Pts/reb/ast co-move through minutes and game environment; independent sums understate combo variance |
| Double-Double / High Scorer / First-5 | Joint/exotic simulation | Excluded from v1 |

### 1f. Pitfalls

- **40-minute games:** every NBA-derived prior, blowout multiplier, and dispersion value is mis-scaled; recalibrate c per prop type on WNBA actuals via the shipped MLB pipeline.
- **2026 expansion shock:** Toronto Tempo and Portland Fire have no prior-season data and two expansion drafts redistributed veterans — season-over-season rates carry role-change error league-wide. (Season facts verified: 44 games, 15 teams, May 8–Sept 24; the season nearly slipped — CBA verbally agreed Mar 18, ratified Mar 24, 2026.)
- **FIBA Women's World Cup collision:** Berlin, Sept 4–13, 2026, overlapping the season's final three weeks (FIBA's fix starts 2030). Check the ESPN injuries/availability feed every slate.
- **Commissioner's Cup:** the final does NOT count toward regular-season stats (rule confirmed). **The 2026 Cup is already over** (final June 30, 2026: Liberty 93–85 over Aces) — the warning is moot for the rest of 2026 but belongs in the annual checklist.
- **Blowout handling ≠ NBA:** blowouts happen (48-pt Liberty–Sun game) but coaches leave starters in longer (BoydsBets) — aggressive NBA garbage-time haircuts systematically under-project stars.
- **DNP grading trap (already solved in edge/data/wnba.py — keep it):** real scratches have `didNotPlay:true` AND empty stats; the `reason` field lies. Grading scratches as 0 biases dispersion low.
- **Data blocks:** stats.wnba.com stalls even locally; Basketball-Reference 403s and rate-jails; TeamRankings is LOCAL-ONLY. ESPN site.api + sportsdataverse-data releases are the only proven datacenter-safe paths.
- **Soft market cuts both ways:** line dispersion across books is the edge, but it also means the consensus line is a weak prior — don't anchor the mean to it; expect limit cuts once winning; and re-measure softness on Feed 2 before counting on it.
- **Roster churn / name matching:** hardship contracts mean frequent new names; diacritics are the known join-miss class — watch `misses['player_missing']`.
- **Overtime:** rare and 5 min — ignore in means, but it fattens the right tail; another reason to calibrate c on actuals, not theory.

---

## 2. Tennis (ATP/WTA)

### 2a. Prop types to cover

Fantasy Score (PrizePicks: +10 match played, +1/−1 game W/L, +3/−3 set W/L, +1 ace, −1 DF), Total games in match, Games won (player), Aces, Double faults, Sets won, Total points won (PP), Breakpoints won (Underdog: return games won), Service games lost (UD), Tiebreaks won (UD). HotStreak carries ~200–330 tennis markets incl. player props.

### 2b. Predictor hierarchy

**Tier 1 — load-bearing, verified**

| Predictor | Evidence | Notes |
|---|---|---|
| Opponent-adjusted serve/return point-win % (Barnett–Clarke combining formula) with Efron–Morris shrinkage | Barnett & Clarke 2005 (IMA J. Management Mathematics); Gollub 2021, J. Sports Analytics 7(4):223–233 (confirmed); Knottenbelt et al. 2012 common-opponent model — **verbatim-verified** "3.8% return on investment over 2173 ATP matches" | The two per-player point-win probabilities generate the entire prop stack. **Verifier nuance:** in Kovalchik 2016, point-based models were the LOWEST-accuracy class for match outcomes — the point engine is necessary for correlated prop distributions but must be anchored to Elo/market for the outcome, which is load-bearing, not optional. |
| Surface-blended Elo as the outcome anchor (never official ranking) | Kovalchik 2016 JQAS 12(3) (2,395 ATP matches, confirmed); Angelini, Candila & De Angelis Weighted Elo, EJOR 297(1):120–132 (2022); FiveThirtyEight surface-blend methodology | **Corrected claim:** Elo is the best **non-market** predictor — bookmaker consensus beat it 72% vs 70% in Kovalchik's own comparison, and Elo's edge concentrates in lower-ranked matchups. The specific 3.56%/2.93% ROI figures could not be verified (paper's verified claim: "meaningfully profitable" on 60k+ matches). Anchor to devigged moneylines where available (existing Feed 2 pattern). |
| Expected match length / set-count distribution (Bo3 vs Bo5, closeness, tiebreak propensity) — modeled jointly via simulation | Barnett hierarchical Markov line of work; Pinnacle set-betting statistics; arXiv 2605.04867 "First server's effect on the expected number of games" (confirmed real; the paper itself caps the first-server effect at ~0.4 games — a small tilt) | Volume is the other half of every count prop; match length is bimodal (2 vs 3 sets). |
| ATP vs WTA structural split (separate models, not a league flag) | TennisStats.com ATP/WTA pages (top-50 DF ~3% vs ~5% of service points, reproducing ~9% vs ~14% of second serves); LiveTennis 2026 serve leaders (Sinner 92.3% vs Sabalenka 86.6% service games won — verified exactly); ATP ace rate roughly double WTA (corroborated) | Every mean and dispersion parameter differs. |
| Ace rate per service point, opponent- and surface-speed-adjusted | Tennis Abstract surface-speed report (live, last updated 2026-06-29; ace-rate-derived, e.g. Dallas 1.43 fastest); Gollub 2021 for the adjustment machinery; Pinnacle/Stake prop guides (books set ace lines from serving profile + surface) | **Flag — WTA data hole:** the surface-speed report is **ATP-only** (wta_surface_speed.html 404s), and current-season raw ace counts are not in Tennis Abstract's JS fragments (see data table). For WTA this feature must be derived in-house or bought. |

**Tier 2 — meaningful, add second**

| Predictor | Evidence | Notes |
|---|---|---|
| Recent form via recency-weighted, **surface-gated** windows | Sipko 2015 (Imperial College MEng thesis, time-discounted averages); Stanford CS229 projects (form features secondary) | Modest after adjustment+shrinkage+Elo; cross-surface windows are actively harmful. |
| Fatigue (cumulative court time, consecutive days, prior five-setters) | Hornery et al. 2007 (PubMed 17326696); serve-biomechanics-under-fatigue study (PMC4993075); consecutive-days study (PubMed 25710259) | Effect sizes small-to-moderate; a tilt, not a driver. |
| Conditions via per-tournament empirical surface-speed rating (absorbs altitude/balls) | Tennis Abstract "Speed of Every Surface" series (altitude effects noted; indoor effect found inconclusive — don't hand-code an indoor bonus) | ATP-only off the shelf. |
| Serve-strength composite (ace rate, 1st-serve win %, hold %) | arXiv 1910.03203 (random forest: serve strength = key outcome predictor); double-ML serving analysis (PMC12764002) | Supports building serve-first — which also generates ace/DF props directly. |

**Tier 3 — marginal or refuted (named reason)**

- **Head-to-head record — REFUTED as a primary feature.** Small stale samples; redundant with Elo+surface (Kovalchik 2016; Sipko 2015 "DIRECT" feature secondary; Wang & Drekic 2026 — useful only inside an ensemble).
- **Official ATP/WTA ranking — redundant.** Consistently beaten by Elo (Kovalchik 2016; arXiv 1705.05831); fallback only for players with no Elo history.
- **DF leverage/context (DFs cluster in low-pressure games) — weak.** Tennisnerd/TennisStats sources are market commentary; the actionable implication is simply wider calibrated dispersion on DF props, not extra mean features.
- **Hand-coded indoor adjustments — refuted.** Tennis Abstract found the indoor effect inconclusive.

### 2c. Minimal viable feature set (v1 — **ATP only**; WTA gated on data, see pitfalls)

1. **Two shrunk, opponent-adjusted, surface-weighted point-win-on-serve probabilities** per matchup (Barnett–Clarke + Efron–Morris).
2. **Surface-blended Elo + devigged match moneyline** to anchor/re-center match and set outcomes (mandatory — point models alone are the worst outcome predictors).
3. **Format flag (Bo3/Bo5)** — only ATP slams are Bo5; all slams use 10-point final-set tiebreaks since 2022.
4. **One Monte Carlo / Markov simulator** producing the joint distribution of sets, games, total games, aces (rate × simulated service points), DFs, and PrizePicks Fantasy Score per replicate.
5. **Per-prop dispersion calibration** on realized ATP outcomes through edge/calib.py.

The market's ace lines are set from serving profile + surface (Pinnacle); the plausible edge is the joint simulation (correlated components, bimodal totals) that per-stat book pricing handles crudely, plus retirement-rule asymmetries per app.

### 2d. Data sources

| Name | What | Access | Cost | Verified status |
|---|---|---|---|---|
| Tennis Abstract | Career match logs WITH raw counts (aces, DFs, serve pts, 1st in/won, BP saved/chances + opponent columns); ATP surface-speed report (live, updated 2026-06-29) | **Corrected path:** raw counts live in the inline `var matchmx` array inside ~400KB `/cgi-bin/player-classic.cgi?p={Player}` HTML — a CGI scrape. `/jsfrags/{Player}.js` exists but holds only ~52 weeks of RATE stats (A%, DF% — no counts). Per-player recency varies (Swiatek current to 2026-06-29; Alcaraz last entry 2026-04-13) | Free; **no license notice on the site** (the CC BY-NC-SA license belonged to the deleted GitHub repos) — ToS-gray | **MISDESCRIBED in research, corrected:** the claimed `/jsmatches/{Player}.js` endpoint **404s** ("verified working" was false). Surface-speed is **ATP-only** |
| Jeff Sackmann tennis_atp / tennis_wta | Canonical historical CSVs 1991+ with serve stats | **GONE:** both repos 404 on GitHub (verified via API 2026-07-11); only tennis_MatchChartingProject survives (pushed 2026-05-25) | — | **BROKEN.** Kaggle mirror "Huge Tennis Database" (guillemservera/tennis) is **ATP-only** and last updated ~June 2024; no WTA mirror surfaced in search. WTA history has no identified source |
| tennis-data.co.uk | Season CSVs ATP 2000+ / WTA 2007+ with closing odds (Bet365, Pinnacle); no serve stats | **HTTP only** (HTTPS fails); alldata.php links Excel files, CSVs on per-year pages | Free | **OK — live-verified**, 2026 data present for both tours. Best free backtest/odds-calibration source |
| TML-Database / stats.tennismylife.org | ATP-only live match DB, 50+ stat fields incl. aces/DFs | GitHub repo (dormant, NOT archived — last push 2026-01-27, no license; data moved to stats.tennismylife.org, live with CSV downloads) | Free | **OK** (ATP-only, dormant repo) |
| ESPN site.api (tennis) | Schedule/results/status only | REST, datacenter-OK | Free | **OK — verified:** scoreboard works but ALL statistics arrays are EMPTY and summary?event= 400s (retested with real ids). The WNBA stats pattern does NOT transfer |
| api-tennis.com | Fixtures, livescore, H2H, stats, odds (Business+ for in-play/WebSockets) | REST; 14-day trial | **$40/mo Starter (8k req/day) → $120/mo Ultra (2M/day)** — verified exactly | **OK.** ATP/WTA/Challenger/ITF coverage plausible but not enumerated on the page |
| tennis-api.com | Point-by-point live, stats, rankings, draws | REST; quote-based pricing | Paid, non-public | **OK (site exists)** — but the "Sportradar at a fraction of the price" quote is the vendor's own homepage testimonial, not independent evidence |
| Sportradar Tennis v3 | Official-grade PBP + stats, 4,000+ competitions | Enterprise sales | Enterprise | **OK.** Sportradar is one of PrizePicks' FOUR scoring partners (with Genius, Stats Perform, Grid) — which one grades tennis specifically is not established |
| Sofascore internal API | Richest free per-match stats JSON (aces, DFs, serve %) | Scrape; returned 200 from this residential machine on a plain-UA first request; datacenter-403 claims rest on community reports (unverified from this environment). LOCAL-ONLY Camoufox pattern if used | Free (fragile) | **OK with caveats;** the apdmatos/sofascore-api wrapper is a thin 5-commit doc repo — not an ingestion dependency |
| The Odds API (tennis) | Match-winner odds (slams, ATP/WTA 1000/500), limited game spreads/totals; **NO tennis player props** | REST | Free tier = **500 CREDITS/mo** (multi-market/region calls burn multiple credits — effective request budget is lower) | **OK — corrected on credit semantics** |

### 2e. Distribution choice per prop type

| Prop | Distribution | Basis |
|---|---|---|
| Total games / player games won | Mixture over set counts (bimodal), generated by a Markov chain / Monte Carlo from per-point serve-win probs — NOT normal, NOT Poisson | Bo3 totals mix 12–22 (2-set) and 22–39 (3-set) regimes; a single normal misprices the trough (Barnett–Clarke 2005; O'Malley formulas; Pinnacle set-betting stats) |
| Aces | Conditionally binomial(service points, ace rate); marginally overdispersed → NB, or better: simulate match length × per-point ace prob | Dominant dispersion driver is variable match length (service points range 60–140+ in Bo3); surface swings rate ~2–3× — matches the repo's NB + calibrated-c pattern |
| Double faults | Conditionally binomial(second serves, DF rate); marginally NB-ish; higher mean/variance on WTA (~5% vs ~3% of service points — corroborated) | Separate ATP/WTA calibrations mandatory; carry wider calibrated dispersion rather than more mean features |
| Sets won | Discrete {0,1,2} / {0..3} from the same engine; a transformed match-win prob | Anchor to devigged moneyline (existing Feed 2 pattern) |
| Breakpoints won / service games lost / tiebreaks | Read off the same match simulation | Keeps them consistent and correlated with games/sets props |
| Fantasy Score (PP formula) | Multimodal by set outcome — score the PP formula per simulation replicate; no normal approximation | Components strongly correlated (games with sets, aces with games played); independent sums understate variance |

### 2f. Pitfalls

- **Retirement/void asymmetry by app:** Underdog voids markets not "unequivocally determined" at stoppage (rule confirmed); PrizePicks reportedly credits the healthy player with every remaining game on retirement — **but that report (Justin Loncaric, X) is from ~June 5, 2025, a year-old single-bettor account — re-confirm PP's current tennis rules before sizing the unders risk.** Retirements/walkovers ≈ 3–4% of ATP matches.
- **WTA is the weak leg of the entire free stack:** no identified WTA history mirror, TML and the Kaggle mirror are ATP-only, no WTA surface-speed report. Do not commit to WTA props until a concrete source is identified (api-tennis.com is the paid fallback).
- **Bo3 vs Bo5 regime change:** counts scale ~1.5×+; the same 14.5-ace line means different percentiles; all slams use 10-point final-set TBs since 2022 (older data has different tails).
- **The canonical dataset disappeared:** any plan assuming "clone Sackmann CSVs" is dead; budget a Tennis Abstract CGI scraper (not a static-JS GET) for current-season counts.
- **ESPN pattern does not transfer** (schedules only, empty stats).
- **Qualifier/Challenger sparsity:** thin tour-level samples with inflated small-sample serve stats — shrinkage (Gollub's Efron–Morris approach) is mandatory.
- **Surface transitions poison form windows:** clay→grass (June) and hard→clay (April) mix regimes where ace rates differ ~2–3×.
- **Stat-definition drift:** tiebreaks count as one game (Underdog explicit: 7-6 7-6 = 14 games won); walkovers excluded from datasets but retirements included with partial stats — filter or per-match averages bias low.
- **Line-shopping reality:** aces is the most liquid tennis prop market; deviating from a devigged book line without a specific informational edge (fatigue, conditions, return quality) is how naive models lose.

---

## 3. Counter-Strike 2

### 3a. Prop types to cover

Kills on Maps 1–2 (core market; 27.5-style lines corroborated by multiple third parties), Headshots on Maps 1–2 (**headshot KILLS — an integer count, not HS%**), Kills+Assists on Maps 1–2, Deaths on Maps 1–2 (intermittent), ADR/damage (occasional), single-map kills (BO1 slates), series kills / Fantasy Score (less common). **Note:** the exact PrizePicks stat_type strings and CS2 league_id are unconfirmed (API 403s scripted fetch) — confirm via the browser-context fetch before schema-locking ingest. **Underdog CS2 availability is unverified as of 2026-07-11** (open endpoint returned only soccer/NFL — possibly the summer lull, possibly a product pivot).

### 3b. Predictor hierarchy

**Tier 1 — load-bearing, verified**

| Predictor | Evidence | Notes |
|---|---|---|
| Player baseline KPR (recency-weighted, last 10–20 maps, regressed) | Live empirical probe on api.bo3.gg (n=660 player-maps / 309 player-series, 35 tier-B+ BO3s); HLTV Rating 3.0 methodology (hltv.org/news/42485, verified — kills/KPR/multi-kills core inputs) | **Verifier correction:** the probe's between-player sd (6.08 vs within 4.81) was computed at ~1 series per player — noise-corrected between-player sd is ~5.0. Qualitative conclusion (player identity is the largest stable factor) survives; don't hard-code the raw contrast. |
| Expected rounds played (match closeness) | Probe: maps-1+2 rounds ranged 34–59 (mean 42.8, sd 6.7), corr(kills, rounds)=0.53; rounds-only fit cut per-map kill sd 5.37→4.51 (~30% of variance); cs2bet.io BO1 24–30 vs BO3 70–90 rounds framing (page verified) | The CS2 analog of pace/totals. **Data gap flagged by verifier:** no listed source provides rounds-total or map-handicap market lines (bo3.gg bet_updates = match-winner odds only) — rounds must be **modeled** from team strength/odds, not ingested. |
| Player HS-share profile (headshots = binomial thinning of kills) | Probe (HS share mean 0.536); independently verified role-driven spread: AWPers sh1ro ~32%, ZywOo ~41% vs riflers ~50% average, elite 60%+ (b1t, donk); propsbot.ai quote verified near-verbatim | **Corrected bands:** AWPers ~25–42% (not 20–35%); the probe's between-player sd 0.175 is inflated by per-map sampling noise — persistent spread is nearer 0.10–0.12. Never model headshots independently of kills. |
| Series format + overtime structure | Pinnacle MR12 explainer (verified: max 24 regulation rounds, first to 13); dmarket MR12 blog; probe max 36 rounds on one map (24 + 2×MR3 OT, arithmetically consistent) | OT is the fat right tail of every over. **"OT stats count on the apps" rests only on community content — a hard pre-launch verification gate, not an assumption.** |

**Tier 2 — meaningful, add second**

| Predictor | Evidence | Notes |
|---|---|---|
| Team map-win probability tilt | Probe: winners averaged KPR 0.742 vs losers 0.578; consistent with HLTV tying rating to round wins | **Weakened by verifier:** the raw gap conflates causation and selection (better teams both win and frag). Adding the full gap on top of a KPR baseline conditioned on P(win) double-counts skill — estimate the within-player/matchup-adjusted win effect (materially smaller). The parlay implication (same-team legs positively correlated) stands. |
| Role (AWPer / rifler / IGL / support) | HLTV "players and roles affected by Rating 2.1" (verified verbatim: AWPer −0.04, rifler −0.03 adjustments; save rates 11.3% vs 8.0%) | **Data-availability correction:** bo3.gg's role field returned **null for both s1mple and donk**, and players_stats has no weapon split to derive AWPer status — role must come from Liquipedia (rate-limited) or manual tagging. Value concentrates in stand-ins/new lineups and headshot props; otherwise mostly captured by the player's own KPR history. |
| Stand-in / roster-change gating | arXiv 2205.09693 (verified: individual AND collective performance deteriorate in new CS:GO teams); Underdog esports scoring rules | Gate/veto rule + role-prior fallback, not a continuous feature. |
| Opponent strength / rating differential | cs2bet.io/pickfinder writeups (quotes verified, but SEO/tout-grade — color, not evidence); mechanism shown by the probe (rounds correlation + winner/loser gap) | Redundant if rounds + win prob are modeled — it acts through those channels; include as their input, not an extra additive term. |

**Tier 3 — marginal or unverified (named reason)**

- **H2H and per-player per-map splits — noise.** 5–20 map samples against within-player sd ~4.8 kills; every tout site pushes them, none validates out-of-sample lift. Shrink hard toward global baseline.
- **Event tier / LAN-vs-online as a direct feature — weak.** The "LAN ~3% lower kills" claim is a single SEO source (cs2bet.io) with an incoherent rationale. Tier matters as a **data-quality filter** (bo3.gg tier field), not a projection feature.
- **Veto/map-pool modeling for maps-1+2 totals — second-order.** Map count is fixed; veto shifts only the map mix. The bandit-modeling paper is real ("Bandit Modeling of Map Selection in CS:GO", IJCAI 2021 AI-for-Sports workshop — author **Michael Stanley** with Xenopoulos & Silva, NYU; "Merstan" was a garbled handle) and bo3.gg exposes full pick/ban history if ever wanted for single-map props.

### 3c. Minimal viable feature set (v1)

1. **Player KPR baseline** (recency-weighted 10–20 maps, shrunk).
2. **Expected rounds model** (from team-strength/odds gap; probe: rounds alone are ~30% of kill variance).
3. **Map-win probability tilt**, sized from within-player estimates (not the raw 0.164 KPR gap).
4. **HS-share thinning** for headshot props (persistent per-player p, sd prior ~0.10–0.12).
5. **Gates:** tier A/S filter, confirmed-lineup check (Liquipedia), BO3+ only, OT-grading rule confirmed per app.
6. **NB dispersion calibrated per prop** — probe priors: kills var/mean ≈ 2.3 marginal, shrinking toward ~1.4 once rounds are conditioned out.

This beats naive lines because DFS-app CS2 pricing (per third-party corroboration) leans on per-map kill averages; an expected-rounds model plus win-prob tilt attacks the two biggest environment terms directly.

### 3d. Data sources

| Name | What | Access | Cost | Verified status |
|---|---|---|---|---|
| bo3.gg public JSON API | Schedules/results with tier + bo_type; per-map player stats (kills, deaths, assists, **headshots** (integer), first_kills, trade_kills, multikills, ADR, per-round cumulative damage); rounds_count; full veto (order/team/choice_type); player profiles; match-winner odds (bet_updates) | REST, no key: base https://api.bo3.gg/api/v1 — /matches, /matches/{slug}?with=games,teams,match_maps, /games/{id}/players_stats, /players/{slug}. Browser-like UA. ~4 req/s worked | Free | **OK — verified live end-to-end** (72k+ matches). Caveats: **role field null in practice** (null for s1mple and donk); six_month_avg_rating is a proprietary ~0–10 scale (not HLTV-like); fully undocumented, no ToS/SLA — no licensing basis for betting use, single point of failure. Worked from a datacenter-side fetch during verification |
| PrizePicks projections API | CS2 prop lines | https://api.prizepicks.com/projections — **403 to scripted clients (reproduced)**; requires the project's Feed-2 browser-context pattern (credentials:'omit', residential IP) | Free | **OK (blocked-as-described).** stat_type strings/league_id unconfirmed until fetched via browser route |
| Underdog Fantasy API | CS2 O/U lines (historically) | https://api.underdogfantasy.com/beta/v3/over_under_lines — openly accessible, no auth | Free | **MISDESCRIBED, corrected:** (1) payload on 2026-07-11 contained ZERO esports (only WC soccer + NFL) — CS2 presence unverified; (2) scoring rule is play-in-EACH-map **AND >50% of the selection's total rounds** (help article 10905524) — not "all maps or void"; forfeits void, 36-hour reschedules void |
| GRID Open Access | Official game-server CS2 data (every kill/headshot round-by-round) | GraphQL/REST after application approval (grid.gg/open-access — verified: CS2 + Dota 2, free for pre-revenue/indie/academic/fans) | Free tier via application | **OK** — but approval is discretionary and a betting-adjacent DFS project may not qualify as fan/research use |
| PandaScore | CS2 stats to per-kill weapon detail | REST with key | Free tier = **static data + calendar + pre-match only** (1,000 req/hr); historical/post-match stats from **EUR 400/mo per game**; live from EUR 1,000/mo; **"customers with a betting-related usage are not permitted to use the stats plans" (verbatim, verified)** | **OK — real licensing blocker for this project** |
| HLTV.org | Canonical ratings/HS%/KPR reference, Rating 3.0 methodology | Browser/manual; scrapers break against Cloudflare intermittently | Free to read | **MISDESCRIBED, corrected:** "verified 403 / programmatically unusable" was overstated — both cited articles fetched fine via automation during verification. Blocking is intermittent, not absolute. Conclusion stands: reference, never a pipeline dependency |
| ESTA dataset + awpy | 1,558 pro CS:GO demos parsed to JSON (878 online, 680 LAN, 2021–2022), CC-BY-SA-4.0; awpy parses fresh CS2 demos | GitHub download (github.com/pnxenopoulos/esta); pip | Free | **OK — verified.** MR15-era: use for distribution SHAPE, never LEVEL |
| Liquipedia API | Rosters, stand-in/transfer news, formats, tiers | MediaWiki API + LPDB (approval); 1 req/2s general, **1 parse req/30s, LPDB capped at 60 req/hr** (verified) — tight for daily multi-team roster sweeps | Free with attribution (CC-BY-SA 3.0) | **OK** — plan around the 60/hr cap |

### 3e. Distribution choice per prop type

| Prop | Distribution | Basis |
|---|---|---|
| Kills Maps 1–2 | NB (probe var/mean 2.33, n=309), best as a compound: simulate rounds R + map-win outcome, then kills \| R ~ NB with mean KPR_context × R | Pure Poisson understates tails; normal misses OT right-skew and the soft cap (kills ≲ rounds). Slots into the existing sigma-gated NB machinery; dispersion ~2.3 raw → ~1.4 rounds-conditioned |
| Headshots Maps 1–2 | Binomial thinning of the kills distribution: HS \| kills ~ Binomial(kills, p_player); marginally NB (probe var/mean 2.19) | p_player highly persistent (AWPer ~25–42% vs rifler ~50%+); P(over) inherits the kills simulation |
| Kills+Assists Maps 1–2 | NB, higher dispersion (probe var/mean 2.54) | Kills and assists positively correlated within player-map (both scale with rounds and round wins) — dispersion stacks |
| Deaths Maps 1–2 | ~Binomial/normal — capped at 1/round, tightest of the family | Losers and entry fraggers die more; lines hardest to beat on variance |
| ADR / damage | Normal (continuous, round-normalized) | Most stable per-player stat; bo3.gg per-map ADR available to calibrate sd |

### 3f. Pitfalls

- **Rounds, not maps, are the exposure** — a projection on "average kills per map" without an expected-rounds model is structurally miscalibrated (34–59 rounds observed across two maps).
- **Overtime fat tail:** MR12 caps regulation at 24 rounds/map but MR3 OTs stack; **whether OT counts toward props is only community consensus — verify per app before launch.**
- **Correlated legs:** same-team overs positively correlated, opposing-team overs anti-correlated through win prob and rounds — ignoring this miscalibrates multi-leg EV.
- **Stand-ins/roster churn:** Underdog's rule is each-map + >50% of rounds (corrected); new lineups underperform (arXiv 2205.09693). Gate on confirmed lineups; bo3.gg's null role field fails exactly here — use Liquipedia.
- **Single-source risk:** bo3.gg is undocumented with no ToS; GRID approval discretionary; PandaScore stats plans ban betting use. The data plan has no licensed fallback — accept the fragility explicitly.
- **Python 3.14 SSL gotcha on bo3.gg:** strict Basic-Constraints check rejects their CA chain — use requests/certifi or browser-context fetch; never ship verify=False.
- **Stat-definition mismatch:** DFS "headshots" = headshot KILLS (bo3.gg `headshots` field); assist definitions can differ (flash assists). Reconcile one graded slate before going live.
- **Era break at MR12 (Oct 2023):** MR15 data has ~25% more regulation rounds — calibrate levels on CS2-era data only (ESTA = shape only).
- **Tier-2/3 online integrity:** documented match-fixing history; filter to tier A/S via bo3.gg even at the cost of slate size.
- **BO1 events are a different dispersion regime** — don't reuse the 2-map calibration on single-map lines.
- **Tout-site citations (cs2bet.io, propsbot.ai, pickfinder.app) are color, not evidence** — quotes verified but near-zero evidentiary weight.

---

## 4. League of Legends

### 4a. Prop types to cover

Kills on Maps 1–2 (PP "MAPS 1-2 Kills", UD `kills_on_maps_1_2` — key verified live in payload), Assists on Maps 1–2, Deaths on Maps 1–2, Fantasy Points on Maps 1–2 (HotStreak formula verified verbatim on help.hotstreak.gg: K×3 + A×2 − D×1 + CS×0.02 + 2 bonus for 10+ K/A; PP/UD formulas need per-app confirmation at build time), Creep Score (HotStreak; PP/UD intermittent — **confirm inventory per app at build time; not verified this pass**), Maps 1+2+3 and single-map variants, UD alternates. HotStreak multi-kill exotics unverified this pass. **Format gate:** Bo3 regular seasons → both maps always played; Worlds Swiss Bo1 rounds → Map 1 props only.

### 4b. Predictor hierarchy

**Tier 1 — load-bearing, verified** *(note: the load-bearing magnitudes below are the researcher's own Oracle's Elixir computations — schema verified, directionally corroborated, nothing found contradicting them, but unaudited until re-run from the raw CSVs)*

| Predictor | Evidence | Notes |
|---|---|---|
| Role/position (kill & assist share structure) | Own OE 2025 computation (tier-1, 2,393 games): kill share bot 31.3%, mid 23.7%, jng 21.0%, top 19.1%, sup 5.0%; assist share inverts (sup 28.6%); position alone R²=0.205 on kills. Direction uncontested across all pro-stats sources | **Citation caveat:** the corroborating LeagueMath analysis is **2015 NA solo-queue data** (1.05M ranked games, patches 5.3–5.8) — direction only, not pro-play evidence. Pro-level numbers rest on the OE computations. |
| Team win probability (market moneyline) | FantasyLabs "Kills per Win and Deaths per Loss" (verified — "an average game basically doesn't exist"; **May 2018**, so re-derive magnitudes); own OE 2025: kills 2.2–2.4× higher in wins (bot 6.37 vs 2.65); +R² to 0.359; ProjektZero table verified (Elo-class ~62–64%) | **Required step the research omitted (verifier):** the headline moneyline prices the **series** — Maps 1–2 props need per-map win prob. Either invert the series price under iid-maps or use Pinnacle's period-1 (map 1) moneylines, observed live in the feed. Pinnacle LoL coverage is seasonal (MSI-only in July). |
| Team kill environment: win-conditioned KPW/DPL + rolling CKPM of both teams | FantasyLabs KPW/DPL article (verified, explicit raw-averages critique); own OE decomposition (+R² to 0.494); ProjektZero quote verified near-verbatim ("Gold is by far the most individually significant stat" — adjacent evidence: it concerns win prediction, not kill environment) | **Data reality (verifier):** no market kill-total anchor existed in the live Pinnacle feed — the kill environment must be built entirely from OE team stats. |
| Series format gate (Bo1/Bo3/Bo5 via lolesports `match.strategy.count`) | Live-verified: getSchedule returns strategy count 3 and 5 with the public API key; Liquipedia Worlds 2025 Swiss page verbatim: "Elimination and advancement matches are Bo3 using Fearless Draft. All other matches are Bo1" | Gate on strategy.count per match, never round number (1-1-record round-3 matches are also Bo1). |

**Tier 2 — meaningful, add second**

| Predictor | Evidence | Notes |
|---|---|---|
| Expected game length (for CS and fantasy) | Own OE: corr(length, total CS) 0.86 bot / 0.78 mid; cv(CS/min) 0.096 vs cv(total CS) 0.193 — ~half of CS variance is length | Adds ~zero for kills once team kills are in (own computation, plausible, unreproduced). **No pre-game length market exists** — the model must generate expected length (gol.gg team averages as fallback). |
| Player skill within role, heavily shrunk | Own OE split-half reliabilities (30+ games): bot/jng 0.57, mid 0.51, top 0.33, **sup 0.10**; ProjektZero player-Elo ceiling ~62–63% (verified, but Feb-2021 NA-era — convergent evidence only) | Real for carries; near-pure noise for supports/top. Shrink much harder than MLB hitters. |
| KP share for assists (assists = share × team kills) | Own OE: KP sup 0.748 … top 0.564; assists conditional on team kills UNDER-dispersed (var/mean 0.5–1.0) | Never model assists as an independent count. |
| Patch/meta shifts via recency weighting | Own OE per-patch swings (28.2→32.1 kills/game at 15.16; 29.7→27.7 at 16.07); iTero.gg durability-patch review verified (12.7→11.6 kills at 12.10) | Effects league-wide — rolling baselines capture them; explicit patch features overfit. Re-widen uncertainty for 1–2 weeks post-patch. |
| Roster-change verification | ProjektZero quote verified ("highly sensitive to player substitutions, roster swaps, and role swaps"); 2026 reorg confirmed via Riot announcement (LTA N/S dissolved, LCS/CBLOL labels back) | Pre-game lineup check via Leaguepedia rosters. Filter lolesports league list by active tournaments (legacy lta_n/lta_s slugs linger). |

**Tier 3 — marginal or refuted (named reason)**

- **Blue/red side — REFUTED as a prop feature.** ~52.9% blue win rate (2025 OE number; event-volatile — Worlds 2023 hit 76.7%), priced into moneylines, negligible direct kill-environment effect, and ProjektZero's side submodel was its worst (51.9%). **Mechanism update (verifier):** the "game-1 loser picks side" rule was replaced in 2026 by "First Selection" (higher seed game 1, previous-game loser thereafter, choosing side OR draft priority) — map-2 side remains unknowable pre-game, so the drop-it conclusion is if anything stronger.
- **Pre-game champion-pool features — REFUTED for mean prediction.** Draft happens after lines post; Fearless Draft (all tier-1 leagues since 2025, staying 2026 — verified) depletes pools across a series, making maps 2–3 systematically noisier. Treat as a variance driver only. (Worlds 2025 most-picked 48→27 stat: own computation, unaudited.)
- **Static league-pace stereotypes — stale/refuted.** 2025 spread only ~4–11% (LPL 30.1 vs LCK 28.8 vs LEC 27.1) and the ordering FLIPPED in 2026 (LCK 29.9 > LPL 28.5); rolling team CKPM absorbs league effects. Never hardcode.

### 4c. Minimal viable feature set (v1)

1. **Role share priors** (kill/assist/death share by position).
2. **Per-map win probability** — devigged series moneyline inverted to map level (or Pinnacle period-1 lines when posted), with the win/loss kill multiplier re-derived from OE 2025–26 (not the stale 2018 FantasyLabs magnitudes).
3. **Team kill environment** — win-conditioned KPW/DPL + rolling CKPM from Oracle's Elixir (no market totals dependency).
4. **Heavily-shrunk player-within-role adjustment** (reliability-weighted by role).
5. **Format gate** from lolesports `strategy.count`; lineup check from Leaguepedia.
6. **Dispersion calibrated conditionally** (see 4e) + **~1.26 variance inflation** for the Maps 1–2 sum (map1–map2 kill corr 0.264 — own computation).

This hierarchy reaches R²≈0.49 on per-game kills with only role + win/loss + team kills (own OE decomposition) — the market's per-player averages can't encode the win-conditioned mixture without doing the same work.

### 4d. Data sources

| Name | What | Access | Cost | Verified status |
|---|---|---|---|---|
| Oracle's Elixir match data | Per-player per-game rows, all pro leagues 2014–2026 (K/D/A, teamkills, total CS, gamelength, side, patch, champion, game number, 160+ cols); official-Riot-derived — definitions match app grading | CSV via public Google Drive: `https://drive.google.com/uc?export=download&id=<fileid>&confirm=t` (2025 id 1v6LRphp2kYciU4SXp0PCjEMuev1bDejc; 2026 id 1hnpbrUpBMS1TZI7IovfpKeZfWJH1Aptm). Old S3 bucket dead (404). curl on this box needs --ssl-no-revoke; the downloads page itself 403s datacenter fetchers — hit Drive URLs directly | Free | **OK — fully verified live** (2026 file contains rows through 2026-07-11, daily updates confirmed). LPL rows historically flagged `datacompleteness=partial` — filter/handle |
| lolesports persisted API | Schedule with `strategy.count` (Bo1/Bo3/Bo5), leagues, standings; live per-frame stats via feed.lolesports.com for grading | REST with public key `x-api-key: 0TvQnueqKa5mxJntVWt0w4LpLfEkrV1Ta8rQBb9Z`; docs vickz84259.github.io/lolesports-api-docs | Free (unofficial-official) | **OK — verified live** (getLeagues + getSchedule 200; strategy counts 3 and 5 observed) |
| Leaguepedia Cargo API | ScoreboardPlayers/ScoreboardGames/TeamRosters — per-game stats, current rosters (sub detection), formats | REST cargoquery on lol.fandom.com; 500 rows/query; `leaguepedia-parser` wrapper | Free (CC BY-SA) | **OK — verified live** (valid JSON rows returned) |
| Underdog lines API | Live LoL lines incl. `kills_on_maps_1_2`, fantasy points, alternates | https://api.underdogfantasy.com/beta/v5/over_under_lines — no auth | Free (undocumented) | **OK — verified live (8.8MB, 200)** with two corrections: **`has_alternates` is false on every line — alternates surface only as separate `line_type:"alternate"` entries** (flag-keyed code finds nothing); inventory was ~1 match (MSI window) — re-check depth when regular splits resume |
| PrizePicks projections API | LoL lines | 403 to plain curl (reproduced); browser-context Feed-2 fetch required; Apify paid fallback unverified | Free via browser fetch | **OK (blocked-as-described);** the browser route was NOT exercised against the LoL league_id this pass — treat as unproven for LoL until done |
| gol.gg | Per-league/patch aggregates (kills/game, game time, side winrates) — sanity checks and length baselines | HTML scrape | Free | **OK — verified live** (LPL stats page 200) |
| Pinnacle esports guest API | LoL moneylines incl. **period-1 (map 1) markets** (observed live) | guest.api.arcadia.pinnacle.com (/sports, /matchups, /markets/straight all worked) | Free to read | **MISDESCRIBED, corrected:** the claimed "game kill-total markets" were absent — the 519KB straight-markets payload had ZERO totals/kills specials; MSI-only coverage in July; **automated access violates Pinnacle ToS — same LOCAL-ONLY posture as the DK/Camoufox feed** |
| PandaScore | LoL stats/odds API | REST | Free tier static/pre-match only; stats from EUR 400/mo; **"only available to customers with non betting-related usage" (verbatim, verified)** | **OK — betting ban makes even the cheap tier off-limits** |
| GRID / riotesportsdata.com | Riot's exclusive official esports data distributor ("The only source of the Official League of Legends Esports data" — verified on page); betting/fantasy tier is Paid | Application-gated | Commercial | **OK with caveat:** free community access exists (grid.gg/open-access 200) but its terms/non-betting restriction were not verifiable from the cited page — verify before planning around it |

### 4e. Distribution choice per prop type

| Prop | Distribution | Basis (own OE computations unless noted) |
|---|---|---|
| Kills (per map) | NB marginally; **~Poisson conditionally** — var/mean 2.35 bot … 1.33 sup marginal, collapsing to 1.00–1.15 conditional on (role, win/loss, team kills) | The overdispersion IS context mixing. Academic precedent: Poisson GLMM on pro kills (Robbie et al., EAI ArtsIT 2022). **Critical for the calib.py pattern:** fit dispersion conditionally or you double-count variance and overprice tail overs |
| Kills Maps 1–2 | Sum of two per-map NBs with cross-map corr 0.264 → **~1.26× variance inflation** vs independence | Combined var/mean bot 2.49 … sup 1.46; both maps always played in Bo3 |
| Assists | KP-share × team kills (beta-binomial style) — NOT independent NB | Marginal var/mean 2.5–3.3 but UNDER-dispersed given team kills (0.50–0.97); independent NB misprices assist overs when team-kill projection is low |
| Deaths | NB, mild (var/mean 1.24–1.34) | Driven by opponent KPW and own loss prob; death share sup 24.5% … bot 16.3% |
| CS | Normal: mean = CS/min × expected length; sd from both components | corr(length, CS) up to 0.86; support CS is a different tiny regime (~34 avg) |
| Fantasy points | Simulated from the joint model — strongly **bimodal by win/loss**; never a single symmetric fit | Draw win/loss from map win prob → team kills → player shares → linear combo. HotStreak formula verified; confirm PP/UD formulas per app |

### 4f. Pitfalls

- **Series vs map win probability** — the omitted-then-required conversion step (see Tier 1). Build it, don't discover it in calibration residuals.
- **Marginal-vs-conditional dispersion trap** — directly relevant to the MLB-style calibration: fitting NB dispersion on marginal data while also modeling context double-counts variance.
- **Game length double-count** — include it for CS/fantasy; exclude it for kills once team kills are in.
- **Fearless Draft variance** — maps 2–3 are systematically noisier than map 1; champion features are worthless pre-game (draft post-line).
- **Patch shocks** — ±5–7% kill-environment swings between adjacent patches; widen uncertainty post-patch.
- **Seasonal calendar** — mid-July is the MSI window: tier-1 splits paused, Underdog/Pinnacle inventories thin, formats different (Bo3/Bo5 + Fearless). Re-verify line volume, league coverage, and PP league_id when splits resume.
- **Roster churn + 2026 reorg** (LTA dissolved, LCS label back — verified) silently invalidates histories; check Leaguepedia rosters pre-game.
- **Underdog alternates mechanics** — key on `line_type:"alternate"`, never `has_alternates`.
- **Grading alignment** — apps grade off the official Riot/GRID feed; OE/Leaguepedia derive from the same data so definitions match, but each app's fantasy formula differs and must be confirmed per app.
- **Stale-source discipline** — FantasyLabs (2018), LeagueMath (2015 solo queue), ProjektZero (2021): all verified as cited, all magnitudes must be re-derived from OE 2025–26.

---

## 5. Soccer (club football + international)

### 5a. Prop types to cover

Shots, Shots on Target, **Passes ATTEMPTED** (both PP and UD grade attempts, not completions — verified on both apps' scoring pages; Opta definition: crosses, throw-ins, keeper throws do NOT count as passes), Tackles (**PP grades attempted = won + lost, verified; the Underdog tackle definition was NOT directly verifiable — verify on the live help page before training**), Goals, Assists, Goals+Assists, Shots Assisted (key passes), Crosses, Clearances, Dribbles Attempted, Goalkeeper Saves, Fantasy Score (PrizePicks formulas **verified verbatim**: outfield 10/goal, 5/assist, 1/shot, 1/SOT, 0.05/pass attempted, 1/tackle, 1/clearance, 1/dribble, 0.5/cross, 0.5/shot assisted, −0.5/foul, −1/YC, −2/RC; GK 5 start + 2/save + 5 clean sheet − 2/goal conceded).

### 5b. Predictor hierarchy

**Tier 1 — load-bearing, verified**

| Predictor | Evidence | Notes |
|---|---|---|
| Expected minutes / starter probability / substitution timing | Mechanically unassailable for counting props; ScoutingStats methodology (verified: prop probabilities conditioned on "assuming they start and play most of the game"); lineups confirm only ~60–75 min pre-kickoff | **Two citations refuted by verifier:** PMC7846542 (Julian et al.) actually found congestion had NO significant effect on distance/technical performance — it does not evidence rotation risk; the fsi.training "~86% expert lineup accuracy" figure could not be found anywhere. The predictor stands on mechanics; re-anchor congestion-rotation on lineup-news data. |
| Recency-weighted per-90 volume rates blended with positional baseline | ScoutingStats methodology verified near-verbatim ("recency-weighted per-90 output, blended with a positional baseline, scaled for the match-up, calibrated against historical results"); Bookie Bashing xSOT workflow (tools exist) | **Citation correction:** arXiv 2508.04008 is NOT a player-level NB shot regression — it is Skripnikov/Cemek/Gillman's TEAM-level count-response GAM (and the same research group as the SAGE citation below — one team, not independent evidence lines). |
| Pre-match odds as game-state proxy (favorite status, implied team goals, expected script) | Syzygy Analytics "Game States II" (July 2025, verified — leading teams take ~5.1 fewer shots/90 while xG moves only ~0.2/90); Skripnikov, Cemek & Gillman 2026 (SAGE, DOI 10.1177/22150218261454824, verified) | Shots ARE far more game-state-sensitive than xG. **Corollary (verifier):** game state adds little for GOALS props (xG barely moves) — this feature's prop list is shots/SOT/tackles/passes, not goals. |
| Set-piece and penalty duty | RotoWire set-piece takers content (verified, incl. 2026 WC all-48-teams article); setpiecetakers.com (live, free, daily); penalty xG ~0.76 (Understat convention; Opta 0.79) | **Corrected magnitude:** PL dead-ball goal share was 20.6% ex-penalties in 2024-25; ~25% ex-pens / 28.3% incl. pens only in the record 2025-26 season. Say "a fifth to a quarter, penalties extra." Duty changes still create instant ceiling shifts. |

**Tier 2 — meaningful, add second**

| Predictor | Evidence | Notes |
|---|---|---|
| Team possession share / tactical style (passes props) | betsmart guide verified (possession-team CMs/CBs "routinely complete 50 to 80 passes per match") | **Two verifier nits:** 50–80 is passes COMPLETED — attempts run higher, don't transplant the number into an attempts model; possession share is partially redundant with odds-implied favorite status — watch double-counting. |
| xG/90, xA/90 (non-penalty) for Goals/Assists props | ScienceDirect S2773186323000282 (ML position-adjusted xG); Understat npxG/xA standard usage; American Soccer Analysis binomial-on-shots work | Strong for goals/assists; **redundant with shots/90 for shot-count props** — don't double-feature. |
| Opponent PPDA / defensive block depth | PPDA explainers with team data (Match Engine Insights, EPL Index, Footballizer); Syzygy shot-quality-vs-volume findings | Directional per prop: high press suppresses opponent pass counts; deep block RAISES shot attempts while suppressing quality. Matchup modifier, partially redundant with possession/odds. |
| Opponent volume-allowed by position | adamchoi.co.uk prop-stat cuts (page verified; tackles-cut depth not directly confirmed — JS-rendered); top-down sportsbook allocation practice | Adds matchup specificity below team-style features. |
| Opponent take-on volume / possession deficit (tackles) | RulesofSport tackles analysis (Saka most PL take-ons 22/23); FPL Defensive Contribution per-90 analyses (tackles+interceptions among most repeatable stats) | Tackles are opportunity-driven. |
| Home/away | MDPI Appl. Sci. 2025 (home effect on individual performance — "small"); arXiv 2205.07193 (causal, EPL); PLOS ONE empty-stadium studies | Real but small; partially double-counted by odds features — keep the coefficient small. |

**Tier 3 — marginal or refuted (named reason)**

- **Formation label / app position tag — downgraded.** Noisy vs actual role (wing-back vs winger); no source demonstrates lift beyond per-90 profiles; FPL DEFCON analyses show role-not-label drives defensive volume. Use observed role from recent matches.
- **Standalone SOT/90 or on-target "skill" — refuted as a headline feature.** Accuracy is noisy and regresses hard; model SOT as shots × heavily-shrunk on-target rate (Action Network + betsmart: volume-not-finishing is why SOT props are playable; Bookie Bashing's own model made only 0.68% ROI over 1,183 bets — margins are thin).
- **Recent-form streaks** beyond the recency-weighted per-90 blend — adds little once minutes and rates are in.

### 5c. Minimal viable feature set (v1)

1. **Minutes mixture:** P(start) × (minutes | start, with early-hook mass at 60–75) + P(sub cameo) — re-run/export at lineup confirmation (~60–75 min pre-kickoff), or price P(start) explicitly.
2. **Per-90 volume rates** (shots, SOT-as-shots×shrunk-rate, passes attempted, tackles, saves) shrunk to positional/role priors.
3. **Odds-implied game state** (favorite status + implied team goals) as the shot/pass environment scaler — reuses Feed 2 odds infra.
4. **Set-piece/penalty duty flags** (setpiecetakers.com / RotoWire).
5. **Per-prop dispersion calibration** on realized outcomes, per league, matched to each app's grading feed.

Start with the props ESPN's free feed can grade (shots, SOT, goals, assists, saves, fouls); add passes/tackles only when the paid or scraped source (5d) is wired.

### 5d. Data sources

| Name | What | Access | Cost | Verified status |
|---|---|---|---|---|
| ESPN site.api (soccer) | Per-match player stats: goals, assists, totalShots, shotsOnTarget, fouls, offsides, saves, shotsFaced, goalsConceded, cards, subIns. **NO passes, NO tackles, NO minutes at player level** (team level has all three). ~80+ league slugs incl. eng.1, usa.1, mex.1, uefa.champions, fifa.world | REST, no auth: /scoreboard?dates=YYYYMMDD, /summary?event={id}. Datacenter-friendly | Free (unofficial) | **OK — verified live 2026-07-11** on WC event 760511, gap confirmed exactly. Expect league pauses (MLS scoreboard empty during WC break) |
| API-Football (api-sports.io) | The passes/tackles/minutes gap-filler: per-fixture player stats (minutes, passes total/key, tackles, duels, dribbles, rating), 1,200+ leagues | REST with key: /fixtures/players?fixture={id} | **~$19/mo Pro is the realistic floor** (7,500/day); Ultra $29/mo | **MISDESCRIBED, corrected:** free tier is limited in available seasons (historically 2021–2023) and almost certainly excludes current-season data — the "free 100 req/day workable slate" plan is invalid. Marketing sites 403 datacenter fetchers; "datacenter-friendly" unproven for the v3 API. Confirm season coverage with a live key before architecting |
| MLS unofficial stats API | Per-player per-match Opta-definition stats | Documented in the akeaswaran gist (~4–5 years old) | Free | **BROKEN — verified:** the gist's exact routes (stats-api.mlssoccer.com/v1/players/matches, /v1/matches, sportapi.mlssoccer.com/api/matches) all returned HTTP 404 on 2026-07-11. The MLS passes/tackles plan has a hole; endpoints must be re-discovered from mlssoccer.com browser traffic |
| Understat | Player shots, xG, xA, npxG, key passes + shot-level coords/situation — the main FREE xG source post-FBref | Scrape of embedded JSON (understatapi / worldfootballR / soccerdata) | Free | **OK — verified:** exactly EPL, La Liga, Bundesliga, Serie A, Ligue 1, RFPL; current through 2026. No MLS/Liga MX |
| FBref / Sports Reference | **Lost ALL Opta advanced stats ~Jan 23, 2026** (Stats Perform terminated the agreement — confirmed via Awful Announcing; followed StatsPerform's exclusive FIFA WC data deal). Basic stats/schedules remain | Scrape; 10 req/min or ~1-day IP jail | Free | **OK (status change confirmed) — do not build on it.** Historical archive mixes StatsBomb (pre-Oct 2022) and Opta definitions — corrupts naive multi-season training sets |
| Sofascore unofficial API | Full per-player stats (passes, tackles, minutes) for essentially every league incl. Liga MX and women's; **one of Underdog's named graders for Liga MX / Argentine Primera / women's leagues** | ScraperFC Sofascore module (live, verified); datacenter fingerprint-blocking real (curl_cffi/residential fixes documented) — LOCAL-ONLY Camoufox pattern | Free (fragile) | **OK** — the "403s after ~500–1500 requests" threshold is community lore, not in any docs; don't engineer around that number |
| FotMob | Per-match player stats; Underdog's second grader for Liga MX/women's | Requires signed x-fm-req header since late 2024; **soccerdata PR #745 added header support** (issue #742 closed) — maintained but fragile. LOCAL-ONLY | Free (scrape) | **OK — corrected:** "broke soccerdata" is stale; a maintained workaround exists |
| WhoScored (Opta mirror) | Full Opta per-match player stats | **ScraperFC dropped WhoScored** (current modules: Capology, ClubELO, FBref, Sofascore, Transfermarkt, Understat) — needs soccerdata's WhoScored scraper or bespoke browser automation; Incapsula-protected, LOCAL-ONLY | Free (high effort) | **MISDESCRIBED, corrected** on the ScraperFC route |
| StatsBomb Open Data | Free event-level data (xG, freeze frames) for selected competitions/WCs — OFFLINE dispersion/definition calibration only, not current-season | GitHub + statsbombpy | Free — research/genuine-interest use with mandatory attribution + logo | **OK with a harder license caveat:** betting-model calibration may strain the research framing — read LICENSE.pdf before shipping |
| adamchoi.co.uk | Per-player SOT/fouls hit-rate tables with opponent context — validation/sanity only | Scrape (JS-rendered) | Free | **OK** (tackles-cut depth unconfirmed) |
| Sportmonks | Commercial fallback: 2,500+ leagues incl. MLS/Liga MX, per-fixture player stats | REST with key | **EUR 29/mo Starter (any 5 leagues)** + **xG add-on ~EUR 24/mo**; free plan covers only Danish Superliga + Scottish Premiership; 14-day trial | **MISDESCRIBED (pricing), corrected** |
| Existing odds feed / The Odds API | Soccer h2h + totals for the game-state feature; soccer_usa_mls and soccer_mexico_ligamx keys confirmed | Existing edge/leagues.py pattern; 500 credits/mo free | Provisioned / free tier | **OK — with the explicit note that The Odds API has NO soccer player props** (props only for selected US sports) |

### 5e. Distribution choice per prop type

| Prop | Distribution | Basis |
|---|---|---|
| Goals | Poisson (lambda from npxG projection + penalty share), or binomial-per-shot | American Soccer Analysis: binomial (n=shots) beat Poisson by ~23% avg error at team level; low player means (0.05–0.6) make lambda quality dominate |
| Shots | Negative binomial | Overdispersion well-documented (Scarf et al.: "Frank's copula with negative binomial marginals most appropriate for shots data" — **this citation remains unchecked by the verifier**; the previously-cited arXiv paper is team-level, not player shots). Drivers: minutes variance, game state, role shifts |
| Shots on Target | Poisson (industry standard) or mild NB, as shots × shrunk on-target rate | Bookie Bashing documents reverse-Poisson xSOT pricing by trading teams; mirrors the sigma-gated approach in edge/lines.py |
| Passes attempted | NB or normal at high counts, **conditioned on the minutes mixture** — honest version is a two-component (start vs sub) mixture with a fat left tail | Means 20–90+; biggest dispersion drivers: early sub, red card, possession swing |
| Tackles | Poisson/NB, low counts, modest overdispersion | Opportunity-driven (opponent possession/dribble volume); FPL DEFCON data shows tackles+interceptions among the most consistent defensive stats |
| GK Saves | NB (Poisson mixed over opponent SOT) | Saves = opponent SOT (overdispersed, game-state-driven) − goals; underdog keepers systematically high-volume |
| Fantasy Score | Monte Carlo the correlated components — no single parametric fit | Goal=10 dominates the right tail; normal approximations badly misprice it (sportsbook practice: 10k match sims) |
| Minutes (latent) | Bimodal mixture: P(start) × (~90 with 60–75 hook mass) + P(sub) × cameo | The structural difference from MLB — every count prop is a compound over this mixture |

### 5f. Pitfalls

- **Rotation + the 60–75-minute hook is the dominant failure mode:** lineups confirm ~60–75 min pre-kickoff; the MLB fixed morning-export cadence does not transplant — re-run at lineup release or price P(start).
- **Grading definitions:** passes = ATTEMPTED on both apps (verified); PP tackles = attempted (verified); **Underdog tackles definition unverified — check before training.** Opta pass definition excludes crosses/throw-ins/keeper throws.
- **Grading truth differs by app AND competition:** Underdog uses Opta for domestic/UEFA/international majors but **SofaScore & FotMob for Liga MX, Argentine Primera, women's leagues** (verified) — match the ground-truth feed per league. PP lists four partners without a per-sport breakdown.
- **The FBref rug-pull (Jan 2026):** most public soccer-modeling tutorials assume FBref passes/tackles/xG that no longer exist; its archive also mixes StatsBomb/Opta eras — same player-match, different tackle counts.
- **ESPN's free feed can't grade passes/tackles/minutes props** — those require API-Football ($19/mo realistic), a re-discovered MLS endpoint, or LOCAL-ONLY scrapes.
- **Shot/SOT definition edge cases move 1-unit lines:** blocked shots count as shots but not SOT; crosses judged as passes don't count as shots; own goals count for neither; a single judgment call flips a 1.5/2.5 grade.
- **Game state contaminates training data:** trailing teams shoot more at lower quality — rates fitted on unadjusted history bake in past script luck (Skripnikov et al. 2026 adjust for exactly this).
- **Competition heterogeneity:** no single free source covers EPL + MLS + Liga MX at pass/tackle granularity — budget per-league adapters exactly as edge/leagues.py already does.
- **Small samples vs MLB:** 34–38 league games, role moves, international breaks — hierarchical shrinkage and slower recency decay matter much more.
- **Extra time in cup ties:** verify per app whether props grade regulation+stoppage only (typical) or include ET — not fully verified per app; check house rules before launch.
- **Anti-scraping reality:** Sofascore fingerprints datacenter traffic, FotMob needs signed headers, WhoScored is behind Incapsula, fbref 403s datacenter — every rich free player-stats source is LOCAL-ONLY residential territory; ESPN site.api is the only proven datacenter-safe player feed and it has the stat gap.

---

## 6. Cross-sport synthesis

### 6a. What the MLB template already provides vs what must be built new

**Reusable as-is (sport-agnostic, shipped):**

- `shrink()` pseudo-count regression, clamp-ratio matchup multipliers with graceful degradation + data_gaps recording.
- The `project_prop` pure-glue pattern (fetching/caching in scan, math pure and testable).
- Poisson/NB/Normal survival math (`edge/stats.py`), `translate_p_over` with sigma gates and tail-price guards (`edge/lines.py`).
- The **entire calibration loop** (`edge/calib.py`): invert closing prices to mu, iterate c_hat, bootstrap CI, n≥50/n≥150 gates, cross-line log-loss validation — already multi-league via REALIZED (mlb + wnba extractors exist).
- Feed 2 line ingestion (PP/UD browser-context fetch, "<Stat> O/U" aliases, DK LOCAL-ONLY Camoufox), `edge/leagues.py` registry, envelope health, board/focus export, the logistic calibrator.

**Must be built new, and it is more than "a stat feed + a mu formula" per sport:**

| Gap | Sports affected | Why the MLB pattern doesn't cover it |
|---|---|---|
| Opportunity is a latent distribution, not a point estimate | WNBA (minutes), Soccer (bimodal start/sub mixture), Tennis (bimodal set count), CS2 (rounds incl. OT tail), LoL (game length for CS) | MLB uses point-estimate PA-by-slot / IP heuristics; these sports need the opportunity **distribution** compounded into the count model |
| Joint simulation for combos/fantasy | All five (WNBA combos + Fantasy Score; Tennis Fantasy Score; LoL fantasy; Soccer fantasy; CS2 K+A) | MLB props are univariate; combo props are sums of positively correlated components — independent convolution understates variance (verified per sport: LoL cross-map corr → 1.26× inflation; tennis components; WNBA shared minutes) |
| Market anchor as a modeling input, not just a translation target | Tennis (Elo loses to bookmaker consensus 70 vs 72 — anchoring mandatory), LoL (series→map win-prob conversion), Soccer (odds-implied game state), CS2 (rounds/win-prob from odds) | edge/lines.py translates prices; these models consume devigged win probs as features |
| Conditional (not marginal) dispersion calibration | LoL explicitly (marginal var/mean ~2+, conditional ~1.0–1.15); CS2 (2.3 → ~1.4 rounds-conditioned); same logic applies everywhere | Fitting c on marginal data while also modeling context double-counts variance and overprices tail overs — calib.py needs a conditioning hook |
| Lineup/roster gating + late re-export | Soccer (lineups 60–75 min pre-KO), WNBA (injury feed per slate), CS2/LoL (stand-ins, Fearless-era roster churn) | MLB's confirmed-starter gate is the seed; soccer breaks the fixed export cadence outright |
| Per-app, per-competition grading-feed mapping | Soccer (Underdog: Opta vs SofaScore/FotMob by league), CS2/Tennis (retirement/void and OT rules per app) | MLB has one stat authority; REALIZED extractors must become (league, app) keyed where graders diverge |

### 6b. Shared machinery opportunities (build once, use five times)

1. **A compound count engine:** `P(over) = E_opportunity[ P(count > line | opportunity) ]` with pluggable opportunity distributions (minutes mixture / rounds / set-count / length) and pluggable conditional count laws (Poisson/NB/binomial-thinning). This one abstraction covers WNBA points, CS2 kills, tennis aces, soccer passes, and LoL kills.
2. **A generic Monte Carlo combo scorer:** one shared environment draw (minutes/rounds/win-loss) → conditional stat draws → arbitrary linear fantasy formula per replicate. Directly reusable for PP/UD/HotStreak fantasy props in all five sports.
3. **Binomial-thinning module** (count × stable share): CS2 headshots (kills × HS%), LoL assists (team kills × KP share), soccer SOT (shots × shrunk on-target rate), WNBA 3PM (3PA × 3P%).
4. **Devig-and-anchor module** extending Feed 2's one-sided devig: series→map/period conversion (LoL), moneyline→win-prob feature extraction (all).
5. **Conditional dispersion calibration** added to calib.py (fit c on residuals given the modeled context), plus per-(league, app) REALIZED extractors.
6. **LOCAL-ONLY scrape lane** (existing Camoufox/residential pattern) formally shared by: DK (existing), Sofascore/FotMob/WhoScored (soccer), TeamRankings (WNBA), Pinnacle guest API (LoL/esports), PrizePicks CS2/LoL league confirmation.

### 6c. Recommended build order

Scored on **data availability × prop volume × model tractability**, using only verified facts:

**1. WNBA — build now.**
Data: the strongest position of the five — ESPN site.api already wrapped in edge/data/wnba.py with DNP handling, REALIZED["wnba"] already in calib.py, weekly calibrate-dispersion.yml already proven in CI for WNBA, and bulk history free via the corrected sportsdataverse-data path. Prop volume: in season now (through Sept 24), full PP/UD boards. Tractability: the closest structural match to the MLB template (rate × opportunity, NB + calibrated c); the only genuinely new piece is the minutes model. The market-softness edge (betstamp) is a decaying hypothesis — another reason to move first and re-measure it on Feed 2 immediately.

**2. League of Legends.**
Data: the free stack is **fully verified working from this machine** (Oracle's Elixir daily CSVs through 2026-07-11, lolesports API with format gating, Leaguepedia rosters, open Underdog endpoint). Tractability: high — the variance decomposition is already done (role → win prob → kill environment reaches R²≈0.49), the dispersion structure is mapped (conditional ~Poisson), and the model is a hierarchical share allocation, not a new simulator. Prop volume: currently thin (MSI window) — which is exactly why building and backtesting now, to be calibrated when regular splits resume, costs nothing in missed slates. Open items before live: PP league_id via browser fetch, series→map win-prob conversion, per-app fantasy formulas.

**3. CS2.**
Data: bo3.gg verified live and rich, but it is a single undocumented dependency with no ToS, the role field is null in practice, and **Underdog CS2 availability is currently unverified** — two material risks LoL doesn't have. Tractability: high (compound rounds→NB, probe priors in hand, HS thinning). Prop volume: PP CS2 lines corroborated by multiple third parties. Sequencing it after LoL lets the compound-count and thinning modules built for LoL/WNBA be reused, and gives time to confirm UD inventory and the OT-grading house rules (a hard launch gate).

**4. Soccer.**
Prop volume is the largest of the five (year-round club calendar, deepest per-app prop menus, PP scoring verified in full detail) — but data availability and tractability are the worst: FBref's Opta stats are gone, the free MLS endpoint is **verified broken (404)**, API-Football's free tier is not production-viable (budget $19/mo), passes/tackles/minutes are absent from the one proven free feed, grading truth fragments by app × competition, and the minutes mixture + lineup-timing problem breaks the export cadence. Pragmatic path: a narrow v1 on the props ESPN can fully grade (shots, SOT, goals, saves) targeting the 2026-27 European season, expanding to passes/tackles once API-Football Pro (with confirmed current-season coverage) or a re-discovered MLS endpoint is wired.

**5. Tennis.**
Highest model-build cost of the five: the literature-correct architecture is a point-level Markov/Monte Carlo engine (a genuinely new machine — MLB's closed-form survival math doesn't apply), and Kovalchik's results make market/Elo anchoring mandatory on top of it. Data took two verified hits: the canonical Sackmann repos are gone, and Tennis Abstract's claimed endpoint was false (real path = CGI-page scraping of `matchmx`). **WTA is currently unbuildable free** (no history mirror, no surface-speed data, ATP-only fresheners) — so even a finished build is ATP-only, halving prop volume. The retirement-grading asymmetry (PP vs UD) also needs re-confirmation before any unders exposure. Build last, ATP-only, with api-tennis.com ($40/mo) as the pre-priced fallback if the scrape stack proves too fragile.

**Order: WNBA → LoL → CS2 → Soccer (narrow, then full) → Tennis (ATP-only).** Each step reuses machinery from the previous (minutes-mixture → compound-count engine → thinning + combo simulator → odds-as-feature → full match simulator), so the marginal build cost falls even as sport difficulty rises.