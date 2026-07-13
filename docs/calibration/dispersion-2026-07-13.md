# Dispersion calibration — 2026-06-13 .. 2026-07-13

| prop | fitted c | 90% CI | n | status |
|---|---|---|---|---|
| Hits | 1.086 | 1.017–1.149 | 601 | trusted |
| Hits+Runs+RBIs | 1.44 | 1.335–1.55 | 515 | trusted |
| Points | 1.674 | 1.442–1.926 | 74 | PROVISIONAL (n < 150) |
| Pts+Rebs | 1.345 | 1.135–1.53 | 58 | PROVISIONAL (n < 150) |
| Pts+Rebs+Asts | 1.461 | 1.263–1.639 | 66 | PROVISIONAL (n < 150) |
| Singles | 0.862 | 0.805–0.921 | 226 | trusted |
| Stolen Bases | 1.006 | 0.745–1.257 | 161 | trusted |
| Strikeouts | 1.418 | 1.3–1.528 | 123 | PROVISIONAL (n < 150) |
| Total Bases | 1.399 | 1.293–1.508 | 405 | trusted |

## Cross-line validation (mean log-loss, lower is better)

| prop | prior c | fitted c | n |
|---|---|---|---|
| 3-Pointers Made | 0.4215 | 0.4215 | 6 |
| Assists | 0.7006 | 0.7006 | 8 |
| Hits | 0.731 | 0.7347 | 44 |
| Hits+Runs+RBIs | 0.7192 | 0.7178 | 12 |
| Points | 0.7048 | 0.7022 | 31 |
| Pts+Asts | 0.7022 | 0.7022 | 27 |
| Pts+Rebs | 0.7016 | 0.6923 | 28 |
| Pts+Rebs+Asts | 0.6794 | 0.6794 | 41 |
| Rebounds | 0.6773 | 0.6773 | 6 |
| Rebs+Asts | 0.7066 | 0.7066 | 10 |
| Strikeouts | 0.7188 | 0.7124 | 26 |

## Paste-ready DISPERSION (trusted rows only)

```python
DISPERSION = {
    "Hits": 1.086,
    "Hits+Runs+RBIs": 1.44,
    "Singles": 0.862,
    "Stolen Bases": 1.006,
    "Total Bases": 1.399,
}
```

Join misses: {'prop_unmapped': 2103, 'stat_missing': 32, 'player_missing': 413}
