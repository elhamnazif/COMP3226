import html
import aiohttp
from aiohttp import web

from config import TURNSTILE_SITE_KEY, TURNSTILE_SECRET_KEY
from limiter import limiter
from session import session_id

URL = "/proxy/captcha"

verified = set()

# The new page uses Cloudflare's Turnstile script and widget
PAGE = """<!doctype html>
<html>
<head>
    <title>Quick check</title>
    <script src="https://challenges.cloudflare.com/turnstile/v0/api.js" async defer></script>
</head>
<body>
    <p>Your session looks automated. Please complete the security check to keep shopping:</p>
    <form method="post">
        <!-- The Turnstile widget goes here -->
        <div class="cf-turnstile" data-sitekey="{sitekey}"></div>
        <input type="hidden" name="next" value="{next}">
        <button type="submit">Continue</button>
    </form>
</body>
</html>"""


def challenge(request):
    """Response for a flagged session: JSON for API calls, a redirect for pages."""
    if "text/html" in request.headers.get("Accept", ""):
        return web.Response(status=302, headers={"Location": f"{URL}?next={request.path_qs}"})
    return web.json_response({"error": "captcha required", "captcha": URL}, status=403)


async def show(request):
    page = PAGE.format(
        sitekey=TURNSTILE_SITE_KEY, 
        next=html.escape(request.query.get("next", "/"))
    )
    return web.Response(text=page, content_type="text/html")


async def verify_turnstile(token: str) -> bool:
    """Calls Cloudflare API to verify the token asynchronously."""
    if not token:
        return False
        
    data = {
        "secret": TURNSTILE_SECRET_KEY,
        "response": token
    }
    
    async with aiohttp.ClientSession() as session:
        try:
            async with session.post("https://challenges.cloudflare.com/turnstile/v0/siteverify", data=data) as resp:
                result = await resp.json()
                return result.get("success", False)
        except Exception as e:
            print(f"Turnstile verify error: {e}")
            return False


async def submit(request):
    session = session_id(request)
    form = await request.post()
    
    # Cloudflare automatically puts the token in 'cf-turnstile-response'
    token = form.get("cf-turnstile-response", "")
    
    # Verify with Cloudflare
    if not await verify_turnstile(token):
        raise web.HTTPFound(URL) # Failed, reload captcha
        
    verified.add(session)
    limiter.reset(session)
    
    next_url = form.get("next", "/")
    # only allow local paths, otherwise this is an open redirect
    raise web.HTTPFound(next_url if next_url.startswith("/") and not next_url.startswith("//") else "/")
