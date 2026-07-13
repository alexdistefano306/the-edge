"""Learned calibration (pure, stdlib-only): plain-Python logistic regression over
[logit(prob_over), prop one-hots, lean direction]. Exists because the backtest
measured structured miscalibration — global over-bias, tail overconfidence, and
per-prop differences — exactly the shape a logistic recalibration corrects.
Deterministic: fixed epochs/learning rate, zero randomness. The gate() NEVER ships
a model that fails to beat raw prob_over (and any sitting champion) on holdout.

Caller contract: callers must exclude `outcome == "push"` rows and rows with a
null `prob_over` before calling `train`/`log_loss`/`gate` — a push would
silently become label 0.0 (treated as "under"), and a null `prob_over` raises
in `featurize`."""
import math

EPS = 1e-4

# Per-league calibrator shape (spec §4.1.6): weight-vector length (features + bias
# term) each league's calibrator model expects. A league absent here has no
# calibrator model defined yet — `scan.load_calibration` treats that as "no
# calibrator for this league" and never even attempts a fetch (WNBA, this slice).
N_WEIGHTS = {"mlb": 6}


def expected_weight_count(league="mlb"):
    """Weight-vector length for `league`'s calibrator, or None if that league has
    no calibrator model defined."""
    return N_WEIGHTS.get(str(league).strip().lower())


def _clamp(p, lo=EPS, hi=1 - EPS):
    return min(max(p, lo), hi)


def _logit(p):
    p = _clamp(p)
    return math.log(p / (1 - p))


def _sigmoid(z):
    if z >= 0:
        return 1 / (1 + math.exp(-z))
    e = math.exp(z)
    return e / (1 + e)


def featurize(row):
    pt = row.get("prop_type")
    return [_logit(row["prob_over"]),
            1.0 if pt == "Hits" else 0.0,
            1.0 if pt == "Total Bases" else 0.0,
            1.0 if pt == "Strikeouts" else 0.0,
            1.0 if str(row.get("lean", "")).upper() == "OVER" else 0.0]


def predict(weights, row):
    x = featurize(row)
    return _sigmoid(weights[0] + sum(w * v for w, v in zip(weights[1:], x)))


def train(rows, lr=0.05, epochs=400):
    n_feat = 5
    w = [0.0] * (n_feat + 1)
    n = len(rows)
    if n == 0:
        return w
    feats = [featurize(r) for r in rows]
    labels = [1.0 if r["outcome"] == "over" else 0.0 for r in rows]
    for _ in range(epochs):
        g = [0.0] * (n_feat + 1)
        for x, y in zip(feats, labels):
            err = _sigmoid(w[0] + sum(wi * v for wi, v in zip(w[1:], x))) - y
            g[0] += err
            for i, v in enumerate(x):
                g[i + 1] += err * v
        for i in range(n_feat + 1):
            w[i] -= lr * g[i] / n
    return w


def log_loss(rows, prob_fn):
    total = 0.0
    for r in rows:
        p = _clamp(prob_fn(r))
        y = 1.0 if r["outcome"] == "over" else 0.0
        total += -(y * math.log(p) + (1 - y) * math.log(1 - p))
    return total / len(rows) if rows else 0.0


def split_holdout(rows, holdout_dates=3):
    dates = sorted({r["date"] for r in rows})
    hold = set(dates[-holdout_dates:]) if dates else set()
    return ([r for r in rows if r["date"] not in hold],
            [r for r in rows if r["date"] in hold])


def gate(train_rows, holdout_rows, champion_weights=None, min_gain=0.001):
    """Train a challenger on train_rows and decide whether it may replace the
    champion. NOTE: the returned "weights" are always the challenger's,
    regardless of "ship" — callers must check ship before persisting them.
    """
    weights = train(train_rows)
    losses = {"raw": log_loss(holdout_rows, lambda r: r["prob_over"]),
              "challenger": log_loss(holdout_rows, lambda r: predict(weights, r))}
    if champion_weights is not None:
        losses["champion"] = log_loss(holdout_rows, lambda r: predict(champion_weights, r))
    ship = losses["challenger"] < losses["raw"] - min_gain and (
        champion_weights is None or losses["challenger"] < losses["champion"] - min_gain)
    if not train_rows:
        ship = False  # zero-information constant (0.5-flat) model must never ship
    return {"ship": ship, "weights": weights, "losses": losses}
