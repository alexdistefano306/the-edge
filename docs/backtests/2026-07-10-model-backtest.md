# Model backtest — 2026-07-10

```
Backtest 2026-06-23..2026-07-09 (17 slates)
Rows: 50703  graded: 7462  pushes: 10  name-misses: 872  skipped: 42369
Lean accuracy: 53.3% (5576)  OVER 50.1% (4202)  UNDER 63.1% (1374)
Calibration (P(over) bucket -> actual over rate):
  0.00-0.30: 31.0% (294)
  0.30-0.35: 35.0% (260)
  0.35-0.40: 34.1% (337)
  0.40-0.45: 43.5% (483)
  0.45-0.50: 40.5% (788)
  0.50-0.55: 47.5% (1088)
  0.55-0.60: 49.7% (1463)
  0.60-0.65: 49.7% (1282)
  0.65-0.70: 53.6% (806)
  0.70-1.01: 47.5% (651)
By prop type:
  Hits: 56.1% (3425)
  Strikeouts: 52.7% (283)
  Total Bases: 48.3% (1868)
```

## Caveats
- Graded vs CLOSING snapshot lines, not pick-time lines.
- Props pulled early (scratches) grade only if the player appears in a final boxscore.
- Name-keyed join; name_misses in the report counts rows dropped by name variants.
- Buckets under n=30 are noise — read the [small] tags.
