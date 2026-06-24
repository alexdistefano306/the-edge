# The Edge — Betting Layer (odds-aware profitability) — Design

*Date: 2026-06-23. Status: approved design, ready for implementation plan.*

---

## Context

The Edge's prediction front-half is live (cloud scan → board.json → dashboard), but the
system has **0 graded picks** and no notion of whether a pick is *profitable to bet*. This
design adds a **betting layer**: it makes The Edge odds-aware and money-aware **without**
turning it into a value/EV model. Reasoning still selects what to believe; the betting layer
decides whether that belief is profitable and where to place it.

### Recorded decisions (deliberate changes to prior scope)

1. **Scope expanded.** The project's prior mandate was "prediction accuracy only —
   payout/promo optimizer explicitly out of scope." The user has intentionally reversed this:
   a betting/profitability layer is now in scope. Project memory will be updated to match.
2. **CLV dropped from the graduation bar.** The user does not care about beating the market.
   The old bar ("…and show positive CLV") is replaced. New bar: **calibrated model + actually
   profitable** (paper loop proves accuracy; real-money ledger proves profit).
3. **Dashboard will surface odds + edge.** This updates the earlier taste constraint of "no
   live betting-market/EV panels." Odds and edge are now shown — but styling stays restrained
   (a column, not a broadcast EV panel), and **reasoning remains the selector**; odds never
   drive which props are picked.

---

## The core metric: edge, not "safety"

A pick makes money **iff our hit rate beats the breakeven the payout demands** — nothing else.
A safety/tier label (how likely the *book* thinks a prop is) is irrelevant and misleading:

- An 80%-implied prop (-400) needs **80%** to break even. Hit it 58% → catastrophic loss.
- A 55%-breakeven prop hit at 80% → ~**+29% ROI**. Same conviction, far more profitable.

So every priced prop carries exactly one decision number:

> **edge = my_P − breakeven**

| Term | Source |
|------|--------|
| `my_P` | **Ours.** Model `P(hit)` at board time; the v3.0 skill's conviction at pick time. Never the market. |
| `breakeven` | The implied probability of the **payout actually offered** (see below). No de-vig — we don't estimate the market's true probability, only whether we clear the price we're charged. |
| `edge` | `my_P − breakeven`, in probability points. Bet/rank by this, **agnostic to favorite vs. dog.** |

There is **no pre-filter by implied probability**. A +18-pt edge on a coin-flip-priced prop
beats a −5-pt edge on a lock. The board sorts by edge.

### Honest dependency
Edge is only as trustworthy as `my_P` is *real*. Today `my_P` is the model's estimate; we do
not yet know our true hit rate by prop class. The **learning loop** (run in parallel — see
§Roadmap) converts `my_P` from a guess into a *measured, calibrated* number. Until then, edge
is directional, not gospel. This is stated on the dashboard, not hidden.

---

## Where breakeven comes from

### Underdog — real odds, free, already downloaded
Underdog's `over_under_lines[].options[]` ships per-side **`american_price`** and
**`payout_multiplier`** in *both* the v5 endpoint we already pull and v6. The current parser
reads only `stat_value` and **discards the odds.** Verified in the captured sample:

> Framber Valdez — Strikeouts O/U 4.5 → `higher` **-157** (`payout_multiplier 0.82`),
> `lower` **+115** (`payout_multiplier 1.03`). 1,121 MLB lines, 6,650 priced options in the sample.
> (This is one juiced line, **not** a typical price — see distribution below.)

**For DFS, `breakeven` comes from the *realized slip payout*, not the tagged odds** — see
"The breakeven model" below. The tagged `american_price` is captured as reference (and for
single-bet books later), but does not drive the DFS decision.

**Underdog pricing is per-prop and per-side, and highly variable** — which is the whole reason
we read the real number rather than assume one. From the sample: the default/balanced line is
**~-112** (52.8% breakeven; the single most common value across all sports), the **MLB median
side is ~-104** (51.0%), and favorite sides juice up to -250 / -556 with plus-money on the
other side. Consequence: a common -112 Underdog line is *cheaper* than PrizePicks' assumed
-122, while a juiced Underdog favorite is far worse — so **no Underdog-vs-PrizePicks
generalization holds; the cheaper home is decided per prop, from the real prices.**

