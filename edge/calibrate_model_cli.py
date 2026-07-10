"""CLI: train the calibrator on ml/training.sqlite and publish calibration.json —
ONLY if it beats raw prob_over (and the sitting champion) on held-out slates.

Run:  python -m edge.calibrate_model_cli   (CI via calibrate-model.yml)"""
import json
import os
import sqlite3
import tempfile

import requests

from edge.calibrator import split_holdout, gate
from edge.dataset import COLUMNS

FEATURE_NAMES = ["bias", "logit_p", "is_hits", "is_tb", "is_ks", "lean_over"]


def _fetch_champion():
    url = os.environ.get("ML_CALIBRATION_URL")
    if not url:
        return None
    try:
        r = requests.get(url, timeout=30)
        r.raise_for_status()
        return r.json().get("weights")
    except Exception as e:
        print(f"no champion readable ({e}); gating vs raw only")
        return None


def main():
    url = os.environ["ML_TRAINING_URL"]
    r = requests.get(url, timeout=120)
    r.raise_for_status()
    with tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False) as f:
        f.write(r.content)
        db_path = f.name
    conn = sqlite3.connect(db_path)
    rows = [dict(zip(COLUMNS, rec)) for rec in
            conn.execute(f"SELECT {', '.join(COLUMNS)} FROM training")]
    conn.close()
    rows = [x for x in rows if x["outcome"] in ("over", "under") and x["prob_over"] is not None]
    print(f"{len(rows)} usable rows")
    if len(rows) < 500:
        print("below 500-row floor — refusing to train")
        return
    out = gate(*split_holdout(rows), champion_weights=_fetch_champion())
    print("losses:", json.dumps({k: round(v, 5) for k, v in out["losses"].items()}))
    if not out["ship"]:
        print("GATE: challenger does not clear the bar — not publishing")
        return
    with open("calibration.json", "w", encoding="utf-8") as f:
        json.dump({"weights": out["weights"], "trained_at_rows": len(rows),
                   "holdout_losses": out["losses"], "feature_names": FEATURE_NAMES}, f)
    print("GATE: SHIP — calibration.json written")


if __name__ == "__main__":
    main()
