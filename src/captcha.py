import html
import random

from aiohttp import web

from limiter import limiter
from session import session_id

URL = "/proxy/captcha"

verified = set()
answers = {}

# replace with real CAPTCHA later
PAGE = """<!doctype html>
<title>Quick check</title>
<p>Your session looks automated. Answer this to keep shopping:</p>
<form method="post">
  <label>{question} = <input name="answer" autofocus></label>
  <input type="hidden" name="next" value="{next}">
  <button>Continue</button>
</form>"""


def challenge(request):
    """Response for a flagged session: JSON for API calls, a redirect for pages."""
    if "text/html" in request.headers.get("Accept", ""):
        return web.Response(status=302, headers={"Location": f"{URL}?next={request.path_qs}"})
    return web.json_response({"error": "captcha required", "captcha": URL}, status=403)


async def show(request):
    a, b = random.randint(1, 9), random.randint(1, 9)
    answers[session_id(request)] = str(a + b)
    page = PAGE.format(question=f"{a} + {b}", next=html.escape(request.query.get("next", "/")))
    return web.Response(text=page, content_type="text/html")


async def submit(request):
    session = session_id(request)
    form = await request.post()
    if answers.pop(session, None) != form.get("answer", "").strip():
        raise web.HTTPFound(URL)
    verified.add(session)
    limiter.reset(session)
    next_url = form.get("next", "/")
    # only allow local paths, otherwise this is an open redirect
    raise web.HTTPFound(next_url if next_url.startswith("/") and not next_url.startswith("//") else "/")
