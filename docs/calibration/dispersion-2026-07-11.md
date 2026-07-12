# Dispersion calibration — 2026-06-11 .. 2026-07-11

| prop | fitted c | 90% CI | n | status |
|---|---|---|---|---|
| Hits | 1.102 | 1.027–1.179 | 469 | trusted |
| Hits+Runs+RBIs | 1.412 | 1.3–1.534 | 407 | trusted |
| Singles | 0.83 | 0.78–0.878 | 176 | trusted |
| Stolen Bases | 1.05 | 0.752–1.338 | 130 | PROVISIONAL (n < 150) |
| Strikeouts | 1.413 | 1.268–1.562 | 72 | PROVISIONAL (n < 150) |
| Total Bases | 1.376 | 1.275–1.482 | 314 | trusted |

## Cross-line validation (mean log-loss, lower is better)

| prop | prior c | fitted c | n |
|---|---|---|---|
| 3-Pointers Made | 0.3138 | 0.3138 | 2 |
| Assists | 1.0568 | 1.0568 | 2 |
| Hits | 0.9358 | 0.8896 | 26 |
| Hits+Runs+RBIs | 0.5795 | 0.5828 | 8 |
| Points | 0.7046 | 0.7046 | 13 |
| Pts+Asts | 0.7317 | 0.7317 | 8 |
| Pts+Rebs | 0.6776 | 0.6776 | 10 |
| Pts+Rebs+Asts | 0.6878 | 0.6878 | 14 |
| Rebounds | 0.6305 | 0.6305 | 2 |
| Strikeouts | 0.7281 | 0.7112 | 14 |

## Paste-ready DISPERSION (trusted rows only)

```python
DISPERSION = {
    "Hits": 1.102,
    "Hits+Runs+RBIs": 1.412,
    "Singles": 0.83,
    "Total Bases": 1.376,
}
```

Join misses: {'prop_unmapped': 1907, 'stat_missing': 31, 'player_missing': 320}
