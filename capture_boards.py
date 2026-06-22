"""One-time diagnostic: capture a real sample from each DFS board so the parsers
can be built to the actual JSON shape. Saves pp_sample.json / ud_sample.json next
to this script and prints a status line for each.

Run:  python "C:\\Users\\Alex\\Documents\\Claude\\Projects\\The Edge Prediction Model\\capture_boards.py"
"""
import os
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}

BOARDS = [
    ("PrizePicks", "pp_sample.json",
     "https://api.prizepicks.com/projections", {"per_page": 25}),
    ("Underdog-v5", "ud_sample.json",
     "https://api.underdogfantasy.com/beta/v5/over_under_lines", None),
    ("Underdog-v6", "ud_v6_sample.json",
     "https://api.underdogfantasy.com/beta/v6/over_under_lines", None),
]


def grab(name, filename, url, params):
    try:
        r = requests.get(url, params=params, headers=HEADERS, timeout=25)
    except requests.exceptions.SSLError as e:
        print(f"{name}: SSL ERROR (your network's TLS proxy — set REQUESTS_CA_BUNDLE). {str(e)[:120]}")
        return
    except Exception as e:
        print(f"{name}: ERROR {type(e).__name__}: {str(e)[:140]}")
        return
    path = os.path.join(HERE, filename)
    with open(path, "w", encoding="utf-8") as f:
        f.write(r.text)
    print(f"{name}: HTTP {r.status_code}  bytes={len(r.text)}  -> {filename}")


if __name__ == "__main__":
    for name, filename, url, params in BOARDS:
        grab(name, filename, url, params)
    print("\nDone. Tell Claude the status lines above (or just say 'done').")
