# Dispersion calibration — 2026-06-20 .. 2026-07-20

| league | prop | fitted c | 90% CI | n | status |
|---|---|---|---|---|---|
| mlb | Hits | 1.093 | 1.044–1.14 | 1671 | trusted |
| mlb | Hits+Runs+RBIs | 1.462 | 1.397–1.527 | 1622 | trusted |
| mlb | Singles | 0.928 | 0.885–0.974 | 987 | trusted |
| mlb | Stolen Bases | 0.948 | 0.825–1.08 | 404 | trusted |
| mlb | Strikeouts | 1.514 | 1.445–1.58 | 323 | trusted |
| mlb | Total Bases | 1.415 | 1.345–1.481 | 1179 | trusted |
| wnba | 3-Pointers Made | 1.077 | 0.97–1.189 | 177 | trusted |
| wnba | Assists | 1.058 | 0.968–1.142 | 189 | trusted |
| wnba | Points | 1.648 | 1.522–1.775 | 384 | trusted |
| wnba | Pts+Asts | 1.555 | 1.396–1.709 | 197 | trusted |
| wnba | Pts+Rebs | 1.609 | 1.476–1.74 | 254 | trusted |
| wnba | Pts+Rebs+Asts | 1.505 | 1.388–1.615 | 278 | trusted |
| wnba | Rebounds | 1.087 | 1.008–1.169 | 254 | trusted |
| wnba | Rebs+Asts | 0.99 | 0.895–1.084 | 136 | PROVISIONAL (n < 150) |

## Cross-line validation (mean log-loss, lower is better)

| league | prop | prior c | fitted c | n |
|---|---|---|---|---|
| mlb | Hits | 0.7044 | 0.7066 | 447 |
| mlb | Hits+Runs+RBIs | 0.6568 | 0.6547 | 653 |
| mlb | Singles | 0.6148 | 0.6062 | 170 |
| mlb | Strikeouts | 0.726 | 0.7058 | 108 |
| mlb | Total Bases | 0.582 | 0.5871 | 154 |
| wnba | 3-Pointers Made | 0.7155 | 0.7348 | 60 |
| wnba | Assists | 0.6888 | 0.6964 | 85 |
| wnba | Points | 0.6831 | 0.6832 | 245 |
| wnba | Pts+Asts | 0.7002 | 0.7008 | 115 |
| wnba | Pts+Rebs | 0.6861 | 0.6861 | 131 |
| wnba | Pts+Rebs+Asts | 0.6846 | 0.6846 | 195 |
| wnba | Rebounds | 0.6559 | 0.6567 | 101 |
| wnba | Rebs+Asts | 0.6734 | 0.6738 | 48 |

## Paste-ready DISPERSION (trusted rows only)

```python
DISPERSION = {
    "mlb": {
        "Hits": 1.093,
        "Hits+Runs+RBIs": 1.462,
        "Singles": 0.928,
        "Stolen Bases": 0.948,
        "Strikeouts": 1.514,
        "Total Bases": 1.415,
    },
    "wnba": {
        "3-Pointers Made": 1.077,
        "Assists": 1.058,
        "Points": 1.648,
        "Pts+Asts": 1.555,
        "Pts+Rebs": 1.609,
        "Pts+Rebs+Asts": 1.505,
        "Rebounds": 1.087,
    },
}
```

Join misses: {'prop_unmapped': 7371, 'player_missing': 3725, 'stat_missing': 148}