**Verified facts (from `ud_v6_sample.json`):** every option carries `american_price` — odds
are **not** gated behind a multiplier (2,047 priced picks sit at a plain 1.0x). `decimal_price`
matches `american_price` exactly (0 mismatches in 2,047), so there is **no hidden JSON
discrepancy.** ~29% of lines are single-sided (only Higher *or* Lower priced).

### The breakeven model — DFS prices off the realized slip payout
You never get the tagged odds on a pick'em entry; you get the **slip payout**, and
`payout_multiplier` is the lever. Verified against the sample: `decimal_price ≈ 2.0 ×
payout_multiplier` (median ratio exactly 2.000) — the multiplier *is* the odds. So:

> **breakeven_DFS = 1 / (efficient_slip_per_leg_decimal × payout_multiplier)**

`efficient_slip_per_leg_decimal` = the per-leg decimal of the platform's **most efficient slip**
(the size with the lowest per-leg breakeven), computed assuming 1.0x legs:
- **Underdog** — most efficient = 2-pick Standard (3.5x) → base decimal **1.871** (-115).
- **PrizePicks** — most efficient = 5-pick Power (20x) → base decimal **1.821** (-122).

Worked (Underdog, base 1.871):

| Pick | Effective decimal | breakeven | ≈ American |
|---|---|---|---|
| 1.0x | 1.871 | **53.5%** | -115 |
| 0.73x | 1.366 | **73.2%** | -273 |
| 1.5x | 2.806 | **35.6%** | +181 |

This is correctly *worse* than the tagged -112 — we price what the slip actually pays, not the
optimistic JSON odds. PrizePicks standard picks are all 1.0x (no per-pick multiplier exposed)
→ flat **54.9% (-122)**. Net: a 1.0x Underdog pick (53.5%) is cheaper than a PP standard (54.9%),
because UD's 2-pick is more efficient than PP's best slip.

**Single-bet books** (Fliff/Rebet/Onyx) are the one exception — there you bet one pick at the
tagged `american_price`, so `breakeven = implied(american_price)`. Added in build ③.

The full slip schedules — and the **4-pick "trap"** (entries pay progressively worse than
parlaying tagged odds at higher counts) — drive **slip-size selection in build ③**, not
per-pick breakeven. Build ① uses the single best-efficiency base above.

### PrizePicks — synthetic price from the optimal slip
PrizePicks standard props carry **no** American number in the JSON (only
`odds_type` = standard/demon/goblin and a boolean `adjusted_odds`). Per the user's direction,
we **assume every standard PP prop is priced at the optimal-slip per-leg breakeven.** From the
current payout table (Power: 2=3x, 3=6x, 4=10x, 5=20x, 6=25x), per-leg breakeven (equal-prob,
all-must-hit) is:

| Slip | Mult | Per-leg breakeven | ≈ American |
|------|------|-------------------|-----------|
| 2 | 3x | 57.74% | -137 |
| 3 | 6x | 55.03% | -122 |
| 4 | 10x | 56.23% | -128 |
| **5** | **20x** | **54.93%** | **-122** |
| 6 | 25x | 58.48% | -141 |

**Optimal = 5-pick Power → `breakeven_PP = 0.549` (≈ -122).** Demon/goblin and Flex
(needs the partial-payout schedule) are out of scope for this build; Flex modeling belongs in
build ③.

### Coverage boundary
Edge is computable only where **both** a price **and** `my_P` exist:
- Price: Underdog props (`payout_multiplier` × efficient-slip base) or PrizePicks standard
  props (flat -122).
- `my_P`: stat types the model projects (currently Strikeouts, Hits, Total Bases). Other stats
  remain sourced/gradeable but carry no edge until projectors are added.
Props missing either are shown without an edge value (not hidden, not faked).

---

## Build ① — Odds scouting (this spec's deliverable)

Small, well-bounded, mostly *recovering data we already download.*

**Components**
1. **Underdog parser change** (`edge/data/underdog.py`): additionally extract, per line, both
   sides' `payout_multiplier` (the DFS breakeven driver) and `american_price` (reference / for
   single-bet books). Carry them on the normalized prop. Purely additive.
