"""
Behaviour-based bot detection for COMP3226.

on_request(event):
    Records completed requests and suspicious behaviour.

bot_score(session):
    Returns a risk score from 0.0 (low risk) to 1.0 (high risk).

This module does not implement rate limiting.
"""

import time
from collections import defaultdict, deque

import mouse_model
import telemetry


# Keep suspicious activity from the previous 60 seconds.
WINDOW_SECONDS = 60

# Maximum number of recorded events per session.
MAX_EVENTS = 200

# Suspicious activity weights.
WEIGHTS = {
    "failed_auth": 0.12,
    "not_found": 0.08,
    "forbidden": 0.12,
    "rate_limited": 0.20,
    "server_error": 0.10,
    "checkout": 0.10,
    "blocked": 0.35,
    "captcha_failed": 0.35,
    "path_probe": 0.15,
    "suspicious_method": 0.10,
}


# Session ID -> deque of (timestamp, event_type)
history = defaultdict(deque)

import re

# Parallel structures for RF feature extraction.
# history stores suspicious events; these store ALL requests and shopping actions.
all_requests = defaultdict(deque)                     # session -> deque of (ts, method, path)
shopping_actions = defaultdict(lambda: defaultdict(int))  # session -> action -> count

SHOPPING_ROUTES = [
    (r"/rest/products/search",       "GET",    "product_browse"),
    (r"/rest/products/\d+",          "GET",    "product_browse"),
    (r"/rest/basket/\d+",            "GET",    "cart_view"),
    (r"/rest/basket/\d+/checkout",   "POST",   "checkout_submit"),
    (r"/api/basketitems",            "POST",   "cart_add"),
    (r"/api/basketitems/\d+",        "PUT",    "cart_update"),
    (r"/api/basketitems/\d+",        "DELETE", "cart_remove"),
]


def _classify_shopping_action(method, path):
    clean = path.split("?", 1)[0].lower()
    for pattern, m, action in SHOPPING_ROUTES:
        if m != method.upper():
            continue
        if re.fullmatch(pattern.lower(), clean):
            return action
    return None


def _cleanup_trackers(session, now):
    reqs = all_requests[session]
    while reqs and now - reqs[0][0] > WINDOW_SECONDS:
        reqs.popleft()
    while len(reqs) > MAX_EVENTS:
        reqs.popleft()

# Paths commonly associated with automated scanning.
SUSPICIOUS_PATHS = (
    "/.env",
    "/.git",
    "/wp-admin",
    "/wp-login",
    "/phpmyadmin",
    "/etc/passwd",
    "/server-status",
    "/actuator",
    "/debug",
)


def _cleanup(session, now):
    """Remove events older than the detection window."""

    events = history[session]

    while events and now - events[0][0] > WINDOW_SECONDS:
        events.popleft()


def _record(session, event_type, now):
    """Record one suspicious event."""

    events = history[session]
    events.append((now, event_type))

    # Prevent unlimited memory growth.
    while len(events) > MAX_EVENTS:
        events.popleft()


def on_request(event):
    """
    Analyse a completed proxy request.

    Expected event fields:
    time, session, method, path, status, ms, score, action
    """

    session = event.get("session")

    if not session:
        return

    now = time.monotonic()
    _cleanup(session, now)

    method = str(event.get("method", "GET")).upper()
    path = str(event.get("path", "")).lower()
    status = int(event.get("status", 0))
    action = str(event.get("action", "")).lower()

    # Track EVERY request for RF features (must come AFTER method/path are set).
    _cleanup_trackers(session, now)
    action_name = _classify_shopping_action(method, path)
    if action_name:
        all_requests[session].append((now, method, path))
        shopping_actions[session][action_name] += 1

    # 1. Failed authentication attempts.
    if status == 401:
        _record(session, "failed_auth", now)

    # 2. Repeated requests to nonexistent resources.
    elif status == 404:
        _record(session, "not_found", now)

    # 3. Forbidden requests.
    elif status == 403:
        _record(session, "forbidden", now)

    # 4. Excessive requests rejected by another component.
    elif status == 429:
        _record(session, "rate_limited", now)

    # 5. Unexpected server errors.
    if status >= 500:
        _record(session, "server_error", now)

    # 6. Requests rejected by security protection.
    if action in ("blocked", "captcha_failed"):
        _record(session, action, now)

    # 7. Attempts to access suspicious system paths.
    if any(item in path for item in SUSPICIOUS_PATHS):
        _record(session, "path_probe", now)

    # 8. Unexpected HTTP methods.
    if method not in ("GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"):
        _record(session, "suspicious_method", now)

    # 9. Repeated checkout attempts.
    if method == "POST" and "/checkout" in path:
        _record(session, "checkout", now)

    telemetry.on_request(event)


def on_mouse(session, points):
    telemetry.on_mouse(session, points)
    mouse_model.on_mouse(session, points)


def bot_score(session):
    return max(rule_score(session), telemetry.score(session), mouse_model.score(session))


def rule_score(session):
    """
    Calculate a risk score between 0.0 and 1.0.

    Higher scores indicate more suspicious activity.
    """

    now = time.monotonic()
    _cleanup(session, now)

    events = history.get(session)

    if not events:
        return 0.0

    # Add the weights of suspicious events.
    score = sum(
        WEIGHTS.get(event_type, 0.0)
        for _, event_type in events
    )

    # Apply a penalty for repeated suspicious activity.
    event_count = len(events)

    if event_count >= 10:
        score += 0.10

    if event_count >= 20:
        score += 0.15

    if event_count >= 40:
        score += 0.20

    return round(min(score, 1.0), 3)

