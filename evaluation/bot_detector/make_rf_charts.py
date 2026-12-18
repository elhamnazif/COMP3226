"""
Generate 4 request-RF charts in the same format as the mouse-RF charts:
  1. rf_unseen_groups.png      - held-out group bot probability dot plot
  2. rf_called_bot.png         - % requests called bot (orange bar chart)
  3. rf_confusion_matrices.png - per-request vs per-session confusion matrices
  4. rf_feature_importance.png - top-12 feature importances (blue bar chart)

Saves to: evaluation/results/figures/
"""
from pathlib import Path
import warnings
warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd
import joblib
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import LeaveOneGroupOut
from sklearn.metrics import confusion_matrix, f1_score

BASE = Path(__file__).resolve().parent
OUT = BASE.parents[1] / "evaluation" / "results" / "figures"
OUT.mkdir(exist_ok=True)

HUMAN = BASE / "datasets/request_level/request_features_labelled.csv"
BOT = BASE / "datasets/request_level/bot_request_features_labelled.csv"
FEATFILE = BASE / "datasets/request_level/feature_columns.txt"
MODEL_PATH = BASE / "models/request_rf_production.joblib"

BASE_FEATS = [
    l.strip() for l in FEATFILE.read_text().splitlines()
    if l.strip() and l.strip() != "other_shopping_count"
]
ENGINEERED = [
    "rate_rps", "rate_rps_60", "cart_per_sec", "cart_per_req",
    "view_per_req", "checkout_per_req", "avg_gap_s", "route_diversity",
    "action_diversity", "cart_browse_ratio", "is_early", "is_rapid",
]


def add_engineered(d):
    eps, d = 1.0, d.copy()
    d["rate_rps"] = d["requests_so_far"] / (d["elapsed_session_s"] + eps)
    d["rate_rps_60"] = d["requests_last_60s"] / (d["elapsed_session_s"] + eps)
    d["cart_per_sec"] = d["cart_add_count"] / (d["elapsed_session_s"] + eps)
    d["cart_per_req"] = d["cart_add_count"] / (d["requests_so_far"] + eps)
    d["view_per_req"] = d["cart_view_count"] / (d["requests_so_far"] + eps)
    d["checkout_per_req"] = d["checkout_submit_count"] / (d["requests_so_far"] + eps)
    d["avg_gap_s"] = d["elapsed_session_s"] / (d["requests_so_far"] + eps)
    d["route_diversity"] = d["unique_routes_so_far"] / (d["requests_so_far"] + eps)
    d["action_diversity"] = d["unique_actions_so_far"] / (d["requests_so_far"] + eps)
    d["cart_browse_ratio"] = d["cart_add_count"] / (d["product_browse_count"] + eps)
    d["is_early"] = (d["requests_so_far"] < 5).astype(int)
    d["is_rapid"] = (d["requests_last_10s"] >= 5).astype(int)
    return d


# Load data
hum = pd.read_csv(HUMAN)
bot = pd.read_csv(BOT)
df = add_engineered(pd.concat([hum, bot], ignore_index=True))
FEATS = BASE_FEATS + ENGINEERED
X = df[FEATS].fillna(0).values
y = df["label"].values
g = df["group_id"].values

bundle = joblib.load(MODEL_PATH)
model = bundle["model"]
threshold = float(bundle.get("threshold", 0.5))

# Global style
plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "axes.edgecolor": "#cccccc",
    "axes.linewidth": 0.8,
    "xtick.color": "#555555",
    "ytick.color": "#555555",
    "axes.labelcolor": "#222222",
    "text.color": "#222222",
})

# Compute OOF probabilities via LOGO (using production hyperparams)
logo = LeaveOneGroupOut()
oof_proba = np.zeros(len(y))
for tr, te in logo.split(X, y, g):
    if len(np.unique(y[tr])) < 2:
        oof_proba[te] = 0.0
        continue
    m = RandomForestClassifier(
        n_estimators=100, max_depth=5, min_samples_leaf=4,
        min_samples_split=10, max_features=None,
        class_weight="balanced_subsample", random_state=42,
    )
    m.fit(X[tr], y[tr])
    oof_proba[te] = m.predict_proba(X[te])[:, 1]

