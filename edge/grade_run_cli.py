"""CLI: grade pending picks from box scores, per league.

Run:  python -m edge.grade_run_cli

MLB requires AIRTABLE_API_KEY and live network access to statsapi.mlb.com.
WNBA requires AIRTABLE_API_KEY and live network access to site.api.espn.com.
If you are behind a TLS-intercepting proxy, set REQUESTS_CA_BUNDLE to your
proxy's root CA bundle first (see README).
"""
import edge.calib as calib
from edge.airtable import open_table, AirtableClient
from edge.grade_run import grade_pending
from edge.grading import VOID
from edge.sources import canonical_stat
from edge.data.mlb import (
    fetch_player_id,
    fetch_schedule,
    find_game_pk,
    fetch_boxscore,
    extract_boxscore_stat,
    fetch_live_feed,
    parse_inning_runs_allowed,
    feed_abstract_state,
)
from edge.data.wnba import wnba_day_stats
from edge.data import tennis as tennis_data

# MLB live-settlement map: Airtable Prop Type -> (box-score group, stat key). The box
# GROUP is load-bearing — two-way players carry the same key in both lines, so a
# pitcher's "Strikeouts" (pitching) and a hitter's "Hitter Strikeouts" (batting), or
# "Hits"/"Hits Allowed" and "Batter Walks"/"Walks Allowed", must read the correct side.
# This is the raw-boxscore counterpart to the flat-substrate stat registry
# (calib.REALIZED, consumed by backtest/dataset/calib): that registry's flat
# name-keyed extractors CANNOT express the batting/pitching split, so this group-aware
# map lives here. WNBA settlement (Task W5) has no group ambiguity and resolves via
# calib.REALIZED['wnba'] over flat ESPN box stats. Covers every prop edge.intake accepts.
STAT_MAP = {
    # pitching
    "Strikeouts":          ("pitching", "strikeOuts"),
    "Walks Allowed":       ("pitching", "baseOnBalls"),
    "Pitching Outs":       ("pitching", "outs"),
    "Outs":                ("pitching", "outs"),
    "Earned Runs Allowed": ("pitching", "earnedRuns"),
    "Hits Allowed":        ("pitching", "hits"),
    "Pitches Thrown":      ("pitching", "numberOfPitches"),
    # batting
    "Hits":              ("batting", "hits"),
    "Total Bases":       ("batting", "totalBases"),
    "Home Runs":         ("batting", "homeRuns"),
    "RBIs":              ("batting", "rbi"),
    "Runs":              ("batting", "runs"),
    "Stolen Bases":      ("batting", "stolenBases"),
    "Batter Walks":      ("batting", "baseOnBalls"),
    "Hitter Strikeouts": ("batting", "strikeOuts"),
    "Doubles":           ("batting", "doubles"),
    "Triples":           ("batting", "triples"),
}
# Composite props summed from several box-score keys within one group.
COMPOSITE = {
    "Hits+Runs+RBIs": ("batting", ("hits", "runs", "rbi")),
}
# Weighted composites: (group, {box-score key: weight}) -> sum(weight * value).
# PrizePicks MLB Hitter Fantasy Score (first-party scoring chart, confirmed
# 2026-07-16 at prizepicks.com/playbook-article/how-to-play-prizepicks-mlb-
# fantasy-scoring-system): Single 3, Double 5, Triple 8, Home Run 10, Run 2,
# RBI 2, Walk 2, Hit By Pitch 2, Stolen Base 5. No caught-stealing penalty,
# hitting stats only. Singles = hits - doubles - triples - homeRuns, so rather
# than derive singles we substitute it into the linear form:
#   3*singles + 5*2B + 8*3B + 10*HR = 3*hits + 2*2B + 5*3B + 7*HR
# hence the hits=3, doubles=2, triples=5, homeRuns=7 weights below (runs/RBI/
# BB/HBP=2, SB=5 carry their chart values directly).
WEIGHTED = {
    "Hitter Fantasy Score": ("batting", {
        "hits": 3, "doubles": 2, "triples": 5, "homeRuns": 7,
        "runs": 2, "rbi": 2, "baseOnBalls": 2, "hitByPitch": 2, "stolenBases": 5,
    }),
}
# 1st Inning Runs Allowed is settled off the GUMBO live feed (per-inning charged
# runs), not the flat boxscore, so it lives outside the box-score maps and is
# special-cased in fetch_actual. Named here so gradeable_prop_types() stays truthful.
INNING_RUNS_ALLOWED = "1st Inning Runs Allowed"


def gradeable_prop_types():
    return set(STAT_MAP) | set(COMPOSITE) | set(WEIGHTED) | {INNING_RUNS_ALLOWED}


