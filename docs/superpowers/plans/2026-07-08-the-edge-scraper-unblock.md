# The Edge — Scraper Unblock (DK + PrizePicks 403s) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Unblock the two 403-ing sources (DraftKings from CI, PrizePicks from CI/local) by routing their fetchers through a Chrome-TLS-impersonating HTTP helper (`curl_cffi`), with automatic fallback to plain `requests`.

**Architecture:** One new module `edge/data/http.py` exposing `get(...)` — tries `curl_cffi` with `impersonate="chrome"` (defeats TLS/JA3-fingerprint bot walls, the mechanism behind both 403s), falls back to plain `requests` when the package is missing or the impersonated call itself 403s. Only the two blocked fetchers switch to it; working sources (Pinnacle, FanDuel, Underdog) stay untouched. All existing fail-soft behavior is preserved — if impersonation doesn't beat a block, the source stays a dead chip exactly as today.

**Tech Stack:** Python 3.12 · `curl_cffi` (pip, free, prebuilt wheels for Windows + ubuntu runners) · pytest.

## Global Constraints

- Free-only; read-only GETs; low frequency — unchanged. This plan changes *how* requests are sent, not what or how often.
- **Empirical outcome, stated honestly:** curl_cffi defeats TLS-fingerprint tiers, not JS-challenge tiers. Success = the health chip flips green; failure = today's behavior, zero regression. Record per-source outcomes (local + CI) in the PR body. Do NOT escalate to proxies, headless browsers, or header roulette if it still 403s — stop and report.
- Parsers are untouched; only fetcher transport changes. All existing tests must keep passing.
- Tests: `python -m pytest tests/ -q`. Conventional commits, no `Co-Authored-By`. One PR: branch `fix/scraper-unblock`.

---

### Task 1: `edge/data/http.py` — impersonating GET with fallback

**Files:**
- Create: `edge/data/http.py`
- Modify: `requirements.txt`
- Test: `tests/data/test_http.py`

**Interfaces:**
- Produces: `get(url, params=None, headers=None, timeout=25)` → a response object exposing `.status_code`, `.json()`, `.raise_for_status()` (both `curl_cffi` and `requests` responses satisfy this). Module-level `cffi_requests` (None when uninstalled) and `plain_requests` kept as module attributes so tests can monkeypatch.

- [ ] **Step 1: Branch + failing tests**

```bash
git checkout main
git pull
git checkout -b fix/scraper-unblock
```

Create `tests/data/test_http.py`:

```python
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
```

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/data/test_http.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'edge.data.http'`.

- [ ] **Step 3: Implement `edge/data/http.py`**

```python
"""HTTP transport for bot-walled sources. DK and PrizePicks 403 plain-requests
clients by TLS/JA3 fingerprint (Akamai / PerimeterX tiers); curl_cffi's Chrome
impersonation defeats the fingerprint tier. Falls back to plain requests when
curl_cffi is missing, errors, or is itself blocked — so behavior is never worse
than today, and call sites keep their existing fail-soft handling."""
try:
    from curl_cffi import requests as cffi_requests
except ImportError:          # optional dependency; plain requests still works
    cffi_requests = None

import requests as plain_requests


def get(url, params=None, headers=None, timeout=25):
    if cffi_requests is not None:
        try:
            r = cffi_requests.get(url, params=params, headers=headers,
                                  timeout=timeout, impersonate="chrome")
            if r.status_code != 403:
                return r
        except Exception:
            pass
    return plain_requests.get(url, params=params, headers=headers, timeout=timeout)
```

Append to `requirements.txt`:

```
curl_cffi>=0.7
```

- [ ] **Step 4: Install + run**

Run: `pip install -r requirements.txt` then `python -m pytest tests/data/test_http.py -q`
Expected: ALL PASS.

- [ ] **Step 5: Commit**

```bash
git add edge/data/http.py tests/data/test_http.py requirements.txt
git commit -m "feat(scrape): Chrome-TLS-impersonating GET with plain-requests fallback"
```

---

### Task 2: Route the two blocked fetchers through it

**Files:**
- Modify: `edge/data/dk.py` (fetcher only)
- Modify: `edge/data/prizepicks.py` (fetcher only)

**Interfaces:**
- Consumes: `edge.data.http.get` (Task 1). Parsers, signatures, and all call sites unchanged.

- [ ] **Step 1: Swap the transports**

`edge/data/dk.py` — replace `import requests` with `from edge.data import http`, and in `fetch_dk_props` replace `requests.get(...)` with `http.get(...)` (same args).

`edge/data/prizepicks.py` — replace `import requests` with `from edge.data import http`, and in `fetch_board` replace `requests.get(API, params=..., headers=HEADERS, timeout=25)` with `http.get(API, params=..., headers=HEADERS, timeout=25)`.

(Leave `pinnacle.py`, `fanduel.py`, `underdog.py` on plain `requests` — they work; don't touch what works.)

- [ ] **Step 2: Full suite + live probes (local)**

Run: `python -m pytest tests/ -q` — ALL PASS (parsers untouched; fetchers aren't unit-tested).
Probe PP (403'd locally before — this is the direct test):
`python -c "from edge.data.prizepicks import fetch_board; b=fetch_board(); print('PP props:', len(b))"`
Probe DK:
`python -c "from edge.data.dk import fetch_dk_props; r=fetch_dk_props(); print('DK rows:', len(r))"`
Expected: row counts (unblocked) or 403 (fingerprint wasn't the only wall) — record both outcomes verbatim for the PR body.

- [ ] **Step 3: Commit + PR**

```bash
git add edge/data/dk.py edge/data/prizepicks.py
git commit -m "fix(scrape): route DK + PrizePicks fetchers through TLS impersonation"
git push -u origin fix/scraper-unblock
gh pr create --title "fix: unblock DK + PrizePicks scrapers via TLS impersonation" --body "curl_cffi chrome impersonation with plain-requests fallback; only the two 403-ing fetchers switch transports. Local probe results: <fill in>. CI results added after merge."
```

---

### Task 3: Prove it from CI

- [ ] **Step 1: Merge, then trigger both consumers**

```bash
gh pr merge --merge
gh workflow run ev.yml
gh workflow run scan.yml
```

- [ ] **Step 2: Read the health lines** (~2 min later)

`gh run list --workflow=ev.yml --limit 1` → success; `gh run view --log | grep "ev_board:"` → note `dk=True/False`.
`gh run list --workflow=scan.yml --limit 1` → success; scan log should show PrizePicks sourcing rather than the skip warning.

- [ ] **Step 3: Record the outcome**

Comment on the merged PR with the CI truth table (dk / prizepicks × local / CI). If either is still blocked: that's the recorded ceiling for free transport-level fixes — the parking lot's next rung (Playwright-fetch experiment) only gets built if the EV feed's ROI ever justifies it. Do not build it now.

---

## Out of scope

Proxies (cost money), headless-browser fetching (heavy; parking lot), touching working sources, retry loops (the 30-min cadence IS the retry).
