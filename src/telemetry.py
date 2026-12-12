"""Flags sessions that shop with (almost) no mouse movement: API-only bots and
plain Playwright clicks. Missing mouse data counts against the session."""

import re
import time

SHOPPING = re.compile(r"^/(api/BasketItems|rest/basket/\d+/checkout)", re.IGNORECASE)
SCORE = 0.8
# a teleporting bot sends about one point per click
MIN_POINTS = 20
# mouse data arrives every 2 s, and logging in uploads a guest basket all at once
GRACE = 3

points_seen = {}
started = {}


def on_request(event):
    if event["method"] in ("POST", "PUT", "DELETE") and SHOPPING.match(event["path"]):
        started.setdefault(event["session"], time.monotonic())


def on_mouse(session, points):
    points_seen[session] = points_seen.get(session, 0) + len(points)


def score(session):
    shopping_for = time.monotonic() - started.get(session, time.monotonic())
    if shopping_for > GRACE and points_seen.get(session, 0) < MIN_POINTS:
        return SCORE
    return 0.0
