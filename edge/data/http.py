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
