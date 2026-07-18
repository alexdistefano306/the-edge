"""CLI: one-time OnyxOdds login into the persistent Camoufox profile.

Run:  python -m edge.onyx_login_cli

Opens a HEADFUL Camoufox on the SAME persistent profile the headless fetcher
(edge/data/onyxodds.fetch_onyxodds_board) uses, at app.onyxodds.com. YOU log in
by hand in that window — this tool never sees or types credentials. The moment
the app fires an authenticated request to api.onyxodds.com (the proof the
session is live and stored in the profile), it says so and closes. From then on
every headless local run (python -m edge.ev_run_local) re-authenticates from
the stored session; re-run this only if OnyxOdds expires the session and the
fetcher starts raising its "no bearer token seen" error again.

Waits up to WAIT_S (default 300s, override EDGE_ONYX_LOGIN_WAIT_S) before
giving up. LOCAL-ONLY by construction: headful browser + human at the keyboard."""
import os
import time

from edge.data.onyxodds import APP_URL, _camoufox, _make_bearer_grabber, profile_dir

WAIT_S = int(os.environ.get("EDGE_ONYX_LOGIN_WAIT_S", "300"))


def main():
    import truststore
    truststore.inject_into_ssl()  # honor Avast/OS trust store for TLS (see dk_browser).

    print(f"onyx login: persistent profile at {profile_dir()}")
    print("A browser window is opening at app.onyxodds.com — log in there.")
    with _camoufox(headless=False) as browser:
        page = browser.new_page()
        holder = {"bearer": None}
        grab = _make_bearer_grabber(holder)
        page.on("request", grab)
        try:
            page.goto(APP_URL, wait_until="domcontentloaded")
            deadline = time.monotonic() + WAIT_S
            while time.monotonic() < deadline:
                if holder["bearer"]:
                    print("onyx login: authenticated session captured — profile saved. "
                          "You can close this; headless runs will work now.")
                    return 0
                page.wait_for_timeout(1000)
        finally:
            page.remove_listener("request", grab)
    print(f"onyx login: no authenticated request seen within {WAIT_S}s — "
          "profile NOT confirmed. Re-run and complete the login in the window.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
