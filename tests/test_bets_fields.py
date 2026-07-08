from edge.bets_fields import ensure_feed_field


class _Resp:
    def __init__(self, status, body):
        self.status_code = status
        self._body = body

    def json(self):
        return self._body


class FakeHttp:
    def __init__(self, existing_fields):
        self.posted = []
        self._existing = existing_fields

    def get(self, url, headers=None, timeout=None):
        return _Resp(200, {"tables": [{"id": "tblNWQpLulcDeT0d6",
                                       "fields": [{"name": n} for n in self._existing]}]})

    def post(self, url, headers=None, json=None, timeout=None):
        self.posted.append(json)
        return _Resp(200, {"id": "fldNEW"})


def test_creates_feed_field_with_three_options():
    http = FakeHttp(existing_fields=["Date", "Stake"])
    created = ensure_feed_field("k", "appZnLemex9T5mqfj", "tblNWQpLulcDeT0d6", http=http)
    assert created == ["Feed"]
    spec = http.posted[0]
    assert spec["type"] == "singleSelect"
    assert [c["name"] for c in spec["options"]["choices"]] == ["reasoning", "market-ev", "live-ev"]


def test_noop_when_feed_exists():
    http = FakeHttp(existing_fields=["Feed"])
    assert ensure_feed_field("k", "b", "tblNWQpLulcDeT0d6", http=http) == []
