"""DraftKings public sportsbook API (read-only, personal use). Pure parser +
thin fetcher, fail-soft at the call site. DK bot-blocks some clients/IPs (403) —
that's expected weather, reported via the envelope's source health, never fatal."""
from edge.data import http

from edge.sources import canonical_stat

EVENTGROUP_URL = "https://sportsbook.draftkings.com/sites/US-SB/api/v5/eventgroups/{group}?format=json"
MLB_EVENT_GROUP = 84240
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/126.0 Safari/537.36",
    "Accept": "application/json",
}
TIMEOUT = 25


def _american(v):
    if v is None:
        return None
    try:
        return int(str(v).replace("+", ""))
    except ValueError:
        return None


def parse_dk_props(eventgroup_json):
    """DK v5 eventgroup payload -> normalized book rows (book='dk'). Offers pair
    Over/Under outcomes per player+line; one-sided offers keep None (devig skips)."""
    rows = []
    eg = eventgroup_json.get("eventGroup") or {}
    for cat in eg.get("offerCategories") or []:
        for desc in cat.get("offerSubcategoryDescriptors") or []:
            stat = canonical_stat(desc.get("name"))
            offers = ((desc.get("offerSubcategory") or {}).get("offers")) or []
            for offer_list in offers:
                for offer in offer_list or []:
                    sides = {}
                    player = line = None
                    for o in offer.get("outcomes") or []:
                        label = str(o.get("label", "")).lower()
                        if label not in ("over", "under"):
                            continue
                        player = o.get("participant") or player
                        line = o.get("line") if o.get("line") is not None else line
                        sides[label] = _american(o.get("oddsAmerican"))
                    if player and line is not None and stat and sides:
                        rows.append({"book": "dk", "player": player, "prop_type": stat,
                                     "line": float(line),
                                     "over_american": sides.get("over"),
                                     "under_american": sides.get("under")})
    return rows


def fetch_dk_props(event_group=MLB_EVENT_GROUP):
    r = http.get(EVENTGROUP_URL.format(group=event_group), headers=HEADERS, timeout=TIMEOUT)
    r.raise_for_status()
    return parse_dk_props(r.json())
