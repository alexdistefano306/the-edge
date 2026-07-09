# The Edge — Verdict Pack (Backtest + Digest + Decision Rules) — Design

*2026-07-09 · from the product-brainstorming session · theme: the build queue is empty and zero real nights have run — the only additions worth making now are ones that make the verdict arrive faster or make the operator more likely to keep showing up until it does.*

## A. Retro-backtest the model from the archives (the big one)

**Why:** the 50-decided-picks bar gates conclusions about the *skill*. The *model's* leans need no waiting: the Blob `lines/*.json` archive already holds weeks of nightly snapshots — every prop's closing line, `prob_over`, and `lean` — and MLB box scores for those dates are fetchable today. Grading them retroactively yields hundreds of decided model-leans immediately: a real calibration read before the first live pick settles.

**What:**
- `edge/backtest.py` (pure): walk archived snapshots grouped by ET slate date (reuse `edge.clv.stamp_to_et_date` + `pick_key` conventions; keep an independent walker that captures `line`, `prob_over`, `lean` at each key's **last appearance per date** = closing state); grade each closing lean against the actual stat (`over`/`under`/`push`); aggregate a report: calibration by `prob_over` bucket (5-pt bins, hit rate of OVER + sample), lean accuracy (OVER/UNDER leans only; neutral "lean" skipped; pushes excluded), by prop type, date range + totals.
- Day grading needs **no player-id resolution**: for each date, fetch the schedule → all final game boxscores → one `{lowercased player name: {strikeOuts, hits, totalBases}}` map per date (name-keyed, the system-wide join convention). Covered prop types = the three the model projects (`Strikeouts`, `Hits`, `Total Bases`; snapshot rows with null `prob_over` are skipped).
- `edge/backtest_run_cli.py`: lists all `lines/` blobs (reuse the CLV job's listing pattern), downloads, grades, prints the report, and writes the artifact to `docs/backtests/<date>-model-backtest.json` + a short `.md` summary — committed, so the baseline is on the record.
- Honest caveats recorded in the artifact: closing-line grading (not pick-time), survivorship of pulled props (scratches graded only if the player actually played), name-match misses counted and reported, small per-bucket samples flagged.

## B. Nightly digest push (adherence)

**Why:** the system is pull-based; personal systems die when the ritual fades. A push notification inverts it.

**What:** `edge/digest.py` (pure `build_message(board, ev_board) -> str`, ≤2000 chars, fail-soft when either input is missing) + `edge/digest_run_cli.py` (fetch both public Blob JSONs, POST to a Discord webhook) + `.github/workflows/digest.yml` (cron `0 21 * * *` ≈ 5 pm ET + manual). Message: date, focus count, top-3 focus props with model edge, Market EV top rows ≥ +3 pts with source health, and the dashboard link. Secrets: `DISCORD_WEBHOOK_URL` (user creates the webhook — 2-minute manual step), plus `BOARD_BLOB_URL`/`EV_BLOB_URL` as repo secrets. No webhook configured → workflow exits 0 with a notice (feature is opt-in).

## C. Pre-registered decision rules + stake guardrails (integrity)

**Why:** the classic failure of gambler-with-a-spreadsheet is moving goalposts after seeing results. Register the rules before the first dollar.

**What:**
- Runbook section **"Decision rules (pre-registered 2026-07-09)"** with concrete defaults (editable now, frozen once real staking starts): per-feed graduation = ≥50 settled slips AND ROI > 0 AND avg CLV > 0 → stakes may scale; per-feed kill = ≥100 settled slips AND ROI < −8% → feed retires, no appeals; skill review = existing 25-decided banner; staking = nightly total ≤ 5% of bankroll across all feeds, single slip ≤ 1%, one-week drawdown ≥ 10% of bankroll → two nights off.
- StatusBar risk line: `risk $today-staked / $cap` where cap = 5% of the localStorage bankroll and today-staked sums today's slips (already fetched for the P/L figure); turns amber at the cap. Display-only — the guardrail is the pre-registered rule, the UI just keeps it visible.

## Out of scope

Automated stake blocking (display-only v1). Telegram/email transports (Discord first). Backtesting the skill (impossible — its picks didn't exist) or the EV feed (its archives are days old; retro-CLV later as parked). Any model changes — the backtest *reads*; changes come after its results are read.

## Sequencing & evaluation

One plan, three phases (A → B → C), three small PRs. Success: (A) a committed backtest report with ≥200 graded leans and a readable calibration table — then a session to read it; (B) a digest lands in Discord at 5 pm; (C) rules committed + risk line visible. The project's next bottleneck after this ships is deliberately non-technical: run nights.
