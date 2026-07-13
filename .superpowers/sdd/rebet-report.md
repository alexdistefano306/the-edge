# Rebet Cloud Adapter — Implementation Report

**Branch:** `feat/rebet-adapter` (already checked out; no new branch created, no push)
**Test result:** full suite `452 passed` (baseline 447 + 8 new parser tests, minus the pre-existing baseline-registry test that needed updating in place, net +5 new test functions across files); golden guard `test_ev_rows_golden_unchanged` PASS, `ev_golden.json` byte-identical (that test is entirely self-contained — hardcoded `BOOK_ROWS`/`DFS_PROPS` calling `edge.ev.consensus`/`ev_rows` directly — so it cannot be touched by a registry/adapter change; confirmed untouched in `git status`).

---

## 1. Parser design

`edge/data/rebet.py::parse_events(payload)` walks `payload["data"]["events"][].odds.market[]`,
keeping only `tab_name == "Player Props"` (Game Lines and any other tab are skipped
outright before any other field is even inspected).

**Player-name normalization (Last, First -> First Last):** `_normalize_player`
splits on the *first* comma only (`name.split(",", 1)`) so a name is never
mis-split if a suffix or extra comma ever appeared, strips whitespace on both
halves, and rejoins as `f"{first} {last}"`. Defensive: a name with no comma
(unexpected shape) passes through unchanged rather than raising, and `None`
passes through as `None` (caught by the `if not player: continue` guard in
`parse_events`, so a market with an unparseable player name is skipped, not
crashed on).
- `"Atkins, Ariel"` -> `"Ariel Atkins"`
- `"Canada, Jordin"` -> `"Jordin Canada"`
- `"Ogwumike, Nneka"` -> `"Nneka Ogwumike"`

