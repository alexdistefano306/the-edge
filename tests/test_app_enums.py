def test_ensure_options_adds_only_missing_choices():
    calls = {"patch": []}

    class _Resp:
        def __init__(self, code, body=None): self.status_code, self._b = code, body or {}
        def json(self): return self._b

    schema = {"tables": [{"id": "tbl1", "fields": [
        {"id": "f1", "name": "Book", "type": "singleSelect",
         "options": {"choices": [{"name": "PrizePicks"}, {"name": "Underdog"}]}}]}]}

    class _Http:
        def get(self, url, headers=None, timeout=30): return _Resp(200, schema)
        def patch(self, url, headers=None, json=None, timeout=30):
            calls["patch"].append(json); return _Resp(200)

    from edge.app_enums import ensure_options
    added = ensure_options("k", "base", "tbl1", "Book", ["Underdog", "parlayplay", "prophetx"], http=_Http())
    assert added == ["parlayplay", "prophetx"]                # Underdog already present
    assert len(calls["patch"]) == 1                            # single PATCH with the merged set
    sent_names = [c["name"] for c in calls["patch"][0]["options"]["choices"]]
    assert sent_names == ["PrizePicks", "Underdog", "parlayplay", "prophetx"]  # existing preserved, new appended


def test_ensure_options_noop_when_all_present():
    class _Resp:
        def __init__(self, code, body=None): self.status_code, self._b = code, body or {}
        def json(self): return self._b

    schema = {"tables": [{"id": "tbl1", "fields": [
        {"id": "f1", "name": "Book", "type": "singleSelect",
         "options": {"choices": [{"name": "PrizePicks"}, {"name": "Underdog"}]}}]}]}

    class _Http:
        def get(self, url, headers=None, timeout=30): return _Resp(200, schema)
        def patch(self, url, headers=None, json=None, timeout=30):
            raise AssertionError("must not PATCH when nothing is missing")

    from edge.app_enums import ensure_options
    added = ensure_options("k", "base", "tbl1", "Book", ["PrizePicks", "Underdog"], http=_Http())
    assert added == []


def test_ensure_options_403_raises_helpful_error():
    class _Resp:
        def __init__(self, code, body=None): self.status_code, self._b = code, body or {}
        def json(self): return self._b

    class _Http:
        def get(self, url, headers=None, timeout=30): return _Resp(403)
        def patch(self, url, headers=None, json=None, timeout=30):
            raise AssertionError("must not PATCH after a 403 schema read")

    from edge.app_enums import ensure_options
    try:
        ensure_options("k", "base", "tbl1", "Book", ["parlayplay"], http=_Http())
        assert False, "expected RuntimeError"
    except RuntimeError as e:
        assert "schema.bases:write" in str(e)


def test_ensure_wnba_enums_adds_across_three_fields_preserving_existing():
    calls = {"patch": []}

    class _Resp:
        def __init__(self, code, body=None): self.status_code, self._b = code, body or {}
        def json(self): return self._b

    schema = {"tables": [{"id": "tbl1", "fields": [
        {"id": "f1", "name": "Sport", "type": "singleSelect",
         "options": {"choices": [{"name": "NBA"}, {"name": "NHL"}, {"name": "MLB"}]}},
        {"id": "f2", "name": "Prop Type", "type": "singleSelect",
         "options": {"choices": [{"name": "Points"}, {"name": "Strikeouts"}]}},
        {"id": "f3", "name": "Key Factors", "type": "multipleSelects",
         "options": {"choices": [{"name": "platoon"}, {"name": "park"}]}},
    ]}]}

    class _Http:
        def get(self, url, headers=None, timeout=30): return _Resp(200, schema)
        def patch(self, url, headers=None, json=None, timeout=30):
            calls["patch"].append((url, json)); return _Resp(200)

    from edge.app_enums import ensure_wnba_enums, WNBA_KEY_FACTORS
    from edge.projection.wnba import PROJECTABLE

    added = ensure_wnba_enums("k", "base", "tbl1", http=_Http())

    assert added["Sport"] == ["WNBA"]
    # "Points" was already present on the mock Prop Type field -- only the rest are new.
    assert set(added["Prop Type"]) == set(PROJECTABLE) - {"Points"}
    assert set(added["Key Factors"]) == set(WNBA_KEY_FACTORS)
    assert len(calls["patch"]) == 3  # one PATCH per field, never a live call in this test

    # Every existing choice (other leagues, other prop types, other tags) survives verbatim.
    sport_patch = next(j for u, j in calls["patch"] if u.endswith("/f1"))
    sport_names = [c["name"] for c in sport_patch["options"]["choices"]]
    assert sport_names[:3] == ["NBA", "NHL", "MLB"]
    assert sport_names[-1] == "WNBA"

    factors_patch = next(j for u, j in calls["patch"] if u.endswith("/f3"))
    factor_names = [c["name"] for c in factors_patch["options"]["choices"]]
    assert factor_names[:2] == ["platoon", "park"]  # untouched, not renamed
    assert set(factor_names[2:]) == set(WNBA_KEY_FACTORS)


