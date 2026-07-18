"""ParlayPlay board adapter (GO, cloud — recon 2026-07-12, re-recon 2026-07-17).
One public GET returns the whole board; we emit each stat's full-game MAIN line as
a canonical DFS prop priced from its two-sided decimal alt-line (ParlayPlay is a
bet TARGET, registry kind 'sportsbook'). decimalPrice 0.0 means "side not offered"
-> None (one-sided).

Transport (re-recon 2026-07-17): the JSON API's Cloudflare tier now serves a
managed challenge (cf-mitigated: challenge) to plain-requests TLS fingerprints —
the old three-header trick (User-Agent + X-Requested-With + X-Parlay-Request) no
longer clears it on ANY IP. Chrome TLS impersonation (edge.data.http.get,
curl_cffi) passes clean — but ONLY if impersonation owns the User-Agent: sending
the old bare "Mozilla/5.0" alongside a Chrome JA3 fingerprint is exactly the
UA/TLS mismatch Cloudflare challenges (verified live: same request 200s without
the override, 403-challenges with it). So HEADERS deliberately carries NO
User-Agent. Same-origin only — there is NO api.parlayplay.io.

Schema (re-recon 2026-07-17): the payload's top-level key moved `offerings` ->
`players` (same inner shape), and alt-line values grew a `matchPeriod` (FG/H1/Q1)
with isMainLine now set per period — the FG pin below is load-bearing (a live
capture showed Q1 mains that would otherwise emit quarter lines as full-game
props). The old key + period-less values still parse (recon fixtures, and any
rollback on their side)."""
from edge.data.http import get as http_get
from edge.sources import normalize_prop, canonical_stat
from edge.data.teams import full_name

OFFERING_URL = "https://parlayplay.io/api/v1/crossgame/offering/"
# NO User-Agent here (see module docstring: impersonation must own the UA).
HEADERS = {"Accept": "application/json", "Referer": "https://parlayplay.io/",
           "X-Requested-With": "XMLHttpRequest", "X-Parlay-Request": "1"}

# league registry key -> ParlayPlay match.league.leagueNameShort values (uppercased
# at compare time). A SET per league: the 2026-07-17 live board labels tennis by
# tour (WTA/ATP, no umbrella TENNIS short) and CS2 "CSGO" (esports sport-id 171).
# soccer's shorts are recon-gated: the live board splits it by competition
# (MLS/MX/FIFA...) — verify which of those belong before that league enables.
LEAGUE_SHORTS = {"mlb": {"MLB"}, "wnba": {"WNBA"},
                 "tennis": {"TENNIS", "WTA", "ATP"},
                 "cs2": {"CS2", "CSGO"}, "soccer": {"SOCCER"}}

# ParlayPlay-PRIVATE stat vocabulary (2026-07-17 live board), applied BEFORE the
# global STAT_ALIASES lookup. Load-bearing trap: ParlayPlay puts the bare label
# "Strikeouts" on BATTER entries (pitchers get "SO (K)"), while the global table
# maps "strikeouts" to pitcher Ks (Underdog's vocabulary) — joining them would
# corrupt the cross-book consensus. Keys are lowercased labels; anything absent
# falls through to canonical_stat as before. "Double Double" / "Triple Double" /
# "First Point Scorer" are deliberately NOT mapped (no cross-book counterpart —
# they pass through raw and never join). CSGO's bare "Kills"/"Headshots" stay
# unmapped pending recon of their map-range scope (cs2 is recon-gated anyway).
STAT_OVERRIDES = {
    "so (k)": "Strikeouts",             # pitcher Ks
    "strikeouts": "Hitter Strikeouts",  # batter Ks — see trap note above
    "outs": "Pitching Outs",
    "homeruns": "Home Runs",
    "3pt made": "3-Pointers Made",
}


def _stat(raw):
    """ParlayPlay challengeName -> canonical prop type (private overrides first,
    then the shared cross-book table)."""
    key = str(raw or "").strip().lower()
    if key in STAT_OVERRIDES:
        return STAT_OVERRIDES[key]
    return canonical_stat(raw)


def _decimal_to_american(d):
    """ParlayPlay decimal price -> American int. 0.0/None/<=1.0 == not offered."""
    if d in (None, 0, 0.0):
        return None
    d = float(d)
    if d <= 1.0:
        return None
    return int(round((d - 1.0) * 100.0)) if d >= 2.0 else int(round(-100.0 / (d - 1.0)))


def _fg_main(values):
    """The stat's FULL-GAME main line, or None. `matchPeriod` is absent on the old
    schema (every line was full-game) -> treated as FG."""
    for v in values:
        if not v.get("isMainLine"):
            continue
        if str(v.get("matchPeriod") or "FG").upper() != "FG":
            continue
        return v
    return None


def parse_offering(payload, league_key, mlb_team_names=True):
    """crossgame/offering payload -> normalized props for ONE league. Emits the
    full-game isMainLine value per stat (the standard displayed line the user
    bets); returns [] for a league ParlayPlay does not carry."""
    shorts = LEAGUE_SHORTS.get(league_key)
    if not shorts:
        return []
    props = []
    payload = payload or {}
    entries = payload.get("players") or payload.get("offerings") or []
    for off in entries:
        match = off.get("match") or {}
        if str((match.get("league") or {}).get("leagueNameShort") or "").upper() not in shorts:
            continue
        player = (off.get("player") or {}).get("fullName")
        if not player:
            continue
        team = ((off.get("player") or {}).get("team") or {}).get("teamAbbreviation")
        for stat in off.get("stats", []):
            values = ((stat.get("altLines") or {}).get("values")) or []
            main = _fg_main(values)
            if main is None or main.get("selectionPoints") is None:
                continue
            oa = _decimal_to_american(main.get("decimalPriceOver"))
            ua = _decimal_to_american(main.get("decimalPriceUnder"))
            if oa is None and ua is None:
                continue
            props.append(normalize_prop(
                player=player,
                prop_type=_stat(stat.get("challengeName")),
                line=main.get("selectionPoints"),
                platform="parlayplay",
                team=full_name(team) if (mlb_team_names and team) else team,
                odds={"over": {"american": oa, "multiplier": None},
                      "under": {"american": ua, "multiplier": None}}))
    return props


def fetch_offering():
    """One GET returns the entire board (~6MB, no pagination). Callers slice it via
    parse_offering(league_key=...). Raises on hard failure (caller is fail-soft).
    Rides edge.data.http.get: Chrome-impersonated TLS first (clears the Cloudflare
    managed challenge), plain requests as the never-worse fallback."""
    r = http_get(OFFERING_URL, headers=HEADERS, timeout=25)
    r.raise_for_status()
    return r.json()
