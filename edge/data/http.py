"""HTTP transport for bot-walled sources. DK and PrizePicks 403 plain-requests
clients by TLS/JA3 fingerprint (Akamai / PerimeterX tiers); ParlayPlay's Cloudflare
tier serves a managed challenge (cf-mitigated: challenge) to the same fingerprints.
curl_cffi's Chrome impersonation defeats the fingerprint tier. Falls back to plain
requests when curl_cffi is missing, errors, or is itself blocked — so behavior is
never worse than today, and call sites keep their existing fail-soft handling.

Local-machine gotcha (2026-07-17): AV HTTPS scanners (Avast Web Shield) MITM TLS
with a root that lives in the OS cert store but NOT in curl_cffi's bundled CAs, so
every curl_cffi GET used to die locally with a cert error and silently fall back to
plain requests — which meant "impersonation works in CI but never on the user's
machine". On a cert failure we now retry once with the OS trust store exported to a
PEM (Windows ssl.enum_certificates; a no-op elsewhere), keeping impersonation alive
behind the proxy. truststore.inject_into_ssl() can't cover this: it patches Python's
ssl module, which curl_cffi (libcurl) never touches."""
try:
    from curl_cffi import requests as cffi_requests
except ImportError:          # optional dependency; plain requests still works
    cffi_requests = None

import requests as plain_requests

_OS_BUNDLE = {"path": None, "built": False}   # per-process cache; path=None => unusable


def _os_ca_bundle():
    """Export the OS trust store (Windows ROOT + CA) to a temp PEM, once per
    process. Returns the path, or None when unavailable (non-Windows, empty store,
    export failure) — callers just skip the retry then."""
    if _OS_BUNDLE["built"]:
        return _OS_BUNDLE["path"]
    _OS_BUNDLE["built"] = True
    try:
        import ssl
        import tempfile
        certs = []
        for store in ("ROOT", "CA"):
            try:
                for der, enc, _trust in ssl.enum_certificates(store):
                    if enc == "x509_asn":
                        certs.append(ssl.DER_cert_to_PEM_cert(der))
            except Exception:      # noqa: BLE001 - one store failing must not kill the other
                continue
        if certs:
            f = tempfile.NamedTemporaryFile("w", suffix=".pem", delete=False,
                                            prefix="edge-os-ca-")
            f.write("".join(certs))
            f.close()
            _OS_BUNDLE["path"] = f.name
    except Exception:              # noqa: BLE001 - never let CA export break a fetch
        pass
    return _OS_BUNDLE["path"]


def get(url, params=None, headers=None, timeout=25):
    if cffi_requests is not None:
        for verify in (True, _os_ca_bundle()):
            if verify is None:     # no OS bundle to retry with
                continue
            try:
                r = cffi_requests.get(url, params=params, headers=headers,
                                      timeout=timeout, impersonate="chrome",
                                      verify=verify)
            except Exception:      # noqa: BLE001 - TLS/transport failure -> next tier
                continue
            if r.status_code != 403:
                return r
            break                  # impersonation REACHED the wall and was refused -> plain
    return plain_requests.get(url, params=params, headers=headers, timeout=timeout)
