"""Book-agnostic prop sourcing: normalize props from any DFS board into one shape
and merge across books. Per-book adapters (prizepicks.py, underdog.py) produce
lists of these normalized props; merge_boards combines them."""
import re
from collections import defaultdict

# Board stat names -> canonical prop type used across the engine (intake variance,
# live.classify_prop, grade_run_cli.STAT_MAP). Built from the real PrizePicks +
# Underdog + Pinnacle MLB vocabularies.
STAT_ALIASES = {
    "pitcher strikeouts": "Strikeouts",
    "strikeouts": "Strikeouts",            # Underdog pitcher Ks
    "total strikeouts": "Strikeouts",      # Pinnacle pitcher Ks
    "earned runs": "Earned Runs Allowed",  # Pinnacle
    "hitter strikeouts": "Hitter Strikeouts",
    "pitching outs": "Pitching Outs",
    "walks allowed": "Walks Allowed",
    "hits allowed": "Hits Allowed",
    "earned runs allowed": "Earned Runs Allowed",
    "pitches thrown": "Pitches Thrown",
    "hits": "Hits",
    "total bases": "Total Bases",
    "home runs": "Home Runs",
    "rbis": "RBIs",
    "runs": "Runs",
    "stolen bases": "Stolen Bases",
    "walks": "Batter Walks",               # PrizePicks hitter walks
    "batter walks": "Batter Walks",        # Underdog
    "hits+runs+rbis": "Hits+Runs+RBIs",
    "hits + runs + rbis": "Hits+Runs+RBIs",
    "h+r+rbi": "Hits+Runs+RBIs",           # DFS-board / Airtable-picks shorthand
    "h + r + rbi": "Hits+Runs+RBIs",       # spaced variant of the same shorthand
    "doubles": "Doubles",
    "triples": "Triples",
    "singles": "Singles",
    # DK sportscontent API marketType.name values (the browser fetcher), all
    # shaped "<Stat> O/U". Unknown DK labels still pass through unchanged.
    "strikeouts thrown o/u": "Strikeouts",
    "total bases o/u": "Total Bases",
    "hits o/u": "Hits",
    "home runs o/u": "Home Runs",
    "rbis o/u": "RBIs",
    "runs o/u": "Runs",
    "walks o/u": "Batter Walks",
    "singles o/u": "Singles",
    "doubles o/u": "Doubles",
    "pitching outs o/u": "Pitching Outs",
    "hits+runs+rbis o/u": "Hits+Runs+RBIs",
    "hits + runs + rbis o/u": "Hits+Runs+RBIs",
    "h+r+rbi o/u": "Hits+Runs+RBIs",       # DK-style "<Stat> O/U" shorthand
    # DFS boards (PrizePicks) also list these two MLB props; the raw label already
    # passes through with this exact casing, but the explicit identity aliases pin
    # the canonical casing against board/Airtable casing variants so they always
    # reach grade_run_cli's group-aware map. (Hitter Fantasy Score: weighted
    # batting composite; 1st Inning Runs Allowed: pitcher first-frame runs charged.)
    "hitter fantasy score": "Hitter Fantasy Score",
    "1st inning runs allowed": "1st Inning Runs Allowed",
    # Confirmed against a LIVE DK MLB slate (2026-07-10): DK's real labels for
    # these carry qualifiers the guessed "<stat> o/u" forms above missed, so they
    # were passing through raw and never joining the DFS/consensus keys.
    "walks (batter) o/u": "Batter Walks",
    "walks allowed o/u": "Walks Allowed",
    "stolen bases o/u": "Stolen Bases",
    "earned runs allowed o/u": "Earned Runs Allowed",
    "hits allowed o/u": "Hits Allowed",
    # WNBA (PrizePicks / Underdog / FanDuel / DK sportscontent vocabularies; combos
    # canonicalized PP-style like MLB's Hits+Runs+RBIs)
    "points": "Points", "rebounds": "Rebounds", "assists": "Assists",
    "pts+rebs+asts": "Pts+Rebs+Asts", "pts + rebs + asts": "Pts+Rebs+Asts", "pts + reb + ast": "Pts+Rebs+Asts", "pts + reb + ast o/u": "Pts+Rebs+Asts",
    "pts+rebs": "Pts+Rebs", "pts + reb": "Pts+Rebs", "points + rebounds": "Pts+Rebs", "pts + reb o/u": "Pts+Rebs",
    "pts+asts": "Pts+Asts", "pts + ast": "Pts+Asts", "points + assists": "Pts+Asts", "pts + ast o/u": "Pts+Asts",
    "rebs+asts": "Rebs+Asts", "reb + ast": "Rebs+Asts", "ast + reb": "Rebs+Asts", "rebounds + assists": "Rebs+Asts", "ast + reb o/u": "Rebs+Asts",
    "3-pt made": "3-Pointers Made", "3-pointers made": "3-Pointers Made", "made threes": "3-Pointers Made", "three pointers made o/u": "3-Pointers Made",
    "points o/u": "Points", "rebounds o/u": "Rebounds", "assists o/u": "Assists",
    # Rebet WNBA market names ("<Last, First> total points (incl. overtime)"): the
    # adapter (edge/data/rebet.py) substring-matches these bare phrases OUT of the
    # noisier full market name (player name prefix + "(incl. overtime)" suffix)
    # before calling canonical_stat, so only the isolated phrase needs an alias
    # here — "three" is intentionally short (Rebet's 3PT market name just contains
    # that word) but is only ever looked up on the pre-extracted phrase, never a
    # raw full label, so it doesn't risk mis-mapping another book's vocabulary.
    "total points": "Points", "total rebounds": "Rebounds", "total assists": "Assists",
    "three": "3-Pointers Made",
    # OnyxOdds mainLines marketName vocabulary (local-only browser adapter,
    # edge/data/onyxodds.py). Onyx labels player props "Player <Stat>" with " + "
    # joined combos; canonicalized to the WNBA/NBA cross-book keys above.
    "player points": "Points", "player rebounds": "Rebounds", "player assists": "Assists",
    "player points + rebounds + assists": "Pts+Rebs+Asts",
    "player points + rebounds": "Pts+Rebs", "player points + assists": "Pts+Asts",
    "player rebounds + assists": "Rebs+Asts",
    # Tennis (PP / UD / FD / DK). UD "Games Played" = total games in the player's
    # match = PP/FD "Total Games".
    "aces": "Aces", "player aces o/u": "Aces",
    "double faults": "Double Faults", "total double faults": "Double Faults",
    "total games": "Total Games", "games played": "Total Games",
    "total games won": "Games Won", "games won": "Games Won", "player total games won": "Games Won",
    "break points won": "Break Points Won", "breakpoints won": "Break Points Won",
    "total sets": "Total Sets", "sets played": "Total Sets", "sets won": "Sets Won",
    # DELIBERATELY UNMAPPED: DK tennis "Player Total Break Points" is break points
    # CREATED, not won — joining it to PP/UD "Break Points Won" would corrupt the
    # consensus. FD WNBA "1st Qtr Points" is a different market than full-game
    # Points. PP "(Combo)" labels ride 2-player combo entities the PP adapter
    # filters out. UD "Double Doubles", "Fantasy Score", "1st Set *" have no
    # cross-book counterpart. Unknown labels already pass through raw by design.
    # Esports (PP "MAPS 1-2 <Stat>" display style; UD payload keys like
    # kills_on_maps_1_2 surface as "Kills on Maps 1-2" display names; recon
    # (docs/recon/) verifies raw labels per app before any league enables).
    "maps 1-2 kills": "Kills (Maps 1-2)", "kills on maps 1-2": "Kills (Maps 1-2)",
    "kills on map 1": "Kills (Map 1)",  # Underdog's live kills_on_map_1 stat (2026-07-14 recon)
    "maps 1-2 headshots": "Headshots (Maps 1-2)", "headshots on maps 1-2": "Headshots (Maps 1-2)",
    "maps 1-2 assists": "Assists (Maps 1-2)", "assists on maps 1-2": "Assists (Maps 1-2)",
    "maps 1-2 deaths": "Deaths (Maps 1-2)", "deaths on maps 1-2": "Deaths (Maps 1-2)",
    "maps 1-2 kills + assists": "Kills+Assists (Maps 1-2)", "kills + assists on maps 1-2": "Kills+Assists (Maps 1-2)",
    "maps 1-2 cs": "CS (Maps 1-2)", "cs on maps 1-2": "CS (Maps 1-2)",
    "maps 1-2 fantasy points": "Fantasy Points (Maps 1-2)", "fantasy points on maps 1-2": "Fantasy Points (Maps 1-2)",
    # Soccer (PP/UD/app vocabularies; grading gotcha: passes/tackles are ATTEMPTED
    # on both PP and UD — canon names say so to keep the grader honest).
    "shots": "Shots", "shots o/u": "Shots",
    "shots on target": "Shots On Target", "shots on goal": "Shots On Target", "shots on target o/u": "Shots On Target",
    "passes": "Passes Attempted", "passes attempted": "Passes Attempted", "pass attempts": "Passes Attempted",
    "tackles": "Tackles", "tackles attempted": "Tackles",
    "goals": "Goals", "goals o/u": "Goals",
    "goals + assists": "Goals+Assists", "goals+assists": "Goals+Assists", "goals and assists": "Goals+Assists",
    "shots assisted": "Shots Assisted", "key passes": "Shots Assisted",
    "goalie saves": "Goalkeeper Saves", "goalkeeper saves": "Goalkeeper Saves", "saves": "Goalkeeper Saves",
    "clearances": "Clearances", "crosses": "Crosses", "dribbles attempted": "Dribbles Attempted",
    "fouls": "Fouls", "fouls committed": "Fouls",
}


