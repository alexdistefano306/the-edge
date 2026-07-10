"""The skill's nightly scorecard (pure): its own graded record, sliced the ways it
reasons — so every run starts by reading what's been working instead of from zero.
Small-sample honesty: slices need n >= min_n; below min_total decided picks the
scorecard says so and offers no slices at all."""
from collections import defaultdict


def _slice(rows_key_pairs, min_n):
    """Returns (slices, clv_n) — slices is the public {n, hit_rate, avg_clv} dict per
    key; clv_n is a parallel {key: CLV-carrying row count} used only for display
    strings, so working/not_working can report the sample the average was actually
    computed over instead of the full (possibly CLV-sparse) slice size."""
    acc = defaultdict(lambda: {"n": 0, "wins": 0, "clv_sum": 0.0, "clv_n": 0})
    for keys, won, clv in rows_key_pairs:
        for k in keys:
            b = acc[k]
            b["n"] += 1
            b["wins"] += 1 if won else 0
            if clv is not None:
                b["clv_sum"] += clv
                b["clv_n"] += 1
    out, clv_n = {}, {}
    for k, b in acc.items():
        if b["n"] >= min_n:
            out[k] = {"n": b["n"], "hit_rate": b["wins"] / b["n"],
                      "avg_clv": round(b["clv_sum"] / b["clv_n"], 3) if b["clv_n"] else None}
            clv_n[k] = b["clv_n"]
    return out, clv_n


def build_scorecard(pick_rows, min_n=5, min_total=10):
    decided = []
    for rec in pick_rows:
        f = rec.get("fields", {})
        if f.get("Result") not in ("Win", "Loss"):
            continue
        decided.append((f, f["Result"] == "Win",
                        float(f["CLV"]) if f.get("CLV") is not None else None))
    n = len(decided)
    if n < min_total:
        return {"generated_at": None, "decided": n,
                "note": "insufficient sample — priors unchanged"}

    def keyed(fn):
        out, _ = _slice([(fn(f) or ["Unknown"], won, clv) for f, won, clv in decided], min_n)
        return out

    by_factor, factor_clv_n = _slice(
        [(f.get("Key Factors") or [], won, clv) for f, won, clv in decided], min_n)
    ranked = sorted(((k, v) for k, v in by_factor.items() if v["avg_clv"] is not None),
                    key=lambda kv: kv[1]["avg_clv"], reverse=True)
    fmt = lambda k, v: f"{k} (avg CLV {v['avg_clv']:+g}, {factor_clv_n[k]} picks)"
    return {
        "generated_at": None,
        "decided": n,
        "hit_rate": sum(1 for _, won, _ in decided if won) / n,
        "by_confidence": keyed(lambda f: [f"{int(f['Confidence %'] // 10) * 10}s"]
                               if f.get("Confidence %") is not None else None),
        "by_edge_type": keyed(lambda f: [f["Edge Type"]] if f.get("Edge Type") else None),
        "by_key_factor": by_factor,
        "by_prop_type": keyed(lambda f: [f["Prop Type"]] if f.get("Prop Type") else None),
        "by_model_agreement": keyed(lambda f: [f["Model Agreement"]]
                                    if f.get("Model Agreement") else None),
        "working": [fmt(k, v) for k, v in ranked[:2] if v["avg_clv"] > 0],
        "not_working": [fmt(k, v) for k, v in ranked[::-1][:2] if v["avg_clv"] < 0],
        "note": None,
    }
