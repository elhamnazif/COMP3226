import asyncio
import csv
import html
import time
import uuid
from datetime import datetime, timezone
from itertools import count

import aiohttp
from aiohttp import web
from multidict import CIMultiDict

import captcha
import checkout_guard
import config
import mouse
import scoring
from limiter import limiter, ip_limiter
from session import session_id


SKIP_HEADERS = {
    "connection",
    "keep-alive",
    "proxy-connection",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
    "host",
    "content-length",
    "x-turnstile-token",
}

LOG_FIELDS = [
    "time", "session", "method", "path",
    "status", "ms", "score", "action",
    "captcha_header_present", "captcha_verified",
    "received_at", "arrival_seq",
    "request_id", "run_id", "rate_limit_key", "rate_limit_enabled", "adaptive_enabled",
    "captcha_enabled", "scoring_enabled", "block_enabled", "checkout_guard_enabled",
    "rate_limit_checked", "rate_limit_allowed", "rate_limit_reason",
    "effective_rate", "tokens_remaining", "retry_after", "rate", "burst", "captcha_always",
]


def copy_headers(headers):
    return CIMultiDict(
        (key, value)
        for key, value in headers.items()
        if key.lower() not in SKIP_HEADERS
    )


INJECTED_HTML = r"""
<script>
(function () {
    if (window.__checkoutTurnstileInstalled) return;
    window.__checkoutTurnstileInstalled = true;

    var siteKey = "__SITE_KEY__";
    var widgetId = null;
    var widgetContainer = null;
    var currentToken = null;
    var pendingCheckout = null;
    var required = false;
    var tokenWaiters = [];

    var xhrRequests = new WeakMap();

    var originalOpen = XMLHttpRequest.prototype.open;
    var originalSend = XMLHttpRequest.prototype.send;

    function showMessage(message) {
        var box = document.getElementById("turnstile-message");

        if (box) {
            box.textContent = message;
            box.style.display = "block";
        }
    }

    function hideMessage() {
        var box = document.getElementById("turnstile-message");

        if (box) {
            box.textContent = "";
            box.style.display = "none";
        }
    }

    function isOrderSummary() {
        return window.location.hash.indexOf("#/order-summary") === 0;
    }

    function isCheckoutUrl(url) {
        try {
            var parsed = new URL(url, window.location.href);

            return /^\/rest\/basket\/[^/]+\/checkout\/?$/i.test(
                parsed.pathname
            );
        } catch (error) {
            return /\/rest\/basket\/[^/]+\/checkout(?:[?#]|$)/i.test(
                String(url || "")
            );
        }
    }

    function getTurnstileToken() {
        var token = currentToken;

        if (
            (!token || typeof token !== "string") &&
            required &&
            window.turnstile
        ) {
            try {
                if (widgetId !== null) {
                    token = window.turnstile.getResponse(widgetId);
                }

                if (!token) {
                    token = window.turnstile.getResponse();
                }
            } catch (error) {
                console.warn(
                    "Turnstile token retrieval failed:",
                    error
                );
            }
        }

        return (
            typeof token === "string" && token.length > 0
                ? token
                : null
        );
    }

    function sendPendingCheckout(token) {
        if (!pendingCheckout || !token) return;

        var pending = pendingCheckout;
        pendingCheckout = null;
        currentToken = null;

        try {
            pending.xhr.setRequestHeader(
                "X-Turnstile-Token",
                token
            );

            console.log(
                "Turnstile: token attached to queued checkout.",
                {
                    tokenPresent: true,
                    tokenLength: token.length
                }
            );

            originalSend.call(pending.xhr, pending.body);
        } catch (error) {
            console.error(
                "Queued checkout submission failed:",
                error
            );

            showMessage(
                "Unable to submit checkout. Please try again."
            );
        }
    }

    window.__checkoutTurnstileReady = function () {
        ensureWidget();
    };

    window.__checkoutTurnstileSuccess = function (token) {
        if (typeof token !== "string" || token.length === 0) {
            currentToken = null;

            showMessage(
                "Verification failed. Please try again."
            );

            return;
        }

        currentToken = token;

        console.log("Turnstile verification callback:", {
            tokenReceived: true,
            tokenLength: token.length
        });

        hideMessage();

        if (pendingCheckout) {
            sendPendingCheckout(token);
        }

        tokenWaiters.splice(0).forEach(function (resolve) {
            resolve(token);
        });
    };

    window.__checkoutTurnstileExpired = function () {
        currentToken = null;

        showMessage(
            "Verification expired. Please complete the security check again."
        );
    };

    window.__checkoutTurnstileError = function () {
        currentToken = null;

        showMessage(
            "Security verification could not load. Please try again."
        );
    };

    function ensureWidget() {
        var oldContainer = document.getElementById(
            "turnstile-checkout-container"
        );

        if (!isOrderSummary()) {
            if (oldContainer) {
                if (window.turnstile && widgetId !== null) {
                    try {
                        window.turnstile.remove(widgetId);
                    } catch (error) {
                        console.warn(
                            "Turnstile removal warning:",
                            error
                        );
                    }
                }

                oldContainer.remove();
            }

            widgetContainer = null;
            widgetId = null;
            currentToken = null;
            pendingCheckout = null;
            required = false;

            return;
        }

        // Automatically display CAPTCHA on the Order Summary page.
        required = true;

        // Find the checkout button or create an insertion point.
        var button = document.querySelector("#checkoutButton");

        if (!button) {
            var target = document.querySelector("app-purchase-basket") ||
                         document.querySelector("main");

            if (!target) return;

            button = document.createElement("div");
            button.id = "turnstile-insertion-point";
            target.appendChild(button);
        }

        if (
            widgetContainer &&
            !document.contains(widgetContainer)
        ) {
            widgetContainer = null;
            widgetId = null;
            currentToken = null;
        }

        if (
            widgetContainer &&
            document.contains(widgetContainer)
        ) {
            if (
                widgetContainer.parentNode !== button.parentNode ||
                widgetContainer.nextSibling !== button
            ) {
                button.parentNode.insertBefore(
                    widgetContainer,
                    button
                );
            }

            return;
        }

        var container = document.createElement("div");
        container.id = "turnstile-checkout-container";
        container.style.margin = "16px 0";
        container.style.padding = "12px";
        container.style.border = "1px solid #dddddd";
        container.style.borderRadius = "6px";
        container.style.background = "#ffffff";

        // Prevent the white background from stretching across the checkout
        container.style.display = "inline-block";
        container.style.width = "fit-content";
        container.style.maxWidth = "100%";
        container.style.boxSizing = "border-box";

        var widget = document.createElement("div");
        widget.id = "turnstile-widget";

        var message = document.createElement("div");
        message.id = "turnstile-message";
        message.style.display = "none";
        message.style.color = "#b00020";
        message.style.fontSize = "13px";
        message.style.marginTop = "8px";

        container.appendChild(widget);
        container.appendChild(message);

        button.parentNode.insertBefore(container, button);
        widgetContainer = container;

        try {
            widgetId = window.turnstile.render(widget, {
                sitekey: siteKey,
                callback: window.__checkoutTurnstileSuccess,
                "expired-callback": window.__checkoutTurnstileExpired,
                "error-callback": window.__checkoutTurnstileError,
                theme: "light",
                size: "normal"
            });
        } catch (error) {
            showMessage(
                "Unable to display security verification."
            );

            console.error(
                "Turnstile render error:",
                error
            );
        }
    }

    window.__ensureCheckoutTurnstile = ensureWidget;

    window.addEventListener("hashchange", ensureWidget);
    window.addEventListener("popstate", ensureWidget);

    var originalPushState = history.pushState;

    history.pushState = function () {
        var result = originalPushState.apply(this, arguments);
        setTimeout(ensureWidget, 0);
        return result;
    };

    var originalReplaceState = history.replaceState;

    history.replaceState = function () {
        var result = originalReplaceState.apply(this, arguments);
        setTimeout(ensureWidget, 0);
        return result;
    };

    var observer = new MutationObserver(function () {
        ensureWidget();
    });

    function startObserver() {
        if (!document.body) {
            setTimeout(startObserver, 50);
            return;
        }

        observer.observe(document.body, {
            childList: true,
            subtree: true
        });

        ensureWidget();
    }

    function askForCaptcha() {
        required = true;
        ensureWidget();
        showMessage("Please complete the security check above to continue.");
    }

    function withToken(input, init, token) {
        var headers = new Headers(input instanceof Request ? input.headers : undefined);

        if (init && init.headers) {
            new Headers(init.headers).forEach(function (value, key) {
                headers.set(key, value);
            });
        }

        headers.set("X-Turnstile-Token", token);

        return Object.assign({}, init || {}, { headers: headers });
    }

    // XHR interception retained for applications using XMLHttpRequest.
    XMLHttpRequest.prototype.open = function (method, url) {
        xhrRequests.set(this, {
            method: String(method || "").toUpperCase(),
            url: String(url || "")
        });

        return originalOpen.apply(this, arguments);
    };

    XMLHttpRequest.prototype.send = function (body) {
        var xhr = this;
        var request = xhrRequests.get(xhr);

        var isCheckout = Boolean(
            request &&
            request.method === "POST" &&
            isCheckoutUrl(request.url)
        );

        if (!isCheckout) {
            return originalSend.apply(xhr, arguments);
        }

        if (!required) {
            xhr.addEventListener("load", function () {
                if (xhr.status === 403 && /captcha_required/.test(xhr.responseText)) {
                    askForCaptcha();
                }
            });

            return originalSend.apply(xhr, arguments);
        }

        console.log("Turnstile: XHR checkout detected.", {
            method: request.method,
            url: request.url
        });

        var token = getTurnstileToken();

        if (token) {
            currentToken = null;

            xhr.setRequestHeader(
                "X-Turnstile-Token",
                token
            );

            console.log(
                "Turnstile: XHR checkout header attached.",
                { tokenLength: token.length }
            );

            return originalSend.call(xhr, body);
        }

        if (pendingCheckout) {
            showMessage(
                "A checkout verification is already in progress."
            );

            return;
        }

        pendingCheckout = {
            xhr: xhr,
            body: body
        };

        showMessage(
            "Please complete the security check above to continue."
        );

        return;
    };

    // IMPORTANT:
    // Juice Shop uses fetch() for its final checkout request.
    // Attach the token to that request before it reaches the proxy.
    (function installFetchInterceptor() {
        if (window.__checkoutFetchInterceptorInstalled) {
            return;
        }

        window.__checkoutFetchInterceptorInstalled = true;

        var originalFetch = window.fetch;

        window.fetch = function (input, init) {
            var requestUrl;
            var requestMethod;

            try {
                requestUrl = input instanceof Request
                    ? input.url
                    : String(input);

                requestMethod = (
                    init && init.method
                        ? init.method
                        : (
                            input instanceof Request
                                ? input.method
                                : "GET"
                        )
                ).toUpperCase();
            } catch (error) {
                return originalFetch.apply(this, arguments);
            }

            if (
                requestMethod !== "POST" ||
                !isCheckoutUrl(requestUrl)
            ) {
                return originalFetch.apply(this, arguments);
            }

            console.log(
                "Turnstile: fetch checkout request detected.",
                {
                    method: requestMethod,
                    url: requestUrl
                }
            );

            var self = this;
            // a Request body can only be read once, keep a copy for the resend
            var retry = input instanceof Request ? input.clone() : input;
            var token = getTurnstileToken();

            var first = token
                ? originalFetch.call(this, input, withToken(input, init, token))
                : originalFetch.apply(this, arguments);

            return first.then(function (response) {
                if (response.status !== 403) return response;

                return response.clone().json().then(function (data) {
                    if (!data || !data.captcha_required) return response;

                    askForCaptcha();

                    return new Promise(function (resolve) {
                        tokenWaiters.push(resolve);
                    }).then(function (token) {
                        currentToken = null;
                        return originalFetch.call(self, retry, withToken(retry, init, token));
                    });
                }, function () {
                    return response;
                });
            });
        };
    })();

    if (document.readyState === "loading") {
        document.addEventListener(
            "DOMContentLoaded",
            startObserver
        );
    } else {
        startObserver();
    }
})();
</script>
"""

