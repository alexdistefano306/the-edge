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
