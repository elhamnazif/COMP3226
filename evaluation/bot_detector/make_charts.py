"""
Generate 4 RF presentation charts — saved to evaluation/results/figures/.

Output files (alongside friend's mouse_*.png in the same directory):
  evaluation/results/figures/rf_score_distribution.png
  evaluation/results/figures/rf_rate_limiter_timeline.png
  evaluation/results/figures/rf_latency_comparison.png
  evaluation/results/figures/rf_score_buildup.png
"""
import pandas as pd, numpy as np
import matplotlib.pyplot as plt
import joblib
from pathlib import Path

BASE = Path(__file__).resolve().parent
OUT = BASE.parents[1] / "evaluation" / "results" / "figures"   # ← evaluation/results/figures, next to mouse charts
OUT.mkdir(exist_ok=True)

# --- Load production RF ---
bundle = joblib.load(BASE / "models/request_rf_production.joblib")
model = bundle["model"]
FEATS = bundle["features"]

# --- Load human + bot training data ---
human = pd.read_csv(BASE / "datasets/request_level/request_features_labelled.csv")
bot = pd.read_csv(BASE / "datasets/request_level/bot_request_features_labelled.csv")

def add_engineered(d):
    eps, d = 1.0, d.copy()
    d["rate_rps"]          = d["requests_so_far"] / (d["elapsed_session_s"] + eps)
    d["rate_rps_60"]       = d["requests_last_60s"] / (d["elapsed_session_s"] + eps)
    d["cart_per_sec"]      = d["cart_add_count"] / (d["elapsed_session_s"] + eps)
    d["cart_per_req"]      = d["cart_add_count"] / (d["requests_so_far"] + eps)
    d["view_per_req"]      = d["cart_view_count"] / (d["requests_so_far"] + eps)
    d["checkout_per_req"]  = d["checkout_submit_count"] / (d["requests_so_far"] + eps)
    d["avg_gap_s"]         = d["elapsed_session_s"] / (d["requests_so_far"] + eps)
    d["route_diversity"]   = d["unique_routes_so_far"] / (d["requests_so_far"] + eps)
    d["action_diversity"]  = d["unique_actions_so_far"] / (d["requests_so_far"] + eps)
    d["cart_browse_ratio"] = d["cart_add_count"] / (d["product_browse_count"] + eps)
    d["is_early"]          = (d["requests_so_far"] < 5).astype(int)
    d["is_rapid"]          = (d["requests_last_10s"] >= 5).astype(int)
    return d

human_score = model.predict_proba(add_engineered(human)[FEATS].fillna(0).values)[:, 1]
bot_score   = model.predict_proba(add_engineered(bot)[FEATS].fillna(0).values)[:, 1]

# --- Load rapid_cart proxy evidence ---
PROXY = BASE.parents[1] / "evaluation/results/raw/proxy/20261213T154933Z.csv"
proxy = pd.read_csv(PROXY)
bot_sess = proxy[proxy.session.str.startswith("user-")].copy().reset_index(drop=True)
bot_sess["seq"] = range(1, len(bot_sess) + 1)


# ================================================================
# CHART 1 — RF score distribution: human vs bot
# ================================================================
fig, ax = plt.subplots(figsize=(10, 5))
bins = np.linspace(0, 1, 30)
ax.hist(human_score, bins=bins, alpha=0.7, label=f"Human (n={len(human_score)})", color="#3498db")
ax.hist(bot_score,   bins=bins, alpha=0.7, label=f"Bot (n={len(bot_score)})",     color="#e74c3c")
ax.axvline(0.7, color="orange",  linestyle="--", label="CAPTCHA threshold (0.7)")
ax.axvline(0.9, color="darkred", linestyle="--", label="Block threshold (0.9)")
ax.set_xlabel("RF bot probability score")
ax.set_ylabel("Number of requests")
ax.set_title("RF Score Distribution: Human vs Bot (1,842 training requests)")
ax.legend(); ax.grid(alpha=0.3)
plt.tight_layout()
plt.savefig(OUT / "rf_score_distribution.png", dpi=150)
plt.close()
print("✓ rf_score_distribution.png")