MOUSE_HTML = r"""
<script>
//To read mouse movements in client

class MouseReader{
    //Reading stuff
    #buffer = [];
    #curPos = {
        rawx: -1,
        rawy: -1,
        scrollX: -1,
        scrollY: -1,
        x: -1.0,
        y: -1.0,
        t: Date.now()
    };
    #lastTime = -1;
    #watcherID;

    //Config stuff
    #tickRate;
    #readDelay;
    scrollObj = document.getElementsByClassName("mat-drawer-content mat-sidenav-content")[0] //This is the scroll element for seemingly eveything

    //All times are in seconds
    //Tick : How often mouse position is read
    //readDelay: Additional delay before reading the 1st value. Total delay = tick + readDelay
    constructor(tick = 1, readDelay=0.005){
        this.setTickRate(tick);
        this.#readDelay = this.toMilSec(readDelay);
    }

    //Handles POSTing payload to endpoint
    //Returns true if successful, false otherwise
    async #Upload(payload, endpoint){
        try{
            const resp = await fetch(endpoint, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify(payload)
            });

            if(!resp.ok){
                throw new Error("Status: ${resp.status}");
            }

            const res = await resp.json();

            //do smtg with the response (like pass or fail)

            console.log('Done!',res)

            return true
        } catch (error) {
            console.error('Err:',error)

            return false
        }
    }

    //Update current position
    #Read = (mouseEvent) => {
        this.#curPos = {
            rawx: mouseEvent.pageX,
            rawy: mouseEvent.pageY,
            scrollX: this.scrollObj.scrollLeft,
            scrollY: this.scrollObj.scrollTop,
            x: mouseEvent.pageX + this.scrollObj.scrollLeft,
            y: mouseEvent.pageY + this.scrollObj.scrollTop,
            t: Date.now()
        }
        if(this.#tickRate == 0) this.#buffer.push({...this.#curPos});
    }

    //Push current position to buffer
    #writeBuffer = () => {
        //Since the mouse movement triggers an event and not polling, need to check if mouse hasn't moved, i.e. curPost.time == lastTime
        //to update the new time
        if(this.#lastTime == this.#curPos.t){
            this.#curPos.t = Date.now();
        }
        this.#buffer.push({...this.#curPos});
        this.#lastTime = this.#curPos.t;
    }

    //Start recording
    startRead(){
        window.addEventListener("mousemove", this.#Read, {passive: true});
        if(this.#tickRate == 0) return;

        // Wait a bit more than the tick rate for curPos to have the new value
        setTimeout(() => {
            this.#watcherID = setInterval(this.#writeBuffer, this.#tickRate)
        }, this.#tickRate + this.#readDelay)
    }

    //Stop recording and clear buffer
    stopRead(){
        window.removeEventListener("mousemove", this.#Read, {passive: true})
        clearInterval(this.#watcherID)
        this.resetRead()
    }

    //Post current buffer to endpoint
    async PostTrack(endpoint){
        if(this.#buffer.length > 0){
            let succ = await this.#Upload(this.getPayload(), endpoint);
            this.resetRead();

            console.log(succ);

            return succ;
        } else {
            console.log("Buffer is empty!");

            return false;
        }
    }

    //Post current buffer and stop recording
    async PostNStop(endpoint){
        await this.PostTrack(endpoint);
        this.stopRead();
    }

    //Post current buffer and restart recording
    async PostNRestart(endpoint){
        await this.PostNStop(endpoint);
        this.startRead();
    }

    //Clear buffer
    resetRead(){
        this.#buffer = [];
    }

    getBuffer(){
        return this.#buffer;
    }

    //Get the payload that will be sent
    getPayload(){
        return {
            width: window.innerWidth,
            height: window.innerHeight,
            points: this.#buffer
        };
    }

    toMilSec(secs){
        return secs*1000
    }

    fromMilSecs(msecs){
        return msecs/1000;
    }

    setTickRate(tick){
        this.#tickRate = tick*1000;
    }

    getTickRate(tick){
        return fromMilSecs(this.#tickRate);
    }

    getCurPos(){
        return this.#curPos;
    }
}

// wait for Angular to render the scroll pane MouseReader reads
(function () {
    var wait = setInterval(function () {
        if (!document.querySelector(".mat-sidenav-content")) return;
        clearInterval(wait);
        var reader = new MouseReader(0);
        reader.startRead();
        setInterval(function () { reader.PostTrack("/proxy/mouse"); }, 2000);
    }, 200);
})();
</script>
"""


