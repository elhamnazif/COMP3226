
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
