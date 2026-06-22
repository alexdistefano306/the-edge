VARIANCE = {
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
}


def variance_class(prop_type):
    return VARIANCE.get(str(prop_type).strip().lower(), "medium")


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