pred = (oof_proba >= threshold).astype(int)
df["oof_proba"] = oof_proba
df["pred"] = pred


# ================================================================
# CHART 1 — Unseen group probability (dot plot like mouse_unseen_personalities)
# ================================================================
bot_df = df[df["label"] == 1].copy()

def map_bot_group(gid):
    if gid == "mouse_bot":
        return "mouse_bot (HTTP)"
    if gid == "checkout_replay":
        return "checkout_replay"
    if "084949" in gid:
        return "direct_api (084949Z)"
    if "direct_api" in gid:
        return "direct_api (short)"
    return gid

bot_df["family"] = bot_df["group_id"].map(map_bot_group)

# Per-session mean probability (like personality average)
sess_means = (
    bot_df.groupby(["family", "session_id"], sort=False)["oof_proba"]
    .mean()
    .reset_index()
)

order = ["direct_api (short)", "direct_api (084949Z)", "checkout_replay", "mouse_bot (HTTP)"]
order = [o for o in order if o in sess_means["family"].unique()]

fig, ax = plt.subplots(figsize=(9, 4.8))
y_pos = {fam: i for i, fam in enumerate(order)}
rng = np.random.default_rng(0)

for fam in order:
    sub = sess_means[sess_means["family"] == fam]
    yc = np.full(len(sub), y_pos[fam], dtype=float)
    # small jitter only if many sessions
    if len(sub) > 5:
        yc = yc + rng.uniform(-0.12, 0.12, size=len(sub))
    ax.scatter(sub["oof_proba"], yc, s=70, color="#f46d25",
               edgecolors="#c45112", linewidths=0.6, zorder=3)

ax.axvline(0.5, color="#666666", linestyle="--", linewidth=1.4)
ax.text(0.505, len(order) - 0.35, "bot if above 0.5", color="#666666", fontsize=12)

ax.set_yticks(range(len(order)))
ax.set_yticklabels(order, fontsize=14, color="#555555")
ax.set_xlim(0.30, 1.0)
ax.set_xlabel("Bot probability when left out of training", fontsize=15)
ax.grid(axis="x", color="#dddddd", linewidth=1)
ax.set_axisbelow(True)
ax.spines["top"].set_visible(False)
ax.spines["right"].set_visible(False)
ax.spines["left"].set_visible(False)
plt.tight_layout()
plt.savefig(OUT / "rf_unseen_groups.png", dpi=160)
plt.close()
print("✓ rf_unseen_groups.png")


# ================================================================
# CHART 2 — % called bot (orange bars like mouse_called_bot)
# ================================================================
def build_called_rows():
    rows = []
    # Humans
    h = df[df["label"] == 0]
    rows.append(("Juice Shop humans", int(h["pred"].sum()), len(h)))
    # direct_api
    da = df[df["group_id"].str.startswith("direct_api")]
    rows.append(("direct_api_purchase (5 runs)", int(da["pred"].sum()), len(da)))
    # checkout replay
    cr = df[df["group_id"] == "checkout_replay"]
    rows.append(("checkout_replay bot", int(cr["pred"].sum()), len(cr)))
    # mouse bot
    mb = df[df["group_id"] == "mouse_bot"]
    rows.append(("mouse_bot (HTTP)", int(mb["pred"].sum()), len(mb)))
    # all bots
    ab = df[df["label"] == 1]
    rows.append(("All bots", int(ab["pred"].sum()), len(ab)))
    return rows

rows_called = build_called_rows()
labels = [r[0] for r in rows_called][::-1]
counts = [r[1] for r in rows_called][::-1]
totals = [r[2] for r in rows_called][::-1]
pcts = [100.0 * c / t if t else 0.0 for c, t in zip(counts, totals)]

fig, ax = plt.subplots(figsize=(9, 4.8))
bars = ax.barh(labels, pcts, color="#f46d25", height=0.55)

