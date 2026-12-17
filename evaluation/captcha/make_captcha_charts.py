import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
from pathlib import Path

OUT = Path(r"C:\Users\Lenovo\COMP3226\results\figures")
OUT.mkdir(parents=True, exist_ok=True)

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "axes.edgecolor": "#cccccc",
    "axes.linewidth": 0.8,
    "axes.labelcolor": "#222222",
    "xtick.color": "#555555",
    "ytick.color": "#555555",
    "text.color": "#222222",
})

# ------------------------------------------------------------
# CHART 1 — 2D sweep: Score vs CAPTCHA_AT
# ------------------------------------------------------------
# Every measured checkout point: (threshold, score, outcome, label)
points = [
    # 0.05 threshold runs
    (0.05, 0.12,  "403", "B1"),
    (0.05, 0.79,  "403", "B2"),
    (0.05, 0.977, "403", "S1"),
    # 0.30 threshold runs
    (0.30, 0.12,  "200", "B3"),
    (0.30, 0.788, "403", "B4"),
    (0.30, 0.993, "403", "D2"),
    (0.30, 1.000, "403", "D1"),
    (0.30, 0.977, "403", "S2"),
    # 0.70 threshold runs
    (0.70, 0.10,  "200", "C2"),
    (0.70, 0.80,  "403", "C2b"),
    (0.70, 0.977, "403", "S3"),
    # 0.90 threshold
    (0.90, 0.977, "403", "S4"),
    # 0.99 threshold
    (0.99, 0.977, "200", "S5"),
]

fig, ax = plt.subplots(figsize=(10, 7))

# Shaded regions
xline = np.linspace(0, 1.05, 200)
ax.fill_between(xline, 0, np.minimum(xline, 1.05), alpha=0.12, color="#2ecc71",
                label="allowed (score < CAPTCHA_AT)")
ax.fill_between(xline, np.minimum(xline, 1.05), 1.05, alpha=0.12, color="#e74c3c",
                label="CAPTCHA challenge (score ≥ CAPTCHA_AT)")
ax.plot(xline, xline, linestyle="--", color="#666666", linewidth=1.5,
        label="boundary score = CAPTCHA_AT")

for t, s, outcome, lbl in points:
    if outcome == "200":
        ax.scatter(t, s, s=140, color="#2ecc71", edgecolors="#1e7e3f",
                   linewidths=1.2, zorder=5)
        ax.annotate(lbl, (t, s), textcoords="offset points", xytext=(6, 4),
                    fontsize=9, color="#1e7e3f", fontweight="bold")
    else:
        ax.scatter(t, s, s=140, color="#e74c3c", marker="X",
                   edgecolors="#a93226", linewidths=1.2, zorder=5)
        ax.annotate(lbl, (t, s), textcoords="offset points", xytext=(6, -12),
                    fontsize=9, color="#a93226", fontweight="bold")

ax.set_xlim(0, 1.05)
ax.set_ylim(0, 1.05)
ax.set_xlabel("CAPTCHA_AT threshold", fontsize=13)
ax.set_ylabel("Session risk score at checkout", fontsize=13)
ax.set_title("Risk-based CAPTCHA 2D sweep — score × threshold", fontsize=15)
ax.grid(alpha=0.25, linestyle=":")

legend_handles = [
    Patch(facecolor="#2ecc71", alpha=0.4, label="200 forwarded (score < threshold)"),
    Patch(facecolor="#e74c3c", alpha=0.4, label="403 captcha_required (score ≥ threshold)"),
]
ax.legend(handles=legend_handles, loc="upper left", fontsize=10)

plt.tight_layout()
plt.savefig(OUT / "captcha_2d_sweep.jpg", dpi=180, format="jpg", pil_kwargs={"quality": 95})
plt.close()
print("✓ captcha_2d_sweep.jpg")

