import csv
import json
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd
from sklearn.ensemble import RandomForestClassifier

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "evaluation" / "bot_detector"))
import scoring  # noqa: E402
from build_production_model import BOT, HUMAN, add_engineered_features  # noqa: E402
from eval_request import FEATS, new_model  # noqa: E402

OUT = ROOT / "evaluation" / "results" / "request_replay.json"
LOGS = {
    # the group's manual shopping sessions, same ones as evaluation/results/raw/mouse/human/
    "human": ["20261210T120633Z.csv", "20261211T020756Z.csv", "20261211T031601Z.csv"],
    "mouse_bot": ["20261209T040947Z.csv"],
}


def retrained():
    df = add_engineered_features(pd.concat([pd.read_csv(HUMAN), pd.read_csv(BOT)], ignore_index=True))
    return {"model": new_model().fit(df[FEATS].fillna(0).values, df["label"].values), "features": FEATS}


def replay(log, bundle):
    # feeds each logged request through the live scoring code at the time it was logged
    scoring._RF_BUNDLE = bundle
    scoring.all_requests.clear()
    scoring.shopping_actions.clear()
    scores = []
    with open(ROOT / "evaluation" / "results" / "raw" / "proxy" / log, newline="") as f:
        for r in csv.DictReader(f):
            if not r["session"].startswith("user-"):
                continue
            t = datetime.fromisoformat(r["time"]).timestamp()
            scoring.time.monotonic = lambda t=t: t
            scoring.on_request({k: r[k] for k in ("session", "method", "path", "status", "action")})
            scores.append(scoring.request_rf_score(r["session"]))
    return scores


def main():
    models = {"saved": scoring._load_rf(), "retrained": retrained()}
    results = {}
    for kind, logs in LOGS.items():
        for name, bundle in models.items():
            scores = [s for log in logs for s in replay(log, bundle)]
            results[f"{kind}_{name}"] = {"requests": len(scores),
                                         "over_captcha": sum(s >= 0.7 for s in scores),
                                         "max": max(scores)}
    OUT.write_text(json.dumps(results, indent=1))
    print(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
