"""Mouse movement features, used by training and the proxy."""

import numpy as np

PAUSE = 0.3
MIN_POINTS = 5

FEATURES = [
    "duration", "distance", "path", "straightness",
    "speed_mean", "speed_std", "speed_max", "peak_at",
    "accel_mean", "accel_std", "turn_mean", "turn_std",
]


def movements(t, x, y):
    t, x, y = np.asarray(t, float), np.asarray(x, float), np.asarray(y, float)
    moved = np.r_[True, (np.diff(x) != 0) | (np.diff(y) != 0)]
    t, x, y = t[moved], x[moved], y[moved]
    cuts = np.flatnonzero(np.diff(t) > PAUSE) + 1
    for ts, xs, ys in zip(np.split(t, cuts), np.split(x, cuts), np.split(y, cuts)):
        if len(ts) >= MIN_POINTS:
            yield ts, xs, ys


def describe(t, x, y):
    dt = np.maximum(np.diff(t), 1e-3)
    dx, dy = np.diff(x), np.diff(y)
    step = np.hypot(dx, dy)
    speed = step / dt
    accel = np.diff(speed) / dt[1:]
    turn = np.abs(np.angle(np.exp(1j * np.diff(np.arctan2(dy, dx)))))
    path = step.sum()
    distance = np.hypot(x[-1] - x[0], y[-1] - y[0])
    return [
        t[-1] - t[0], distance, path, distance / path if path else 1.0,
        speed.mean(), speed.std(), speed.max(), np.argmax(speed) / len(speed),
        np.abs(accel).mean(), accel.std(), turn.mean(), turn.std(),
    ]


def features(t, x, y):
    return [describe(*m) for m in movements(t, x, y)]