**Line extraction from `specifiers`:** the line is *not* its own field — it's
embedded in a pipe-delimited string (`"player=sr:player:1151490|total=10.5"`).
`_line_from_specifiers` splits on `"|"`, finds the segment starting with
`"total="`, and `float()`s the remainder. No `total=` segment (e.g. the Game
Lines market's `specifiers: ""`) -> `None` -> the market is skipped in
`parse_events` before any other work happens on it.

**Stat extraction from a noisy market `name`:** Rebet's market `name` is not a
clean stat label — it's `"<Last, First> total points (incl. overtime)"`. Rather
than trying to parse the whole string, `_stat_phrase` substring-searches for one
of four bare phrases (`"total points"`, `"total rebounds"`, `"total assists"`,
`"three"`) and hands *that* isolated phrase to `edge.sources.canonical_stat`,
which looks it up in `STAT_ALIASES`. No phrase found -> `canonical_stat(None)` ->
`None` -> market skipped ("unmappable stat", per the brief).

**Odds:** each market's `outcome[]` has two entries; matched by `name` prefix
(`"over "` / `"under "`, case-insensitive) rather than list position, so a
one-sided market (only one outcome present) still resolves correctly with the
missing side left `None`. `_parse_american` converts `display_odds.american`
("-108", "+121") to `int` — Python's `int()` already accepts a leading `+` or
`-` sign natively, so the helper is really just a `None`/blank/junk guard, not a
custom sign parser.

## 2. Field mapping (verified against the real fixture)

| Normalized field | Rebet JSON path | Example |
|---|---|---|
| `player` | `market.player_name`, "Last, First" -> "First Last" | `"Atkins, Ariel"` -> `"Ariel Atkins"` |
| `prop_type` | `canonical_stat(_stat_phrase(market.name))` | `"... total points ..."` -> `Points`; `"... total rebounds ..."` -> `Rebounds` |
| `line` | `total=` value inside `market.specifiers` | `10.5`, `4.5`, `8.5` |
| `team` | `market.player_team.name` | `"Los Angeles Sparks"` |
| `opponent` | always `None` (per brief — Rebet's market shape has no clean opponent field to pull without extra event-level lookup) | `None` |
| `odds.over.american` | `outcome[name startswith "over "].display_odds.american`, int-parsed | Atkins `-108`; Canada `+121` -> `121` |
| `odds.under.american` | `outcome[name startswith "under "].display_odds.american`, int-parsed | Atkins `-123`; Canada `-162` |
| `platform` | literal `"rebet"` | — |

The 3 Player Props markets in the fixture (Atkins/Points, Canada/Rebounds,
Ogwumike/Rebounds) all parse to two-sided props; the 4th market ("Which team
wins?", `tab_name: "Game Lines"`) is skipped and contributes zero props.

## 3. Aliases added (`edge/sources.py::STAT_ALIASES`)

```
"total points": "Points", "total rebounds": "Rebounds", "total assists": "Assists",
"three": "3-Pointers Made",
```

These are looked up only on the pre-extracted phrase from `_stat_phrase`, never
on a raw full market label, so the short generic key `"three"` doesn't risk
mis-mapping another book's vocabulary elsewhere in the shared `STAT_ALIASES`
dict (documented inline with a comment). No alias exists yet for a "PLAYER_3PT"
market name in the *real* fixture (the staged fixture only carries Points/
Rebounds examples) — the `"three"` phrase is per the brief's explicit
instruction; it is untested against a real 3PT market name since none was in
the staged capture (flagged in Concerns).

## 4. Registry + wiring

- **`edge/apps.py`**: added `"rebet": {"kind": "sportsbook", "role": "target", "enabled": True, "local_only": False}` — a cloud bet target alongside parlayplay/prophetx. Rewrote the stale top-of-file comment block: it previously listed Rebet as one of three NO-GO apps (citing the native-app-only `api.rebet.app` 403 wall from the earlier same-day recon); that verdict is now superseded by the later live capture proving a public CloudFront CDN carries real prices, so the comment now only discusses HotStreak/Fliff as the remaining NO-GOs and notes Rebet's flip + pointer to `edge/data/rebet.py`.
- **`edge/leagues.py`**: added a `"rebet"` key to every league's config dict (all leagues, not just the three top-level ones, for schema consistency with the fall-pre-wired NFL/NBA/NHL/CS2/LoL/soccer one-liners). WNBA: `{"sport_id": "sr:sport:2", "league_id": "sr:tournament:486"}` (live-verified 2026-07-12). All others: `None` (Rebet's recon only confirmed WNBA ids at capture time).
- **`edge/ev_run_cli.py`**: imported `edge.data.rebet as _rebet`; added a module-level `_rebet_parse_fn(payload, key, cfg)` helper (needed as a real function, not an inline lambda, because it has to branch on `cfg.get("rebet")` being falsy — mirrors the `pinnacle_league`/`fd` "skip silently if this league has no config" convention) and a `CLOUD_APP_FETCHERS` entry `{"name": "rebet", "payload_fn": lambda: True, "parse_fn": _rebet_parse_fn}`. Rebet has no single whole-board GET (each category is its own per-league CDN request keyed by `sport_id`/`league_id`), so it follows ProphetX's truthy-sentinel-payload pattern rather than ParlayPlay's shared-payload pattern.
- The self-defending import-time assert (`_local_only_in_ci`) still holds trivially: `rebet`'s registry entry has `local_only: False`, so it's never flagged.

## 5. TDD RED -> GREEN

- **RED:** wrote `tests/data/test_rebet.py` first, importing `parse_events`, `_normalize_player`, `_parse_american`, `_line_from_specifiers` from `edge.data.rebet` (module didn't exist yet) -> would have failed with `ModuleNotFoundError`.
- **GREEN:** implemented `edge/data/rebet.py` -> `pytest tests/data/test_rebet.py -v` -> **8 passed** (name normalization, american-string parsing incl. `"+121"`, specifiers line parse, two-sided odds + team, positive-odds-in-context, canonical prop types, Game Lines skip + exact prop count, empty/malformed payload safety).
- Full suite immediately after: **1 failed** — `tests/test_apps.py::test_registry_baseline_is_parlayplay_prophetx_and_onyxodds` (asserts exact `APPS` dict equality; any new registry entry breaks it by design, same as the ProphetX/OnyxOdds precedent). Renamed to `..._and_rebet` and updated the expected dict + `target_apps()` set.
- Re-ran full suite: **452 passed** in ~50s.
- **Hermeticity check (caught, then fixed):** `main()`-driven tests in `test_ev_run_cli.py`/`test_ev_run_local.py` build boards for WNBA (which now has a truthy `cfg["rebet"]`), so without a stub they would call the real `_rebet.fetch_rebet_props` -> live `requests.get` against the CloudFront CDN on every test run. Confirmed by wall-clock: pre-stub full suite ran in ~50s, post-stub in ~22s (both green — the difference was time spent on real, failing/slow network attempts in this sandbox, not a correctness difference). Added `monkeypatch.setattr(ev_run_cli._rebet, "fetch_rebet_props", lambda sport_id, league_id, **k: [])` to `test_ev_run_cli.py::_patch` and the analogous stub (imported `edge.data.rebet as _rebet` directly) to `test_ev_run_local.py::_patch`, matching the existing parlayplay/prophetx precedent. Final suite: **452 passed in ~22s**.

## 6. Files changed

- `edge/data/rebet.py` (new) — parser + fetcher
- `tests/data/test_rebet.py` (new) — 8 parser tests
- `tests/fixtures/recon/rebet_wnba_props.json` (already present/untracked before this work; now committed)
- `edge/sources.py` — 4 new `STAT_ALIASES` entries
- `edge/apps.py` — registry entry + comment rewrite
- `edge/leagues.py` — `"rebet"` key added to every league config
- `edge/ev_run_cli.py` — import, `_rebet_parse_fn` helper, `CLOUD_APP_FETCHERS` entry
- `tests/test_apps.py` — baseline registry test updated (renamed + rebet added to expected dict/target set)
- `tests/test_ev_run_cli.py` — hermeticity stub added to `_patch`
- `tests/test_ev_run_local.py` — hermeticity stub added to `_patch` (+ new import)

## 7. Self-review

- **Golden byte-identical?** Yes. `test_ev_rows_golden_unchanged` passes; it never touches the registry/leagues/ev_run_cli machinery at all (self-contained `consensus`/`ev_rows` call over hardcoded rows), so it structurally cannot regress from this change. Confirmed `tests/fixtures/ev_golden.json` does not appear in `git status`.
- **Game Lines skipped?** Yes — `test_game_lines_market_is_skipped` asserts the parsed prop count is exactly 3 (the fixture's 3 Player Props markets) and that neither team name ("Atlanta Dream"/"Los Angeles Sparks") ever surfaces as a `player` value, which would only happen if the Game Lines "Which team wins?" market leaked through.
- **Cloud, not local_only?** Yes — `APPS["rebet"]["local_only"] is False`; `test_no_local_only_app_rides_the_ci_fetcher_list` (existing test, unmodified) already asserts no `CLOUD_APP_FETCHERS` entry has `local_only: True`, and it still passes with rebet added to that list.
- **American string parsing (incl. "+121")?** Yes — `test_parses_american_odds_strings_incl_plus_sign` covers `"-108"`, `"+121"`, `"-162"`, `None`, `""`; the in-context test also asserts Jordin Canada's over price parses to `121` (not a string, not `"+121"`).
- **Fail-soft?** Per-category try/except inside `fetch_rebet_props` (mirrors ProphetX's per-event pattern: one bad category is logged and skipped, the rest still run). **[CORRECTED — see §9]** The original implementation swallowed *every* category failure and returned `[]`, so a full CDN outage was recorded as a healthy-empty lane, NOT propagated — my claim here that "total failure raises" was inaccurate for the as-shipped code. Fixed in the follow-up commit (§9): when all categories fail, the last exception is re-raised so `_pull_into` marks the lane dead.
- **Registry keys lowercase?** Yes — `"rebet"` is lowercase; the import-time `_assert_lowercase_keys()` guard still passes (proven by the full suite running at all, since that assert runs at import time).

## 8. Concerns

1. **`"three"` -> `3-Pointers Made` alias is untested against a real Rebet 3PT market name.** The staged fixture (`tests/fixtures/recon/rebet_wnba_props.json`) only contains Points and Rebounds examples; no PLAYER_3PT market was captured. The alias is added per the brief's explicit instruction (market name "contains... 'three' -> 3-Pointers Made"), but if Rebet's real 3PT market name phrasing differs (e.g. "total threes" or "made threes" without the bare word "three"), it would silently fall through as unmappable (skipped, not a crash) until a live 3PT capture confirms or corrects the phrase. Flagging for whoever runs the first live smoke test.
2. **`opponent` is always `None`.** Per the brief. The fixture's `competitors[]` (home/away with names) could derive an opponent by cross-referencing `player_team.id` against the event's two competitors, but that wasn't requested and would add event-level state-threading the brief didn't ask for — left as a possible future enhancement, not implemented.
3. **`tests/test_apps.py` / `test_ev_run_cli.py` / `test_ev_run_local.py` were not in the brief's explicit file list** but required updates: the registry-baseline test asserts exact `APPS` equality (breaks on any new entry, by design — same as the ProphetX/OnyxOdds precedent), and the `main()`-driven CI/local tests needed a hermetic stub once WNBA's `cfg["rebet"]` went from absent to truthy. Both are minimal, mechanical, and match established precedent in this codebase.
4. **~~`fetch_rebet_props` network path is untested~~** — CLOSED in §9. Two tests now drive `fetch_rebet_props` with a fake `http` client (all-fail and partial-fail). The CDN URL, param names, and category ids themselves are still taken from the brief and the fixture's `_note`, not independently re-verified live.

## 9. Follow-up fix — mark lane dead on full CDN outage (review-requested, Important)

**Problem (review-caught):** the original `fetch_rebet_props` wrapped *every* per-category CDN call in try/except and returned `props` (possibly `[]`) unconditionally. A full CDN outage / IP block therefore caught all categories and returned `[]`, which `_pull_into` records as `{"ok": True, "props": 0}` — a healthy-empty lane indistinguishable from "Rebet legitimately had no props today". This masks a real outage, contradicting the feed's per-source staleness-honesty (`ev_run_cli.py` module docstring) and my own §7 claim (which was inaccurate). ProphetX avoids this: its discovery GET is un-guarded so a systemic failure propagates; only per-event failures are swallowed.

**Fix (minimal, ProphetX-spirit):** `fetch_rebet_props` now counts successful category calls and captures the last exception. If **zero** categories succeeded and at least one raised (the CDN-down signature), it **re-raises the last exception** so `_pull_into` marks the lane `ok:false`. A **partial** failure (>=1 category ok) still swallows the bad category and returns the good data (some categories carrying no props is a normal healthy day). Empty-but-successful responses still return `[]` normally (ok stays >0, nothing re-raised) — a genuinely-empty slate is still a healthy-empty lane, as it should be.

**Tests added (`tests/data/test_rebet.py`, +2):**
- `test_fetch_raises_when_every_category_fails` — fake `http` whose `.get` raises for all categories -> asserts `pytest.raises(ConnectionError)` (NOT `[]`).
- `test_fetch_tolerates_partial_failure_and_returns_good_category_props` — fake `http` that raises for the first category and serves the fixture for the rest -> asserts both categories attempted, good-category props returned, all `platform == "rebet"`.

These also close the previously-open concern #4 (untested network path).

**Verification:** `pytest tests/data/test_rebet.py -v` -> **10 passed**; full suite `pytest tests -q` -> **454 passed** (452 + 2); golden guard `test_ev_rows_golden_unchanged` -> **PASS**, `ev_golden.json` untouched in `git status`. Landed as a separate commit on `feat/rebet-adapter`: `fix(rebet): mark lane dead when the whole CDN is unreachable (not healthy-empty)`.
