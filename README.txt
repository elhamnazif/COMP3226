COMP3226 - Bot or Not: Behavioural Bot Detection and Adaptive Rate Limiting
Against Checkout Scalping

Group: Yong You Shen, Jiyou Won, Goh Weng Xuan, Muhammad Elham Nazif

Run all commands below from the repo root.

Project layout

Third-party code:
  OWASP Juice Shop v20.3.0  The target, run unmodified from the official
                            Docker image (bkimminich/juice-shop:v20.3.0)

Our code and data:
  docker-compose.yml        Starts Juice Shop with a healthcheck
  target/                   Testbed scripts (precondition check and reset)
  src/                      Defensive middleware (not written yet)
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

Stop Juice Shop:

  docker compose down

Target URL: http://127.0.0.1:3000 (unprotected baseline, direct to Juice Shop).

Bots (evaluation/bots/)

Every bot takes --base-url (default http://127.0.0.1:3000, the unprotected
baseline) so the same script can target the defensive proxy later. Output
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
