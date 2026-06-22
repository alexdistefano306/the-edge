"""edge.scan — the daily front-half, one command.

Sources tonight's MLB props from the DFS boards, pulls verified stats from MLB
StatsAPI, projects and enriches the props we model numerically, and writes a full
annotated `board.json` (every prop) plus a focus subset `focus_set.json` (line
withheld) for The Edge v3.0 to reason over. Reasoning + logging is the next step.

Run:  python -m edge.scan            # writes board.json + focus_set.json
      python -m edge.scan --publish  # also uploads board.json to Vercel Blob
Requires live network. Behind a TLS proxy? Set REQUESTS_CA_BUNDLE (see README).
"""
import json
import os
import sys
from datetime import datetime, timezone

from edge.data import prizepicks, underdog
from edge.data.mlb import (
    fetch_player_id, fetch_pitcher_gamelog, fetch_hitter_gamelog,
    aggregate_pitcher_gamelog, aggregate_hitter_gamelog,
    recent_form, splits_summary,
)
from edge.data.parks import park_factor
from edge.sources import merge_boards, dedupe_props
from edge.live import classify_prop, project_prop
from edge.board import build_board, board_envelope, PROP_STAT_KEY

SEASON = 2026
DEFAULT_EXPECTED_IP = 5.5
# Canonical props we can numerically project today (others are sourced + gradeable
# but not auto-ranked until a projector exists for them).
PROJECTABLE = {"Strikeouts", "Hits", "Total Bases"}
HERE = os.path.dirname(os.path.abspath(__file__))


def collect_props():
    """Pull and merge both boards. A board that fails is skipped loudly, not silently."""
    boards = []
    for name, fn in (("PrizePicks", lambda: prizepicks.fetch_board(standard_only=True)),
                     ("Underdog", underdog.fetch_board)):
        try:
            b = fn()
            print(f"{name}: {len(b)} props")
            boards.append(b)
        except Exception as e:
            print(f"{name}: FAILED ({type(e).__name__}: {str(e)[:90]}) — skipping")
    return merge_boards(*boards)


def make_enricher(season=SEASON):
    """Return enrich(prop): fetch the player's log once, project, and enrich.
    Returns the projectable dict or {'skip_reason': ...}. Caches player-id lookups."""
    id_cache = {}

    def enrich(prop):
        prop_type = prop["prop_type"]
        if prop_type not in PROJECTABLE:
            return {"skip_reason": "not_projectable"}
        stat_key = PROP_STAT_KEY[prop_type]
        cache_key = (prop["player"], prop.get("team"))
        if cache_key not in id_cache:
            try:
                id_cache[cache_key] = fetch_player_id(prop["player"], team=prop.get("team"))
            except Exception:
                id_cache[cache_key] = None
        pid = id_cache[cache_key]
        if not pid:
            return {"skip_reason": "player_id_unresolved"}
        try:
            role = classify_prop(prop_type)
            if role == "pitcher":
                data = fetch_pitcher_gamelog(pid, season)
                splits = (data.get("stats") or [{}])[0].get("splits", [])
                agg = aggregate_pitcher_gamelog(data)
                if not agg.get("k_pct"):
                    return {"skip_reason": "insufficient_history"}
                stats = {"k_pct": agg["k_pct"], "expected_ip": agg.get("avg_ip") or DEFAULT_EXPECTED_IP}
                inputs = {"model": "pitcher_k", "season": season, "k_pct": round(agg["k_pct"], 4),
                          "expected_ip": round(stats["expected_ip"], 2), "games_sampled": agg["games"]}
            else:
                data = fetch_hitter_gamelog(pid, season)
                splits = (data.get("stats") or [{}])[0].get("splits", [])
                agg = aggregate_hitter_gamelog(data)
                rate = agg["hits_per_pa"] if prop_type == "Hits" else agg["tb_per_pa"]
                if not rate:
                    return {"skip_reason": "insufficient_history"}
                park = park_factor(prop.get("venue"))
                stats = {"per_pa_rate": rate, "park_factor": park}
                inputs = {"model": "hitter_per_pa", "season": season, "per_pa_rate": round(rate, 4),
                          "expected_pa": 4.3, "park_factor": park, "games_sampled": agg["games"]}
            projection = project_prop(prop, stats)
            if projection is None:
                return {"skip_reason": "no_projector"}
            return {
                "projection": projection,
                "inputs": inputs,
                "recent_form": recent_form(splits, stat_key, prop["line"]),
                "splits": splits_summary(splits, stat_key),
                "context": {"venue": prop.get("venue"), "park_factor": park_factor(prop.get("venue"))},
                "data_gaps": [] if prop.get("opponent") else ["opponent"],
            }
        except Exception as e:
            print(f"  enrich failed for {prop['player']} {prop_type}: {type(e).__name__}")
            return {"skip_reason": "insufficient_history"}

    return enrich


def main(top_n=15, publish=False):
    boards = collect_props()
    props = dedupe_props(boards)
    print(f"merged + deduped: {len(props)} props")

    entries = build_board(props, make_enricher(), top_n=top_n)
    counts = {"merged_deduped": len(props),
              "projectable": sum(1 for e in entries if e["projectable"]),
              "in_focus": sum(1 for e in entries if e["in_focus"])}
    env = board_envelope(entries, source_counts=counts, season=SEASON,
                         generated_at=datetime.now(timezone.utc).isoformat())

    board_path = os.path.join(HERE, "..", "board.json")
    with open(board_path, "w", encoding="utf-8") as fh:
        json.dump(env, fh, indent=2, default=str)

    # back-compat: derive focus_set.json (reasoning_view/meta, line withheld) from focus entries
    focus = [_to_reasoning_packet(e) for e in entries if e["in_focus"]]
    focus_path = os.path.join(HERE, "..", "focus_set.json")
    with open(focus_path, "w", encoding="utf-8") as fh:
        json.dump(focus, fh, indent=2, default=str)

    print(f"\nboard: {len(entries)} props ({counts['projectable']} rated, {counts['in_focus']} in focus) -> board.json")
    for e in entries:
        if e["in_focus"]:
            p = e["projection"]
            print(f"  {e['player']:24s} {e['prop_type']:14s} P(over)={p['prob_over']:.2f} {p['lean']}")

    if publish:
        from edge.publish import publish_board
        url = publish_board(env)
        print(f"published -> {url}")
    else:
        print("\nNext: open the dashboard, or run with --publish to upload board.json.")


def _to_reasoning_packet(entry):
    """A focus entry -> the v3.0 skill's reasoning_view/meta shape (line withheld)."""
    return {
        "reasoning_view": {
            "player": entry["player"], "team": entry["team"], "opponent": entry["opponent"],
            "prop_type": entry["prop_type"], "projection": entry["projection"],
            "recent_form": entry["recent_form"], "splits": entry["splits"],
            "inputs": entry["inputs"], "data_gaps": entry["data_gaps"],
        },
        "meta": {"line": entry["line"], "platform": entry["book"], "player_id": entry["player_id"]},
    }


if __name__ == "__main__":
    main(publish="--publish" in sys.argv)
