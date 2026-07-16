# League-scoped (spec §4.1.4): {league: {prop_type: 'stable'|'medium'|'volatile'}}.
# MLB carries today's real values unchanged. WNBA classes (Task W3) follow the
# research confidence tiers (points/PRA highest-confidence; 3PM streaky/volatile),
# lowercased like the MLB keys (variance_class lowercases on lookup). Judgment
# calls, not fitted — anything unlisted falls through to the 'medium' default.
VARIANCE = {
    "mlb": {
        "strikeouts": "stable",
        "pitching outs": "stable",
        "outs": "stable",
        "pitches thrown": "stable",
        "hits": "medium",
        "hits+runs+rbis": "medium",
        "walks allowed": "medium",
        "batter walks": "medium",
        "hitter strikeouts": "medium",
        "earned runs allowed": "medium",
        "hits allowed": "medium",
        "total bases": "volatile",
        "home runs": "volatile",
        "rbis": "volatile",
        "runs": "volatile",
        "stolen bases": "volatile",
        "doubles": "volatile",
        "triples": "volatile",
        # 1st-inning runs allowed is a tiny-count event stat (usually 0-1) with a
        # heavy zero-mass and long right tail -> volatile, like the other
        # low-count scoring props above. Hitter fantasy score is a many-component
        # linear aggregate (hits/XBH/runs/RBI/BB/HBP/SB), and summing several
        # weakly-correlated counts damps the per-component noise -> medium, matching
        # the WNBA 'fantasy score' aggregate's bucket.
        "1st inning runs allowed": "volatile",
        "hitter fantasy score": "medium",
    },
    "wnba": {
        "points": "stable",
        "pts+rebs+asts": "stable",
        "pts+rebs": "stable",
        "pts+asts": "stable",
        "rebounds": "medium",
        "assists": "medium",
        "rebs+asts": "medium",
        "3-pointers made": "volatile",
        "fantasy score": "medium",
    },
    # LoL (spec 2026-07-14 §4.5 confidence tiers): Kills is the modeled core, and
    # the Maps-1-2 aggregate of two maps is the most stable; single-map Kills
    # carries more variance; Assists is thinner/lower-confidence. Lowercased like
    # the other buckets (variance_class lowercases on lookup); unlisted -> medium.
    "lol": {
        "kills (maps 1-2)": "stable",
        "kills (map 1)": "medium",
        "assists (maps 1-2)": "medium",
    },
    # CS2 (research 2026-07-12 addendum, CS2 section): the two-map Kills
    # aggregate is the most stable; single-map Kills carries more round-count
    # variance; Headshots is a COMPOUND over-dispersed stat (kills thinned by a
    # noisy hs_share) -> volatile. Lowercased like the other buckets; unlisted
    # -> medium.
    "cs2": {
        "kills (maps 1-2)": "stable",
        "kills (map 1)": "medium",
        "headshots (maps 1-2)": "volatile",
    },
    # Tennis (spec §9 / Task T5): the same-day-graded games/sets family is the
    # stable core; the serve-stat family (aces / double faults / break points
    # won) is volatile. MIRRORS edge.projection.tennis_context.VARIANCE_CLASS
    # exactly (the projector returns its bucket via ctx.variance_for locally, so
    # both must agree). Lowercased like the other buckets (variance_class
    # lowercases on lookup); unlisted -> medium.
    "tennis": {
        "total games": "stable",
        "games won": "stable",
        "total sets": "stable",
        "sets won": "stable",
        "aces": "volatile",
        "double faults": "volatile",
        "break points won": "volatile",
    },
}


def variance_class(prop_type, league="mlb"):
    """Volatility bucket for `prop_type` within `league`. The `league` arg is
    back-compat-optional: every existing MLB caller (no league arg) gets today's
    exact MLB behavior via the 'mlb' default. A league with no entry for a
    prop_type — including an entirely empty bucket like 'wnba' pending Task W3, or
    an unregistered league — defaults to 'medium'."""
    bucket = VARIANCE.get(str(league).strip().lower(), {})
    return bucket.get(str(prop_type).strip().lower(), "medium")


def parse_props_input(text):
    """Parse 'Player | Prop | Line | Platform' lines (platform optional)."""
    rows = []
    for raw in text.strip().splitlines():
        raw = raw.strip()
        if not raw or raw.startswith("#"):
            continue
        parts = [p.strip() for p in raw.split("|")]
        if len(parts) < 3:
            continue
        try:
            line = float(parts[2])
        except ValueError:
            continue
        rows.append({
            "player": parts[0],
            "prop_type": parts[1],
            "line": line,
            "platform": parts[3] if len(parts) > 3 and parts[3] else "Unspecified",
        })
    return rows