def test_ensure_wnba_enums_idempotent_second_call_is_noop():
    class _Resp:
        def __init__(self, code, body=None): self.status_code, self._b = code, body or {}
        def json(self): return self._b

    from edge.projection.wnba import PROJECTABLE
    schema = {"tables": [{"id": "tbl1", "fields": [
        {"id": "f1", "name": "Sport", "type": "singleSelect",
         "options": {"choices": [{"name": "NBA"}, {"name": "NHL"}, {"name": "MLB"}, {"name": "WNBA"}]}},
        {"id": "f2", "name": "Prop Type", "type": "singleSelect",
         "options": {"choices": [{"name": p} for p in PROJECTABLE]}},
        {"id": "f3", "name": "Key Factors", "type": "multipleSelects",
         "options": {"choices": [{"name": "platoon"}, {"name": "teammate-out"},
                                  {"name": "minutes"}, {"name": "blowout-spread"}]}},
    ]}]}

    class _Http:
        def get(self, url, headers=None, timeout=30): return _Resp(200, schema)
        def patch(self, url, headers=None, json=None, timeout=30):
            raise AssertionError("must not PATCH when nothing is missing")

    from edge.app_enums import ensure_wnba_enums
    added = ensure_wnba_enums("k", "base", "tbl1", http=_Http())
    assert added == {"Sport": [], "Prop Type": [], "Key Factors": []}


def test_ensure_lol_enums_adds_across_three_fields_preserving_existing():
    calls = {"patch": []}

    class _Resp:
        def __init__(self, code, body=None): self.status_code, self._b = code, body or {}
        def json(self): return self._b

    schema = {"tables": [{"id": "tbl1", "fields": [
        {"id": "f1", "name": "Sport", "type": "singleSelect",
         "options": {"choices": [{"name": "NBA"}, {"name": "NHL"}, {"name": "MLB"},
                                  {"name": "WNBA"}]}},
        {"id": "f2", "name": "Prop Type", "type": "singleSelect",
         "options": {"choices": [{"name": "Points"}, {"name": "Strikeouts"}]}},
        {"id": "f3", "name": "Key Factors", "type": "multipleSelects",
         "options": {"choices": [{"name": "platoon"}, {"name": "teammate-out"}]}},
    ]}]}

    class _Http:
        def get(self, url, headers=None, timeout=30): return _Resp(200, schema)
        def patch(self, url, headers=None, json=None, timeout=30):
            calls["patch"].append((url, json)); return _Resp(200)

    from edge.app_enums import ensure_lol_enums, LOL_KEY_FACTORS
    from edge.projection.lol import PROJECTABLE

    added = ensure_lol_enums("k", "base", "tbl1", http=_Http())

    assert added["Sport"] == ["LoL"]
    assert set(added["Prop Type"]) == set(PROJECTABLE)
    assert set(added["Key Factors"]) == set(LOL_KEY_FACTORS)
    assert len(calls["patch"]) == 3  # one PATCH per field, never a live call in this test

    # Every existing choice (other leagues, other prop types, other tags) survives verbatim.
    sport_patch = next(j for u, j in calls["patch"] if u.endswith("/f1"))
    sport_names = [c["name"] for c in sport_patch["options"]["choices"]]
    assert sport_names[:4] == ["NBA", "NHL", "MLB", "WNBA"]
    assert sport_names[-1] == "LoL"

    factors_patch = next(j for u, j in calls["patch"] if u.endswith("/f3"))
    factor_names = [c["name"] for c in factors_patch["options"]["choices"]]
    assert factor_names[:2] == ["platoon", "teammate-out"]  # untouched, not renamed
    assert set(factor_names[2:]) == set(LOL_KEY_FACTORS)