def extract_value(box, player_id, prop_type):
    """Pull the actual value for a prop type from a box score, or None."""
    if prop_type in STAT_MAP:
        group, key = STAT_MAP[prop_type]
        return extract_boxscore_stat(box, player_id, key, group=group)
    if prop_type in COMPOSITE:
        group, keys = COMPOSITE[prop_type]
        vals = [extract_boxscore_stat(box, player_id, k, group=group) for k in keys]
        if any(v is None for v in vals):
            return None
        return sum(vals)
    if prop_type in WEIGHTED:
        group, weights = WEIGHTED[prop_type]
        total = 0
        for key, weight in weights.items():
            v = extract_boxscore_stat(box, player_id, key, group=group)
            # statsapi zero-fills every key inside a present batting group, so an
            # absent key means the whole group is missing (a DNP / pitcher-only
            # entry). Never zero-fill a DNP into a real score (repo-wide rule).
            if v is None:
                return None
            total += weight * v
        return total
    return None


def fetch_actual(fields):
    """Resolve a logged pick to the player's real stat, or None if unavailable.

    pick -> player_id (by name + team) -> game_pk (team + game date) ->
    box score -> value. Returns None on any miss so the pick is retried next run.

    The Airtable "Prop Type" is run through sources.canonical_stat first, so a
    pick logged under a board/shorthand label (e.g. "H+R+RBI") grades via its
    canonical mapping ("Hits+Runs+RBIs"). Already-canonical labels are unchanged.
    """
    prop_type = canonical_stat(fields.get("Prop Type"))
    game_date = fields.get("Game Date")
    if prop_type not in gradeable_prop_types() or not game_date:
        return None
    try:
        player_id = fetch_player_id(fields.get("Player", ""), team=fields.get("Team"))
        if not player_id:
            return None
        game_pk = find_game_pk(fetch_schedule(game_date), fields.get("Team"))
        if not game_pk:
            return None
        if prop_type == INNING_RUNS_ALLOWED:
            return fetch_inning_runs_allowed(game_pk, player_id)
        return extract_value(fetch_boxscore(game_pk), player_id, prop_type)
    except Exception:
        return None


def fetch_inning_runs_allowed(game_pk, pitcher_id, inning=1):
    """1st Inning Runs Allowed off the GUMBO live feed, double-guarded so a
    mid-game or inconsistent feed never grades. Shared by this CLI's fetch_actual
    and settle_run_cli's fetch_value (the Bets/Flex-slip pipeline) — both resolve
    player/game the same way and must settle this prop identically. Returns the
    inning-`inning` count of runs charged to the pitcher, or None (pick stays
    Pending, retried):

      * game must be Final (else mid-game feeds would grade partial counts);
      * the pitcher's ALL-innings charged total (from the feed) must reconcile
        with the boxscore pitching-group 'runs' — a mismatch means the feed's
        responsiblePitcher attribution is incomplete, so bail rather than
        mis-settle. A missing boxscore 'runs' (never pitched) -> None.
    """
    feed = fetch_live_feed(game_pk)
    if feed_abstract_state(feed) != "Final":
        return None
    box_runs = extract_boxscore_stat(
        fetch_boxscore(game_pk), pitcher_id, "runs", group="pitching")
    if box_runs is None:
        return None
    if parse_inning_runs_allowed(feed, pitcher_id, inning=None) != box_runs:
        return None
    return parse_inning_runs_allowed(feed, pitcher_id, inning=inning)


def wnba_gradeable_prop_types():
    # calib.REALIZED['wnba'] is the single composite-capable stat registry (spec
    # §4.1.5) -- unlike MLB's group-aware STAT_MAP, WNBA has no batting/pitching
    # ambiguity to resolve, so the registry doubles as the gradeable-set source.
    return set(calib.REALIZED.get("wnba", {}))


def wnba_fetch_actual(fields):
    """Resolve a logged WNBA pick to the player's real stat, or None if
    unavailable.

    pick -> that day's FINAL games (wnba_day_stats merges every final game on
    Game Date via edge.data.wnba's fetch_scoreboard + fetch_boxscore) -> the
    flat per-player stat dict -> value via calib.REALIZED['wnba'][prop_type]
    (composite-capable, e.g. Pts+Rebs+Asts sums correctly). Returns None on any
    miss -- including a DNP, which parse_boxscore_stats drops rather than
    zero-fills -- so determine_result grades it Void, never Loss.
    """
    prop_type = fields.get("Prop Type")
    game_date = fields.get("Game Date")
    extractor = calib.REALIZED.get("wnba", {}).get(prop_type)
    if extractor is None or not game_date:
        return None
    try:
        day_stats = wnba_day_stats(game_date)
    except Exception:
        return None
    stats = day_stats.get(str(fields.get("Player", "")).lower().strip())
    if stats is None:
        return None
    return extractor(stats)


