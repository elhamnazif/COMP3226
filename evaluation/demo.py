import csv
import os
import subprocess
import sys
import time
import urllib.request
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROXY = "http://127.0.0.1:8080"
COMPOSE = ["docker", "compose", "-f", "docker-compose.yml", "-f", "compose.rate-limit.yml"]


def run(*cmd):
    subprocess.run(cmd, cwd=ROOT, check=True)


def rows():
    newest = max((ROOT / "results/raw/proxy").glob("*.csv"), key=os.path.getmtime)
    with open(newest, newline="") as f:
        return list(csv.DictReader(f))


def show(since):
    sessions = {}
    for r in rows()[since:]:
        if not r["session"].startswith("user-"):
            continue
        s = sessions.setdefault(r["session"], {"score": 0.0, "actions": Counter()})
        s["score"] = max(s["score"], float(r["score"]))
        if r["action"] != "forwarded":
            s["actions"][f"{r['action']} ({r['status']})"] += 1
    if not sessions:
        print("  no logged-in sessions")
    for name, s in sessions.items():
        actions = ", ".join(f"{a} x{n}" for a, n in s["actions"].items())
        print(f"  {name}: highest score {s['score']:.2f} | {actions or 'all requests let through'}")


def step(title, explain):
    print(f"\n========== {title} ==========\n{explain}")
    input("Press Enter to start...")
    return len(rows())


def wait_for_proxy():
    for _ in range(60):
        try:
            urllib.request.urlopen(PROXY, timeout=2)
            return
        except Exception:
            time.sleep(1)
    sys.exit("Proxy didn't come up. Is Docker Desktop running?")


print("Starting Juice Shop and the proxy...")
run(*COMPOSE, "up", "-d", "--build")
# fresh log and empty rate limiter
run(*COMPOSE, "restart", "proxy")
wait_for_proxy()
start = len(rows())

since = step(
    "1. Human",
    f"go to {PROXY}, log in, add stuff and check out (should be no captcha)",
)
input("Press Enter when you've checked out...")
show(since)

since = step(
    "2. Browser bot at checkout",
    "playwright bot checks out (should get the captcha)",
)
subprocess.run([sys.executable, "evaluation/bots/captcha_playwright_demo_complete_v6.py", "--hold", "20"],
               cwd=ROOT, stdout=subprocess.DEVNULL)
show(since)

for n, mode in [(3, "straight"), (4, "humanjs")]:
    since = step(f"{n}. Mouse bot ({mode})", f"{mode} mouse bot checks out (should get the captcha)")
    subprocess.run(["node", "mouse_bot.mjs", "--mode", mode, "--checkout", "--headed", "--hold", "15"],
                   cwd=ROOT / "evaluation/bots/mouse_bot", stdout=subprocess.DEVNULL)
    show(since)

since = step(
    "5. API bot",
    "rapid_cart_bot through the API (should get slowed down)",
)
subprocess.run([sys.executable, "evaluation/bots/rapid_cart_bot.py", "--base-url", PROXY],
               cwd=ROOT, stdout=subprocess.DEVNULL)
show(since)

print("\n========== All sessions ==========")
show(start)