def test_ensure_lol_enums_idempotent_second_call_is_noop():
    class _Resp:
        def __init__(self, code, body=None): self.status_code, self._b = code, body or {}
        def json(self): return self._b

    from edge.projection.lol import PROJECTABLE
    schema = {"tables": [{"id": "tbl1", "fields": [
        {"id": "f1", "name": "Sport", "type": "singleSelect",
         "options": {"choices": [{"name": "NBA"}, {"name": "NHL"}, {"name": "MLB"},
                                  {"name": "WNBA"}, {"name": "LoL"}]}},
        {"id": "f2", "name": "Prop Type", "type": "singleSelect",
         "options": {"choices": [{"name": p} for p in PROJECTABLE]}},
        {"id": "f3", "name": "Key Factors", "type": "multipleSelects",
         "options": {"choices": [{"name": "platoon"}, {"name": "kill-share"},
                                  {"name": "kill-environment"}, {"name": "series-format"}]}},
    ]}]}

    class _Http:
        def get(self, url, headers=None, timeout=30): return _Resp(200, schema)
        def patch(self, url, headers=None, json=None, timeout=30):
            raise AssertionError("must not PATCH when nothing is missing")

    from edge.app_enums import ensure_lol_enums
    added = ensure_lol_enums("k", "base", "tbl1", http=_Http())
    assert added == {"Sport": [], "Prop Type": [], "Key Factors": []}


def test_ensure_cs2_enums_adds_across_three_fields_preserving_existing():
    calls = {"patch": []}

    class _Resp:
        def __init__(self, code, body=None): self.status_code, self._b = code, body or {}
        def json(self): return self._b

    schema = {"tables": [{"id": "tbl1", "fields": [
        {"id": "f1", "name": "Sport", "type": "singleSelect",
         "options": {"choices": [{"name": "NBA"}, {"name": "NHL"}, {"name": "MLB"},
                                  {"name": "WNBA"}, {"name": "LoL"}]}},
        {"id": "f2", "name": "Prop Type", "type": "singleSelect",
         "options": {"choices": [{"name": "Points"}, {"name": "Strikeouts"}]}},
        {"id": "f3", "name": "Key Factors", "type": "multipleSelects",
         "options": {"choices": [{"name": "platoon"}, {"name": "teammate-out"}]}},
    ]}]}

    class _Http:
        def get(self, url, headers=None, timeout=30): return _Resp(200, schema)
        def patch(self, url, headers=None, json=None, timeout=30):
            calls["patch"].append((url, json)); return _Resp(200)

    from edge.app_enums import ensure_cs2_enums, CS2_KEY_FACTORS
    from edge.projection.cs2 import PROJECTABLE

    added = ensure_cs2_enums("k", "base", "tbl1", http=_Http())

    assert added["Sport"] == ["CS2"]
    assert set(added["Prop Type"]) == set(PROJECTABLE)
    assert set(added["Key Factors"]) == set(CS2_KEY_FACTORS)
    assert len(calls["patch"]) == 3  # one PATCH per field, never a live call in this test

    # Every existing choice (other leagues, other prop types, other tags) survives verbatim.
    sport_patch = next(j for u, j in calls["patch"] if u.endswith("/f1"))
    sport_names = [c["name"] for c in sport_patch["options"]["choices"]]
    assert sport_names[:5] == ["NBA", "NHL", "MLB", "WNBA", "LoL"]
    assert sport_names[-1] == "CS2"

    factors_patch = next(j for u, j in calls["patch"] if u.endswith("/f3"))
    factor_names = [c["name"] for c in factors_patch["options"]["choices"]]
    assert factor_names[:2] == ["platoon", "teammate-out"]  # untouched, not renamed
    assert set(factor_names[2:]) == set(CS2_KEY_FACTORS)