# ==================================================
# Request-level Random Forest (production model)
# ==================================================
import joblib
import numpy as np
from pathlib import Path

_RF_BUNDLE = None

def _load_rf():
    global _RF_BUNDLE
    if _RF_BUNDLE is not None:
        return _RF_BUNDLE
    path = Path(__file__).parents[1] / "evaluation/bot_detector/models/request_rf_production.joblib"
    if path.exists():
        _RF_BUNDLE = joblib.load(path)
        print(f"[scoring] Loaded RF from {path}")
    else:
        print(f"[scoring] WARNING: RF model not found at {path}")
    return _RF_BUNDLE


def request_rf_score(session):
    """Score the current request with the production request-level RF."""
    bundle = _load_rf()
    if bundle is None:
        return 0.0

    reqs = all_requests.get(session)
    if not reqs or len(reqs) < 3:
        return 0.0  # cold start

    now = time.monotonic()
    times = [t for t, _, _ in reqs]
    elapsed = max(now - times[0], 0.001)
    recent_60 = sum(1 for t in times if now - t <= 60)
    recent_10 = sum(1 for t in times if now - t <= 10)
    gaps = [times[i] - times[i - 1] for i in range(1, len(times))]
    last_20 = gaps[-20:] if gaps else [0.0]

    counts = shopping_actions.get(session, {})
    n = len(reqs)
    routes_seen = len({p for _, _, p in reqs})

    # Build the action sequence for repetition features (after Fix A, reqs
    # already contains only mapped shopping routes so this matches training).
    seq = [_classify_shopping_action(m, p) or "other" for _, m, p in reqs]
    actions_seen = len(set(seq))

    # consecutive_route_repeat_ratio — fraction of adjacent same-action pairs
    if n >= 2:
        same_adj = sum(1 for i in range(1, n) if seq[i] == seq[i - 1])
        consec_ratio = same_adj / (n - 1)
    else:
        consec_ratio = 0.0

    # action_trigram_repeat_ratio — fraction of 3-windows repeating an earlier window
    if n >= 3:
        trigrams = [tuple(seq[i:i + 3]) for i in range(n - 2)]
        seen, repeats = set(), 0
        for tg in trigrams:
            if tg in seen:
                repeats += 1
            else:
                seen.add(tg)
        trigram_ratio = repeats / len(trigrams)
    else:
        trigram_ratio = 0.0

    feat = {
        "requests_last_60s":   recent_60,
        "requests_last_10s":   recent_10,
        "requests_so_far":     n,
        "elapsed_session_s":   elapsed,
        "gap_count_last_20":   len(last_20),
        "last_gap_s":          gaps[-1] if gaps else 0.0,
        "median_gap_last_20_s": float(np.median(last_20)),
        "gap_std_last_20_s":    float(np.std(last_20)),
        "unique_routes_so_far": routes_seen,
        "unique_actions_so_far": actions_seen,
        "consecutive_route_repeat_ratio": round(consec_ratio, 4),
        "action_trigram_repeat_ratio":    round(trigram_ratio, 4),
        "product_browse_count":  counts.get("product_browse", 0),
        "cart_view_count":       counts.get("cart_view", 0),
        "cart_add_count":        counts.get("cart_add", 0),
        "cart_remove_count":     counts.get("cart_remove", 0),
        "cart_update_count":     counts.get("cart_update", 0),
        "checkout_submit_count": counts.get("checkout_submit", 0),
        "other_shopping_count":  0,
    }
    eps = 1.0
    feat["rate_rps"]          = n / (elapsed + eps)
    feat["rate_rps_60"]       = recent_60 / (elapsed + eps)
    feat["cart_per_sec"]      = feat["cart_add_count"] / (elapsed + eps)
    feat["cart_per_req"]      = feat["cart_add_count"] / (n + eps)
    feat["view_per_req"]      = feat["cart_view_count"] / (n + eps)
    feat["checkout_per_req"]  = feat["checkout_submit_count"] / (n + eps)
    feat["avg_gap_s"]         = elapsed / (n + eps)
    feat["route_diversity"]   = routes_seen / (n + eps)
    feat["action_diversity"]  = actions_seen / (n + eps)
    feat["cart_browse_ratio"] = feat["cart_add_count"] / (feat["product_browse_count"] + eps)
    feat["is_early"]          = int(n < 5)
    feat["is_rapid"]          = int(recent_10 >= 5)

    X = np.array([[feat.get(c, 0) for c in bundle["features"]]])
    return round(float(bundle["model"].predict_proba(X)[0, 1]), 3)

# Override bot_score to blend rule + RF
_original_bot_score = bot_score

# latest score from each detector per session, the proxy logs these
parts = {}

def bot_score(session):
    rule = rule_score(session)
    rf = request_rf_score(session)
    tele = telemetry.score(session)
    mouse = round(mouse_model.score(session), 3)
    parts[session] = {"rule_score": rule, "rf_score": rf, "telemetry_score": tele, "mouse_score": mouse}
    return round(max(rule, rf, tele, mouse), 3)

# Eager-load RF at import so proxy startup confirms model availability.
_load_rf()
