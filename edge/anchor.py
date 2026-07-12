"""Cross-app probability tiers: pure math only (network lives in the runners).

Spec (docs/superpowers/specs/2026-07-11-the-edge-apps-crossapp-ev-design.md):
sharp devig is always preferred; an app that prices like the sharp consensus is
ANCHOR-GRADE (probability source, never a bet target); everything else can only
form a SOFT consensus that excludes the bet target's own price."""
from statistics import median

SHARPNESS_GAP = 0.015    # median |p_app - p_sharp| below this -> anchor-grade
SHARPNESS_MIN_N = 50     # overlapping two-sided props required to trust the test
SOFT_MIN_BOOKS = 2       # apps (excluding the target) a soft consensus needs


def sharpness_report(app_market, sharp_market):
    """Overlapping two-sided (key, line) entries -> the spec's sharpness verdict.
    One-sided rows on EITHER side are excluded — the test compares real devigs."""
    gaps = [abs(app_market[k]["p_over"] - sharp_market[k]["p_over"])
            for k in app_market.keys() & sharp_market.keys()
            if not app_market[k].get("one_sided") and not sharp_market[k].get("one_sided")]
    n = len(gaps)
    med = round(median(gaps), 6) if gaps else None
    return {"n": n, "median_gap": med,
            "anchor_grade": bool(n >= SHARPNESS_MIN_N and med is not None and med < SHARPNESS_GAP)}


def exclude_book(entry, book):
    """A by_book consensus entry minus one book's contribution, or None when
    fewer than SOFT_MIN_BOOKS remain (no self-referential edge, ever)."""
    rest = {b: p for b, p in (entry.get("by_book") or {}).items() if b != book}
    if len(rest) < SOFT_MIN_BOOKS:
        return None
    return {**entry, "p_over": sum(rest.values()) / len(rest), "books": sorted(rest),
            "by_book": rest}


def app_book_rows(dfs_props):
    """Deduped DFS entries (sources.dedupe_props shape) -> consensus() book rows,
    one per platform carrying an American price on either side. Platforms without
    odds (PrizePicks flat) contribute nothing — they are targets, not sources."""
    rows = []
    for p in dfs_props:
        for platform, odds in (p.get("odds_by_platform") or {}).items():
            if not odds:
                continue
            oa = (odds.get("over") or {}).get("american")
            ua = (odds.get("under") or {}).get("american")
            if oa is None and ua is None:
                continue
            rows.append({"book": platform, "player": p["player"],
                         "prop_type": p["prop_type"], "line": float(p["line"]),
                         "over_american": oa, "under_american": ua})
    return rows
