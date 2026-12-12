"""Scores each session's mouse movements with the Random Forest from
detection/train_mouse.py. The score is the mean bot probability of its movements."""

from pathlib import Path

import joblib
import numpy as np

from mouse_features import features

MODEL = Path(__file__).parent / "models" / "mouse_rf.joblib"
# fewer movements than this are too noisy to judge
MIN_MOVES = 3
KEEP = 5000

model = joblib.load(MODEL)
model.n_jobs = 1

points = {}
probs = {}


def valid(p):
    return isinstance(p, dict) and all(
        isinstance(p.get(k), (int, float)) and not isinstance(p.get(k), bool) for k in ("t", "x", "y"))


def on_mouse(session, new):
    pts = points.setdefault(session, [])
    pts.extend(p for p in new if valid(p))
    del pts[:-KEEP]
    pts.sort(key=lambda p: p["t"])
    t, x, y = (np.array([p[k] for p in pts], float) for k in ("t", "x", "y"))
    rows = features(t / 1000, x, y)
    if len(rows) >= MIN_MOVES:
        probs[session] = float(model.predict_proba(rows)[:, 1].mean())


def score(session):
    return probs.get(session, 0.0)
