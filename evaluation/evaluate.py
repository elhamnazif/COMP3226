import csv
import re
from collections import defaultdict
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "evaluation" / "results" / "figures"

BLUE, BOT = "#257de0", "#f47230"
TEXT, MUTED, GRID = "#191919", "#666666", "#e5e5e5"

plt.rcParams.update({
    "font.size": 9, "text.color": TEXT, "axes.labelcolor": TEXT,
    "axes.edgecolor": GRID, "xtick.color": MUTED, "ytick.color": MUTED,
    "axes.spines.top": False, "axes.spines.right": False, "pdf.fonttype": 42,
})

NAMES = {
    "direct_api_purchase": "Direct API", "same_account_checkout_replay": "Checkout replay",
    "multi_session_scalping": "Multi-session scalping",
    "browser_bot": "Browser bot", "mouse_bot_straight": "Mouse bot (straight)",
    "mouse_bot_humanjs": "Mouse bot (HumanJS)",
}

with open(ROOT / "evaluation" / "results" / "checkout_comparison.csv", newline="") as f:
    rows = list(csv.DictReader(f))
runs = defaultdict(list)
for r in rows:
    runs[r["bot"], r["defence"]].append(r)
bots = list(dict.fromkeys(r["bot"] for r in rows))


def mean(bot, defence, key):
    return np.mean([float(r[key]) for r in runs[bot, defence]])


def orders():
    fig, ax = plt.subplots(figsize=(5, 2.8))
    y = np.arange(len(bots))
    ax.barh(y - 0.18, [mean(b, "none", "orders") for b in bots], height=0.36, color=MUTED, label="No proxy")
    ax.barh(y + 0.18, [mean(b, "proxy", "orders") for b in bots], height=0.36, color=BLUE, label="Proxy")
    for i, b in enumerate(bots):
        for dy, defence in [(-0.18, "none"), (0.18, "proxy")]:
            n = mean(b, defence, "orders")
            ax.text(n + 0.04, i + dy, f"{n:.1f}".removesuffix(".0"), va="center", fontsize=7, color=TEXT)
    ax.set_yticks(y, [NAMES[b] for b in bots])
    ax.invert_yaxis()
    ax.set_xlabel(f"Orders placed (mean of {len(runs[bots[0], 'none'])} trials)")
    ax.xaxis.grid(True, color=GRID)
    ax.set_axisbelow(True)
    ax.legend(frameon=False, loc="lower right")
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT / "checkout_orders.pdf", bbox_inches="tight")
    fig.savefig(OUT / "checkout_orders.png", dpi=300, bbox_inches="tight")
    plt.close(fig)


def table():
    print("| Bot | Orders (no proxy) | Orders (proxy) | Highest score | Caught by | Proxy response | Seconds (no proxy / proxy) |")
    print("|---|---|---|---|---|---|---|")
    for b in bots:
        proxied = runs[b, "proxy"]
        scores = [float(r["score"]) for r in proxied if r["score"]]
        # only counts as caught if the score was high enough for the CAPTCHA
        caught = sorted({r["caught_by"] for r in proxied if r["caught_by"] and float(r["score"]) >= 0.7})
        actions = sorted({a for r in proxied for a in re.findall(r"([a-z_]+) \d{3}", r["actions"])})
        print(f"| {NAMES[b]} | {mean(b, 'none', 'orders'):.1f} | {mean(b, 'proxy', 'orders'):.1f} "
              f"| {max(scores, default=0):.2f} | {', '.join(caught) or '-'} | {', '.join(actions) or '-'} "
              f"| {mean(b, 'none', 'seconds'):.0f} / {mean(b, 'proxy', 'seconds'):.0f} |")


orders()
table()
