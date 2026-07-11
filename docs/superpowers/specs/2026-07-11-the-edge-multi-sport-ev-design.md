# The Edge — Multi-Sport Market EV (Feed 2 beyond MLB)

**Date:** 2026-07-11
**Status:** Building
**Scope:** Feed 2 (Market EV) sourcing + runners + dashboard. Feed 1 (reasoning skill) and Feed 3 (live) stay MLB — they need per-sport models/graders; Feed 2's devig-vs-breakeven math is sport-agnostic, so it generalizes by config alone.

## What ships

| League | DFS side (live-verified 2026-07-11) | Sharp side (live-verified) | Verdict |
|---|---|---|---|
| WNBA | Underdog 608 props (`sport_id "WNBA"`), PrizePicks 144 (`league_id 3`) | DK 80 O/U rows (league `94682`, existing parser unchanged), FanDuel 150+/slate (eventType `7522`, competition `11295025`, 5 tab slugs, MLB-identical format), Pinnacle league `578` (props post near tip-off) | **Ship — flagship** |
| Tennis | Underdog 171 (`"TENNIS"`, SoloGame), PrizePicks 51 (`league_id 5`) | FanDuel Total Games / Double Faults O/U (new parser: line embedded in market name), DK Aces / Games Won (relaxed parser + per-tournament league-id discovery) | **Ship** |
| NFL/NBA/NHL | ids captured where verifiable (NFL: 4 sources confirmed; UD already lists 812 Week-1 props in July) | — | **Pre-wired, `enabled=False`** until fall re-recon |

## What deliberately does NOT ship (structural, not deferred work)

- **MLS/soccer:** PrizePicks has no MLS league (soccer bucket `82` served NWSL on probe day), Underdog carries no MLS sport_id, and *every* sharp book's soccer player markets are Yes/No goalscorer/booking pools with **no O/U line to devig** — verified live against the in-progress FIFA World Cup payload (21 player-prop entries, zero Over/Under participants). No join is possible anywhere.
- **Golf:** DFS-rich (UD 404, PP 147) but Pinnacle golf is 2-ball head-to-head moneylines only and FD is futures/finish-position; DK's "2 Ball Round Score" props are pairing-scoped with weekly-rotating tournament ids. No dependable sharp anchor.
- **UFC/MMA:** DFS-rich (UD 621, PP 73) but Pinnacle "Fight Props" and DK MMA markets are all binary Yes/No (win-by-method, ITD) — no numeric lines. FD has no locatable MMA event type.

A DFS board with no sharp two-sided O/U counterpart has a breakeven but no consensus probability — market EV is undefined there. These stay out until a book starts pricing O/U stat lines.

## Design

- **`edge/leagues.py` registry:** plain-dict per-league config — source ids (Pinnacle league / PP league_id / UD sport_id / FD event_type+competition_ids+tabs+market_style / DK league+page+subcat_hints+individual), `enabled` flag, and a month/day season window (wrap-around supported for NFL Sep→Feb). Runners call `active_leagues(today)` — sports auto-activate/deactivate by date; adding a sport in the future is a registry entry, not an engine change.
- **Adapters stay registry-agnostic** (explicit params; the runner wires the registry in). Notable per-source mechanics, all recon-verified:
  - *PrizePicks:* combo player entities (2-player parlay rows) and tennis doubles pairs (`"A / B"`) are filtered; team abbrs only pass through the MLB name map when the league is MLB (`ATL` = Atlanta Dream, not the Braves); Cloudflare 429s back-to-back league pulls → 30s runner pacing + one 35s in-adapter retry.
  - *Underdog:* one 9MB v5 payload has every sport — fetched once per run, parsed per league. Individual sports live in `solo_games` (not `games`); opponent = the other player.
  - *FanDuel:* tab slugs must be exact (unknown slugs silently return the default tab); tennis markets embed the line in the market name (`"Linda Noskova Total Games 20.5"`) with plain Over/Under runners — separate parser keyed on known stat phrases.
  - *DraftKings (local browser only, unchanged constraint):* WNBA parses with the existing `Player`-participant rule; tennis athletes are typed `Team`, needing a relaxed single-participant O/U rule; tennis league ids rotate per tournament and are discovered at run time from the DK tennis sports page. One Camoufox session covers all leagues. Plain-HTTP `dk.py` stays MLB/CI-only.
  - *Pinnacle:* already league-parametrized; WNBA is league `578`. Tennis/soccer skipped (no O/U props on the guest API).
- **Canonical stat vocabulary** extended for WNBA + tennis in `sources.py`. Semantics-guarded: DK "Player Total Break Points" (created ≠ won), FD "1st Qtr Points", UD "Double Doubles"/"Fantasy Score" stay deliberately unmapped rather than corrupting the consensus join.
- **Runners** loop active leagues; consensus/EV join runs **per league** (no cross-league key collisions); rows carry `league`; envelope `schema_version 2` with per-source per-league health under the same five source keys. Match-failure (both sides delivered, zero join) is evaluated per league and exits nonzero naming the league — one league's key drift can't hide behind another's healthy join.
- **Dashboard:** league chips filter the board when >1 league is present; rows get a small neutral league tag; source health strip unchanged (per-league detail in tooltips). Old single-league boards render unchanged.

## Verification bar

pytest + vitest green, then a real `python -m edge.ev_run_local` producing a board with MLB + WNBA (+ tennis when the slate allows) edged rows from live sources — the same bar PR #44/#45 used. The hourly login-loop (PR #47) and CI ev.yml pick the change up with no workflow edits.
