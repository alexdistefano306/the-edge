import edge.data.http as http


class _Resp:
    def __init__(self, status):
        self.status_code = status

    def raise_for_status(self):
        pass


class _Fake:
    """Stand-in for a requests-like module; records calls."""
    def __init__(self, status):
        self.status = status
        self.calls = []

    def get(self, url, **kw):
        self.calls.append((url, kw))
        return _Resp(self.status)


def test_uses_impersonation_when_available_and_not_blocked(monkeypatch):
    cffi, plain = _Fake(200), _Fake(200)
    monkeypatch.setattr(http, "cffi_requests", cffi)
    monkeypatch.setattr(http, "plain_requests", plain)
    r = http.get("https://x.test/a", params={"q": 1})
    assert r.status_code == 200
    assert len(cffi.calls) == 1 and plain.calls == []
    assert cffi.calls[0][1]["impersonate"] == "chrome"


def test_falls_back_to_plain_when_impersonated_call_403s(monkeypatch):
    cffi, plain = _Fake(403), _Fake(200)
    monkeypatch.setattr(http, "cffi_requests", cffi)
    monkeypatch.setattr(http, "plain_requests", plain)
    r = http.get("https://x.test/a")
    assert r.status_code == 200
    assert len(cffi.calls) == 1 and len(plain.calls) == 1
    assert "impersonate" not in plain.calls[0][1]


def test_falls_back_when_curl_cffi_not_installed(monkeypatch):
    plain = _Fake(200)
    monkeypatch.setattr(http, "cffi_requests", None)
    monkeypatch.setattr(http, "plain_requests", plain)
    assert http.get("https://x.test/a").status_code == 200
    assert len(plain.calls) == 1


def test_falls_back_when_impersonated_call_raises(monkeypatch):
    class _Boom:
        def get(self, url, **kw):
            raise RuntimeError("tls error")
    plain = _Fake(200)
    monkeypatch.setattr(http, "cffi_requests", _Boom())
    monkeypatch.setattr(http, "plain_requests", plain)
    assert http.get("https://x.test/a").status_code == 200
