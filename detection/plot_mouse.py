import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RESULTS = json.loads((ROOT / "evaluation" / "results" / "mouse_model.json").read_text())
OUT = ROOT / "evaluation" / "results" / "figures"

BLUE, BOT = "#257de0", "#f47230"
TEXT, MUTED, GRID = "#191919", "#666666", "#e5e5e5"
BLUES = ["#ffffff", "#cce3fd", "#84b9f3", "#257de0", "#0f4a96"]

plt.rcParams.update({
    "font.size": 9, "text.color": TEXT, "axes.labelcolor": TEXT,
    "axes.edgecolor": GRID, "xtick.color": MUTED, "ytick.color": MUTED,
    "axes.spines.top": False, "axes.spines.right": False, "pdf.fonttype": 42,
})

NAMES = {
    "human": "Iliou humans", "js_human": "Our humans (Juice Shop)",
    "moderate_bot": "Iliou moderate bots", "advanced_bot": "Iliou advanced bots",
    "js_straight": "Straight-line bot", "js_humanjs": "HumanJS bot",
}


def save(fig, name):
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT / f"{name}.pdf", bbox_inches="tight")
    fig.savefig(OUT / f"{name}.png", dpi=300, bbox_inches="tight")
    plt.close(fig)


def called_bot():
    kinds = ["human", "js_human", "moderate_bot", "advanced_bot", "js_straight", "js_humanjs"]
    fig, ax = plt.subplots(figsize=(5, 2.4))
    for i, kind in enumerate(kinds):
        caught, total = map(int, RESULTS["called_bot"][kind].split("/"))
        ax.barh(i, caught / total * 100, height=0.6, color=BOT)
        ax.text(caught / total * 100 + 1.5, i, f"{caught}/{total}", va="center", color=TEXT)
    ax.set_yticks(range(len(kinds)), [NAMES[k] for k in kinds])
    ax.invert_yaxis()
    ax.set_xlim(0, 112)
    ax.set_xticks([0, 25, 50, 75, 100])
    ax.set_xlabel("Sessions called bot (%)")
    ax.xaxis.grid(True, color=GRID)
    ax.set_axisbelow(True)
    save(fig, "mouse_called_bot")


def confusion():
    fig, axes = plt.subplots(1, 2, figsize=(5, 2.3))
    for ax, level in zip(axes, ["per_movement", "per_session"]):
        r = RESULTS[level]
        counts = np.array([[r["tn"], r["fp"]], [r["fn"], r["tp"]]])
        share = counts / counts.sum(axis=1, keepdims=True)
        ax.imshow(share, cmap=plt.matplotlib.colors.LinearSegmentedColormap.from_list("b", BLUES), vmin=0, vmax=1)
        for (y, x), n in np.ndenumerate(counts):
            ax.text(x, y, f"{n}\n{share[y, x]:.1%}", ha="center", va="center",
                    color="white" if share[y, x] > 0.6 else TEXT)
        ax.set_xticks([0, 1], ["Human", "Bot"])
        ax.set_yticks([0, 1], ["Human", "Bot"])
        ax.set_xlabel("Predicted")
        ax.set_title(f"{level.replace('_', ' ').capitalize()} (F1 {r['f1']:.3f})", color=TEXT)
        ax.tick_params(length=0)
        for spine in ax.spines.values():
            spine.set_visible(False)
    axes[0].set_ylabel("Actual")
    fig.tight_layout()
    save(fig, "mouse_confusion")


def unseen():
    fig, ax = plt.subplots(figsize=(4, 2))
    names = list(RESULTS["unseen_personalities"])
    for i, name in enumerate(names):
        probs = RESULTS["unseen_personalities"][name]["probs"]
        ax.scatter(probs, [i] * len(probs), s=36, color=BOT, edgecolor="white", linewidth=1, zorder=3)
    ax.axvline(0.5, color=MUTED, linestyle="--", linewidth=1)
    ax.text(0.51, -0.45, "bot if above 0.5", color=MUTED, fontsize=8)
    ax.set_yticks(range(len(names)), [n.capitalize() for n in names])
    ax.set_ylim(len(names) - 0.5, -0.8)
    ax.set_xlim(0.3, 1)
    ax.set_xlabel("Bot probability when left out of training")
    ax.xaxis.grid(True, color=GRID)
    ax.set_axisbelow(True)
    save(fig, "mouse_unseen_personalities")


def importance():
    items = sorted(RESULTS["importance"].items(), key=lambda kv: kv[1])
    fig, ax = plt.subplots(figsize=(4, 2.8))
    ax.barh([k for k, _ in items], [v for _, v in items], height=0.6, color=BLUE)
    ax.set_xticks([0, 0.05, 0.1, 0.15])
    ax.set_xlabel("Feature importance")
    ax.xaxis.grid(True, color=GRID)
    ax.set_axisbelow(True)
    save(fig, "mouse_importance")


called_bot()
confusion()
unseen()
importance()
