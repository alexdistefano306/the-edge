"""Registry of leagues the Market EV feed sources props for. One row per league
holds every book-specific id/knob (Pinnacle league id, PrizePicks/Underdog sport
ids, FanDuel event type + tabs, DK browser league/page) so the feed loops over
`active_leagues()` instead of hardcoding MLB everywhere. Every source-facing
field is live-recon-verified 2026-07-11 unless the entry says otherwise.

MLS, golf, and UFC are deliberately absent, not overlooked (recon 2026-07-11):
  - MLS: no sharp book offers two-sided O/U player props (shots, tackles, etc.)
    to devig against, though PrizePicks/Underdog both carry MLS player props.
  - Golf: no sharp book prices individual-round-stat O/U for golfers; only
    outright/matchup markets exist, nothing to join DFS player props to.
  - UFC: no sharp book offers two-sided O/U on fighter stats (strikes, takedowns);
    fight outcome/method markets aren't the same bet as a DFS player prop.
In all three, PrizePicks/Underdog have entries but there is no sharp-book
consensus to build a P(over) from, so they can't be devigged the way MLB/WNBA/
tennis can. Re-add if a sharp book ever ships two-sided player O/U for these.
"""
from datetime import date

# kalshi_series: per-league list of Kalshi player-prop SERIES tickers whose "<Player>:
# k+" threshold markets edge.data.kalshi parses into P(over) ladders (folded into the
# book consensus as a pre-devigged source, NOT a DFS bet target). Only stats present in
# edge.data.kalshi.STAT_MAP (points/rebounds/assists/pra + NFL pass/rush yards) map, so
# leagues with no mappable Kalshi player props carry []. A missing/wrong ticker is
# harmless: fetch_kalshi_ladders skips a non-2xx series and the lane stays fail-soft.
# NOTE (2026-07-12): the WNBA/NBA/NFL tickers below are PLAUSIBLE, not live-verified —
# the sandbox blocks the Kalshi API (TLS interception) and the public site exposes only
# leader/milestone families (kxleaderwnbapts, kxwnba40pts), not the per-game ladder
# series. CONFIRM the real series_ticker values in a live run before trusting the lane.
LEAGUES = {
    "mlb": {
        "label": "MLB", "enabled": True, "season": ((3, 15), (11, 10)),
        "pinnacle_league": 246, "pp_league_id": "2", "ud_sport_id": "MLB", "mlb_team_names": True,
        "kalshi_series": [],  # no MLB stats in kalshi STAT_MAP yet -> nothing to price
        "rebet": None,  # Rebet WNBA-only at recon time (2026-07-12) -- no sport/league id captured for MLB yet
        "fd": {"event_type": 7511, "competition_ids": None, "tabs": ("pitcher-props",), "market_style": "player-dash-stat"},
        "dk_browser": {"league": "84240", "page": "https://sportsbook.draftkings.com/leagues/baseball/mlb", "subcat_hints": None, "individual": False},
    },
    "wnba": {
        "label": "WNBA", "enabled": True, "season": ((5, 1), (10, 20)),
        "pinnacle_league": 578, "pp_league_id": "3", "ud_sport_id": "WNBA", "mlb_team_names": False,
        "kalshi_series": ["KXWNBAPTS", "KXWNBAREB", "KXWNBAAST"],  # PLAUSIBLE — live-check tickers
        "rebet": {"sport_id": "sr:sport:2", "league_id": "sr:tournament:486"},  # live-verified 2026-07-12
        "fd": {"event_type": 7522, "competition_ids": (11295025,), "tabs": ("player-points", "player-assists", "player-rebounds", "player-combos", "player-threes"), "market_style": "player-dash-stat"},
        "dk_browser": {"league": "94682", "page": "https://sportsbook.draftkings.com/leagues/basketball/wnba", "subcat_hints": ("points o/u", "rebounds o/u", "assists o/u", "threes o/u", "pts + reb + ast o/u", "pts + ast o/u", "ast + reb o/u", "pts + reb o/u"), "individual": False},
    },
    "tennis": {
        "label": "Tennis", "enabled": True, "season": ((1, 1), (12, 31)),
        "pinnacle_league": None,  # verified: Pinnacle tennis carries no O/U player props, only futures
        "pp_league_id": "5", "ud_sport_id": "TENNIS", "mlb_team_names": False,
        "kalshi_series": [],  # no tennis player-prop ladders in kalshi STAT_MAP
        "rebet": None,  # no Rebet sport/league id captured for tennis at recon time
        "fd": {"event_type": 2, "competition_ids": None, "tabs": ("player-markets",), "market_style": "player-line-in-name", "within_hours": 26},
        "dk_browser": {"league": None, "page": None, "discover_sport": "tennis", "subcat_hints": ("player aces", "player games won"), "individual": True},
    },
    # Fall pre-wiring — ids captured live 2026-07-11 where possible, enabled=False until a
    # live-season re-recon verifies payload shapes (esp. participant types / tab slugs).
    "nfl": {"label": "NFL", "enabled": False, "season": ((9, 1), (2, 15)), "pinnacle_league": 889, "pp_league_id": "9", "ud_sport_id": "NFL", "mlb_team_names": False, "kalshi_series": ["KXNFLPASSYDS", "KXNFLRUSHYDS"], "rebet": None, "fd": {"event_type": 6423, "competition_ids": (12282733,), "tabs": None, "market_style": "player-dash-stat"}, "dk_browser": {"league": "88808", "page": "https://sportsbook.draftkings.com/leagues/football/nfl", "subcat_hints": None, "individual": False}},
    "nba": {"label": "NBA", "enabled": False, "season": ((10, 1), (6, 30)), "pinnacle_league": 487, "pp_league_id": "7", "ud_sport_id": None, "mlb_team_names": False, "kalshi_series": ["KXNBAPTS", "KXNBAREB", "KXNBAAST"], "rebet": None, "fd": {"event_type": 7522, "competition_ids": (10547864,), "tabs": None, "market_style": "player-dash-stat"}, "dk_browser": {"league": None, "page": "https://sportsbook.draftkings.com/leagues/basketball/nba", "subcat_hints": None, "individual": False}},
    "nhl": {"label": "NHL", "enabled": False, "season": ((9, 15), (6, 30)), "pinnacle_league": 1456, "pp_league_id": "8", "ud_sport_id": None, "mlb_team_names": False, "kalshi_series": [], "rebet": None, "fd": {"event_type": 7524, "competition_ids": None, "tabs": None, "market_style": "player-dash-stat"}, "dk_browser": {"league": None, "page": "https://sportsbook.draftkings.com/leagues/hockey/nhl", "subcat_hints": None, "individual": False}},
    # Cross-app-EV sports (spec 2026-07-11): enabled flips ONLY when the league's
    # grading source is wired (soccer: ESPN site.api; lol: Oracle's Elixir/Leaguepedia;
    # cs2: bo3.gg — see docs/research/2026-07-11-projection-predictors.md §build order).
    # None ids are recon-gated (docs/recon/), not unknown-unknowns: PP esports league
    # ids need the browser-context fetch; UD sport ids need a live-slate payload;
    # Rebet carried no esports at 2026-07-12 recon capture time.
    # ud_sport_id="CS" confirmed live 2026-07-14 from UD capture (Feed-1 sourcing,
    # spec §7); enabled stays False (Feed 2 off, §3a P2); pp_league_id None
    # (UD-only).
    "cs2": {"label": "CS2", "enabled": False, "season": ((1, 1), (12, 31)),
            "pinnacle_league": None, "pp_league_id": None, "ud_sport_id": "CS", "mlb_team_names": False,
            "kalshi_series": [], "rebet": None, "fd": None, "dk_browser": None},
    # ud_sport_id="LOL" confirmed live 2026-07-14 recon (Feed-1 sourcing path,
    # spec §4.4) -- enabled stays False (Feed 2 stays off, §3a P2) and
    # pp_league_id stays None (UD-only; no PrizePicks LoL league id captured).
    "lol": {"label": "LoL", "enabled": False, "season": ((1, 1), (12, 31)),
            "pinnacle_league": None, "pp_league_id": None, "ud_sport_id": "LOL", "mlb_team_names": False,
            "kalshi_series": [], "rebet": None, "fd": None, "dk_browser": None,
            "thunderpick_game_id": 3},
    "soccer": {"label": "Soccer", "enabled": False, "season": ((1, 1), (12, 31)),
               "pinnacle_league": None, "pp_league_id": None, "ud_sport_id": None, "mlb_team_names": False,
               "kalshi_series": [], "rebet": None, "fd": None, "dk_browser": None},
}


def in_season(cfg, d=None):
    """True if date `d` falls within cfg['season'] = ((start_month, start_day),
    (end_month, end_day)), inclusive on both ends. Most leagues have start <=
    end within one calendar year; leagues that wrap the year boundary (NFL
    Sep -> Feb) have start > end, so the window is treated as everything from
    start through Dec 31 PLUS everything from Jan 1 through end."""
    d = d or date.today()
    start, end, cur = cfg["season"][0], cfg["season"][1], (d.month, d.day)
    if start <= end:
        return start <= cur <= end
    return cur >= start or cur <= end


def active_leagues(today=None):
    """Enabled + in-season leagues, as (key, cfg) pairs in LEAGUES' declared
    order (mlb, wnba, tennis, then the disabled fall sports)."""
    today = today or date.today()
    return [(key, cfg) for key, cfg in LEAGUES.items()
            if cfg["enabled"] and in_season(cfg, today)]