for i, (c, t, p) in enumerate(zip(counts, totals, pcts)):
    if p > 0:
        ax.text(p - 1.0, i, f"{c}/{t}", va="center", ha="right",
                color="black", fontsize=13, fontweight="bold")
    else:
        ax.text(1.5, i, f"{c}/{t}", va="center", ha="left",
                color="black", fontsize=13, fontweight="bold")

ax.set_xlim(0, 105)
ax.set_xlabel("Requests called bot (%)", fontsize=15)
ax.set_yticklabels(labels, fontsize=13, color="#555555")
ax.grid(axis="x", color="#dddddd", linewidth=1)
ax.set_axisbelow(True)
ax.spines["top"].set_visible(False)
ax.spines["right"].set_visible(False)
plt.tight_layout()
plt.savefig(OUT / "rf_called_bot.png", dpi=160)
plt.close()
print("✓ rf_called_bot.png")


# ================================================================
# CHART 3 — Confusion matrices: per request vs per session
# ================================================================
# Per request
cm_req = confusion_matrix(y, pred, labels=[0, 1])
f1_req = f1_score(y, pred, zero_division=0)

# Per session aggregation
sess_pred = (
    df.groupby("session_id")
    .agg(label=("label", "first"), proba=("oof_proba", "mean"))
    .reset_index()
)
sess_pred["pred"] = (sess_pred["proba"] >= threshold).astype(int)
cm_sess = confusion_matrix(sess_pred["label"], sess_pred["pred"], labels=[0, 1])
f1_sess = f1_score(sess_pred["label"], sess_pred["pred"], zero_division=0)

blue_cmap = plt.cm.Blues

def plot_cm(ax, cm, title, f1):
    # row-normalized percentages
    row_sums = cm.sum(axis=1, keepdims=True)
    pct = np.divide(cm, row_sums, out=np.zeros_like(cm, dtype=float), where=row_sums != 0) * 100

    ax.imshow(pct, cmap=blue_cmap, vmin=0, vmax=100, aspect="equal")

    for i in range(2):
        for j in range(2):
            val = cm[i, j]
            p = pct[i, j]
            color = "white" if p > 50 else "black"
            ax.text(j, i, f"{val}\n{p:.1f}%", ha="center", va="center",
                    color=color, fontsize=15)

    ax.set_xticks([0, 1]); ax.set_yticks([0, 1])
    ax.set_xticklabels(["Human", "Bot"], fontsize=13, color="#555555")
    ax.set_yticklabels(["Human", "Bot"], fontsize=13, color="#555555")
    ax.set_xlabel("Predicted", fontsize=14)
    ax.set_title(f"{title} (F1 {f1:.3f})", fontsize=16)
    for spine in ax.spines.values():
        spine.set_visible(False)

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 5))
plot_cm(ax1, cm_req, "Per request", f1_req)
plot_cm(ax2, cm_sess, "Per session", f1_sess)
ax1.set_ylabel("Actual", fontsize=14)
plt.tight_layout()
plt.savefig(OUT / "rf_confusion_matrices.png", dpi=160)
plt.close()
print("✓ rf_confusion_matrices.png")

# ================================================================
# CHART 4 — Feature importance (ALL features, blue bars)
# ================================================================
imp = pd.Series(model.feature_importances_, index=bundle["features"]).sort_values(ascending=False)

fig, ax = plt.subplots(figsize=(10, 11))
ax.barh(imp.index[::-1], imp.values[::-1], color="#1f77b4", height=0.6)
ax.set_yticks(range(len(imp)))
ax.set_yticklabels(imp.index[::-1], fontsize=10, color="#555555")
ax.set_xlabel("Feature importance", fontsize=15)
ax.grid(axis="x", color="#dddddd", linewidth=1)
ax.set_axisbelow(True)
ax.spines["top"].set_visible(False)
ax.spines["right"].set_visible(False)
plt.tight_layout()
plt.savefig(OUT / "rf_feature_importance.png", dpi=160)
plt.close()
print("✓ rf_feature_importance.png")

print(f"\nDone! Saved 4 RF charts to: {OUT}")