def test_ensure_cs2_enums_prop_type_reuses_lol_shared_kills_strings():
    """CS2 and LoL both emit the canonical 'Kills (Map 1)' / 'Kills (Maps 1-2)' Prop
    Type strings (edge/lines.py documents this cross-league collision). If LoL already
    provisioned the Prop Type field, ensure_cs2_enums must only report the genuinely-new
    'Headshots (Maps 1-2)' string as added -- not re-add or duplicate the shared kills
    strings."""
    calls = {"patch": []}

    class _Resp:
        def __init__(self, code, body=None): self.status_code, self._b = code, body or {}
        def json(self): return self._b

    schema = {"tables": [{"id": "tbl1", "fields": [
        {"id": "f1", "name": "Sport", "type": "singleSelect",
         "options": {"choices": [{"name": "LoL"}]}},
        {"id": "f2", "name": "Prop Type", "type": "singleSelect",
         "options": {"choices": [{"name": "Kills (Map 1)"}, {"name": "Kills (Maps 1-2)"},
                                  {"name": "Assists (Maps 1-2)"}]}},
        {"id": "f3", "name": "Key Factors", "type": "multipleSelects",
         "options": {"choices": []}},
    ]}]}

    class _Http:
        def get(self, url, headers=None, timeout=30): return _Resp(200, schema)
        def patch(self, url, headers=None, json=None, timeout=30):
            calls["patch"].append((url, json)); return _Resp(200)

    from edge.app_enums import ensure_cs2_enums

    added = ensure_cs2_enums("k", "base", "tbl1", http=_Http())
    assert added["Prop Type"] == ["Headshots (Maps 1-2)"]


def test_ensure_cs2_enums_idempotent_second_call_is_noop():
    class _Resp:
        def __init__(self, code, body=None): self.status_code, self._b = code, body or {}
        def json(self): return self._b

    from edge.projection.cs2 import PROJECTABLE
    schema = {"tables": [{"id": "tbl1", "fields": [
        {"id": "f1", "name": "Sport", "type": "singleSelect",
         "options": {"choices": [{"name": "NBA"}, {"name": "NHL"}, {"name": "MLB"},
                                  {"name": "WNBA"}, {"name": "LoL"}, {"name": "CS2"}]}},
        {"id": "f2", "name": "Prop Type", "type": "singleSelect",
         "options": {"choices": [{"name": p} for p in PROJECTABLE]}},
        {"id": "f3", "name": "Key Factors", "type": "multipleSelects",
         "options": {"choices": [{"name": "platoon"}, {"name": "kpr-tilt"},
                                  {"name": "hs-role"}, {"name": "bo-format"}]}},
    ]}]}

    class _Http:
        def get(self, url, headers=None, timeout=30): return _Resp(200, schema)
        def patch(self, url, headers=None, json=None, timeout=30):
            raise AssertionError("must not PATCH when nothing is missing")

    from edge.app_enums import ensure_cs2_enums
    added = ensure_cs2_enums("k", "base", "tbl1", http=_Http())
    assert added == {"Sport": [], "Prop Type": [], "Key Factors": []}


