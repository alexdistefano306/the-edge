# The Edge — Daily Runbook (evaluation mode)

How to run the focus → skill → picks → slip → settle loop each night. Evaluation mode =
paper: you size and track slips exactly like real bets and look for consistent slip-level
ROI before risking money. (Per-leg hit rate is not the metric — losing parlays at 80%/leg is
the failure mode.)

---

## One-time first-run pre-flight (do once)

Confirm the plumbing before the first real night, so it fails fast on setup — not at midnight:

1. **Skill is v3.0 (installed).** In Claude Desktop, run `/the-edge` and confirm the banner
   says **v3.0**. If it still says v2.0/v2.1, the bundle wasn't uploaded — upload
   `the-edge.skill` via Claude's skill UI (see "Updating the skill" below) and re-check.
2. **Supabase `picks` table has the `bet_status` column** (STRONG BET / BET / NO BET) —
   part of the base schema (`migrations/0001_pickstore.sql`).
3. **Vercel prod env vars live:** `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` (or
   `SUPABASE_ANON_KEY`). Values come from the Supabase project settings — never commit
   them; the repo is public.
4. **Bets table exists** — the Supabase `bets` table, also from `migrations/0001_pickstore.sql`.

---

## Nightly loop

1. **Scan** runs automatically (`scan.yml`, hourly midday→evening ET). To force a fresh board:
   `python -m edge.scan --publish`.
2. **Open the dashboard** → the board shows tonight's ~15 **focus** props.
3. **Export focus** → click **"Export focus"** (leave "include lines" OFF — the skill reasons
   blind). It copies a JSON array to your clipboard. *Don't re-scan after this* until you've
   built your slips, or the focus set can shift under you.
4. **Run the skill** → in Claude Desktop, type `/the-edge`, then **Ctrl+V** the focus list.
   The skill reasons blind through Step 5.
5. **Line Reveal** → at the verdict the skill needs the line. If it didn't self-source one,
   it asks you once: paste tonight's lines as `Player | Prop | Line | Book`, **one per line**.
   - Use the line from the **DFS app you'll actually bet** (PrizePicks / Underdog) — *not* a
     sportsbook. That's the line the Ledger settles against.
   - If the skill already found a line, just **confirm** it rather than re-pasting.
6. **Picks log to Supabase** → every pick (BET and NO BET) lands in the Supabase **picks**
   table with Confidence, **Bet Status**, verbatim prop_type, ET Game Date, and the model
   version. From Claude Desktop the skill writes via the Supabase MCP; from Claude Code the
   write path is `python scripts/log_picks.py picks.json` (reads `SUPABASE_URL` +
   `SUPABASE_KEY` from the git-ignored `.env`).
7. **Builder** → open the **Builder** tab. Your focus legs show with the skill's Confidence +
   **Bet Status** badge. Build a slip from the **BET** legs; watch correlation flags + the
   cross-book routing. Set the stake via the **¼-Kelly suggested** value (adjust the bankroll
   field; "use" prefills it).
8. **Send to Ledger** → creates a **Pending** row in the Bets table.
9. **Settle** runs overnight (`settle.yml`, ~12am/2am/9am ET) and grades each leg from the box
   score → Win / Loss / Partial + P/L.
10. **CLV** runs overnight too (`clv.yml`, ~4am ET) and scores every pick against its
    closing line — see the dashboard's **CLV** tab. Positive avg CLV (and BET picks
    beating NO-BET picks) is the leading indicator the edge is real, long before
    win/loss records mean anything.

---

## Decision rules (pre-registered 2026-07-09)

Written BEFORE real staking so results can't move the goalposts. Editable until the
first real slip settles; frozen after.

**Per-feed graduation** — a feed's stakes may scale only when ALL of:
≥50 settled slips · ROI > 0 · avg CLV > 0 (reasoning feed: picks CLV; EV feeds: retro
feed-CLV from archives).

**Per-feed kill** — a feed retires (no appeals, no "one more week") when:
≥100 settled slips AND ROI < −8%.

**Skill revision** — the Eval tab's 25-decided-picks banner, as built. Every revision
bumps Model Version so cohorts stay comparable.

**Staking** — nightly total across ALL feeds ≤ 5% of bankroll · single slip ≤ 1% ·
if a rolling week draws down ≥ 10% of bankroll: two nights off, no exceptions.

---

## Live nights (Feed 3)

1. Start the engine at first pitch: `python -m edge.live_run_cli` (repo root; Ctrl+C to stop).
   First run: `pip install -r requirements.txt` — includes `truststore`, which the engine
   auto-injects so AV HTTPS-scanning (Avast on this box MITMs the sportsbooks) doesn't
   SSL-block Pinnacle/FanDuel. Without it the books are unreachable locally → no alerts.
2. Open the dashboard locally beside it (`cd dashboard && npm run dev`) → **Live** workspace.
   The deployed site always shows "engine offline" — live is local-only by design.
3. Alerts open at **+4.0 pts** vs the sharp-book consensus and expire the moment the edge
   closes. The context line (Ks/pitches/inning) is GUMBO game state, not a verdict.
4. Execution is your thumb in the Underdog app. Log anything you take in the **Ledger**
   with feed **live-ev** (2+ legs, same platform) so live P/L reports separately.
5. Every alert and snapshot lands in `live/YYYY-MM-DD.db` — the night is evaluable later
   whether or not you bet. No conclusions before 50 settled live-ev slips.

---

## Settle: confirming it ran

- GitHub → repo **Actions → settle** → the latest run should be green. The log prints
  `Settled: N  Skipped (box score not posted yet): M`.
- **Manual fallback:** the Ledger's **W / P / L** buttons cover anything the auto-settler
  skips (box score never posted, odd prop type). Power, Flex (including partials), and
  single-bets all auto-settle.

---

## No-BET nights & skipping days

- A night where the skill returns **all NO BET**: the picks still log (calibration data), but
  you build **no slip**. That's normal, not a failure.
- **Skipping a day is fine** — the evaluation sample is per-pick, not per-day. Don't force junk
  slips to "not miss a day"; that poisons the sample.

---

## Updating the skill (when the v3.0 markdown changes)

The live `/the-edge` is an **uploaded** Claude Desktop skill, not the repo file. To deploy a
change: rebuild the bundle (`the-edge.skill`, already built from `the-edge-SKILL-v3.0.md`) and
**upload it through Claude Desktop's skill UI**. Editing/committing the repo `.md` alone does
**not** change what `/the-edge` runs. After uploading, re-run step 1 of the pre-flight to
confirm the v3.0 banner.

---

## The review ritual (learning loop)

The **Eval** tab shows a "Review due" banner every 25 decided picks under the current
Model Version. When it fires:

1. Open the Eval tab in a session with Claude.
2. Read the worst cohorts first — lowest hit-rate Edge Type / Key Factor slices with
   real sample sizes — and pull those picks' **Reasoning** cards from the Supabase
   `picks` table (`reasoning` column). Read what the logic actually said; don't guess
   from the tags.
3. Decide specific skill changes (weighting, a heuristic to kill, a factor to demand
   an ingestor for). Ship them; rebuild + re-upload the skill bundle.
4. **Bump Model Version** (v3.1 → v3.2) in the skill. This resets the banner and keeps
   cohorts comparable — the next 25 picks measure whether the change actually helped.

Never rename a Key Factors tag (it orphans history). Add tags only alongside the data
ingestor that feeds them.
