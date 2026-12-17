COMP3226 - Bot or Not: Behavioural Bot Detection and Adaptive Rate Limiting
Against Checkout Scalping

Group: Yong You Shen, Jiyou Won, Goh Weng Xuan, Muhammad Elham Nazif

Run all commands below from the repo root.

Project layout

Third-party code:
  OWASP Juice Shop v20.3.0  The target, run unmodified from the official
                            Docker image (bkimminich/juice-shop:v20.3.0)

Our code and data:
  docker-compose.yml        Starts Juice Shop and the proxy
  target/                   Testbed scripts (precondition check and reset)
  src/                      Defensive middleware (reverse proxy)
  detection/                Mouse model training
  evaluation/bots/          Attack and workload bots
  results/raw/<bot>/        Raw bot output, one timestamped file/folder per run
  pyproject.toml, uv.lock   Python dependencies (requirements.txt is exported
                            from uv.lock)

Setup

Requires Docker Desktop (Compose v2) and uv (https://docs.astral.sh/uv/).
uv installs Python 3.11+ automatically.

  uv sync
  uv run python -m playwright install chromium

uv sync creates .venv from uv.lock. The Playwright command downloads Chromium
once for the browser bots.

Without uv:

  pip install -r requirements.txt

Testbed

Start Juice Shop and wait until it is healthy (first run pulls the image):

  docker compose up -d --wait

Check preconditions (Juice Shop v20.3.0, product 42 stock = 1):

  uv run python target/check_testbed.py

Reset between trials. Juice Shop re-seeds its DB on every start, wiping
accounts, baskets, and orders and restoring stock:

  uv run python target/reset.py

Stop everything:

  docker compose down

  http://127.0.0.1:3000   Juice Shop directly (unprotected baseline)
  http://127.0.0.1:8080   Juice Shop behind our proxy

Proxy (src/)

proxy.py forwards everything to Juice Shop and logs each request to
results/raw/proxy/<start time>.csv. On top of that:

  checkout_guard.py  one checkout per basket at a time, and re-checks stock
                     before a checkout goes through
  limiter.py         token bucket per session, slower for higher bot scores
  captcha.py         checks Cloudflare Turnstile tokens. Checkouts scoring
                     0.7+ get a challenge; passing it resets the rate limit.
                     Writes scoring 0.9+ are blocked
  scoring.py         bot_score() is the highest of the rule score,
                     telemetry.py and mouse_model.py
  config.py          thresholds and rates
  mouse.py           receives mouse positions from every page (MouseReader
                     in proxy.py) and saves them to results/raw/mouse/
  telemetry.py       scores 0.8 for sessions that shop while barely moving
                     the mouse (API-only bots, plain Playwright clicks)
  mouse_model.py     scores each session's mouse movements with the Random
                     Forest in src/models/

Parts can be switched off for the ablation runs, e.g.

  RATE_LIMIT=0 CAPTCHA=0 docker compose up -d --wait

(flags: SCORING, RATE_LIMIT, CAPTCHA, BLOCK, CHECKOUT_GUARD, all on by default)

To run it outside Docker against Juice Shop on :3000:

  uv run python src/proxy.py

Mouse model (detection/)

Random Forest trained on the Iliou et al. (2021) Web Bot Detection Dataset
(https://m4d.iti.gr/web-bot-detection-dataset/, CC BY-NC-SA) plus our Juice
Shop sessions: humans in results/raw/mouse/human/, bots from mouse_bot runs.
The dataset isn't in the repo; the first command downloads it to data/.

  uv run python detection/download_data.py
  uv run python detection/train_mouse.py

This saves src/models/mouse_rf.joblib and the cross-validation scores in
results/mouse_model.json. Features are in src/mouse_features.py.

Graphs from those scores go in results/figures/:

  uv run --with matplotlib python detection/plot_mouse.py

Request model graphs come from a leave-one-run-out test of the request RF
without the 3 features the proxy always sends as 0:

  uv run python detection/eval_request.py
  uv run --with matplotlib python detection/plot_request.py

To check what the saved and retrained request RF would score live, this
replays logged human and mouse_bot proxy sessions through the proxy's scoring
code and saves results/request_replay.json:

  uv run python detection/replay_request.py

Checkout comparison

Runs each bot that places orders 3 times against Juice Shop directly and 3
times through the proxy, resetting before every run. Orders are counted with
Juice Shop's accountant account. Results go in results/checkout_comparison.csv.
Takes about 20 minutes with the stack up:

  uv run python evaluation/compare_checkout.py
  uv run --with matplotlib python evaluation/plot_checkout.py

Bots (evaluation/bots/)

Every bot takes --base-url (default http://127.0.0.1:3000, the unprotected
baseline). Use --base-url http://127.0.0.1:8080 to go through the proxy. Output
goes to results/raw/<bot>/. Bots that need accounts register fresh throwaway
ones, so they run unattended after a reset.

  uv run python evaluation/bots/<bot>.py [--base-url URL] [--help]

  rapid_cart_bot.py (Weng Xuan)
    40 rapid add/update/delete basket calls, no throttling.

  same_account_checkout_replay_bot.py (Weng Xuan)
    3 concurrent checkouts of one basket (missing idempotency).
    Pass --yes to skip the confirmation prompt.

  multi_session_scalping_bot.py (Weng Xuan)
    3 accounts race for product 42 with stock 1 (TOCTOU oversell).
    Requires a fresh reset first (stock must be 1).

  direct_api_purchase_bot.py (Jiyou)
    Sequential purchases through the API only, no browser.

  checkout_abandonment_bot.py (Jiyou)
    Browser fills a basket, enters checkout, then abandons.
    Pass --headless to hide the browser.

  high_frequency_targeting_bot.py (You Shen)
    Browser adds every in-stock product and checks out.

  scrape_stock.py (You Shen)
    Saves stock and product pages for reservation_cycling_bot.py.

  reservation_cycling_bot.py (You Shen)
    Cycles throwaway accounts to hold all limited-stock items.
    Run scrape_stock.py first.

  mouse_bot/mouse_bot.mjs (Elham)
    Browser shops through the proxy so its mouse data gets recorded. Node,
    because HumanJS is a JavaScript library. Needs Node 20+:

      cd evaluation/bots/mouse_bot
      npm ci
      npx playwright install chromium
      node mouse_bot.mjs --mode humanjs --runs 4

    --mode teleport (plain Playwright clicks), straight (straight lines at
    a steady speed) or humanjs (curved, human-like paths, cycling through
    HumanJS's four personalities). Sessions used are saved to
    results/raw/mouse_bot/ so train_mouse.py can label them.

Helper modules (not run directly):
  juice_shop_functions.py, parse_qty.py, testbed.py

Offline unit tests (no target needed):

  cd evaluation/bots && uv run python -m unittest test_direct_api_purchase_bot

Existing results (results/raw/)

Timestamps like YYYYMMDDTHHMMSS are local time (MYT); a trailing Z is UTC.

rapid_cart/20261104T130005_v1.csv - first version (no product_id column)
rapid_cart/20261104T133800.csv - mid-term Table 2
rapid_cart/20261126T141539.csv - re-run, 26 Nov (Juice Shop on port 3001)
same_account_checkout_replay/20261104T142904.csv - mid-term Table 2
same_account_checkout_replay/20261126T141800.csv - re-run, 26 Nov
multi_session_scalping/20261104T131746_add_only.csv - add-to-basket stage only
multi_session_scalping/20261104T135131.csv - mid-term Table 2
multi_session_scalping/20261126T142218.csv - re-run, 26 Nov
checkout_abandonment/attempts-20261124T*.csv - 3 runs, 24 Nov
direct_api_purchase/20261124T*Z/ - 2 runs, 24 Nov (1 and 10 orders)
mouse/20261209T040947Z.jsonl - mouse_bot runs used for training
mouse/human/ - group's manual shopping sessions used for training
mouse_live_test/ - mouse_bot runs through the proxy with the model on, 12 Dec

MouseReader

Mouse movement reader has been appended to the additional <script\> that gets injected to juice-shop (The INJECTED_HTML in proxy.py)

To use:
```
const reader = new MouseReader();
reader.startRead();
```
to start recording mouse movements.

To end recording and POST the results to some API:
```
reader.PostNStop("http://localhost:8000");
```
POST sends a json with the following format:
```
{
    width: <Viewport width>,
    height: <Viewport height>,
    points: [{
        rawx: <Viewport x pos>,
        rawy: <Viewport y pos>,
        scrollX: <How far right has been scrolled>,
        scrollY: <How far down has been scrolled>,
        x: rawx + scrollX,
        y: rawy + scrollY,
        t: <time recording was taken>
    }]
}
```

MouseReader by default polls every 1 second. This can be changed on instantiation:
```
const reader = new MouseReader(tick=5); //Poll every 5 seconds
```

If scrolling is not properly recorded, it might be because the scroll pane is different. Currently it seems as though all pages share the same scroll object:
```
document.getElementsByClassName("mat-drawer-content mat-sidenav-content")[0]
```
but if it changes, set the 'scrollObj' property:
```
reader.scrollObj = <insert reference to obj>
```

Read more in INJECTED_HTML in proxy.py