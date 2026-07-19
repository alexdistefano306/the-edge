# Dispersion calibration — 2026-07-09 .. 2026-07-19

| league | prop | fitted c | 90% CI | n | status |
|---|---|---|---|---|---|
| mlb | Hits | 1.077 | 1.025–1.127 | 1249 | trusted |
| mlb | Hits+Runs+RBIs | 1.445 | 1.379–1.516 | 1168 | trusted |
| mlb | Singles | 0.926 | 0.873–0.978 | 665 | trusted |
| mlb | Stolen Bases | 0.978 | 0.815–1.142 | 309 | trusted |
| mlb | Strikeouts | 1.492 | 1.413–1.57 | 251 | trusted |
| mlb | Total Bases | 1.376 | 1.309–1.443 | 879 | trusted |
| wnba | 3-Pointers Made | 1.102 | 0.984–1.222 | 152 | trusted |
| wnba | Assists | 1.097 | 0.996–1.198 | 156 | trusted |
| wnba | Points | 1.683 | 1.548–1.817 | 327 | trusted |
| wnba | Pts+Asts | 1.627 | 1.448–1.797 | 165 | trusted |
| wnba | Pts+Rebs | 1.611 | 1.46–1.755 | 215 | trusted |
| wnba | Pts+Rebs+Asts | 1.523 | 1.389–1.648 | 239 | trusted |
| wnba | Rebounds | 1.057 | 0.97–1.139 | 212 | trusted |
| wnba | Rebs+Asts | 1.007 | 0.893–1.11 | 114 | PROVISIONAL (n < 150) |

## Cross-line validation (mean log-loss, lower is better)

| league | prop | prior c | fitted c | n |
|---|---|---|---|---|
| mlb | Hits | 0.7074 | 0.714 | 222 |
| mlb | Hits+Runs+RBIs | 0.6658 | 0.664 | 301 |
| mlb | Singles | 0.6964 | 0.6775 | 56 |
| mlb | Strikeouts | 0.7225 | 0.705 | 77 |
| mlb | Total Bases | 0.5888 | 0.5888 | 56 |
| wnba | 3-Pointers Made | 0.7467 | 0.7635 | 47 |
| wnba | Assists | 0.7083 | 0.7173 | 65 |
| wnba | Points | 0.6822 | 0.6807 | 202 |
| wnba | Pts+Asts | 0.6972 | 0.691 | 93 |
| wnba | Pts+Rebs | 0.6867 | 0.6834 | 111 |
| wnba | Pts+Rebs+Asts | 0.6802 | 0.6802 | 165 |
| wnba | Rebounds | 0.653 | 0.6541 | 78 |
| wnba | Rebs+Asts | 0.6664 | 0.6661 | 40 |

## Paste-ready DISPERSION (trusted rows only)

```python
DISPERSION = {
    "mlb": {
        "Hits": 1.077,
        "Hits+Runs+RBIs": 1.445,
        "Singles": 0.926,
        "Stolen Bases": 0.978,
        "Strikeouts": 1.492,
        "Total Bases": 1.376,
    },
    "wnba": {
        "3-Pointers Made": 1.102,
        "Assists": 1.097,
        "Points": 1.683,
        "Pts+Asts": 1.627,
        "Pts+Rebs": 1.611,
        "Pts+Rebs+Asts": 1.523,
        "Rebounds": 1.057,
    },
}
```

Join misses: {'prop_unmapped': 6075, 'player_missing': 3527, 'stat_missing': 103}