# ================================================================
# CHART 2 — rapid_cart timeline with rate limiter actions
# ================================================================
fig, ax = plt.subplots(figsize=(12, 5))
action_colors = {
    "forwarded":         "#2ecc71",
    "delayed":           "#f39c12",
    "rate_limited":      "#e74c3c",
    "duplicate_checkout":"#9b59b6",
    "out_of_stock":      "#95a5a6",
}
colors = bot_sess["action"].map(action_colors).fillna("#7f8c8d")
ax.scatter(bot_sess["seq"], bot_sess["score"], c=colors, s=80, alpha=0.85, edgecolors="black")
ax.axvline(20, color="blue", linestyle=":", alpha=0.7)
ax.axhline(0.7, color="orange", linestyle="--", alpha=0.4)
ax.axhline(0.9, color="darkred", linestyle="--", alpha=0.4)

from matplotlib.lines import Line2D
legend_elems = [
    Line2D([0],[0], marker='o', color='w', markerfacecolor='#2ecc71', markersize=10, label='forwarded'),
    Line2D([0],[0], marker='o', color='w', markerfacecolor='#f39c12', markersize=10, label='delayed'),
    Line2D([0],[0], marker='o', color='w', markerfacecolor='#e74c3c', markersize=10, label='rate_limited (429)'),
    Line2D([0],[0], color='blue', linestyle=':', label='BURST=20 limit'),
]
ax.legend(handles=legend_elems, loc="upper left", fontsize=9)
ax.set_xlabel("Request number in session")
ax.set_ylabel("RF bot score")
ax.set_title("rapid_cart_bot through proxy — score progression + rate limiter response")
ax.set_ylim(-0.05, 1.05); ax.grid(alpha=0.3)
plt.tight_layout()
plt.savefig(OUT / "rf_rate_limiter_timeline.png", dpi=150)
plt.close()
print("✓ rf_rate_limiter_timeline.png")


# ================================================================
# CHART 3 — Latency comparison: forwarded vs delayed
# ================================================================
fwd = proxy[proxy.action == "forwarded"]["ms"].dropna()
dly = proxy[proxy.action == "delayed"]["ms"].dropna()

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 5))
if len(dly) > 0:
    ax1.boxplot([fwd, dly])
    ax1.set_xticklabels(["Forwarded", "Delayed"])
    ax1.set_ylabel("Latency (ms)")
    ax1.set_title("Latency per action (box plot)")
    ax1.grid(alpha=0.3)

means = [fwd.mean(), dly.mean() if len(dly) else 0]
ax2.bar(["Forwarded", "Delayed"], means, color=["#2ecc71", "#f39c12"])
for i, v in enumerate(means):
    ax2.text(i, v + max(means)*0.02, f"{v:.0f} ms", ha="center", fontsize=11)
ax2.set_ylabel("Mean latency (ms)")
ratio = means[1]/means[0] if means[0] else 0
ax2.set_title(f"Mean latency — {ratio:.1f}× slowdown when delayed")
ax2.grid(alpha=0.3)
plt.tight_layout()
plt.savefig(OUT / "rf_latency_comparison.png", dpi=150)
plt.close()
print("✓ rf_latency_comparison.png")


# ================================================================
# CHART 4 — Cumulative score buildup: bot vs human baseline
# ================================================================
fig, ax = plt.subplots(figsize=(10, 5))
ax.plot(bot_sess["seq"], bot_sess["score"], marker="o", markersize=4,
        color="#e74c3c", label="rapid_cart bot (user-25)")
ax.axhline(human_score.mean(), color="#3498db", linestyle="--",
           label=f"Human mean score ({human_score.mean():.2f})")
ax.fill_between(bot_sess["seq"], 0, bot_sess["score"],
                where=bot_sess["score"] > 0.7, alpha=0.2, color="red",
                label="High-risk zone (score > 0.7)")
ax.axhline(0.7, color="orange", linestyle="--", alpha=0.5, label="CAPTCHA threshold")
ax.set_xlabel("Request number in session")
ax.set_ylabel("Score")
ax.set_title("Cumulative RF score buildup: bot vs human baseline")
ax.legend(loc="upper left"); ax.grid(alpha=0.3)
plt.tight_layout()
plt.savefig(OUT / "rf_score_buildup.png", dpi=150)
plt.close()
print("✓ rf_score_buildup.png")

print(f"\n✅ All 4 charts saved to: {OUT}")
