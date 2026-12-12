"""Mouse Random Forest on Iliou et al. (2021) plus our Juice Shop sessions."""

import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import confusion_matrix
from sklearn.model_selection import StratifiedGroupKFold

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from mouse_features import FEATURES, features  # noqa: E402

DATA = ROOT / "data" / "iliou"
MODEL = ROOT / "src" / "models" / "mouse_rf.joblib"
RESULTS = ROOT / "results" / "mouse_model.json"
MOUSE_LOGS = ROOT / "results" / "raw" / "mouse"
BOT_RUNS = ROOT / "results" / "raw" / "mouse_bot"
NUMBER = re.compile(r"-?\d+")
# phase 1 moves look like [x,y], phase 2 like [m(x,y)] mixed with clicks and keys
MOVE = re.compile(r"(?:m\()?(-?\d+),(-?\d+)\)?")


def parse(times, coords):
    t, x, y = [], [], []
    for ms, entry in zip(NUMBER.findall(times), re.findall(r"\[([^\]]*)\]", coords)):
        move = MOVE.fullmatch(entry)
        if move:
            t.append(int(ms) / 1000)
            x.append(int(move[1]))
            y.append(int(move[2]))
    return np.array(t), np.array(x), np.array(y)


def load_sessions():
    sessions = {}

    labels = {}
    for f in (DATA / "phase1" / "annotations").glob("*/*"):
        for line in f.read_text().splitlines():
            if line.strip():
                sid, kind = line.split()
                labels[sid] = kind
    for f in (DATA / "phase1" / "data" / "mouse_movements").glob("*/*/mouse_movements.json"):
        r = json.loads(f.read_text())
        sid = r["session_id"]
        sessions[f"p1-{sid}"] = labels[sid], parse(r["mousemove_times"], r["mousemove_total_behaviour"])

    phase2 = DATA / "phase2" / "data" / "mouse_movements"
    for kind, name in [("human", "humans/mouse_movements_humans"),
                       ("moderate_bot", "bots/mouse_movements_moderate_bots"),
                       ("advanced_bot", "bots/mouse_movements_advanced_bots")]:
        with open(phase2 / f"{name}.json") as f:
            for line in f:
                r = json.loads(line)
                sessions[f"p2-{kind}-{r['session_id']}"] = kind, parse(
                    r["mousemove_times"], r["mousemove_total_behaviour"])
    return sessions


def read_log(path):
    with open(path, encoding="utf-8") as f:
        for line in f:
            row = json.loads(line)
            row["time"] = datetime.fromisoformat(row["time"])
            yield row


def to_arrays(points):
    points = sorted(points, key=lambda p: p["t"])
    return (np.array([p["t"] for p in points]) / 1000,
            np.array([p["x"] for p in points]), np.array([p["y"] for p in points]))


def load_juice_shop():
    points = {}

    runs = [run for f in BOT_RUNS.glob("*.json") for run in json.loads(f.read_text())["sessions"]]
    for run in runs:
        run["start"], run["end"] = datetime.fromisoformat(run["start"]), datetime.fromisoformat(run["end"])
    for f in MOUSE_LOGS.glob("*.jsonl"):
        for row in read_log(f):
            for run in runs:
                # user ids restart after every reset, so match on the time too
                if row["session"] == run["session"] and run["start"] <= row["time"] <= run["end"]:
                    key = f"js-{run['personality'] or run['mode']}-{run['start']:%H%M%S}-{row['session']}"
                    points.setdefault(key, (f"js_{run['mode']}", []))[1].extend(row["points"])

    for f in (MOUSE_LOGS / "human").glob("*.jsonl"):
        for row in read_log(f):
            # before login every run shares Docker's ip- session
            if not row["session"].startswith("user-"):
                continue
            key = f"js-human-{f.stem}-{row['session']}"
            points.setdefault(key, ("js_human", []))[1].extend(row["points"])

    return {key: (kind, to_arrays(p)) for key, (kind, p) in points.items()}


def unseen_personalities(df, X, y, weight):
    """Train without one HumanJS personality, then test on it."""
    out = {}
    for name in ["careful", "fast", "distracted", "precise"]:
        test = df.session.str.startswith(f"js-{name}-").to_numpy()
        model = new_model().fit(X[~test], y[~test], sample_weight=weight[~test])
        probs = df[test].assign(prob=model.predict_proba(X[test])[:, 1]).groupby("session").prob.mean()
        out[name] = {"caught": f"{(probs > 0.5).sum()}/{len(probs)}", "probs": probs.round(2).tolist()}
    return out


def new_model():
    return RandomForestClassifier(n_estimators=200, min_samples_leaf=5, class_weight="balanced",
                                  n_jobs=-1, random_state=0)


def scores(truth, pred):
    tn, fp, fn, tp = confusion_matrix(truth, pred, labels=[0, 1]).ravel()
    return {
        "tp": int(tp), "fp": int(fp), "tn": int(tn), "fn": int(fn),
        "precision": round(tp / (tp + fp), 3), "recall": round(tp / (tp + fn), 3),
        "f1": round(2 * tp / (2 * tp + fp + fn), 3), "fpr": round(fp / (fp + tn), 3),
    }


def main():
    rows, no_movements = [], Counter()
    for sid, (kind, points) in {**load_sessions(), **load_juice_shop()}.items():
        moves = features(*points)
        no_movements[kind] += not moves
        rows += [[sid, kind, *row] for row in moves]
    df = pd.DataFrame(rows, columns=["session", "kind", *FEATURES])
    df["bot"] = (~df.kind.isin(["human", "js_human"])).astype(int)
    # one fold per person, not per session
    df["group"] = df.session.str.replace(r"^(js-human-.+)-user-\d+$", r"\1", regex=True)
    # Juice Shop has far fewer movements, so weight it to count as much as Iliou
    js = df.session.str.startswith("js-").to_numpy()
    weight = np.where(js, (~js).sum() / js.sum(), 1.0)

    X, y = df[FEATURES].to_numpy(), df.bot.to_numpy()
    df["prob"] = 0.0
    folds = StratifiedGroupKFold(5, shuffle=True, random_state=0)
    for train, test in folds.split(X, df.kind, df.group):
        model = new_model().fit(X[train], y[train], sample_weight=weight[train])
        df.loc[test, "prob"] = model.predict_proba(X[test])[:, 1]

    per_session = df.groupby("session").agg(kind=("kind", "first"), bot=("bot", "first"), prob=("prob", "mean"))
    per_session["pred"] = (per_session.prob > 0.5).astype(int)

    results = {
        "sessions": per_session.kind.value_counts().to_dict(),
        "no_movements": {k: v for k, v in no_movements.items() if v},
        "movements": df.kind.value_counts().to_dict(),
        "juice_shop_weight": round(float(weight.max()), 1),
        "per_movement": scores(df.bot, df.prob > 0.5),
        "per_session": scores(per_session.bot, per_session.pred),
        "called_bot": {k: f"{g.pred.sum()}/{len(g)}" for k, g in per_session.groupby("kind")},
        "unseen_personalities": unseen_personalities(df, X, y, weight),
    }

    model = new_model().fit(X, y, sample_weight=weight)
    results["importance"] = dict(sorted(zip(FEATURES, model.feature_importances_.round(3).tolist()),
                                        key=lambda kv: -kv[1]))
    MODEL.parent.mkdir(exist_ok=True)
    joblib.dump(model, MODEL, compress=3)
    RESULTS.write_text(json.dumps(results, indent=2))
    print(json.dumps(results, indent=2))
    print(f"Saved {MODEL.relative_to(ROOT)} and {RESULTS.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
