import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RESULTS = json.loads((ROOT / "evaluation" / "results" / "request_model.json").read_text())
OUT = ROOT / "evaluation" / "results" / "figures"

BLUE, BOT = "#257de0", "#f47230"
TEXT, MUTED, GRID = "#191919", "#666666", "#e5e5e5"
BLUES = ["#ffffff", "#cce3fd", "#84b9f3", "#257de0", "#0f4a96"]

plt.rcParams.update({
    "font.size": 9, "text.color": TEXT, "axes.labelcolor": TEXT,
    "axes.edgecolor": GRID, "xtick.color": MUTED, "ytick.color": MUTED,
    "axes.spines.top": False, "axes.spines.right": False, "pdf.fonttype": 42,
})


def save(fig, name):
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT / f"{name}.pdf", bbox_inches="tight")
    fig.savefig(OUT / f"{name}.png", dpi=300, bbox_inches="tight")
    plt.close(fig)


def name(group, i):
    if group.startswith("group_"):
        return f"Human {int(group[-3:])}"
    if group.startswith("direct_api"):
        return f"Direct API run {i}"
    return {"checkout_replay": "Checkout replay", "mouse_bot": "Mouse bot"}[group]


def called_bot():
    groups = RESULTS["groups"]
    runs = [g for g in groups if g.startswith("direct_api")]
    labels = [name(g, runs.index(g) + 1 if g in runs else 0) for g in groups]
    fig, ax = plt.subplots(figsize=(5, 3))
    for i, g in enumerate(groups.values()):
        share = g["called_bot"] / g["n"] * 100
        ax.barh(i, share, height=0.6, color=BOT if g["label"] else BLUE)
        ax.text(share + 1.5, i, f"{g['called_bot']}/{g['n']}", va="center", color=TEXT)
    ax.set_yticks(range(len(labels)), labels)
    ax.invert_yaxis()
    ax.set_xlim(0, 115)
    ax.set_xticks([0, 25, 50, 75, 100])
    ax.set_xlabel("Requests called bot when the run was left out (%)")
    ax.xaxis.grid(True, color=GRID)
    ax.set_axisbelow(True)
    save(fig, "request_called_bot")


def confusion():
    r = RESULTS
    counts = np.array([[r["tn"], r["fp"]], [r["fn"], r["tp"]]])
    share = counts / counts.sum(axis=1, keepdims=True)
    fig, ax = plt.subplots(figsize=(2.6, 2.3))
    ax.imshow(share, cmap=plt.matplotlib.colors.LinearSegmentedColormap.from_list("b", BLUES), vmin=0, vmax=1)
    for (y, x), n in np.ndenumerate(counts):
        ax.text(x, y, f"{n}\n{share[y, x]:.1%}", ha="center", va="center",
                color="white" if share[y, x] > 0.6 else TEXT)
    ax.set_xticks([0, 1], ["Human", "Bot"])
    ax.set_yticks([0, 1], ["Human", "Bot"])
    ax.set_xlabel("Predicted")
    ax.set_ylabel("Actual")
    ax.set_title(f"Per request (F1 {r['f1']:.3f})", color=TEXT)
    ax.tick_params(length=0)
    for spine in ax.spines.values():
        spine.set_visible(False)
    save(fig, "request_confusion")


def scores():
    fig, axes = plt.subplots(2, 1, figsize=(5, 2.6), sharex=True)
    bins = np.linspace(0, 1, 21)
    for ax, kind, colour in zip(axes, ["human", "bot"], [BLUE, BOT]):
        probs = RESULTS["probs"][kind]
        ax.hist(probs, bins=bins, color=colour, weights=np.full(len(probs), 100 / len(probs)))
        ax.axvline(0.7, color=MUTED, linestyle="--", linewidth=1)
        ax.set_ylabel(f"{kind.capitalize()}s (%)")
        ax.set_ylim(0, 100)
        ax.set_yticks([0, 50, 100])
        ax.yaxis.grid(True, color=GRID)
        ax.set_axisbelow(True)
    axes[0].text(0.71, 75, "CAPTCHA from 0.7", color=MUTED, fontsize=8)
    axes[1].set_xlabel("Bot score when the run was left out")
    fig.tight_layout()
    save(fig, "request_scores")


def importance():
    items = sorted(RESULTS["importance"].items(), key=lambda kv: kv[1])[-10:]
    fig, ax = plt.subplots(figsize=(4, 2.6))
    ax.barh([k for k, _ in items], [v for _, v in items], height=0.6, color=BLUE)
    ax.set_xlabel("Feature importance (top 10)")
    ax.xaxis.grid(True, color=GRID)
    ax.set_axisbelow(True)
    save(fig, "request_importance")


called_bot()
confusion()
scores()
importance()
