import argparse
import json
import secrets
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib import error, parse, request

DEFAULT_BASE_URL = "http://127.0.0.1:3000"
REPO_ROOT = Path(__file__).resolve().parents[2]
RESULTS_ROOT = REPO_ROOT / "evaluation" / "results" / "raw"

# stops UnicodeEncodeError on Windows when printing names like "LEGO™"
# https://stackoverflow.com/a/52372390
for stream in (sys.stdout, sys.stderr):
    stream.reconfigure(encoding="utf-8", errors="replace")


def local_base_url(value):
    if parse.urlsplit(value).hostname not in ("127.0.0.1", "localhost"):
        raise argparse.ArgumentTypeError("only localhost targets allowed")
    return value.rstrip("/")


def add_base_url_argument(parser):
    parser.add_argument("--base-url", type=local_base_url, default=DEFAULT_BASE_URL)


def result_dir(bot_name):
    folder = RESULTS_ROOT / bot_name
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def result_file(bot_name, suffix=".csv"):
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return result_dir(bot_name) / f"{stamp}{suffix}"


def register_account(base_url, prefix="bot"):
    email = f"{prefix}-{secrets.token_hex(6)}@example.com"
    password = "Test-" + secrets.token_hex(12) + "!"
    body = json.dumps({"email": email, "password": password, "passwordRepeat": password,
                       "securityQuestion": {"id": 1}, "securityAnswer": secrets.token_hex(4)})
    req = request.Request(f"{base_url}/api/Users", data=body.encode(), method="POST",
                          headers={"Content-Type": "application/json"})
    try:
        with request.urlopen(req, timeout=15):
            pass
    except error.URLError as exc:
        raise RuntimeError(f"Couldn't register {email}: {exc}") from exc
    return email, password