2. **`edge/odds.py`** (new, pure functions, no I/O):
   - `efficient_base_decimal(slip_table) -> float` — per-leg decimal of the most efficient slip
     (UD 2-pick 3.5x → 1.871; PP 5-pick 20x → 1.821). Slip tables as constants, updatable.
   - `dfs_breakeven(base_decimal, payout_multiplier) -> float` = `1 / (base_decimal × mult)`.
     PrizePicks standard → `mult = 1.0` → 0.549 (-122).
   - `american_to_implied(american) -> float` — single-pick breakeven for single-bet books
     (build ③) and reference.
   - `compute_edge(my_p, breakeven) -> float`.
3. **Board assembly** (`edge/board.py` / `edge/scan.py`): for each prop attach, per available
   platform, `{platform, payout_multiplier, american_price (ref), breakeven, my_P, edge}`. Sort
   the board/focus set by best available edge.
4. **Dashboard** (`dashboard/`): add `my_P`, `breakeven`, `edge` beside the existing model and
   skill leans — restrained styling, edge as the sort key, with a one-line caveat that edge is
   model-estimated until the loop calibrates it. Odds/line stay reference-only.
5. **Pick logging**: snapshot `{platform, odds/assumed, breakeven, my_P, edge}` with each
   logged pick so the loop and the ledger can use the price that was actually available.

**Testing**
- `odds.py`: `efficient_base_decimal` → 1.871 (UD table) and 1.821 (PP table); `dfs_breakeven`
  at 1.0x→0.535 (UD) / 0.549 (PP-mult-1.0), 0.73x→0.732, 1.5x→0.356; `american_to_implied`
  known values (-157→0.611, +115→0.465, -122→0.549); `compute_edge` sign/magnitude.
- Underdog parser: against `ud_v6_sample.json`, assert `payout_multiplier`/`american_price`
  are extracted for an MLB line (Framber Valdez Strikeouts).
- Board assembly: a projected Underdog 1.0x prop gets breakeven 0.535; a projected PP-standard
  prop gets 0.549; a non-projected prop carries no edge.

---

## Roadmap (separate specs/plans, in sequence)

- **② Real-money ledger.** A separate record of *actual* bets: stake, platform, the real
  odds/multiplier taken, result, dollars P/L. Answers "am I profitable?" — distinct from the
  paper loop's "is the model accurate?".
- **③ Cost-vs-profit + platform routing.** Given a pick and `my_P`, compute **entry breakeven**
  across every platform and recommend *where and at what slip size* to bet for max edge/EV:
  - **Underdog Standard:** 2=3.5x, 3=6.5x, 4=10x, 5=20x, 6=35x, 7=65x, 8=120x. Per-leg breakeven
    ranges ~53.5% (2–3 pick) to ~56% (4-pick); **the 4-pick is the worst value, 2–3 pick the
    best.** Each leg's `payout_multiplier` (≠1.0 for discounted/boosted picks) and correlated
    picks adjust the entry total — model both.
  - **Underdog Flex** (0/1/2 losses, 3–8 picks) — partial-payout schedule; EV must weight each
    miss-count outcome by `my_P`.
  - **PrizePicks** Power **and** Flex (no per-pick odds; slip schedule only).
  - **Single-bet books** (Fliff/Rebet/Onyx) — tagged `american_price`, no slip math.
  Output: the platform + structure that maximizes edge/EV for the pick.
- **Parallel action (not a build): run the learning loop once.** Export the blind focus set →
  reason with v3.0 → log to Airtable as Pending with the `Baseline Lean` (model-vs-skill)
  field on → grade next day. Repeat daily so `my_P` calibrates. This is the data the entire
  betting layer depends on.

## Deferred / out of scope (this build)
- PrizePicks demon/goblin numeric pricing; PrizePicks Flex breakeven (→ ③).
- Single-bet book odds (Fliff/Rebet/Onyx) (→ ③).
- Paid odds API — unnecessary; only a fallback if Underdog scraping degrades.
- Projectors for stat types beyond K/Hits/TB (tracked separately).
