import argparse
import csv
import json
import os
import subprocess
import sys
import time
import urllib.request
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BOTS_DIR = ROOT / "evaluation" / "bots"
OUT = ROOT / "evaluation" / "results" / "checkout_comparison.csv"
TARGETS = {"none": "http://127.0.0.1:3000", "proxy": "http://127.0.0.1:8080"}
PY = sys.executable

BOTS = {
    "direct_api_purchase": [PY, BOTS_DIR / "direct_api_purchase_bot.py", "--runs", "3", "--delay", "1"],
    "same_account_checkout_replay": [PY, BOTS_DIR / "same_account_checkout_replay_bot.py", "--yes"],
    "multi_session_scalping": [PY, BOTS_DIR / "multi_session_scalping_bot.py"],
    "browser_bot": [PY, BOTS_DIR / "captcha_playwright_demo_complete_v6.py", "--headless", "--hold", "0"],
    "mouse_bot_straight": ["node", BOTS_DIR / "mouse_bot" / "mouse_bot.mjs", "--mode", "straight", "--checkout", "--hold", "0"],
    "mouse_bot_humanjs": ["node", BOTS_DIR / "mouse_bot" / "mouse_bot.mjs", "--mode", "humanjs", "--checkout", "--hold", "0"],
}
PARTS = ["rule_score", "rf_score", "telemetry_score", "mouse_score"]


def get(url, token=None):
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"} if token else {})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)


def order_count():
    # Juice Shop's built in accountant can see every order
    body = json.dumps({"email": "accountant@juice-sh.op", "password": "i am an awesome accountant"}).encode()
    req = urllib.request.Request(TARGETS["none"] + "/rest/user/login", body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        token = json.load(r)["authentication"]["token"]
    return len(get(TARGETS["none"] + "/rest/order-history/orders", token)["data"])


def reset():
    # fresh accounts, orders and stock, and an empty proxy log and rate limiter
    subprocess.run([PY, ROOT / "target" / "reset.py"], cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
    for _ in range(60):
        try:
            urllib.request.urlopen(TARGETS["proxy"], timeout=2)
            return
        except Exception:
            time.sleep(1)
    sys.exit("proxy didn't come back after the reset")


def proxy_rows():
    newest = max((ROOT / "evaluation" / "results" / "raw" / "proxy").glob("*.csv"), key=os.path.getmtime)
    with open(newest, newline="") as f:
        return [r for r in csv.DictReader(f) if r["session"].startswith("user-")]


def what_proxy_did(rows):
    if not rows:
        return {"score": "", "caught_by": "", "actions": ""}
    top = max(rows, key=lambda r: float(r["score"]))
    caught_by = max(PARTS, key=lambda p: float(top.get(p) or 0)) if float(top["score"]) else ""
    actions = Counter(f"{r['action']} {r['status']}" for r in rows if r["action"] != "forwarded")
    return {"score": top["score"], "caught_by": caught_by.removesuffix("_score"),
            "actions": " ".join(f"{a} x{n}" for a, n in actions.items())}


def trial(bot, defence):
    reset()
    before = order_count()
    start = time.perf_counter()
    done = subprocess.run([*BOTS[bot], "--base-url", TARGETS[defence]], cwd=ROOT,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=600)
    seconds = round(time.perf_counter() - start, 1)
    row = {"bot": bot, "defence": defence, "orders": order_count() - before,
           "seconds": seconds, "exit_code": done.returncode}
    row.update(what_proxy_did(proxy_rows()) if defence == "proxy" else {"score": "", "caught_by": "", "actions": ""})
    return row


def main():
    parser = argparse.ArgumentParser(description="Run each checkout bot with and without the proxy")
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--bots", default=",".join(BOTS))
    args = parser.parse_args()

    fields = ["bot", "defence", "trial", "orders", "seconds", "exit_code", "score", "caught_by", "actions"]
    with open(OUT, "w", newline="") as f:
        writer = csv.DictWriter(f, fields)
        writer.writeheader()
        for bot in args.bots.split(","):
            for defence in TARGETS:
                for n in range(1, args.trials + 1):
                    row = {**trial(bot, defence), "trial": n}
                    writer.writerow(row)
                    f.flush()
                    print(row)
    print(f"saved {OUT}")


if __name__ == "__main__":
    main()
