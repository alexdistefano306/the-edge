"""ProphetX adapter (GO, cloud, anchor CANDIDATE — recon 2026-07-12). A public P2P
betting exchange: unauthenticated /trade/public/api/v2/events/{id}/markets returns
two-sided American prices with real order-book depth. We take top-of-book (best
resting price) per side. One prop per marketLine (a market carries several fixed
lines) so the anchor_app tier has multiple points to translate across.

Registry role is decided by edge/recon_sharpness_cli.py on a fresh live capture
(Task 2 Step 5), NOT here. Player name is not its own field: it's the market 'name'
minus its stat-label suffix (categoryName words + generic qualifiers), which
extracts UTF-8 names ('Gary Sánchez', 'María Conde') correctly."""
from edge.sources import normalize_prop, canonical_stat

BASE = "https://www.prophetx.co/trade/public/api"
# league registry key -> ProphetX tournament 'type'/sport filter used by
# fetch_prophetx_board's discovery call (recon: MLB/WNBA/tennis/soccer carried;
# NO esports). Opaque eventId ranges differ per sport; discovery yields them.
_SPORTS = {"mlb": "baseball", "wnba": "basketball", "tennis": "tennis", "soccer": "soccer"}
_QUALIFIERS = {"total", "pitching", "batting", "made", "player", "allowed"}


def _player_from(name, category):
    """Market 'name' minus its trailing stat-label words. Deterministic: strip
    trailing tokens that are in the categoryName OR a generic qualifier set."""
    stop = _QUALIFIERS | {t.lower() for t in (category or "").split()}
    words = (name or "").split()
    while words and words[-1].lower() in stop:
        words.pop()
    return " ".join(words)


def _top(levels):
    """Best (top-of-book) (american, line) from a side's best-first level list."""
    for lvl in levels or []:
        odds = lvl.get("odds")
        if odds is not None:
            return int(odds), lvl.get("line")
    return None, None


def parse_markets(markets, league_key=None, mlb_team_names=False):
    """A list of ProphetX market dicts -> normalized props (platform 'prophetx').
    league_key is informational only (rows join by player/prop/line)."""
    props = []
    for m in markets or []:
        category = m.get("categoryName")
        player = _player_from(m.get("name"), category)
        if not player:
            continue
        prop_type = canonical_stat(category)
        for ml in m.get("marketLines", []):
            sels = ml.get("selections") or [[], []]
            over_odds, over_line = _top(sels[0] if len(sels) > 0 else [])
            under_odds, under_line = _top(sels[1] if len(sels) > 1 else [])
            line = over_line if over_line is not None else under_line
            if line is None:
                continue
            props.append(normalize_prop(
                player=player, prop_type=prop_type, line=line, platform="prophetx",
                odds={"over": {"american": over_odds, "multiplier": None},
                      "under": {"american": under_odds, "multiplier": None}}))
    return props


def fetch_prophetx_board(league_key):
    """Discover the league's live events, then pull + parse each event's markets.
    Network only (untested); parse_markets is the pure, tested core. Returns [] for
    an unsupported league. Brotli responses auto-decompress under requests/httpx."""
    import requests
    sport = _SPORTS.get(league_key)
    if sport is None:
        return []
    hdr = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
    tours = requests.get(f"{BASE}/v1/tournaments",
                         params={"expand": "events", "type": "highlight", "limit": 150},
                         headers=hdr, timeout=25)
    tours.raise_for_status()
    event_ids = _event_ids_for_sport(tours.json(), sport)
    out = []
    for eid in event_ids:
        try:
            r = requests.get(f"{BASE}/v2/events/{eid}/markets", headers=hdr, timeout=25)
            r.raise_for_status()
            out += parse_markets((r.json() or {}).get("markets") or r.json(), league_key)
        except Exception as exc:  # noqa: BLE001 - one dead event must not kill the pull
            print(f"[prophetx] event {eid} failed: {exc}")
    return out


def _event_ids_for_sport(tournaments_json, sport):
    """Numeric eventIds under tournaments matching `sport` (shape verified live at
    wire time; recon captured tournaments?expand=events). Best-effort/defensive."""
    ids = []
    for t in (tournaments_json or {}).get("tournaments", []) or []:
        if sport not in str(t.get("sport") or t.get("name") or "").lower():
            continue
        for ev in t.get("events", []) or []:
            eid = ev.get("eventId") or ev.get("id")
            if eid is not None:
                ids.append(eid)
    return ids