# ------------------------------------------------------------
# CHART 2 — Conditions C1-C6: HTTP status + token state
# ------------------------------------------------------------
conds = ["C1\nunprotected", "C2\nlow-risk", "C3\nmissing",
         "C4\ninvalid", "C5\nvalid", "C6\nreused"]
http_codes = [200, 200, 403, 403, 200, 403]
token_state = ["none", "none", "missing", "invalid", "valid", "reused"]
actions = ["forwarded", "forwarded", "captcha_required",
           "captcha_failed", "captcha_passed", "captcha_failed"]

colors = ["#2ecc71" if c == 200 else "#e74c3c" for c in http_codes]

fig, ax = plt.subplots(figsize=(11, 6))
bars = ax.bar(conds, [1]*len(conds), color=colors, edgecolor="#444444", linewidth=1.5)

for i, (bar, code, tok, act) in enumerate(zip(bars, http_codes, token_state, actions)):
    ax.text(bar.get_x() + bar.get_width()/2, 0.5,
            f"HTTP {code}\n{act}\ntoken: {tok}",
            ha="center", va="center", color="white", fontsize=10, fontweight="bold")

ax.set_yticks([])
ax.set_xlabel("Condition", fontsize=13)
ax.set_title("CAPTCHA baseline vs protected conditions (C1–C6)", fontsize=15)

legend_handles = [
    Patch(facecolor="#2ecc71", label="HTTP 200 — allowed (forwarded / captcha_passed)"),
    Patch(facecolor="#e74c3c", label="HTTP 403 — challenged (captcha_required / failed)"),
]
ax.legend(handles=legend_handles, loc="upper center", bbox_to_anchor=(0.5, -0.08),
          ncol=2, fontsize=10)

plt.tight_layout()
plt.savefig(OUT / "captcha_conditions.jpg", dpi=180, format="jpg", pil_kwargs={"quality": 95})
plt.close()
print("✓ captcha_conditions.jpg")

# ------------------------------------------------------------
# CHART 3 — RQ3 outcome: completion + latency
# ------------------------------------------------------------
conditions = [
    "Unprotected\n(C1)",
    "Rate-limited only\n(rapid_cart)",
    "CAPTCHA valid token\n(C5)",
    "CAPTCHA missing/invalid\n(C3/C4)",
]
human_completion = [1.0, 1.0, 1.0, 0.0]   # human checkout completed
bot_completion   = [1.0, 37/40, 0.0, 0.0] # bot checkout completed
mean_ms          = [241, 19650, 421, 20]  # approximate from CSVs

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5))

x = np.arange(len(conditions))
w = 0.36
ax1.bar(x - w/2, human_completion, w, label="Human", color="#3498db")
ax1.bar(x + w/2, bot_completion,   w, label="Bot",   color="#e74c3c")
ax1.set_xticks(x)
ax1.set_xticklabels(conditions, fontsize=9)
ax1.set_ylabel("Checkout completion rate", fontsize=12)
ax1.set_ylim(0, 1.15)
ax1.axhline(1.0, color="#666", linestyle=":", linewidth=0.8)
ax1.set_title("Checkout completion by condition", fontsize=13)
ax1.legend(loc="lower right")
ax1.grid(axis="y", alpha=0.3)

bars = ax2.bar(conditions, mean_ms, color="#f39c12")
for b, v in zip(bars, mean_ms):
    ax2.text(b.get_x() + b.get_width()/2, v + max(mean_ms)*0.02,
             f"{v} ms", ha="center", fontsize=9)
ax2.set_ylabel("Mean checkout request time (ms)", fontsize=12)
ax2.set_title("Latency per condition", fontsize=13)
ax2.set_xticks(range(len(conditions)))
ax2.set_xticklabels(conditions, fontsize=9)
ax2.grid(axis="y", alpha=0.3)

plt.tight_layout()
plt.savefig(OUT / "captcha_rq3_outcome.jpg", dpi=180, format="jpg", pil_kwargs={"quality": 95})
plt.close()
print("✓ captcha_rq3_outcome.jpg")

print(f"\nSaved 3 charts to: {OUT}")