_MAP_RANGE_SEP_RE = re.compile(r"(\d)\s*\+\s*(\d)")


def canonical_stat(raw):
    """Normalize a board's stat label to the engine's canonical prop type.
    Unknown labels pass through (title-trimmed) so they're still sourced — the
    grader will warn loudly if it can't map them.

    Some books (Underdog's live esports feed, confirmed 2026-07-14) render the
    two-map range with a "+" instead of a hyphen -- "Kills on Maps 1+2" rather
    than the "kills on maps 1-2" the aliases above are keyed on. Normalize a
    digit-"+"-digit map range to a hyphen before the lookup so those still
    match. This deliberately targets digit-"+"-digit only: a letter-"+"-letter
    join like "Kills+Assists" is a different, legitimate token and must not be
    touched."""
    if raw is None:
        return None
    key = _MAP_RANGE_SEP_RE.sub(r"\1-\2", str(raw).strip().lower())
    return STAT_ALIASES.get(key, str(raw).strip())


def normalize_prop(player, prop_type, line, platform, team=None, opponent=None, odds=None,
                   league=None):
    """One canonical prop shape used everywhere downstream. `odds` (Underdog only)
    is {'over': {'american': int|None, 'multiplier': float|None}, 'under': {...}}
    or None for books that don't price per pick (e.g. PrizePicks standard).

    `league` puts the sport on every prop from the moment it's sourced (Feed 1's
    per-league scan loop populates it before merge/dedupe key on it — see
    edge.scan.collect_props). It defaults to None: Feed 2 tags its EV rows with the
    league downstream instead, so its props share a constant None here and keying
    on it is a no-op for that path."""
    return {
        "player": player,
        "prop_type": prop_type,
        "line": float(line),
        "platform": platform,
        "team": team,
        "opponent": opponent,
        "odds": odds,
        "league": league,
    }


