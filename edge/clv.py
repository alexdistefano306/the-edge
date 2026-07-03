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
    """Snapshot dicts (chronological order) -> {key: {line, captured_at[, prob_over, lean]}}
    where each key holds its LAST appearance. Later snapshots overwrite earlier ones."""
    closing = {}
    for snap in snapshots:
        at = snap.get("captured_at")
        for p in snap.get("props", []):
            if p.get("line") is None:
                continue
            entry = {"line": float(p["line"]), "captured_at": at}
            if p.get("prob_over") is not None:
                entry["prob_over"] = float(p["prob_over"])
            if p.get("lean"):
                entry["lean"] = str(p["lean"])
            closing[pick_key(p["player"], p["prop_type"])] = entry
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
    patch = {"Closing Line": close, "CLV": round(clv, 1), "Closing Captured At": hit["captured_at"]}
    # Model backfill (learning loop): what OUR model believed at the close — one
    # consistent convention, zero extra downloads. Neutral "lean" writes nothing.
    if hit.get("prob_over") is not None:
        patch["Model P(over)"] = round(hit["prob_over"], 2)
    lean = str(hit.get("lean") or "").upper()
    if lean in ("OVER", "UNDER"):
        patch["Baseline Lean"] = lean.capitalize()
    return patch


class PicksClvClient:
    """Injectable-table client (real pyairtable Table or a fake), mirroring
    edge/bets.BetsClient. Fill-empty-only is enforced at fetch time: only rows whose
    Closing Captured At is blank are candidates, so re-runs are idempotent. The text
    field is the sentinel because a number field holding 0 satisfies {CLV}=BLANK()
    in Airtable formulas — zero-CLV picks would be refetched forever."""

    def __init__(self, table):
        self.table = table

    def get_unscored(self, dates):
        days = ",".join(f"{{Game Date}}='{d}'" for d in dates)
        formula = f"AND({{Closing Captured At}}='', {{Line}}>0, OR({days}))"
        return self.table.all(formula=formula)

    def write(self, record_id, patch):
        return self.table.update(record_id, patch)


def score_pending(client, dates, snapshots):
    """Score every candidate pick (Game Date in `dates`, not yet scored) against the
    closing lines. Returns {"scored", "pending", "skipped"}: scored = patch written;
    pending = prop never appeared in a snapshot (retried next night while inside the
    lookback window); skipped = unusable line despite the fetch filter."""
    closing = closing_lines(snapshots)
    scored = pending = skipped = 0
    for rec in client.get_unscored(dates):
        fields = rec.get("fields", {})
        try:
            line_ok = float(fields.get("Line") or 0) > 0
        except (TypeError, ValueError):
            line_ok = False
        if not line_ok:
            skipped += 1
            continue
        patch = clv_for_pick(fields, closing)
        if patch is None:
            pending += 1
            continue
        client.write(rec["id"], patch)
        scored += 1
    return {"scored": scored, "pending": pending, "skipped": skipped}


def snapshot_paths_for_dates(pathnames, dates):
    """Blob pathnames -> the snapshot paths whose ET slate date is in `dates`,
    chronologically sorted (the stamps are fixed-width ISO-derived, so lexicographic
    order IS time order)."""
    return sorted(p for p in pathnames if stamp_to_et_date(p) in dates)
