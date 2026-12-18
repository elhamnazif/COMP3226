import numpy as np
import matplotlib.pyplot as plt
from pathlib import Path

OUT = Path(r"C:\Users\Lenovo\COMP3226\evaluation\results\figures")
OUT.mkdir(parents=True, exist_ok=True)

conditions = [
    "Unprotected\n(C1)",
    "Rate-limited only\n(fixed BURST=20)",
    "Adaptive-rate only\n(RL_ADAPTIVE=1)",
    "CAPTCHA valid token\n(C5)",
    "CAPTCHA missing/invalid\n(C3/C4)",
]

human = [1.00, 1.00, 1.00, 1.00, 0.00]
bot = [1.00, 37/40, 22/30, 0.00, 0.00]

latency_ms = [241, 19650, 4524, 421, 20]

latency_label = [
    "241 ms",
    "19,650 ms\n(16 delayed × ~900 ms)",
    "4,524 ms\n(8 × 429, tokens→0.5)",
    "421 ms\n(+ solve ~9.8 s)",
    "~20 ms\n(rejected)",
]

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "axes.edgecolor": "#cccccc",
    "axes.linewidth": 0.8,
    "axes.labelcolor": "#222222",
    "xtick.color": "#555555",
    "ytick.color": "#555555",
    "text.color": "#222222",
})

# Larger figure
fig, (ax1, ax2, ax3) = plt.subplots(
    1, 3,
    figsize=(25, 8),
    gridspec_kw={"width_ratios": [1.5, 1, 1]}
)

x = np.arange(len(conditions))
w = 0.36

# --- Completion rates ---
ax1.bar(x - w/2, human, w, label="Human", color="#3498db")
ax1.bar(x + w/2, bot, w, label="Bot", color="#e74c3c")

ax1.set_xticks(x)
ax1.set_xticklabels(
    conditions,
    fontsize=8,
    linespacing=1.6,
    ha="center"
)
ax1.set_ylabel("Checkout completion rate", fontsize=12, labelpad=10)
ax1.set_ylim(0, 1.15)
ax1.axhline(1.0, color="#666", linestyle=":", linewidth=0.8)
ax1.set_title("Checkout completion by condition", fontsize=13, pad=16)
ax1.legend(loc="lower right", fontsize=10)
ax1.grid(axis="y", alpha=0.3)

# --- Checkout response time ---
checkout_conditions = [
    "Unprotected\n(C1)",
    "CAPTCHA valid\n(C5)",
    "CAPTCHA rejected\n(C3/C4)"
]

checkout_latency = [241, 421, 20]

checkout_labels = [
    "241 ms",
    "421 ms\n(solve time excluded)",
    "~20 ms\n(rejected)"
]

x2 = np.arange(len(checkout_conditions))

bars2 = ax2.bar(
    x2,
    checkout_latency,
    color="#f39c12",
    width=0.6
)

ax2.set_yscale("log")
ax2.set_ylabel("Checkout response time (ms, log scale)", fontsize=11)
ax2.set_title("Checkout response time", fontsize=13, pad=16)
ax2.set_xticks(x2)
ax2.set_xticklabels(checkout_conditions, fontsize=9)
ax2.set_ylim(10, 1000)

for b, lbl in zip(bars2, checkout_labels):
    ax2.annotate(
        lbl,
        xy=(b.get_x() + b.get_width()/2, b.get_height()),
        xytext=(0, 8),
        textcoords="offset points",
        ha="center",
        va="bottom",
        fontsize=8
    )

ax2.grid(axis="y", alpha=0.3)


# --- Total bot-run duration ---
bot_conditions = [
    "Fixed rate\n(40 requests)",
    "Adaptive rate\n(30 requests)"
]

bot_duration = [19.65, 4.524]

bot_labels = [
    "19.65 s",
    "4.524 s"
]

x3 = np.arange(len(bot_conditions))

bars3 = ax3.bar(
    x3,
    bot_duration,
    color="#8e44ad",
    width=0.6
)

ax3.set_ylabel("Total bot-run duration (seconds)", fontsize=11)
ax3.set_title("Bot-run duration", fontsize=13, pad=16)
ax3.set_xticks(x3)
ax3.set_xticklabels(bot_conditions, fontsize=9)
ax3.set_ylim(0, 25)

for b, lbl in zip(bars3, bot_labels):
    ax3.annotate(
        lbl,
        xy=(b.get_x() + b.get_width()/2, b.get_height()),
        xytext=(0, 8),
        textcoords="offset points",
        ha="center",
        va="bottom",
        fontsize=9
    )

ax3.grid(axis="y", alpha=0.3)

# Main title
fig.suptitle(
    "human recovery vs bot disadvantage",
    fontsize=16,
    fontweight="bold",
    y=0.97
)

# Explicitly reserve space for title and x-axis labels
fig.subplots_adjust(
    top=0.84,
    bottom=0.30,
    left=0.06,
    right=0.98,
    wspace=0.35
)

# High-resolution PNG
output_path = OUT / "captcha_rq3_outcome.png"

fig.savefig(
    output_path,
    dpi=300,
    format="png",
    bbox_inches="tight",
    pad_inches=0.3
)

plt.close(fig)

print("Saved:", output_path)
