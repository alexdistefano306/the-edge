# App sharpness re-classification -- 2026-07-20

Weekly re-test of each enabled cloud app's live prices against the sharp
consensus (Pinnacle + FanDuel over MLB/WNBA). A RECOMMEND line is ADVISORY
ONLY: the edge/apps.py `role` flip stays a human-reviewed one-line edit, the
same policy as the DISPERSION constants. Nothing here auto-edits the registry.

## Apps
- parlayplay: insufficient live data (n=0 < 50; host blocked or too few overlaps) -- role:target unchanged
- rebet: insufficient live data (n=0 < 50; host blocked or too few overlaps) -- role:target unchanged
- prophetx: insufficient live data (n=0 < 50; host blocked or too few overlaps) -- role:target unchanged

## Kalshi (probability source -- advisory, no role to flip)
- kalshi: insufficient live data (n=0 < 50; Kalshi API blocked or too few overlaps)

## Skipped (local-only, no logged-in session in CI)
- onyxodds
