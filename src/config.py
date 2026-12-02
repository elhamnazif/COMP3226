import os
from pathlib import Path


def flag(name):
    return os.environ.get(name, "1") == "1"


UPSTREAM = os.environ.get("UPSTREAM", "http://127.0.0.1:3000")
PORT = int(os.environ.get("PORT", "8080"))
LOG_DIR = Path(os.environ.get("LOG_DIR", Path(__file__).parents[1] / "results" / "raw" / "proxy"))

# set to 0 to switch a part off for the ablation runs
SCORING = flag("SCORING")
RATE_LIMIT = flag("RATE_LIMIT")
CAPTCHA = flag("CAPTCHA")
BLOCK = flag("BLOCK")
CHECKOUT_GUARD = flag("CHECKOUT_GUARD")

RATE = 5.0  # API requests per second allowed at score 0
MIN_RATE = 0.5
BURST = 20
CAPTCHA_AT = 0.7
BLOCK_AT = 0.9

CAPTCHA_AT = 0.7
BLOCK_AT = 0.9

TURNSTILE_SITE_KEY = os.environ.get("TURNSTILE_SITE_KEY", "0x4AAAAAAGT47T4WytZhNgGO")
TURNSTILE_SECRET_KEY = os.environ.get("TURNSTILE_SECRET_KEY", "0x4AAAAAAGT47X2EMU9yNngFUocLzYT6pus")
