from edge.data.dk import parse_dk_props

FIXTURE = {"eventGroup": {"offerCategories": [
    {"name": "Pitcher Props", "offerSubcategoryDescriptors": [
        {"name": "Strikeouts", "offerSubcategory": {"offers": [[
            {"outcomes": [
                {"label": "Over", "oddsAmerican": "-130", "line": 6.5, "participant": "Kevin Gausman"},
                {"label": "Under", "oddsAmerican": "+100", "line": 6.5, "participant": "Kevin Gausman"},
            ]},
            {"outcomes": [   # one-sided offer -> emitted with under None; devig skips it later
                {"label": "Over", "oddsAmerican": "-115", "line": 5.5, "participant": "Tarik Skubal"},
            ]},
        ]]}},
    ]},
]}}


def test_parse_dk_props_normalizes_two_sided_offer():
    rows = parse_dk_props(FIXTURE)
    g = next(r for r in rows if r["player"] == "Kevin Gausman")
    assert g == {"book": "dk", "player": "Kevin Gausman", "prop_type": "Strikeouts",
                 "line": 6.5, "over_american": -130, "under_american": 100}


def test_parse_dk_props_one_sided_keeps_none():
    rows = parse_dk_props(FIXTURE)
    s = next(r for r in rows if r["player"] == "Tarik Skubal")
    assert s["over_american"] == -115 and s["under_american"] is None


def test_parse_dk_props_tolerates_empty():
    assert parse_dk_props({}) == []
    assert parse_dk_props({"eventGroup": {}}) == []
