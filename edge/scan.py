"""edge.scan — the daily front-half, one command.

Sources tonight's MLB props from the DFS boards, pulls verified stats from MLB
StatsAPI, projects the props we model numerically, and writes a ranked focus set
for The Edge v3.0 to reason over (line withheld). Reasoning + logging is the next
step (Cowork chat today; API call later).

Run:  python -m edge.scan
Requires live network. Behind a TLS proxy? Set REQUESTS_CA_BUNDLE (see README).
"""
import json
import os

from edge.data import prizepicks, underdog
from edge.data.mlb import (
    fetch_player_id, fetch_pitcher_gamelog, fetch_hitter_gamelog,
    aggregate_pitcher_gamelog, aggregate_hitter_gamelog,
)
from edge.data.parks import park_factor
from edge.sources import merge_boards, dedupe_props
from edge.live import classify_prop, project_prop
from edge.pipeline import assemble_focus_set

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


def make_projector(season=SEASON):
    """Return a project(prop) callable that fetches stats and projects, caching
    player-id lookups. Returns None for props we can't numerically project."""
    id_cache = {}

    def project(prop):
        if prop["prop_type"] not in PROJECTABLE:
            return None
        cache_key = (prop["player"], prop.get("team"))
        if cache_key not in id_cache:
            try:
                id_cache[cache_key] = fetch_player_id(prop["player"], team=prop.get("team"))
            except Exception:
                id_cache[cache_key] = None
        pid = id_cache[cache_key]
        if not pid:
            return None
        try:
            if classify_prop(prop["prop_type"]) == "pitcher":
                agg = aggregate_pitcher_gamelog(fetch_pitcher_gamelog(pid, season))
                if not agg.get("k_pct"):
                    return None
                stats = {"k_pct": agg["k_pct"],
                         "expected_ip": agg.get("avg_ip") or DEFAULT_EXPECTED_IP}
            else:
                agg = aggregate_hitter_gamelog(fetch_hitter_gamelog(pid, season))
                rate = agg["hits_per_pa"] if prop["prop_type"] == "Hits" else agg["tb_per_pa"]
                if not rate:
                    return None
                stats = {"per_pa_rate": rate, "park_factor": park_factor(prop.get("venue"))}
            return project_prop(prop, stats)
        except Exception:
            return None

    return project


def context_for(prop):
    return {"base_rates": {}, "venue": prop.get("venue"),
            "park_factor": park_factor(prop.get("venue"))}


def main(top_n=15):
    props = dedupe_props(collect_props())
    print(f"merged + deduped: {len(props)} props")
    focus = assemble_focus_set(props, make_projector(), context_for, top_n=top_n)

    out_path = os.path.join(HERE, "..", "focus_set.json")
    payload = [{"reasoning_view": f["reasoning_view"], "meta": f["meta"]} for f in focus]
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, default=str)

    print(f"\nfocus set: {len(focus)} packets -> focus_set.json")
    for f in focus:
        rv = f["reasoning_view"]
        print(f"  {rv['player']:24s} {rv['prop_type']:14s} "
              f"P(over)={rv['projection']['prob_over']:.2f}  mu={rv['projection']['mu']:.2f}")
    print("\nNext: hand focus_set.json to The Edge v3.0 to reason (blind to the line) and log.")


if __name__ == "__main__":
    main()
