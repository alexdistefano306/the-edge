"""Tennis data adapter for The Edge (T4): the analogue of `edge/data/lol.py` /
`edge/data/cs2.py`, adapted for tennis's multi-source, two-player, split-cadence
grading. Five things live here, all PURE + fixture-tested (no network in tests):

  1. Sackmann-mirror parser (`parse_sackmann_csv`) -> normalized per-match rows;
     `explode_player_rows` splits each match into the two players' serve+return
     perspectives; `serve_rates` / `rolling_rates` derive the point-win / ace /
     df / hold / return priors over a surface-gated, retirement-filtered window.
  2. Offline surface-blended Elo (`build_elo` -> `EloModel`): the match-win
     ANCHOR (spec M2 -- there is NO live moneyline; DFS books carry none), built
     from the mirror's chronological results. `EloModel.win_prob(a, b, surface)`
     is P(A beats B) from the two (surface-blended) Elos.
  3. ESPN tennis-scoreboard parser (`parse_scoreboard`, `split_linescore`):
     same-day games/sets off the per-set linescore (pipe notation `6-4|3-6|7-5`;
     ESPN's `statistics` arrays are EMPTY -- recon §4). TB counts as a game.
  4. Opponent resolution + DFS<->ESPN<->mirror name-normalization
     (`resolve_opponent`, `normalize_name`, `names_match`): PrizePicks props
     carry no opponent (spec M3), so the opponent is resolved independently from
     the ESPN scoreboard, searching BOTH tours. GATE #8: price only on a UNIQUE
     match; ambiguous/absent/doubles -> `NOT_RESOLVED`.
  5. tennis-data.co.uk parser (`parse_tennis_data_csv`): closing odds + game/set
     counts for backtest/odds-calibration (HTTP-only source; no serve stats).
  + grading resolution (`realized_for_date`) feeding `calib.REALIZED['tennis']`:
     games/sets SAME-DAY from ESPN, aces/DFs/Break-Points LAGGED off the mirror
     (Break Points Won via the DERIVED `opp_bpFaced - opp_bpSaved`, spec M6).

SCHEMA PROVENANCE (recon 2026-07-14, `scratchpad/tennis-recon.md`):
  CONFIRMED: the Sackmann per-match columns used here
  (`w_ace,w_df,w_svpt,w_1stIn,w_1stWon,w_2ndWon,w_SvGms,w_bpSaved,w_bpFaced` +
  the `l_`-prefixed mirror, `score,best_of,surface,tourney_date(YYYYMMDD),round,
  minutes,winner_name,loser_name`); ESPN scoreboard endpoint + pipe linescore +
  empty statistics; tennis-data.co.uk `W1..L5,Wsets/Lsets,PSW/PSL,B365W/B365L,
  MaxW/MaxL,AvgW/AvgL,Surface,Best of,Comment`.
  PROVISIONAL (confirm on first live pull, LoL/CS2 OE-header precedent):
    * the exact ESPN JSON path of the per-set score (here reconstructed from
      `competitions[].competitors[].linescores[].value`; ESPN may instead ship a
      single pipe string, which `split_linescore` also handles);
    * the ESPN retirement/walkover status token (matched by keyword on
      `status.type.{name,description,detail,shortDetail}`);
    * ESPN `surface` / `format.sets.count` for best_of (may be absent -> None);
    * Sackmann `tourney_date` is the TOURNAMENT date, not the individual match
      date -- lag-grading keys on it as the best available date, refine if the
      mirror later exposes a per-match date;
    * super-tiebreak final set: `split_linescore` sums raw set values (a 10-pt
      super-TB rendered as e.g. "1-0" contributes 1 game; if ESPN renders it
      "10-8" that would over-count -- confirm the app + ESPN rendering).

LOCAL-ONLY / CI POSTURE (mirrors `edge/data/lol.py` + `dk_browser.py`): the
Sackmann-mirror fetch is IP/ToS-sensitive and residential-IP only; ESPN + tennis-
data.co.uk are keyless HTTP/site-api but still exercised by hand. Every `fetch_*`
funnels through the single `_http_get` chokepoint and is NEVER run in tests --
only the pure parsers/Elo/normalizer/grading helpers are. Import + parse = ZERO
network (the `requests` import is lazy, inside `_http_get`).

TLS: a live caller should `truststore.inject_into_ssl()` first (Avast MITMs some
hosts on this machine), same convention as `edge/live_run_cli.py` -- not injected
here, to keep the fetchers side-effect-free beyond the one network call.
"""
import csv
import io
import json
import os
import re
import unicodedata
from datetime import date as _date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

_ET = ZoneInfo("America/New_York")
TIMEOUT = 25

# Descriptive UA (contact + purpose) -- ESPN + Sackmann are shared community
# resources, not bot-walled odds APIs; be a polite client.
_HEADERS = {
    "User-Agent": "TheEdgePropModel/1.0 (+alexdistefano306@gmail.com; "
                  "research use, backoff-respecting)"
}


# ---------------------------------------------------------------------------
# Numeric coercion -- _opt_* distinguish a GAP (absent/blank/null -> None) from
# a real 0 (cs2 hardening: a blank serve column must not read as zero aces).
# ---------------------------------------------------------------------------


def _opt_int(v):
    """int(v), or None when v is absent/blank/non-numeric -- NOT 0. A genuine
    "0" string is preserved as 0."""
    if v is None:
        return None
    s = str(v).strip()
    if s == "" or s.lower() in ("na", "nan", "null", "none"):
        return None
    try:
        return int(float(s))   # tolerate "8.0"-style ints
    except (TypeError, ValueError):
        return None