async def forward(request, body):
    try:
        headers = copy_headers(request.headers)
        headers["Accept-Encoding"] = "identity"

        async with request.app["client"].request(
            request.method,
            config.UPSTREAM + request.path_qs,
            headers=headers,
            data=body or None,
            allow_redirects=False,
        ) as upstream_response:

            response_body = await upstream_response.read()

            response_headers = copy_headers(
                upstream_response.headers
            )

            content_type = response_headers.get(
                "Content-Type", ""
            )

            if (
                request.method == "GET"
                and "text/html" in content_type.lower()
            ):
                try:
                    page = response_body.decode("utf-8")

                    script = MOUSE_HTML

                    if config.CAPTCHA and config.TURNSTILE_SITE_KEY:
                        script = (
                            '<script src="https://challenges.cloudflare.com/'
                            'turnstile/v0/api.js?render=explicit&onload='
                            '__checkoutTurnstileReady" async defer></script>'
                            + INJECTED_HTML.replace(
                                "__SITE_KEY__",
                                html.escape(
                                    config.TURNSTILE_SITE_KEY,
                                    quote=True,
                                ),
                            )
                            + script
                        )

                    closing_body = page.lower().rfind("</body>")

                    if closing_body != -1:
                        page = (
                            page[:closing_body]
                            + script
                            + page[closing_body:]
                        )

                        response_body = page.encode("utf-8")

                except (UnicodeDecodeError, LookupError) as error:
                    print(
                        "HTML injection skipped:",
                        type(error).__name__,
                    )

            return web.Response(
                status=upstream_response.status,
                body=response_body,
                headers=response_headers,
            )

    except aiohttp.ClientError as error:
        print(
            "Upstream connection error:",
            type(error).__name__,
        )

        return web.json_response(
            {"error": "Juice Shop is unreachable"},
            status=502,
        )


