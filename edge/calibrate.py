from collections import defaultdict

GRADUATION_SAMPLE = 50


def _rate(correct, total):
    return (correct / total) if total else 0.0


def calibrate(picks):
    decided = [p for p in picks if p["result"] in ("Win", "Loss")]
    wins = sum(1 for p in decided if p["result"] == "Win")

    model_dec = [p for p in picks if p.get("model_correct") is not None]
    base_dec = [p for p in picks if p.get("baseline_correct") is not None]

    by_edge = defaultdict(lambda: {"decided": 0, "wins": 0})
    by_prop = defaultdict(lambda: {"decided": 0, "wins": 0})
    for p in decided:
        for bucket, key in ((by_edge, "edge_type"), (by_prop, "prop_type")):
            b = bucket[p.get(key, "Unknown")]
            b["decided"] += 1
            b["wins"] += 1 if p["result"] == "Win" else 0

    overs = sum(1 for p in decided if p.get("direction") == "OVER")

    by_conf = defaultdict(lambda: {"decided": 0, "wins": 0})
    for p in decided:
        c = p.get("confidence")
        if c is None:
            continue
        b = by_conf[f"{int(c // 10) * 10}s"]
        b["decided"] += 1
        b["wins"] += 1 if p["result"] == "Win" else 0

    return {
        "sample": len(picks),
        "decided": len(decided),
        "hit_rate": _rate(wins, len(decided)),
        "model_correct_rate": _rate(sum(1 for p in model_dec if p["model_correct"]), len(model_dec)),
        "baseline_correct_rate": _rate(sum(1 for p in base_dec if p["baseline_correct"]), len(base_dec)),
        "over_share": _rate(overs, len(decided)),
        "by_edge_type": {k: {**v, "hit_rate": _rate(v["wins"], v["decided"])} for k, v in by_edge.items()},
        "by_prop_type": {k: {**v, "hit_rate": _rate(v["wins"], v["decided"])} for k, v in by_prop.items()},
        "by_confidence": {k: {**v, "hit_rate": _rate(v["wins"], v["decided"])}
                          for k, v in sorted(by_conf.items())},
        "below_threshold": len(decided) < GRADUATION_SAMPLE,
    }


def _opposite(direction):
    return "UNDER" if str(direction).upper() == "OVER" else "OVER"


def picks_from_rows(rows):
    """Map graded Airtable records into calibrate() input.

    Each row is {'fields': {...}}. `model_correct` derives from Result.
    `baseline_correct` is computed only when a 'Baseline Lean' was stored at pick
    time (set from meta.baseline_lean); otherwise it stays None and the baseline
    benchmark is simply unavailable for that pick.
    """
    out = []
    for r in rows:
        f = r.get("fields", {})
        result = f.get("Result")
        if result not in ("Win", "Loss", "Push"):
            continue
        direction = f.get("Direction")
        decided = result in ("Win", "Loss")
        model_correct = (result == "Win") if decided else None

        baseline = f.get("Baseline Lean")
        baseline_correct = None
        if baseline and decided:
            winning = direction if result == "Win" else _opposite(direction)
            baseline_correct = str(baseline).upper() == str(winning).upper()

        out.append({
            "result": result,
            "confidence": f.get("Confidence %"),
            "edge_type": f.get("Edge Type") or "Unknown",
            "prop_type": f.get("Prop Type", "Unknown"),
            "direction": direction,
            "model_correct": model_correct,
            "baseline_correct": baseline_correct,
        })
    return out


def format_report(rep):
    lines = [
        f"Sample: {rep['sample']} picks ({rep['decided']} decided)",
        f"Hit rate: {rep['hit_rate']:.1%}"
        + ("  [SMALL SAMPLE — no conclusions]" if rep["below_threshold"] else ""),
        f"Model vs baseline: {rep['model_correct_rate']:.1%} vs {rep['baseline_correct_rate']:.1%}",
        f"OVER share: {rep['over_share']:.1%} (healthy 40-60%)",
        "By edge type:",
    ]
    for k, v in rep["by_edge_type"].items():
        lines.append(f"  {k}: {v['hit_rate']:.1%} ({v['decided']})")
    lines.append("Reliability (hit rate by stated confidence):")
    for k, v in rep["by_confidence"].items():
        lines.append(f"  {k}: {v['hit_rate']:.1%} ({v['decided']}) — stated ~{k[:-1]}%")
    return "\n".join(lines)
