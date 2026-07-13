"""Retro-backtest of the MODEL's archived closing leans (grading is vs closing
snapshots, not pick-time — recorded as a caveat in the artifact). Reads history,
changes nothing: the point is a calibration verdict before live picks settle.

Realized-value resolution is sourced from the shared league-scoped stat registry
`edge.calib.REALIZED` (F4) — no local prop->stat dict. The model only leans on the
projectable props (Strikeouts/Hits/Total Bases), all present in REALIZED['mlb'], so
grading is unchanged; a prop that is unmapped for the league, or whose box-score stat
is absent, resolves to None and drops the row (never a zero-filled under)."""
from edge.calib import REALIZED
from edge.clv import pick_key, stamp_to_et_date


def closing_by_date(path_snapshots):
    """[(blob path, parsed snapshot)] -> {et_date: {key: closing row}}.
    Later paths overwrite earlier within a date (paths sort chronologically)."""
    out = {}
    for path, snap in sorted(path_snapshots, key=lambda t: t[0]):
        date = stamp_to_et_date(path)
        if not date:
            continue
        day = out.setdefault(date, {})
        for p in snap.get("props", []):
            if p.get("line") is None:
                continue
            day[pick_key(p["player"], p["prop_type"])] = {
                "player": p["player"], "prop_type": p["prop_type"],
                "line": float(p["line"]), "prob_over": p.get("prob_over"), "lean": p.get("lean"),
                "book": p.get("book"), "mu": p.get("mu"), "features": p.get("features"),
            }
    return out


def grade_row(row, day_stats, league="mlb"):
    """A closing row + that date's name-keyed stats -> graded outcome, or None when
    unmatchable (no prob_over, prop type unmapped for the league, player not in any
    boxscore, or a required stat key absent — dropped, not zero-filled). `league` is
    back-compat-optional: MLB callers get today's behavior via the 'mlb' default."""
    if row.get("prob_over") is None:
        return None
    extractor = REALIZED.get(league, {}).get(row["prop_type"])
    if extractor is None:
        return None
    stats = day_stats.get(str(row["player"]).lower().strip())
    if stats is None:
        return None
    value = extractor(stats)
    if value is None:                    # missing stat -> drop, don't zero-fill
        return None
    line = row["line"]
    outcome = "push" if value == line else ("over" if value > line else "under")
    return {"prob_over": row["prob_over"], "lean": row.get("lean"), "outcome": outcome}


def _bucket_edges():
    edges = [(0.0, 0.30)]
    lo = 0.30
    while lo < 0.70 - 1e-9:
        edges.append((round(lo, 2), round(lo + 0.05, 2)))
        lo += 0.05
    edges.append((0.70, 1.01))
    return edges


def backtest_report(closing, stats_by_date):
    sample = graded_rows = 0
    name_misses = skipped = pushes = 0
    grades = []
    dates = sorted(set(closing) & set(stats_by_date))
    for date in dates:
        day_stats = stats_by_date[date]
        for row in closing[date].values():
            sample += 1
            if row.get("prob_over") is None or row["prop_type"] not in REALIZED["mlb"]:
                skipped += 1
                continue
            g = grade_row(row, day_stats)
            if g is None:
                name_misses += 1
                continue
            graded_rows += 1
            if g["outcome"] == "push":
                pushes += 1
                continue
            grades.append(g)

    def acc(rows):
        n = len(rows)
        correct = sum(1 for g in rows
                      if str(g["lean"]).upper() == ("OVER" if g["outcome"] == "over" else "UNDER"))
        return {"n": n, "accuracy": (correct / n) if n else 0.0}, correct

    leaned = [g for g in grades if str(g["lean"]).upper() in ("OVER", "UNDER")]
    overall, correct = acc(leaned)
    over_side, _ = acc([g for g in leaned if str(g["lean"]).upper() == "OVER"])
    under_side, _ = acc([g for g in leaned if str(g["lean"]).upper() == "UNDER"])

    buckets = []
    for lo, hi in _bucket_edges():
        rows = [g for g in grades if lo <= g["prob_over"] < hi]
        buckets.append({"lo": lo, "hi": hi, "n": len(rows),
                        "over_rate": (sum(1 for g in rows if g["outcome"] == "over") / len(rows))
                        if rows else 0.0})

    by_prop = {}
    for prop in sorted({r["prop_type"] for day in closing.values() for r in day.values()}):
        prop_grades = []
        for date in dates:
            for row in closing[date].values():
                if row["prop_type"] != prop:
                    continue
                g = grade_row(row, stats_by_date[date])
                if g and g["outcome"] != "push" and str(g["lean"]).upper() in ("OVER", "UNDER"):
                    prop_grades.append(g)
        stats, _ = acc(prop_grades)
        if stats["n"]:
            by_prop[prop] = {"n": stats["n"], "lean_accuracy": stats["accuracy"]}

    return {
        "dates": {"first": dates[0] if dates else None, "last": dates[-1] if dates else None,
                  "n": len(dates)},
        "sample": sample, "graded": graded_rows, "pushes": pushes,
        "name_misses": name_misses, "skipped": skipped,
        "lean": {"n": overall["n"], "correct": correct, "accuracy": overall["accuracy"],
                 "over": over_side, "under": under_side},
        "buckets": buckets, "by_prop_type": by_prop,
    }


def format_report(rep):
    lines = [
        f"Backtest {rep['dates']['first']}..{rep['dates']['last']} ({rep['dates']['n']} slates)",
        f"Rows: {rep['sample']}  graded: {rep['graded']}  pushes: {rep['pushes']}  "
        f"name-misses: {rep['name_misses']}  skipped: {rep['skipped']}",
        f"Lean accuracy: {rep['lean']['accuracy']:.1%} ({rep['lean']['n']})  "
        f"OVER {rep['lean']['over']['accuracy']:.1%} ({rep['lean']['over']['n']})  "
        f"UNDER {rep['lean']['under']['accuracy']:.1%} ({rep['lean']['under']['n']})",
        "Calibration (P(over) bucket -> actual over rate):",
    ]
    for b in rep["buckets"]:
        if b["n"]:
            lines.append(f"  {b['lo']:.2f}-{b['hi']:.2f}: {b['over_rate']:.1%} ({b['n']})"
                         + ("  [small]" if b["n"] < 30 else ""))
    lines.append("By prop type:")
    for k, v in rep["by_prop_type"].items():
        lines.append(f"  {k}: {v['lean_accuracy']:.1%} ({v['n']})")
    return "\n".join(lines)
