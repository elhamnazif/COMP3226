"""Flags sessions that shop with (almost) no mouse movement: API-only bots and
plain Playwright clicks. Missing mouse data counts against the session."""

import re

SHOPPING = re.compile(r"^/(api/BasketItems|rest/basket/\d+/checkout)", re.IGNORECASE)
SCORE = 0.8
# a teleporting bot sends about one point per click
MIN_POINTS = 20
# mouse data arrives every 2 s, so a quick first click comes before it
GRACE = 2

points_seen = {}
shopping = {}


def on_request(event):
    if event["method"] in ("POST", "PUT", "DELETE") and SHOPPING.match(event["path"]):
        shopping[event["session"]] = shopping.get(event["session"], 0) + 1


def on_mouse(session, points):
    points_seen[session] = points_seen.get(session, 0) + len(points)


def score(session):
    if shopping.get(session, 0) >= GRACE and points_seen.get(session, 0) < MIN_POINTS:
        return SCORE
    return 0.0
