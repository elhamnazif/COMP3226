"""Reverse proxy in front of Juice Shop."""

import asyncio
import csv
import time
from datetime import datetime, timezone

import aiohttp
from aiohttp import web
from multidict import CIMultiDict

import captcha
import checkout_guard
import config
import scoring
from limiter import limiter
from session import session_id

SKIP_HEADERS = {"connection", "keep-alive", "proxy-connection", "te", "trailer",
                "transfer-encoding", "upgrade", "host", "content-length"}

LOG_FIELDS = ["time", "session", "method", "path", "status", "ms", "score", "action"]


def copy_headers(headers):
    return CIMultiDict((k, v) for k, v in headers.items() if k.lower() not in SKIP_HEADERS)


async def forward(request, body):
    try:
        async with request.app["client"].request(
            request.method, config.UPSTREAM + request.path_qs,
            headers=copy_headers(request.headers), data=body or None, allow_redirects=False,
        ) as resp:
            resp_body = await resp.read()
            headers = copy_headers(resp.headers)
            
            if "text/html" in headers.get("Content-Type", "") and request.method == "GET":
                try:
                    html_text = resp_body.decode('utf-8')
                    injected_script = f"""
                    <script src="https://challenges.cloudflare.com/turnstile/v0/api.js" async defer></script>
                    <script>
                    (function() {{
                        const originalSend = XMLHttpRequest.prototype.send;
                        XMLHttpRequest.prototype.send = function(body) {{
                            const xhr = this;
                            if (xhr.__url && xhr.__url.includes('/rest/basket/') && xhr.__url.includes('/checkout')) {{
                                const args = arguments;
                                turnstile.render(document.body, {{
                                    sitekey: '{config.TURNSTILE_SITE_KEY}',
                                    callback: function(token) {{
                                        xhr.setRequestHeader('X-Turnstile-Token', token);
                                        originalSend.apply(xhr, args);
                                    }}
                                }});
                                return; // 暂停发送
                            }}
                            originalSend.apply(xhr, arguments);
                        }};
                        
                        const originalOpen = XMLHttpRequest.prototype.open;
                        XMLHttpRequest.prototype.open = function(method, url) {{
                            this.__url = url;
                            return originalOpen.apply(this, arguments);
                        }};
                    }})();
                    </script>
                    """
                    if "</body>" in html_text:
                        html_text = html_text.replace("</body>", injected_script + "</body>")
                        resp_body = html_text.encode('utf-8')
                except Exception as e:
                    print(f"HTML Injection failed: {e}")

            return web.Response(status=resp.status, body=resp_body, headers=headers)
    except aiohttp.ClientError:
        return web.json_response({"error": "Juice Shop is unreachable"}, status=502)


async def pipe(source, target):
    async for msg in source:
        if msg.type == aiohttp.WSMsgType.TEXT:
            await target.send_str(msg.data)
        elif msg.type == aiohttp.WSMsgType.BINARY:
            await target.send_bytes(msg.data)


async def forward_websocket(request):
    browser = web.WebSocketResponse()
    await browser.prepare(request)
    url = config.UPSTREAM.replace("http", "ws", 1) + request.path_qs
    async with request.app["client"].ws_connect(url) as server:
        tasks = [asyncio.create_task(pipe(browser, server)), asyncio.create_task(pipe(server, browser))]
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in tasks:
            task.cancel()
    return browser


async def handle(request):
    if request.headers.get("Upgrade", "").lower() == "websocket":
        return await forward_websocket(request)

    start = time.perf_counter()
    session = session_id(request)
    score = scoring.bot_score(session) if config.SCORING else 0.0
    body = await request.read()
    action = "forwarded"

    if config.BLOCK and score >= config.BLOCK_AT and checkout_guard.is_checkout(request):
        resp, action = web.json_response({"error": "blocked"}, status=403), "blocked"
        
    elif config.CAPTCHA and score >= config.CAPTCHA_AT and session not in captcha.verified:
        if checkout_guard.is_checkout(request):
            token = request.headers.get("X-Turnstile-Token")
            is_valid = await captcha.verify_turnstile(token) if token else False
            
            if is_valid:
                captcha.verified.add(session)
                resp = await forward(request, body)
                action = "captcha_passed"
            else:
                resp, action = web.json_response({"error": "Invalid or missing CAPTCHA token"}, status=403), "captcha_failed"
        else:
            resp, action = captcha.challenge(request), "captcha_redirect"
            
    else:
        if config.RATE_LIMIT and request.path.startswith(("/api/", "/rest/")):
            if await limiter.wait(session, score):
                action = "delayed"
        if config.CHECKOUT_GUARD and checkout_guard.is_checkout(request):
            resp, guard_action = await checkout_guard.checkout(request, body, forward)
            if guard_action != "forwarded":
                action = guard_action
        else:
            resp = await forward(request, body)

    event = {
        "time": datetime.now(timezone.utc).isoformat(), "session": session,
        "method": request.method, "path": request.path_qs, "status": resp.status,
        "ms": round((time.perf_counter() - start) * 1000, 2), "score": score, "action": action,
    }
    request.app["log"].writerow(event)
    scoring.on_request(event)
    return resp


async def setup(app):
    config.LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_path = config.LOG_DIR / f"{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.csv"
    log_file = open(log_path, "w", newline="", encoding="utf-8", buffering=1)
    app["log"] = csv.DictWriter(log_file, LOG_FIELDS)
    app["log"].writeheader()
    app["client"] = aiohttp.ClientSession(auto_decompress=False)
    print(f"Proxying :{config.PORT} -> {config.UPSTREAM}, logging to {log_path}")
    yield
    await app["client"].close()
    log_file.close()


def main():
    app = web.Application(client_max_size=10 * 1024 * 1024)
    app.cleanup_ctx.append(setup)
    app.router.add_get(captcha.URL, captcha.show)
    app.router.add_post(captcha.URL, captcha.submit)
    app.router.add_route("*", "/{tail:.*}", handle)
    web.run_app(app, port=config.PORT, print=None)


if __name__ == "__main__":
    main()
