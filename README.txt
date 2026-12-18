COMP3226 - Bot or Not: Behavioural Bot Detection and Adaptive Rate Limiting
Against Checkout Scalping

Group 4: Yong You Shen, Jiyou Won, Goh Weng Xuan, Muhammad Elham Nazif

Run all commands below from the repo root.

Project layout

Third-party code:
  OWASP Juice Shop v20.3.0  The target, run unmodified from the official
                            Docker image (bkimminich/juice-shop:v20.3.0)

Our code and data:
  docker-compose.yml        Starts Juice Shop and the proxy
  target/                   Testbed scripts (precondition check and reset)
  src/                      Defensive middleware (reverse proxy, prototype.py)
  detection/                Mouse and request model training and evaluation
  evaluation/bots/          Attack and workload bots
  evaluation/benchmark.py   Checkout comparison, with and without the proxy
  evaluation/results/       Results, figures and raw output (raw/<bot>/, one
                            timestamped file/folder per run)
  pyproject.toml, uv.lock   Python dependencies (requirements.txt is exported
                            from uv.lock)

Mapping to the brief's archive structure

  src/prototype.py         src/prototype.py (the proxy)
  src/config.py            src/config.py
  src/utils.py             no single file, helpers live in each defence
                           module (limiter.py, captcha.py, scoring.py, ...)
  target/testbed_app.py    none, the target is the official Juice Shop image.
                           target/ holds check_testbed.py and reset.py
  evaluation/benchmark.sh  evaluation/benchmark.py (Python, not shell)
  evaluation/evaluate.py   one script per result: detection/eval_request.py,
                           detection/train_mouse.py, detection/plot_*.py,
                           evaluation/plot_checkout.py
  evaluation/results/      evaluation/results/

Setup

Requires Docker Desktop (Compose v2) and uv (https://docs.astral.sh/uv/).
uv installs Python 3.11+ automatically.

  uv sync
  uv run python -m playwright install chromium

uv sync creates .venv from uv.lock. The Playwright command downloads Chromium
once for the browser bots.

Without uv:

  pip install -r requirements.txt

The CAPTCHA needs Cloudflare Turnstile keys in a .env file in the repo root
(ours aren't included). Cloudflare's test keys always pass and work on
localhost:

  TURNSTILE_SITE_KEY=1x00000000000000000000AA
  TURNSTILE_SECRET_KEY=1x0000000000000000000000000000000AA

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

prototype.py forwards everything to Juice Shop and logs each request to
evaluation/results/raw/proxy/<start time>.csv. On top of that:

  checkout_guard.py  one checkout per basket at a time, and re-checks stock
                     before a checkout goes through
  limiter.py         token bucket per session, slower for higher bot scores
  captcha.py         checks Cloudflare Turnstile tokens. Checkouts scoring
                     0.7+ get a challenge; passing it resets the rate limit.
                     Writes scoring 0.9+ are blocked
  scoring.py         bot_score() is the highest of the rule score, the
                     request RF, telemetry.py and mouse_model.py
  config.py          thresholds and rates
  mouse.py           receives mouse positions from every page (MouseReader
                     in prototype.py) and saves them to evaluation/results/raw/mouse/
  telemetry.py       scores 0.8 for sessions that shop while barely moving
                     the mouse (API-only bots, plain Playwright clicks)
  mouse_model.py     scores each session's mouse movements with the Random
                     Forest in src/models/

Parts can be switched off for the ablation runs, e.g.

  RATE_LIMIT=0 CAPTCHA=0 docker compose up -d --wait

(flags: SCORING, RATE_LIMIT, CAPTCHA, BLOCK, CHECKOUT_GUARD, all on by default)

To run it outside Docker against Juice Shop on :3000:

  uv run python src/prototype.py

Mouse model (detection/)

Random Forest trained on the Iliou et al. (2021) Web Bot Detection Dataset
(https://m4d.iti.gr/web-bot-detection-dataset/, CC BY-NC-SA) plus our Juice
Shop sessions: humans in evaluation/results/raw/mouse/human/, bots from mouse_bot runs.
The dataset isn't in the repo; the first command downloads it to data/.

  uv run python detection/download_data.py
  uv run python detection/train_mouse.py

This saves src/models/mouse_rf.joblib and the cross-validation scores in
evaluation/results/mouse_model.json. Features are in src/mouse_features.py.

Graphs from those scores go in evaluation/results/figures/:

  uv run --with matplotlib python detection/plot_mouse.py

The request RF (Weng Xuan) is trained on evaluation/bot_detector/datasets/
request_level/. This rebuilds the model the proxy loads,
evaluation/bot_detector/models/request_rf_production.joblib:

  uv run python evaluation/bot_detector/build_production_model.py

Request model graphs come from a leave-one-run-out test of the request RF
without the 3 features the proxy always sends as 0:

  uv run python detection/eval_request.py
  uv run --with matplotlib python detection/plot_request.py

To check what the saved and retrained request RF would score live, this
replays logged human and mouse_bot proxy sessions through the proxy's scoring
code and saves evaluation/results/request_replay.json:

  uv run python detection/replay_request.py

Checkout comparison

Runs each bot that places orders 3 times against Juice Shop directly and 3
times through the proxy, resetting before every run. Orders are counted with
Juice Shop's accountant account. Results go in evaluation/results/checkout_comparison.csv.
Takes about 20 minutes with the stack up:

  uv run python evaluation/benchmark.py
  uv run --with matplotlib python evaluation/plot_checkout.py

Rate limiting sweep (Jiyou, evaluation/rate_limit/)

Tries refill rates 1, 5 and 10 and bursts 5 and 20 against a read-only API
endpoint, normal and burst traffic, 5 repeats each, with the proxy's other
parts off. PowerShell, from the repo root with the stack up:

  powershell -ExecutionPolicy Bypass -File evaluation/rate_limit/run_api_sweep.ps1 -Python .venv/Scripts/python.exe

The run used in the report is in
evaluation/evidence/rate_limit/api_sweep_20261216T145321441Z.zip.
API_SWEEP_README.md summarises it.

CAPTCHA tests (Weng Xuan, evaluation/captcha/)

sweep_one.ps1 and test_adaptive_captcha.ps1 raise a session's score with
failed logins and then try to check out through the proxy. The Python scripts
build rq3_evidence_table.csv, sweep_2d_matrix.csv and the captcha_* figures
from the proxy logs in evaluation/results/raw/proxy/. They use paths from Weng Xuan's
laptop, so change PROXY_DIR / OUT / BASE at the top before running.

Bots (evaluation/bots/)

Every bot takes --base-url (default http://127.0.0.1:3000, the unprotected
baseline). Use --base-url http://127.0.0.1:8080 to go through the proxy. Output
goes to evaluation/results/raw/<bot>/. Bots that need accounts register fresh throwaway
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
    evaluation/results/raw/mouse_bot/ so train_mouse.py can label them.

Helper modules (not run directly):
  juice_shop_functions.py, parse_qty.py, testbed.py

Offline unit tests (no target needed):

  cd evaluation/bots && uv run python -m unittest test_direct_api_purchase_bot

Existing results (evaluation/results/raw/)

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