def tennis_gradeable_prop_types():
    # calib.REALIZED['tennis'] is the single stat registry (spec §4.1.5) -- no
    # batting/pitching ambiguity, so it doubles as the gradeable-set source, like
    # WNBA. Games/sets settle same-day off ESPN; aces/DFs/Break-Points-Won lag
    # off the Sackmann mirror backfill (spec §6 / GATE #2) -- the SAME fetch path
    # simply finds the serve keys later once the mirror carries them.
    return set(calib.REALIZED.get("tennis", {}))


def _year_of(game_date):
    try:
        return int(str(game_date)[:4])
    except (TypeError, ValueError):
        return None


def tennis_fetch_actual(fields):
    """Resolve a logged tennis pick to its realized value, or None / the VOID
    sentinel (spec §6.2/B1).

    pick -> that day's ESPN scoreboard (both tours, same-day games/sets) + the
    lagged Sackmann mirror (aces/DFs/Break-Points-Won) -> the per-player realized
    dict (edge.data.tennis.realized_for_date, which does the split-cadence
    resolution + retirement filtering UPSTREAM) -> value via
    calib.REALIZED['tennis'][prop_type], keyed by join_key(player).

    B1 LINE-AWARE VOID RULE (spec §6.2): if the resolved record is a RETIRED /
    walkover match (`retired: True`), the outcome is only "unequivocally
    determined" for the OVER side if the partial count already surpassed the line
    -- so return the numeric actual when `actual > line` (settle normally), else
    return grading.VOID (grade_pending settles Void; determine_result emits
    "Void"). A missing key/value -> None (stays Pending: e.g. the lag family
    before the mirror backfills; a walkover with no record). Returns None on any
    fetch error so the pick is retried next run.
    """
    prop_type = fields.get("Prop Type")
    game_date = fields.get("Game Date")
    extractor = calib.REALIZED.get("tennis", {}).get(prop_type)
    if extractor is None or not game_date:
        return None
    year = _year_of(game_date)
    try:
        espn_matches = []
        for tour in ("atp", "wta"):
            espn_matches += tennis_data.fetch_scoreboard(game_date, tour) or []
        mirror_rows = []
        if year is not None:
            for tour in ("atp", "wta"):
                mirror_rows += tennis_data.explode_player_rows(
                    tennis_data.fetch_sackmann(year, tour) or [])
        realized = tennis_data.realized_for_date(
            game_date, espn_matches=espn_matches, sackmann_player_rows=mirror_rows)
    except Exception:
        return None
    rec = realized.get(tennis_data.join_key(fields.get("Player", "")))
    if rec is None:
        return None
    actual = extractor(rec)
    if actual is None:
        return None
    if rec.get("retired"):
        line = fields.get("Line")
        try:
            if line is not None and float(actual) > float(line):
                return actual   # over side unequivocally determined -> settle
        except (TypeError, ValueError):
            pass
        return VOID   # not determined at stoppage -> Void (spec §6.2/B1)
    return actual


# Per-league fetch dispatch (spec §4.1.5): Airtable Sport value -> (fetch_actual
# fn, gradeable-prop-types fn). MLB keeps its exact existing group-aware path;
# WNBA + Tennis are new. Add a league here (plus its own fetch_actual) to onboard
# it -- main() and grade_pending need no further change. Tennis's fetch_actual
# can return the grading.VOID sentinel (B1), which grade_pending settles "Void".
DISPATCH = {
    "MLB": (fetch_actual, gradeable_prop_types),
    "WNBA": (wnba_fetch_actual, wnba_gradeable_prop_types),
    "Tennis": (tennis_fetch_actual, tennis_gradeable_prop_types),
}


def main():
    client = AirtableClient(open_table())
    for sport, (fetch_fn, gradeable_fn) in DISPATCH.items():
        rows = client.get_ungraded(sport)
        gradeable = gradeable_fn()
        # Surface picks that can NEVER grade with the current mappings (don't hide
        # them in the silent 'skipped' bucket — that's how the loop went cold before).
        # Canonicalize first (matching fetch_actual) so a mappable shorthand like
        # "H+R+RBI" isn't falsely warned. canonical_stat is idempotent on the
        # already-canonical WNBA/tennis registry names, so their warnings are
        # unchanged.
        canonical_types = {canonical_stat(r["fields"].get("Prop Type")) for r in rows}
        ungradeable = sorted((canonical_types - gradeable) - {None})
        if ungradeable:
            print(f"WARNING: no box-score mapping for these {sport} prop types — "
                  "they will NEVER auto-grade until added: " + ", ".join(ungradeable))
        summary = grade_pending(client, fetch_fn, sport=sport)
        print(f"{sport} — Graded: {summary['graded']}  "
              f"Skipped (box score not posted yet): {summary['skipped']}")


if __name__ == "__main__":
    main()
