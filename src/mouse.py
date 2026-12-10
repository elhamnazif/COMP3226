import json
from datetime import datetime, timezone

from aiohttp import web

import config
import scoring
from session import session_id

URL = "/proxy/mouse"


async def collect(request):
    try:
        data = await request.json()
        points = data["points"]
        if not isinstance(points, list):
            raise TypeError
    except (ValueError, KeyError, TypeError):
        return web.json_response({"error": "bad mouse data"}, status=400)

    session = session_id(request)
    row = {
        "time": datetime.now(timezone.utc).isoformat(), "session": session,
        "width": data.get("width"), "height": data.get("height"), "points": points,
    }
    request.app["mouse_log"].write(json.dumps(row) + "\n")
    scoring.on_mouse(session, points)
    return web.json_response({"ok": True})


async def setup(app):
    config.MOUSE_DIR.mkdir(parents=True, exist_ok=True)
    path = config.MOUSE_DIR / f"{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.jsonl"
    with open(path, "w", encoding="utf-8", buffering=1) as app["mouse_log"]:
        yield