async def pipe(source, target):
    async for message in source:
        if message.type == aiohttp.WSMsgType.TEXT:
            await target.send_str(message.data)

        elif message.type == aiohttp.WSMsgType.BINARY:
            await target.send_bytes(message.data)


async def forward_websocket(request):
    browser = web.WebSocketResponse()
    await browser.prepare(request)

    url = (
        config.UPSTREAM.replace("http", "ws", 1)
        + request.path_qs
    )

    async with request.app["client"].ws_connect(url) as server:
        tasks = [
            asyncio.create_task(pipe(browser, server)),
            asyncio.create_task(pipe(server, browser)),
        ]

        await asyncio.wait(
            tasks,
            return_when=asyncio.FIRST_COMPLETED,
        )

        for task in tasks:
            task.cancel()

    return browser


def is_protected_write(request):
    return (
        request.method.upper()
        in ("POST", "PUT", "PATCH", "DELETE")
        and request.path.startswith(("/api/", "/rest/"))
    )


async def handle(request):
    if request.headers.get("Upgrade", "").lower() == "websocket":
        return await forward_websocket(request)

    received_at = datetime.now(timezone.utc).isoformat()
    arrival_seq = next(request.app["arrival_counter"])

    start = time.perf_counter()
    session = session_id(request)

    score = (
        scoring.bot_score(session)
        if config.SCORING
        else 0.0
    )

    rate_key = f"ip-{request.remote or 'unknown'}"
    try:
        request_id = str(uuid.UUID(request.headers.get("X-Request-ID", "")))
    except (ValueError, AttributeError):
        request_id = str(uuid.uuid4())
    decision = None
    captcha_header_present = bool(request.headers.get("X-Turnstile-Token", ""))
    captcha_verified = ""
    if config.RATE_LIMIT and request.path.startswith(("/api/", "/rest/")):
        decision = ip_limiter.check(rate_key, score)
    if decision is not None and not decision.allowed:
        action = "rate_limited" if decision.reason == "exhausted" else "limiter_capacity"
        resp = web.json_response(
            {"error": "Too many requests" if decision.reason == "exhausted"
             else "Rate limiter capacity reached", "retry_after": decision.retry_after},
            status=429 if decision.reason == "exhausted" else 503,
            headers={"Retry-After": str(decision.retry_after), "Cache-Control": "no-store"},
        )
    else:
        body = await request.read()
        action = "forwarded"

        # Verify checkout CAPTCHA before bot-score blocking.
        if (
            config.CAPTCHA
            and checkout_guard.is_checkout(request)
            and (config.CAPTCHA_ALWAYS or score >= config.CAPTCHA_AT)
            # scores this high get blocked below, no point asking for a CAPTCHA first
            and not (config.BLOCK and score >= config.BLOCK_AT)
        ):
            token = request.headers.get(
                "X-Turnstile-Token",
                "",
            )

            print(
                "Checkout CAPTCHA received:",
                "token present" if token else "token missing",
            )

            captcha_verified = await captcha.verify_turnstile(token)

            print(
                "Checkout CAPTCHA verification:",
                "passed" if captcha_verified else "failed",
            )

            if not captcha_verified:
                resp = web.json_response(
                    {"error": "Invalid or missing CAPTCHA token", "captcha_required": True},
                    status=403,
                )

                # a missing token is the challenge being issued, only a bad one counts against the session
                action = "captcha_failed" if token else "captcha_required"

            else:
                limiter.reset(session)

                if (
                    config.RATE_LIMIT
                    and request.path.startswith(("/api/", "/rest/"))
                ):
                    if await limiter.wait(session, score):
                        action = "delayed"

                if config.CHECKOUT_GUARD:
                    resp, guard_action = await checkout_guard.checkout(
                        request,
                        body,
                        forward,
                    )

                    if guard_action != "forwarded":
                        action = guard_action
                    else:
                        action = "captcha_passed"

                else:
                    resp = await forward(request, body)
                    action = "captcha_passed"

        elif (
            config.BLOCK
            and score >= config.BLOCK_AT
            and is_protected_write(request)
        ):
            resp = web.json_response(
                {
                    "error": "Request blocked due to suspicious activity"
                },
                status=403,
            )

            action = "blocked"

        else:
            if (
                config.RATE_LIMIT
                and request.path.startswith(("/api/", "/rest/"))
            ):
                if await limiter.wait(session, score):
                    action = "delayed"

            if (
                config.CHECKOUT_GUARD
                and checkout_guard.is_checkout(request)
            ):
                resp, guard_action = await checkout_guard.checkout(
                    request,
                    body,
                    forward,
                )

                if guard_action != "forwarded":
                    action = guard_action

            else:
                resp = await forward(request, body)

    event = {
        "time": datetime.now(timezone.utc).isoformat(),
        "session": session,
        "method": request.method,
        "path": request.path_qs,
        "status": resp.status,
        "ms": round(
            (time.perf_counter() - start) * 1000,
            2,
        ),
        "score": score,
        "action": action,
        "captcha_header_present": captcha_header_present,
        "captcha_verified": captcha_verified,
        "received_at": received_at,
        "arrival_seq": arrival_seq,
    }

    resp.headers["X-Request-ID"] = request_id
    event.update({
        "request_id": request_id, "run_id": config.EVIDENCE_RUN_ID, "rate_limit_key": rate_key,
        "rate_limit_enabled": int(config.RATE_LIMIT), "adaptive_enabled": int(config.RL_ADAPTIVE),
        "captcha_enabled": int(config.CAPTCHA), "scoring_enabled": int(config.SCORING),
        "block_enabled": int(config.BLOCK), "checkout_guard_enabled": int(config.CHECKOUT_GUARD),
        "rate_limit_checked": int(decision is not None),
        "rate_limit_allowed": "" if decision is None else int(decision.allowed),
        "rate_limit_reason": "" if decision is None else decision.reason,
        "effective_rate": "" if decision is None else decision.rate,
        "tokens_remaining": "" if decision is None else decision.remaining,
        "retry_after": "" if decision is None else decision.retry_after,
        "rate": config.RATE, "burst": config.BURST, "captcha_always": int(config.CAPTCHA_ALWAYS),
    })
    request.app["log"].writerow({**event, "path": request.path})
    scoring.on_request(event)

    print(
        "Request result:",
        request.method,
        request.path,
        resp.status,
        "score=",
        score,
        "action=",
        action,
        "captcha_header=",
        captcha_header_present,
        "captcha_verified=",
        captcha_verified,
    )

    return resp


