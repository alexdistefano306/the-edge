"""Closing-line-value scoring (pure logic). The closing line for a prop is its line in
the LAST archived snapshot that still contains it — DFS apps pull a prop when its game
locks, so last-seen ~= close within the 30-min snapshot cadence. CLV is signed so
positive always means the market moved toward the pick. Network lives in clv_run_cli."""
import re

STAMP_RE = re.compile(r"lines/(\d{4}-\d{2}-\d{2})T(\d{2})-(\d{2})-(\d{2})-(\d+)Z\.json$")


def pick_key(player, prop_type):
    """Join key: player|prop_type, lowered/trimmed. Line and book are NOT keys —
    same convention as the dashboard's slipBuilder.pickKey."""
    return f"{str(player).lower().strip()}|{str(prop_type).lower().strip()}"


def stamp_to_et_date(pathname):
    """A snapshot blob pathname -> its ET slate date, or None if it isn't a snapshot.
    Scans only run ~noon-11:30pm ET, so the capture's ET calendar date IS the slate date."""
    m = STAMP_RE.search(str(pathname))
    if not m:
        return None
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo
    date, hh, mm, ss, _ms = m.groups()
    utc = datetime.fromisoformat(f"{date}T{hh}:{mm}:{ss}+00:00")
    return utc.astimezone(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")


def closing_lines(snapshots):
    """Snapshot dicts (chronological order) -> {key: {line, captured_at}} where each
    key holds its LAST appearance. Later snapshots overwrite earlier ones."""
    closing = {}
    for snap in snapshots:
        at = snap.get("captured_at")
        for p in snap.get("props", []):
            if p.get("line") is None:
                continue
            closing[pick_key(p["player"], p["prop_type"])] = {
                "line": float(p["line"]), "captured_at": at,
            }
    return closing


def clv_for_pick(fields, closing):
    """Airtable pick fields -> the CLV patch, or None when unscorable (no logged line,
    or the prop never appeared in a snapshot). CLV 0.0 is real data (matched the close)."""
    try:
        line = float(fields.get("Line") or 0)
    except (TypeError, ValueError):
        return None
    if line <= 0:
        return None
    hit = closing.get(pick_key(fields.get("Player", ""), fields.get("Prop Type", "")))
    if hit is None:
        return None
    close = hit["line"]
    under = str(fields.get("Direction", "")).lower().startswith("u")
    clv = (line - close) if under else (close - line)
    return {"Closing Line": close, "CLV": round(clv, 1), "Closing Captured At": hit["captured_at"]}
