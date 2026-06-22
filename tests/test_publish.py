from edge import publish


def test_blob_put_builds_authorized_request(monkeypatch):
    captured = {}

    class FakeResp:
        status_code = 200
        def raise_for_status(self): pass
        def json(self): return {"url": "https://blob.vercel-storage.com/board.json"}

    def fake_put(url, data=None, headers=None, timeout=None):
        captured.update(url=url, data=data, headers=headers)
        return FakeResp()

    monkeypatch.setattr(publish.requests, "put", fake_put)
    out = publish.blob_put("board.json", b"{}", token="vbl_TEST")
    assert out == "https://blob.vercel-storage.com/board.json"
    assert "board.json" in captured["url"]
    assert captured["headers"]["authorization"] == "Bearer vbl_TEST"
    assert captured["headers"]["x-content-type"] == "application/json"
    assert captured["data"] == b"{}"


def test_publish_board_reads_token_from_env(monkeypatch):
    monkeypatch.setenv("BLOB_READ_WRITE_TOKEN", "vbl_ENV")
    seen = {}
    monkeypatch.setattr(publish, "blob_put",
                        lambda path, data, token: seen.update(path=path, token=token) or "ok")
    out = publish.publish_board({"schema_version": 2})
    assert out == "ok"
    assert seen["token"] == "vbl_ENV"
    assert seen["path"] == "board.json"