def test_ensure_tennis_enums_adds_across_three_fields_preserving_existing():
    calls = {"patch": []}

    class _Resp:
        def __init__(self, code, body=None): self.status_code, self._b = code, body or {}
        def json(self): return self._b

    schema = {"tables": [{"id": "tbl1", "fields": [
        {"id": "f1", "name": "Sport", "type": "singleSelect",
         "options": {"choices": [{"name": "NBA"}, {"name": "NHL"}, {"name": "MLB"},
                                  {"name": "WNBA"}, {"name": "LoL"}, {"name": "CS2"}]}},
        {"id": "f2", "name": "Prop Type", "type": "singleSelect",
         "options": {"choices": [{"name": "Points"}, {"name": "Strikeouts"}]}},
        {"id": "f3", "name": "Key Factors", "type": "multipleSelects",
         "options": {"choices": [{"name": "platoon"}, {"name": "kpr-tilt"}]}},
    ]}]}

    class _Http:
        def get(self, url, headers=None, timeout=30): return _Resp(200, schema)
        def patch(self, url, headers=None, json=None, timeout=30):
            calls["patch"].append((url, json)); return _Resp(200)

    from edge.app_enums import ensure_tennis_enums, TENNIS_KEY_FACTORS
    from edge.projection.tennis import PROJECTABLE

    added = ensure_tennis_enums("k", "base", "tbl1", http=_Http())

    assert added["Sport"] == ["Tennis"]
    assert set(added["Prop Type"]) == set(PROJECTABLE)
    assert set(added["Key Factors"]) == set(TENNIS_KEY_FACTORS)
    assert len(calls["patch"]) == 3  # one PATCH per field, never a live call in this test

    # Every existing choice (other leagues, other prop types, other tags) survives verbatim.
    sport_patch = next(j for u, j in calls["patch"] if u.endswith("/f1"))
    sport_names = [c["name"] for c in sport_patch["options"]["choices"]]
    assert sport_names[:6] == ["NBA", "NHL", "MLB", "WNBA", "LoL", "CS2"]
    assert sport_names[-1] == "Tennis"

    factors_patch = next(j for u, j in calls["patch"] if u.endswith("/f3"))
    factor_names = [c["name"] for c in factors_patch["options"]["choices"]]
    assert factor_names[:2] == ["platoon", "kpr-tilt"]  # untouched, not renamed
    assert set(factor_names[2:]) == set(TENNIS_KEY_FACTORS)


def test_ensure_tennis_enums_idempotent_second_call_is_noop():
    class _Resp:
        def __init__(self, code, body=None): self.status_code, self._b = code, body or {}
        def json(self): return self._b

    from edge.projection.tennis import PROJECTABLE
    schema = {"tables": [{"id": "tbl1", "fields": [
        {"id": "f1", "name": "Sport", "type": "singleSelect",
         "options": {"choices": [{"name": "NBA"}, {"name": "NHL"}, {"name": "MLB"},
                                  {"name": "WNBA"}, {"name": "LoL"}, {"name": "CS2"},
                                  {"name": "Tennis"}]}},
        {"id": "f2", "name": "Prop Type", "type": "singleSelect",
         "options": {"choices": [{"name": p} for p in PROJECTABLE]}},
        {"id": "f3", "name": "Key Factors", "type": "multipleSelects",
         "options": {"choices": [{"name": "platoon"}, {"name": "surface-speed"},
                                  {"name": "elo-anchor"}, {"name": "retirement-risk"}]}},
    ]}]}

    class _Http:
        def get(self, url, headers=None, timeout=30): return _Resp(200, schema)
        def patch(self, url, headers=None, json=None, timeout=30):
            raise AssertionError("must not PATCH when nothing is missing")

    from edge.app_enums import ensure_tennis_enums
    added = ensure_tennis_enums("k", "base", "tbl1", http=_Http())
    assert added == {"Sport": [], "Prop Type": [], "Key Factors": []}