async def setup(app):
    app["arrival_counter"] = count(1)
    config.LOG_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    log_path = config.LOG_DIR / (
        f"{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}_{uuid.uuid4().hex[:8]}.csv"
    )

    log_file = open(
        log_path,
        "w",
        newline="",
        encoding="utf-8",
        buffering=1,
    )

    app["log"] = csv.DictWriter(
        log_file,
        LOG_FIELDS,
    )

    app["log"].writeheader()

    app["client"] = aiohttp.ClientSession(
        auto_decompress=False,
    )

    print(
        f"Proxying :{config.PORT} -> {config.UPSTREAM}, "
        f"logging to {log_path}"
    )

    if config.CAPTCHA:
        if not config.TURNSTILE_SITE_KEY:
            print(
                "WARNING: Turnstile site key is not configured"
            )

        if not config.TURNSTILE_SECRET_KEY:
            print(
                "WARNING: Turnstile secret key is not configured"
            )

    yield

    await app["client"].close()
    log_file.close()


def main():
    app = web.Application(
        client_max_size=10 * 1024 * 1024,
    )

    app.cleanup_ctx.append(setup)
    app.cleanup_ctx.append(mouse.setup)

    app.router.add_post(mouse.URL, mouse.collect)
    app.router.add_route(
        "*",
        "/{tail:.*}",
        handle,
    )

    web.run_app(
        app,
        port=config.PORT,
        print=None,
    )


if __name__ == "__main__":
    main()