def merge_boards(*boards):
    """Combine props from multiple books into one list.

    Dedups *identical* (league, player, prop_type, line, platform) entries. The
    SAME player+prop at a different line or on a different book is kept — that's a
    distinct bet (and the cross-book line difference is itself signal). `league`
    leads the key so two sports never collide (props share a constant league
    within any one run, so this is a no-op for single-league callers)."""
    seen, out = set(), []
    for board in boards:
        for p in board:
            key = (str(p.get("league")).lower(), str(p["player"]).lower(),
                   str(p["prop_type"]).lower(), float(p["line"]),
                   str(p["platform"]).lower())
            if key in seen:
                continue
            seen.add(key)
            out.append(p)
    return out


def dedupe_props(props):
    """Collapse the same (league, player, prop_type, line) offered on multiple books
    into a single entry — for reasoning it's one bet. Every book is recorded in
    'platforms'; each book's odds are kept in 'odds_by_platform' so the price survives
    the collapse (a PrizePicks-first prop no longer drops Underdog's odds). `league`
    leads the key so two sports never collapse together (a no-op within a
    single-league run, where every prop shares one league)."""
    out = {}
    for p in props:
        key = (str(p.get("league")).lower(), str(p["player"]).lower(),
               str(p["prop_type"]).lower(), float(p["line"]))
        if key in out:
            entry = out[key]
            if p["platform"] not in entry["platforms"]:
                entry["platforms"].append(p["platform"])
            entry["odds_by_platform"][p["platform"]] = p.get("odds")
        else:
            entry = dict(p)
            entry["platforms"] = [p["platform"]]
            entry["odds_by_platform"] = {p["platform"]: p.get("odds")}
            out[key] = entry
    return list(out.values())


def lines_by_player_stat(props):
    """Group props by (player, prop_type) and list each book's line, so a caller
    can see where books disagree on the same prop."""
    grouped = defaultdict(list)
    for p in props:
        grouped[(p["player"], p["prop_type"])].append(
            {"platform": p["platform"], "line": p["line"]})
    return dict(grouped)
