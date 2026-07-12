# Dispersion calibration — 2026-06-11 .. 2026-07-11

| prop | fitted c | 90% CI | n | status |
|---|---|---|---|---|
| Hits | 1.111 | 1.03–1.189 | 451 | trusted |
| Hits+Runs+RBIs | 1.419 | 1.303–1.539 | 392 | trusted |
| Singles | 0.834 | 0.782–0.882 | 171 | trusted |
| Stolen Bases | 1.066 | 0.739–1.394 | 123 | PROVISIONAL (n < 150) |
| Strikeouts | 1.368 | 1.21–1.51 | 68 | PROVISIONAL (n < 150) |
| Total Bases | 1.384 | 1.278–1.489 | 303 | trusted |

## Cross-line validation (mean log-loss, lower is better)

| prop | prior c | fitted c | n |
|---|---|---|---|
| 3-Pointers Made | 0.3138 | 0.3138 | 2 |
| Assists | 1.0568 | 1.0568 | 2 |
| Hits | 0.9958 | 0.9397 | 20 |
| Hits+Runs+RBIs | 0.6514 | 0.6462 | 6 |
| Points | 0.7046 | 0.7046 | 13 |
| Pts+Asts | 0.7317 | 0.7317 | 8 |
| Pts+Rebs | 0.6776 | 0.6776 | 10 |
| Pts+Rebs+Asts | 0.6878 | 0.6878 | 14 |
| Rebounds | 0.6305 | 0.6305 | 2 |
| Strikeouts | 0.7281 | 0.7121 | 14 |

## Paste-ready DISPERSION (trusted rows only)

```python
DISPERSION = {
    "Hits": 1.111,
    "Hits+Runs+RBIs": 1.419,
    "Singles": 0.834,
    "Total Bases": 1.384,
}
```

Join misses: {'prop_unmapped': 1907, 'stat_missing': 30, 'player_missing': 334}