def _opt_float(v):
    if v is None:
        return None
    s = str(v).strip()
    if s == "" or s.lower() in ("na", "nan", "null", "none"):
        return None
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def _et_date(dt_str):
    """A naive/ISO UTC timestamp -> its ET CALENDAR date (isoformat), a real
    timezone conversion (parse as UTC, convert via ZoneInfo) -- NOT a naive
    slice of the UTC date portion. Tennis is globally scheduled, so a match at
    e.g. 00:30 UTC lands on the PREVIOUS ET date. `calib.grade_observations`
    joins by this same ET-date convention (see `edge/data/lol.py._et_date`)."""
    if not dt_str:
        return None
    s = str(dt_str).strip()
    try:
        if "T" in s:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        else:
            dt = datetime.strptime(s[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return dt.astimezone(_ET).date().isoformat()


def _sackmann_date(yyyymmdd):
    """Sackmann `tourney_date` 'YYYYMMDD' (a bare date, tournament-level -- see
    the module PROVISIONAL note) -> ISO 'YYYY-MM-DD', or None if unparseable."""
    s = "".join(ch for ch in str(yyyymmdd or "") if ch.isdigit())
    if len(s) != 8:
        return None
    return f"{s[0:4]}-{s[4:6]}-{s[6:8]}"


# ---------------------------------------------------------------------------
# Sackmann mirror parser (priors + rolling serve/return rates)
# ---------------------------------------------------------------------------

# A retirement/walkover leaves partial serve stats that bias per-match averages
# LOW (spec §6.2) -- these tokens in the `score` string flag such a row so the
# rolling-rate + Elo computations can exclude it. "W/O" (walkover) rows carry no
# stats at all; "RET"/"DEF"/"Def." are mid-match stoppages; a lone "Walkover"
# spelled out is caught too.
_RET_RE = re.compile(r"\b(ret|reti?red|w/?o|walkover|def|abn|abandoned)\b", re.I)

# The serve stat columns per side (winner `w_`, loser `l_`).
_STAT_COLS = ("ace", "df", "svpt", "1stIn", "1stWon", "2ndWon",
              "SvGms", "bpSaved", "bpFaced")


def is_retirement(score):
    """True if a Sackmann/tennis-data `score`/comment string indicates a
    retirement, walkover, default, or an abandoned match (partial or no stats)."""
    return bool(_RET_RE.search(str(score or "")))


def parse_sackmann_csv(text, tour):
    """PURE parser for a Sackmann `atp_matches_YYYY.csv` / `wta_matches_YYYY.csv`
    -> list of normalized per-match rows tagged with `tour` ("atp"/"wta", kept
    SEPARATE -- ATP and WTA are never pooled). Rows keep BOTH players' serve
    columns (`w_*` and `l_*`, gap-aware via `_opt_int`) plus `winner_name`,
    `loser_name`, `surface`, `best_of`, `date` (tourney_date -> ISO), `round`,
    `minutes`, `score`, and a `retirement` bool (from `is_retirement(score)` --
    the row is EMITTED here with the flag; the rolling-rate + Elo layers do the
    actual exclusion). Rows missing both player names are dropped (unidentifiable).
    Tolerant to column drift: unknown columns ignored, absent columns -> None."""
    reader = csv.DictReader(io.StringIO(text))
    out = []
    for r in reader:
        winner = str(r.get("winner_name") or "").strip()
        loser = str(r.get("loser_name") or "").strip()
        if not winner and not loser:
            continue
        score = r.get("score")
        row = {
            "tour": tour,
            "winner_name": winner or None,
            "loser_name": loser or None,
            "winner_hand": (r.get("winner_hand") or None),
            "loser_hand": (r.get("loser_hand") or None),
            "winner_rank": _opt_int(r.get("winner_rank")),
            "loser_rank": _opt_int(r.get("loser_rank")),
            "surface": (str(r.get("surface")).strip() if r.get("surface") else None),
            "best_of": _opt_int(r.get("best_of")),
            "round": (str(r.get("round")).strip() if r.get("round") else None),
            "minutes": _opt_int(r.get("minutes")),
            "score": (str(score).strip() if score else None),
            "date": _sackmann_date(r.get("tourney_date")),
            "retirement": is_retirement(score),
        }
        for side in ("w", "l"):
            for col in _STAT_COLS:
                row[f"{side}_{col}"] = _opt_int(r.get(f"{side}_{col}"))
        out.append(row)
    return out


def explode_player_rows(match_rows):
    """Split each normalized match row into the TWO players' perspectives: one
    row per player carrying that player's own serve columns AND the opponent's
    serve columns (`opp_*`, needed for return-point-win and Break Points Won).
    Both rows inherit `date`/`surface`/`tour`/`best_of`/`round`/`retirement`.
    This is what `serve_rates`, `rolling_rates`, and the lag-grading path in
    `realized_for_date` consume."""
    out = []
    for m in match_rows:
        for me, opp, won in (("w", "l", True), ("l", "w", False)):
            player = m.get("winner_name" if me == "w" else "loser_name")
            opponent = m.get("loser_name" if me == "w" else "winner_name")
            if not player:
                continue
            row = {
                "player": player,
                "opponent": opponent,
                "won": won,
                "tour": m.get("tour"),
                "date": m.get("date"),
                "surface": m.get("surface"),
                "best_of": m.get("best_of"),
                "round": m.get("round"),
                "retirement": m.get("retirement", False),
            }
            for col in _STAT_COLS:
                row[col] = m.get(f"{me}_{col}")
                row[f"opp_{col}"] = m.get(f"{opp}_{col}")
            out.append(row)
    return out


def _rate(num, den):
    """num/den, or None when either is missing or den <= 0 (a GAP, not 0.0)."""
    if num is None or den is None or den <= 0:
        return None
    return num / den


def serve_rates(player_row):
    """Derived per-match serve/return rates for one exploded player row (recon
    §3c formulas): serve_point_win = (1stWon+2ndWon)/svpt, ace_rate = ace/svpt,
    df_rate = df/svpt, first_in = 1stIn/svpt, hold = (SvGms - breaks_suffered)/
    SvGms with breaks_suffered = bpFaced - bpSaved, and return_point_win =
    1 - opponent's serve-point-win (off the same row's `opp_*` columns). Any
    rate whose inputs are missing is None (never fabricated)."""
    spw = _rate(_add(player_row.get("1stWon"), player_row.get("2ndWon")),
                player_row.get("svpt"))
    breaks_suffered = _sub(player_row.get("bpFaced"), player_row.get("bpSaved"))
    svgms = player_row.get("SvGms")
    hold = None
    if breaks_suffered is not None and svgms is not None and svgms > 0:
        hold = (svgms - breaks_suffered) / svgms
    opp_spw = _rate(_add(player_row.get("opp_1stWon"), player_row.get("opp_2ndWon")),
                    player_row.get("opp_svpt"))
    return {
        "serve_point_win": spw,
        "ace_rate": _rate(player_row.get("ace"), player_row.get("svpt")),
        "df_rate": _rate(player_row.get("df"), player_row.get("svpt")),
        "first_in": _rate(player_row.get("1stIn"), player_row.get("svpt")),
        "hold": hold,
        "return_point_win": (None if opp_spw is None else 1.0 - opp_spw),
    }


def _add(a, b):
    if a is None or b is None:
        return None
    return a + b


def _sub(a, b):
    if a is None or b is None:
        return None
    return a - b


def rolling_rates(player_rows, surface=None, window=None):
    """Pool RAW COUNTS (not a mean of per-match ratios) over a player's recent
    completed matches -> {serve_point_win, ace_rate, df_rate, first_in, hold,
    return_point_win, n_matches, n_serve, n_ace, n_df, n_first_in, n_hold,
    n_return}. Retirement/walkover rows are EXCLUDED (spec §6.2 -- partial
    stats bias serve averages low). `surface` (if given) gates to that surface
    only -- recency windows MUST be surface-gated (clay->grass flips ace rates
    2-3x, spec §5.2). `window` (if given) keeps only the most recent N matches
    by date (descending). Pooling over counts is the correct small-sample
    estimator; empty pools -> None rates, counts 0.

    PER-STAT ROW-SETS + EFFECTIVE COUNTS (audit fix): each rate's numerator
    AND denominator accumulate only over rows where THAT stat is present -- a
    row with svpt but a blank ace column previously fed the shared denominator
    while adding nothing to the ace numerator, biasing ace_rate low (an
    implicit zero-fill). And `n_matches = len(rows)` counted stat-less rows,
    so the Efron-Morris shrink weighted a 2-stat-row observation as if 10
    matches backed it. The `n_serve`/`n_ace`/`n_df`/`n_return` effective
    counts are what `tennis.build_match_sim` now shrinks by; `n_matches`
    remains the raw window size (diagnostics / back-compat)."""
    rows = [r for r in player_rows
            if not r.get("retirement")
            and (surface is None or (r.get("surface") or "").lower() == surface.lower())]
    rows.sort(key=lambda r: (r.get("date") or ""), reverse=True)
    if window is not None:
        rows = rows[:window]

    serve_num = serve_den = n_serve = 0
    ace_num = ace_den = n_ace = 0
    df_num = df_den = n_df = 0
    fi_num = fi_den = n_fi = 0
    svgms_tot = breaks_tot = n_hold = 0
    ret_num = ret_den = n_ret = 0
    for r in rows:
        svpt = r.get("svpt")
        has_svpt = svpt is not None and svpt > 0
        if has_svpt:
            won = _add(r.get("1stWon"), r.get("2ndWon"))
            if won is not None:
                serve_num += won; serve_den += svpt; n_serve += 1
            if r.get("ace") is not None:
                ace_num += r["ace"]; ace_den += svpt; n_ace += 1
            if r.get("df") is not None:
                df_num += r["df"]; df_den += svpt; n_df += 1
            if r.get("1stIn") is not None:
                fi_num += r["1stIn"]; fi_den += svpt; n_fi += 1
        svgms = r.get("SvGms")
        bs = _sub(r.get("bpFaced"), r.get("bpSaved"))
        if svgms is not None and svgms > 0 and bs is not None:
            svgms_tot += svgms; breaks_tot += bs; n_hold += 1
        opp_svpt = r.get("opp_svpt")
        if opp_svpt is not None and opp_svpt > 0:
            opp_won = _add(r.get("opp_1stWon"), r.get("opp_2ndWon"))
            if opp_won is not None:
                ret_num += opp_won; ret_den += opp_svpt; n_ret += 1

    return {
        "n_matches": len(rows),
        "n_serve": n_serve, "n_ace": n_ace, "n_df": n_df,
        "n_first_in": n_fi, "n_hold": n_hold, "n_return": n_ret,
        "serve_point_win": (serve_num / serve_den) if n_serve else None,
        "ace_rate": (ace_num / ace_den) if n_ace else None,
        "df_rate": (df_num / df_den) if n_df else None,
        "first_in": (fi_num / fi_den) if n_fi else None,
        "hold": ((svgms_tot - breaks_tot) / svgms_tot) if n_hold else None,
        "return_point_win": (1.0 - ret_num / ret_den) if n_ret else None,
    }


# ---------------------------------------------------------------------------
# Offline surface-blended Elo (the match-win ANCHOR -- spec M2, no live money-
# line). Standard logistic Elo with a per-surface book blended into an overall
# book. Pure + deterministic given the (chronologically ordered) match rows.
# ---------------------------------------------------------------------------


class EloModel:
    """Surface-blended tennis Elo. Two books are maintained per tour build: an
    `overall` book and a per-`by_surface` book. A player's rating on a surface
    is `surface_weight * surface_rating + (1 - surface_weight) * overall_rating`
    (an unrated surface component defaults to `base`). `win_prob(a, b, surface)`
    is the logistic P(A beats B) = 1 / (1 + 10**((R_b - R_a)/400)) on the two
    blended ratings.

    GATE #7 (availability) is enforced by the CALLER (T5 enricher), not here:
    a player with no rated history simply reads `base`; the enricher decides
    whether that counts as "insufficient rated history -> withhold pricing"."""

    def __init__(self, k=32.0, surface_weight=0.5, base=1500.0):
        self.k = float(k)
        self.surface_weight = float(surface_weight)
        self.base = float(base)
        self.overall = {}                # {player: rating}
        self.by_surface = {}             # {surface_lower: {player: rating}}
        self.games = {}                  # {player: matches counted} (diagnostics)

    @staticmethod
    def _expected(r_a, r_b):
        return 1.0 / (1.0 + 10.0 ** ((r_b - r_a) / 400.0))

    def _book_update(self, book, winner, loser):
        r_w = book.get(winner, self.base)
        r_l = book.get(loser, self.base)
        e_w = self._expected(r_w, r_l)
        book[winner] = r_w + self.k * (1.0 - e_w)
        book[loser] = r_l + self.k * (0.0 - (1.0 - e_w))

    def update(self, winner, loser, surface=None):
        """Apply one match result to the overall book and (if `surface` given)
        that surface's book. Winner/loser are player names as-is (Sackmann
        spelling); the caller must pass consistent spelling."""
        if not winner or not loser:
            return
        self._book_update(self.overall, winner, loser)
        if surface:
            book = self.by_surface.setdefault(surface.strip().lower(), {})
            self._book_update(book, winner, loser)
        self.games[winner] = self.games.get(winner, 0) + 1
        self.games[loser] = self.games.get(loser, 0) + 1

    def rating(self, player, surface=None):
        """Blended rating for `player` on `surface` (overall-only when surface
        is None or the player is unrated on it). Unknown players read `base`."""
        overall = self.overall.get(player, self.base)
        if not surface:
            return overall
        surf = self.by_surface.get(surface.strip().lower(), {}).get(player, self.base)
        return self.surface_weight * surf + (1.0 - self.surface_weight) * overall

    def win_prob(self, player_a, player_b, surface=None):
        """P(A beats B) from the two (surface-blended) ratings."""
        return self._expected(self.rating(player_a, surface),
                              self.rating(player_b, surface))


# Within-tournament round ordering (audit fix): Sackmann `date` is the
# TOURNAMENT date, so every round of one event shares it -- a bare name
# tiebreak could apply the final before the first round, computing expected
# scores off ratings that should already reflect the earlier upsets. The
# `round` column orders them. Unknown labels sort mid (50), after the known
# early rounds but deterministically.
_ROUND_ORDER = {"q1": 0, "q2": 1, "q3": 2, "rr": 3, "er": 3,
                "r128": 10, "r64": 11, "r32": 12, "r16": 13,
                "qf": 20, "sf": 21, "br": 22, "f": 23}


def _round_rank(round_label):
    return _ROUND_ORDER.get(str(round_label or "").strip().lower(), 50)


def build_elo(match_rows, k=32.0, surface_weight=0.5, base=1500.0):
    """Build an `EloModel` from normalized Sackmann match rows, applied in
    CHRONOLOGICAL order: by `date`, then by ROUND (Q1 < ... < R128 < ... < F --
    audit fix: `date` is tournament-level, so the round column is the real
    within-event clock), then a stable name tiebreak so the result is
    deterministic. Retirement/walkover rows are SKIPPED (spec §6.2 -- excluded
    from the Elo computation as well as the rolling rates). Missing winner/loser
    names skip the row rather than corrupt a rating."""
    elo = EloModel(k=k, surface_weight=surface_weight, base=base)
    ordered = sorted(
        match_rows,
        key=lambda m: (m.get("date") or "", _round_rank(m.get("round")),
                       str(m.get("winner_name") or ""),
                       str(m.get("loser_name") or "")))
    for m in ordered:
        if m.get("retirement"):
            continue
        elo.update(m.get("winner_name"), m.get("loser_name"), m.get("surface"))
    return elo


# ---------------------------------------------------------------------------
# ESPN scoreboard parser (same-day games/sets; statistics arrays are EMPTY)
# ---------------------------------------------------------------------------

_TB_PARENS_RE = re.compile(r"\(\d+\)")   # strip "(5)" TB-point annotations


def split_linescore(linescore):
    """Split an ESPN/tennis-data per-set linescore (pipe notation, e.g.
    '6-4|3-6|7-5', tiebreak annotations like '7-6(5)' tolerated) into per-set
    (a_games, b_games) tuples and totals -> {sets, games_a, games_b,
    total_games, sets_a, sets_b, total_sets}.

    TIEBREAK COUNTS AS A GAME (spec §6.1): a 7-6 set credits 7 games to the
    winner, 6 to the loser -- because the raw set value for the TB set already
    reads 7/6, summing the values gives the correct games count natively. A set
    is won by whichever side has the strictly higher game count (a level
    a==b set, which shouldn't occur in a completed match, is credited to
    neither). See the module PROVISIONAL note on super-tiebreak final sets."""
    sets = []
    games_a = games_b = sets_a = sets_b = 0
    for chunk in str(linescore or "").split("|"):
        chunk = _TB_PARENS_RE.sub("", chunk).strip()
        if not chunk or "-" not in chunk:
            continue
        left, _, right = chunk.partition("-")
        a = _opt_int(left)
        b = _opt_int(right)
        if a is None or b is None:
            continue
        sets.append((a, b))
        games_a += a
        games_b += b
        if a > b:
            sets_a += 1
        elif b > a:
            sets_b += 1
    return {
        "sets": sets,
        "games_a": games_a,
        "games_b": games_b,
        "total_games": games_a + games_b,
        "sets_a": sets_a,
        "sets_b": sets_b,
        "total_sets": len(sets),
    }


def _status_flags(status):
    """ESPN competition `status` -> (completed, retired, walkover). Retirement/
    walkover are matched by keyword across the status type's text fields
    (PROVISIONAL token -- confirm the literal ESPN string on the first live
    pull)."""
    t = (status or {}).get("type") or status or {}
    text = " ".join(str(t.get(k) or "") for k in
                    ("name", "description", "detail", "shortDetail")).lower()
    completed = bool(t.get("completed"))
    retired = ("retir" in text or "ret." in text
               or bool(re.search(r"\bret\b", text)))
    walkover = "walkover" in text or "w/o" in text or "w.o." in text
    return completed, retired, walkover


def _linescore_from_competitors(competitors):
    """Reconstruct the pipe-notation linescore from two competitors' ESPN
    `linescores` arrays (each element `{"value": games}`), competitor A first.
    -> '6-4|3-6|7-5' or '' when a competitor has no linescores (e.g. walkover)."""
    if len(competitors) < 2:
        return ""
    a_ls = [ls.get("value") for ls in (competitors[0].get("linescores") or [])]
    b_ls = [ls.get("value") for ls in (competitors[1].get("linescores") or [])]
    parts = []
    for i in range(max(len(a_ls), len(b_ls))):
        a = _opt_int(a_ls[i]) if i < len(a_ls) else None
        b = _opt_int(b_ls[i]) if i < len(b_ls) else None
        if a is None or b is None:
            continue
        parts.append(f"{a}-{b}")
    return "|".join(parts)


def _athlete_name(competitor):
    ath = competitor.get("athlete") or {}
    return str(ath.get("displayName") or ath.get("shortName") or "").strip()


def parse_scoreboard(payload, tour=None):
    """PURE parser for an ESPN tennis scoreboard payload (`.../sports/tennis/
    {atp|wta}/scoreboard?dates=YYYYMMDD`) -> a list of per-match dicts:
    {tour, player_a, player_b, winner, linescore, sets, games_a, games_b,
    total_games, sets_a, sets_b, total_sets, completed, retired, walkover,
    surface, best_of, date}.

    Competitor A is the first-ordered competitor (games_a/sets_a are A's). Games
    come ONLY from the per-set linescore -- ESPN's `statistics` arrays are EMPTY
    (recon §4). `surface` / `best_of` are read from PROVISIONAL payload paths
    (`competition.surface`, `competition.format.sets.count`) and are None when
    absent. `date` is the match's ET calendar date (see `_et_date`)."""
    out = []
    for ev in (payload or {}).get("events") or []:
        comp = (ev.get("competitions") or [{}])[0] or {}
        competitors = comp.get("competitors") or []
        if len(competitors) < 2:
            continue
        competitors = sorted(
            competitors, key=lambda c: (c.get("order") if c.get("order") is not None else 99))
        name_a = _athlete_name(competitors[0])
        name_b = _athlete_name(competitors[1])
        if not name_a or not name_b:
            continue
        completed, retired, walkover = _status_flags(comp.get("status"))
        linescore = _linescore_from_competitors(competitors)
        ls = split_linescore(linescore)
        fmt = (comp.get("format") or {}).get("sets") or {}
        winner = None
        if competitors[0].get("winner"):
            winner = name_a
        elif competitors[1].get("winner"):
            winner = name_b
        out.append({
            "tour": tour,
            "player_a": name_a,
            "player_b": name_b,
            "winner": winner,
            "linescore": linescore,
            "sets": ls["sets"],
            "games_a": ls["games_a"],
            "games_b": ls["games_b"],
            "total_games": ls["total_games"],
            "sets_a": ls["sets_a"],
            "sets_b": ls["sets_b"],
            "total_sets": ls["total_sets"],
            "completed": completed,
            "retired": retired,
            "walkover": walkover,
            "surface": (str(comp.get("surface")).strip() if comp.get("surface") else None),
            "best_of": _opt_int(fmt.get("count")),
            "date": _et_date(comp.get("date") or ev.get("date")),
        })
    return out


# ---------------------------------------------------------------------------
# Name normalization + opponent resolution (spec M3 / GATE #8)
# ---------------------------------------------------------------------------

_DOUBLES_RE = re.compile(r"\s/\s")   # "Arevalo M / Pavic M" -> a doubles pair

# Letters NFKD can't decompose (no combining mark -- audit fix: Kubot's l-stroke,
# Djere's d-stroke etc. survived accent-stripping, so those players never
# name-matched). Applied BEFORE the NFKD pass.
_TRANSLIT = str.maketrans({
    "ł": "l", "Ł": "L", "đ": "d", "Đ": "D", "ø": "o", "Ø": "O",
    "æ": "ae", "Æ": "AE", "œ": "oe", "Œ": "OE", "ß": "ss", "þ": "th", "Þ": "TH",
})


def _strip_accents(s):
    s = str(s).translate(_TRANSLIT)
    return "".join(c for c in unicodedata.normalize("NFKD", s)
                   if not unicodedata.combining(c))


def join_key(name):
    """The canonical dict key for joining a player's realized values across
    DFS board / ESPN / Sackmann spellings: accent-folded (incl. the
    non-decomposable letters), lowercased, whitespace-trimmed. EVERY consumer
    of `realized_for_date` must look players up through this (audit fix:
    raw-lowercased keys kept accents, so ESPN's 'Iga Świątek' never joined a
    board row's 'Iga Swiatek' and accented players silently never graded)."""
    return _strip_accents(str(name or "")).lower().strip()


def normalize_name(name):
    """A DFS/ESPN/Sackmann name in any of the three formats -- "Carlos Alcaraz"
    (First Last), "Alcaraz C." (Last Initial), "C. Alcaraz" (Initial Last), or
    "Alcaraz" (last only) -- into a canonical (last, first_initial) key.
    first_initial is None when the name carries no first name. Accent-folded and
    lowercased; hyphenated surnames kept intact. The surname key is the LAST
    surname token (audit fix): particle surnames arrive with the particles in
    different positions per format ('Luca Van Assche' vs 'Van Assche L.'), so
    keying on the final token ('assche', 'minaur', 'potro', 'zandschulp') makes
    the formats agree; the slightly looser key is guarded by the caller's
    uniqueness gate (GATE #8). Returns None for a doubles pair (contains ' / ')
    -- a doubles pair is not a single player and is never resolvable."""
    if not name or _DOUBLES_RE.search(str(name)):
        return None
    cleaned = _strip_accents(str(name)).lower().replace(".", " ")
    tokens = [t for t in cleaned.split() if t]
    if not tokens:
        return None
    if len(tokens) == 1:
        return (tokens[0], None)
    # "Alcaraz C." / "van Assche L." -> last token is a single-letter initial.
    if len(tokens[-1]) == 1:
        return (tokens[-2], tokens[-1])
    # "C. Alcaraz" -> first token is a single-letter initial.
    if len(tokens[0]) == 1:
        return (tokens[-1], tokens[0])
    # "First [Middle/particle] Last" -> last token is the surname key.
    return (tokens[-1], tokens[0][0])


def names_match(a, b):
    """True if two names plausibly refer to the same player. Surnames must match
    exactly (after normalization); first initials must agree WHEN BOTH are known
    (a last-only name matches any first initial for that surname -- the caller's
    uniqueness gate, not this predicate, guards against a wrong same-surname
    match)."""
    na, nb = normalize_name(a), normalize_name(b)
    if na is None or nb is None:
        return False
    if na[0] != nb[0]:
        return False
    if na[1] and nb[1]:
        return na[1] == nb[1]
    return True


# Sentinel for "could not resolve a unique opponent" -- the enricher (T5) fails
# soft on it (skip + data_gap, GATE #8). A distinct object so callers test it
# with `is NOT_RESOLVED`, never confusing it with a legitimately empty dict.
NOT_RESOLVED = object()


def resolve_opponent(dfs_name, matches):
    """Resolve a DFS player name to its unique ESPN scoreboard match (spec M3 /
    GATE #8). `matches` is the combined `parse_scoreboard` output across BOTH
    tours (the DFS board doesn't tag tour). Returns
    {opponent, surface, best_of, tour, player} for the UNAMBIGUOUS single match
    that contains `dfs_name`, else `NOT_RESOLVED`:
      * a doubles pair (' / ' in the name) -> NOT_RESOLVED (filtered up front);
      * no match containing the name -> NOT_RESOLVED;
      * two-or-more matches containing the (normalized) name -> NOT_RESOLVED
        (ambiguous -- mis-resolution silently misprices, so refuse to guess).
    `opponent` is the OTHER player's name (as spelled on the scoreboard)."""
    if normalize_name(dfs_name) is None:   # doubles pair / unparseable
        return NOT_RESOLVED
    hits = []
    for m in matches:
        # Check BOTH sides independently (audit fix: an elif hid within-match
        # ambiguity -- when both players of ONE match satisfy names_match, e.g.
        # Karolina vs Kristyna Pliskova with a 'Pliskova K.' board name, the
        # old code counted one hit and priced, potentially resolving a player
        # as her own opponent). Two hits from one match now trip the
        # uniqueness gate exactly like two hits from two matches.
        if names_match(dfs_name, m.get("player_a")):
            hits.append((m, m.get("player_b")))
        if names_match(dfs_name, m.get("player_b")):
            hits.append((m, m.get("player_a")))
    if len(hits) != 1:
        return NOT_RESOLVED
    m, opponent = hits[0]
    return {
        "opponent": opponent,
        "surface": m.get("surface"),
        "best_of": m.get("best_of"),
        "tour": m.get("tour"),
        "player": dfs_name,
    }


# ---------------------------------------------------------------------------
# tennis-data.co.uk parser (closing odds + game/set counts -- backtest only)
# ---------------------------------------------------------------------------

_TD_ODDS = ("PSW", "PSL", "B365W", "B365L", "MaxW", "MaxL", "AvgW", "AvgL")


def parse_tennis_data_csv(text):
    """PURE parser for a tennis-data.co.uk per-year CSV -> list of match dicts:
    {date, tournament, surface, best_of, winner, loser, comment, retirement,
    sets ([(w_games, l_games), ...]), w_sets, l_sets, + closing odds
    psw/psl/b365w/b365l/maxw/maxl/avgw/avgl (floats, None when absent)}.
    Game counts come from the `W1,L1,...,W5,L5` columns; `Comment` (Completed/
    Retired/Walkover) drives `retirement`. HTTP-only source (see fetch layer).
    Tolerant to column drift / absent optional columns."""
    reader = csv.DictReader(io.StringIO(text))
    out = []
    for r in reader:
        winner = str(r.get("Winner") or "").strip()
        loser = str(r.get("Loser") or "").strip()
        if not winner and not loser:
            continue
        sets = []
        for i in range(1, 6):
            w = _opt_int(r.get(f"W{i}"))
            l = _opt_int(r.get(f"L{i}"))
            if w is None and l is None:
                continue
            sets.append((w or 0, l or 0))
        comment = str(r.get("Comment") or "").strip()
        row = {
            "date": (str(r.get("Date")).strip() if r.get("Date") else None),
            "tournament": (str(r.get("Tournament")).strip() if r.get("Tournament") else None),
            "surface": (str(r.get("Surface")).strip() if r.get("Surface") else None),
            "best_of": _opt_int(r.get("Best of")),
            "winner": winner or None,
            "loser": loser or None,
            "comment": comment or None,
            "retirement": is_retirement(comment),
            "sets": sets,
            "w_sets": _opt_int(r.get("Wsets")),
            "l_sets": _opt_int(r.get("Lsets")),
        }
        for col in _TD_ODDS:
            row[col.lower()] = _opt_float(r.get(col))
        out.append(row)
    return out


# ---------------------------------------------------------------------------
# Grading resolution + REALIZED['tennis'] shape (split cadence)
# ---------------------------------------------------------------------------


# Sackmann `tourney_date` is the TOURNAMENT START date; a lag-graded prop's ET
# date can fall anywhere in the event's span. 20 days covers every tour event
# (slams run 14-15 days incl. qualifying).
_TOURNEY_SPAN_DAYS = 20

_GAMES_SETS_KEYS = ("games_won", "total_games", "sets_won", "total_sets",
                    "retired")


def _iso_date(s):
    try:
        return _date.fromisoformat(str(s))
    except (TypeError, ValueError):
        return None


def realized_for_date(date, espn_matches=None, sackmann_player_rows=None, tour=None):
    """Resolve, per player, the realized prop values for ET calendar `date` ->
    {join_key(player): {games_won, total_games, sets_won, total_sets,
    [retired], aces, double_faults, break_points_won}}. This is what feeds
    `calib`'s `stats_by_date`; `calib.REALIZED['tennis']` extractors just read
    these keys (mirrors the LoL data-layer pattern -- resolution happens
    UPSTREAM here, the extractor is a thin key read). Keys are `join_key`
    (accent-folded) -- every caller must look players up through `join_key`
    (audit fix: raw-lowercased keys silently never graded accented players).

    SPLIT CADENCE (spec §6): games/sets are resolved SAME-DAY from ESPN
    (`espn_matches`, whose ET date == `date`); aces/double_faults/break_points
    are resolved from the LAGGED Sackmann mirror (`sackmann_player_rows` -- the
    `explode_player_rows` output). Break Points Won is the DERIVED breaks-BY-
    the-player count `opp_bpFaced - opp_bpSaved` (spec M6), NOT a raw bp column.
    A games/sets value can be present while the serve stat is still pending:
    the serve keys are then simply ABSENT (the extractor reads None) -- NEVER
    zero-filled, so the prop stays ungraded until the mirror backfills.
    `tour` (optional) filters both sources.

    GRADING SAFETY (audit fixes):
      * Only COMPLETED ESPN matches grade -- a scheduled / in-progress /
        suspended event (completed=False) contributes NOTHING (previously its
        empty/partial linescore zero-filled games_won=0, silently grading
        massive spurious unders during any intraday run).
      * A RETIRED match's partial games/sets ARE emitted but carry
        `retired: True`, the signal the T5/B1 line-aware Void rule needs
        (void unless the line was already surpassed, spec §6.1).
      * A player with TWO+ completed matches on one ET date (rain-backlog
        doubleheaders) is ABSTAINED entirely for games/sets -- the output is
        keyed by player, so it cannot say WHICH match a prop belongs to;
        drop-not-guess (LoL precedent).
      * The LAGGED mirror join is CORROBORATED, never guessed: Sackmann rows
        carry only the tournament-level `tourney_date`, so every match a
        player plays in one event shares one date (previously last-row-wins
        graded an Aces prop with an arbitrary round's stats, and day-2+ props
        never joined at all). A row within the tournament window
        [tourney_date, tourney_date + 20d] joins ONLY when (a) the same-day
        ESPN record identifies the opponent and exactly one candidate row's
        opponent names_match it, or (b) the row is the player's ONLY candidate
        AND its tourney_date equals `date` exactly (a day-1 prop). Anything
        ambiguous stays ungraded (keys absent -> extractor None).
      * Retirement/walkover Sackmann rows contribute NO serve stats (partial +
        biased, spec §6.2).

    Pure + network-free (inputs passed in, like `edge/data/lol.py`)."""
    out = {}
    espn_opp = {}         # join_key -> opponent display name (lag-join witness)
    completed_seen = {}   # join_key -> completed-match count (doubleheader gate)

    for m in espn_matches or []:
        if tour is not None and m.get("tour") not in (None, tour):
            continue
        if m.get("date") != date:
            continue
        if m.get("walkover"):
            continue   # no games/sets to grade (voided match, spec §6.1)
        if not (m.get("completed") or m.get("retired")):
            continue   # scheduled / in-progress / suspended: NEVER grade
        for who, opp_who, games, sets_ in (
                ("player_a", "player_b", m.get("games_a"), m.get("sets_a")),
                ("player_b", "player_a", m.get("games_b"), m.get("sets_b"))):
            key = join_key(m.get(who))
            if not key:
                continue
            completed_seen[key] = completed_seen.get(key, 0) + 1
            rec = out.setdefault(key, {})
            rec["games_won"] = games
            rec["total_games"] = m.get("total_games")
            rec["sets_won"] = sets_
            rec["total_sets"] = m.get("total_sets")
            if m.get("retired"):
                rec["retired"] = True   # the B1 Void layer's line-aware signal
            espn_opp[key] = m.get(opp_who)

    # Doubleheader abstain: 2+ completed matches for one player on one date --
    # per-player keys cannot say which match a prop belongs to; drop-not-guess.
    for key, count in completed_seen.items():
        if count > 1:
            rec = out.get(key)
            if rec is not None:
                for k in _GAMES_SETS_KEYS:
                    rec.pop(k, None)
                if not rec:
                    out.pop(key, None)
            espn_opp.pop(key, None)   # nor can it corroborate the lag join

    # Lagged serve stats: group candidate rows per player over the tournament
    # window, then join only on corroboration (see docstring).
    target = _iso_date(date)
    candidates = {}
    for r in sackmann_player_rows or []:
        if tour is not None and r.get("tour") not in (None, tour):
            continue
        if r.get("retirement"):
            continue
        row_date = _iso_date(r.get("date"))
        if target is None or row_date is None:
            continue
        if not (row_date <= target <= row_date + timedelta(days=_TOURNEY_SPAN_DAYS)):
            continue
        key = join_key(r.get("player"))
        if key:
            candidates.setdefault(key, []).append(r)

    for key, rows in candidates.items():
        chosen = None
        witness = espn_opp.get(key)
        if witness:
            matching = [r for r in rows if names_match(r.get("opponent"), witness)]
            if len(matching) == 1:
                chosen = matching[0]
        elif len(rows) == 1 and rows[0].get("date") == date:
            chosen = rows[0]   # unique day-1 row, exact-date join
        if chosen is None:
            continue           # ambiguous / uncorroborated: stays ungraded
        rec = out.setdefault(key, {})
        rec["aces"] = chosen.get("ace")
        rec["double_faults"] = chosen.get("df")
        # Break Points Won = breaks BY this player = opp_bpFaced - opp_bpSaved.
        rec["break_points_won"] = _sub(chosen.get("opp_bpFaced"),
                                       chosen.get("opp_bpSaved"))

    return out


# ---------------------------------------------------------------------------
# Disk cache (fail-soft: a live-fetch failure falls back to the last cache,
# never crashes the pipeline -- mirrors edge/data/lol.py)
# ---------------------------------------------------------------------------

_HERE = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = os.path.join(_HERE, "..", "..", "cache", "tennis")


def _cache_path(name):
    return os.path.join(CACHE_DIR, f"{name}.json")


def load_cached(name):
    """Local disk cache read -> None if absent/unreadable (never raises)."""
    path = _cache_path(name)
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def save_cached(name, data):
    """Local disk cache write (best-effort; a write failure is logged, not
    raised, so a read-only filesystem can't crash a pull)."""
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        with open(_cache_path(name), "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, default=str)
    except OSError as exc:
        print(f"[tennis] cache write failed ({name}): {exc}")


# ---------------------------------------------------------------------------
# Live fetchers (LOCAL-ONLY, UNTESTED) -- every one funnels through _http_get,
# the single network chokepoint the zero-network test monkeypatches. `requests`
# is imported lazily so `import edge.data.tennis` makes ZERO network calls.
# ---------------------------------------------------------------------------

ESPN_SCOREBOARD = "https://site.api.espn.com/apis/site/v2/sports/tennis/{tour}/scoreboard"
# Sackmann mirror raw CSVs (NonCommercial, user-approved personal use). The
# repos were confirmed LIVE again this session; the update cadence (GATE #5) and
# the literal header must be confirmed on the first successful residential pull.
SACKMANN_RAW = ("https://raw.githubusercontent.com/JeffSackmann/"
                "tennis_{tour}/master/{tour}_matches_{year}.csv")
# tennis-data.co.uk is HTTP-ONLY (HTTPS fails) -- backtest/odds source, lagged.
TENNIS_DATA_URL = "http://www.tennis-data.co.uk/{year}/{file}"


def _http_get(url, params=None, headers=None):
    """LIVE single network chokepoint (LOCAL-ONLY). `requests` imported here so
    module import is network-free; the zero-network test monkeypatches THIS."""
    import requests
    r = requests.get(url, params=params, headers=headers or _HEADERS, timeout=TIMEOUT)
    r.raise_for_status()
    return r


def fetch_scoreboard(date, tour):
    """LIVE (LOCAL-ONLY, UNTESTED): ESPN tennis scoreboard for `tour`
    ('atp'/'wta') on `date` -> parse_scoreboard rows. Keyless site.api; likely
    datacenter-OK (WNBA precedent) but exercised by hand here."""
    yyyymmdd = "".join(ch for ch in str(date) if ch.isdigit())[:8]
    r = _http_get(ESPN_SCOREBOARD.format(tour=tour), params={"dates": yyyymmdd})
    return parse_scoreboard(r.json(), tour)


def fetch_sackmann(year, tour):
    """LIVE (LOCAL-ONLY, UNTESTED): download + parse one Sackmann-mirror
    per-year CSV. Residential-IP only (ToS/IP-sensitive, spec §6). Fail-soft to
    the disk cache on any error, never raising into the pipeline."""
    try:
        r = _http_get(SACKMANN_RAW.format(tour=tour, year=year))
        rows = parse_sackmann_csv(r.text, tour)
        save_cached(f"sackmann_{tour}_{year}", rows)
        return rows
    except Exception as exc:   # noqa: BLE001 -- fail-soft to cache
        print(f"[tennis] Sackmann fetch failed ({tour} {year}): {exc} -- using cache")
        return load_cached(f"sackmann_{tour}_{year}") or []


def fetch_tennis_data(year, file):
    """LIVE (LOCAL-ONLY, UNTESTED): download + parse a tennis-data.co.uk per-year
    CSV (`file` e.g. 'ausopen.csv' or the season file). HTTP-only host."""
    r = _http_get(TENNIS_DATA_URL.format(year=year, file=file))
    return parse_tennis_data_csv(r.text)
