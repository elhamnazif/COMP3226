import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import confusion_matrix, f1_score, roc_auc_score
from sklearn.model_selection import LeaveOneGroupOut

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "evaluation" / "bot_detector"
sys.path.insert(0, str(DATA))
from build_production_model import BASE_FEATS, add_engineered_features  # noqa: E402

OUT = ROOT / "evaluation" / "results" / "request_model.json"

# the proxy always sends 0 for these, and other_shopping_count is 0 for every
# human row only because those routes were left out of the human data
DROP = ["other_shopping_count", "consecutive_route_repeat_ratio", "action_trigram_repeat_ratio"]
ENGINEERED = ["rate_rps", "rate_rps_60", "cart_per_sec", "cart_per_req", "view_per_req",
              "checkout_per_req", "avg_gap_s", "route_diversity", "action_diversity",
              "cart_browse_ratio", "is_early", "is_rapid"]
FEATS = [f for f in BASE_FEATS + ENGINEERED if f not in DROP]
CAPTCHA_AT = 0.7


def new_model():
    # same settings as build_production_model.py
    return RandomForestClassifier(n_estimators=100, max_depth=5, min_samples_leaf=4,
                                  min_samples_split=10, max_features=None,
                                  class_weight="balanced_subsample", random_state=42)


def counts(y, pred):
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    return {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)}


def main():
    df = pd.concat([pd.read_csv(DATA / "datasets/request_level/request_features_labelled.csv"),
                    pd.read_csv(DATA / "datasets/request_level/bot_request_features_labelled.csv")],
                   ignore_index=True)
    df = add_engineered_features(df)
    X, y, g = df[FEATS].fillna(0).values, df["label"].values, df["group_id"].values

    # each run (one person or one bot run) is held out in turn
    probs = np.zeros(len(y))
    for tr, te in LeaveOneGroupOut().split(X, y, g):
        probs[te] = new_model().fit(X[tr], y[tr]).predict_proba(X[te])[:, 1]

    pred = (probs >= 0.5).astype(int)
    groups = {}
    for group in dict.fromkeys(g):
        mask = g == group
        groups[str(group)] = {"label": int(y[mask][0]), "n": int(mask.sum()),
                              "called_bot": int(pred[mask].sum()),
                              "over_captcha": int((probs[mask] >= CAPTCHA_AT).sum())}

    full = new_model().fit(X, y)
    results = {
        "features": FEATS,
        "dropped": DROP,
        "rows": {"human": int((y == 0).sum()), "bot": int((y == 1).sum())},
        "f1": round(f1_score(y, pred), 3),
        "auc": round(roc_auc_score(y, probs), 3),
        **counts(y, pred),
        "groups": groups,
        "probs": {"human": probs[y == 0].round(3).tolist(), "bot": probs[y == 1].round(3).tolist()},
        "importance": dict(zip(FEATS, full.feature_importances_.round(4).tolist())),
    }
    OUT.write_text(json.dumps(results, indent=1))
    print(json.dumps({k: v for k, v in results.items() if k not in ("probs", "features")}, indent=1))


if __name__ == "__main__":
    main()
