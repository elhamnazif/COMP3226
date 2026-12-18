import os
from pathlib import Path


def flag(name):
    return os.environ.get(name, "1") == "1"


UPSTREAM = os.environ.get("UPSTREAM", "http://127.0.0.1:3000")
PORT = int(os.environ.get("PORT", "8080"))
LOG_DIR = Path(os.environ.get("LOG_DIR", Path(__file__).parents[1] / "evaluation" / "results" / "raw" / "proxy"))
MOUSE_DIR = Path(os.environ.get("MOUSE_DIR", Path(__file__).parents[1] / "evaluation" / "results" / "raw" / "mouse"))

# set to 0 to switch a part off for the ablation runs
SCORING = flag("SCORING")
RATE_LIMIT = flag("RATE_LIMIT")
CAPTCHA = flag("CAPTCHA")
BLOCK = flag("BLOCK")
CHECKOUT_GUARD = flag("CHECKOUT_GUARD")

TURNSTILE_SITE_KEY = os.environ.get("TURNSTILE_SITE_KEY", "")
TURNSTILE_SECRET_KEY = os.environ.get("TURNSTILE_SECRET_KEY", "")

RATE = float(os.environ.get("RATE", "5"))  # tokens/second at score 0
MIN_RATE = float(os.environ.get("MIN_RATE", "0.5"))
BURST = int(os.environ.get("BURST", "20"))
CAPTCHA_AT = float(os.environ.get("CAPTCHA_AT", "0.7"))
BLOCK_AT = 0.9

# Added IP admission budget. Main's session limiter remains separate.
# off by default, every client behind the same IP shares this bucket so one bot's score would slow them all
RL_ADAPTIVE = os.environ.get("RL_ADAPTIVE", "0") == "1"
RL_IDLE_TTL = float(os.environ.get("RL_IDLE_TTL", "600"))
RL_MAX_KEYS = int(os.environ.get("RL_MAX_KEYS", "10000"))
EVIDENCE_RUN_ID = os.environ.get("EVIDENCE_RUN_ID", "interactive")
# Evaluation-only switch. Default False preserves main's score-triggered CAPTCHA.
CAPTCHA_ALWAYS = os.environ.get("CAPTCHA_ALWAYS", "0") == "1"
