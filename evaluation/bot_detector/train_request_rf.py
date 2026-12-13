"""
Request-level Random Forest — group-disjoint LOGO evaluation.
Human: 183 requests, 4 groups (group_001..004).
Bot  : 112 requests, 5 groups (direct_api_<run>).
Human-only test folds report TN rate (specificity). Bot-only test folds
report F1. Pooled metrics across all folds are the primary result.
"""
import json
from pathlib import Path
import joblib, numpy as np, pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (f1_score, roc_auc_score,
                             confusion_matrix, precision_score, recall_score)
from sklearn.model_selection import LeaveOneGroupOut

BASE = Path(__file__).resolve().parent
HUMAN = BASE / "datasets/request_level/request_features_labelled.csv"
BOT   = BASE / "datasets/request_level/bot_request_features_labelled.csv"
FEATFILE = BASE / "datasets/request_level/feature_columns.txt"

FEATS = [l.strip() for l in FEATFILE.read_text().splitlines() if l.strip()]
print(f"Features ({len(FEATS)}):", FEATS)

hum = pd.read_csv(HUMAN); bot = pd.read_csv(BOT)
df = pd.concat([hum, bot], ignore_index=True)
print(f"\nCombined: {len(df)} requests")
print(df.groupby(['label', 'group_id']).size().to_string())

X = df[FEATS].fillna(0).values
y = df["label"].values
g = df["group_id"].values

logo = LeaveOneGroupOut()
rows, oof = [], np.full(len(y), -1)
for tr, te in logo.split(X, y, g):
    if len(np.unique(y[tr])) < 2:
        rows.append({"group": g[te][0], "n_test": len(te),
                     "class": "single-class train (skipped)",
                     "score": None}); continue
    m = RandomForestClassifier(n_estimators=200, max_depth=10,
                               class_weight="balanced", random_state=42)
    m.fit(X[tr], y[tr]); p = m.predict(X[te]); oof[te] = p
    tn, fp, fn, tp = confusion_matrix(y[te], p, labels=[0,1]).ravel()
    if set(y[te]) == {0}:   # human-only fold
        rows.append({"group": g[te][0], "n_test": len(te), "class": "human-only",
                     "score": f"TN_rate={tn/(tn+fp):.3f}"})
    elif set(y[te]) == {1}: # bot-only fold
        rows.append({"group": g[te][0], "n_test": len(te), "class": "bot-only",
                     "score": f"F1={f1_score(y[te], p, zero_division=0):.3f}"})
    else:
        rows.append({"group": g[te][0], "n_test": len(te), "class": "both",
                     "score": f"F1={f1_score(y[te], p, zero_division=0):.3f}"})

res = pd.DataFrame(rows)
print("\nLOGO per-fold (score column is meaningful per class):")
print(res.to_string(index=False))

cm = confusion_matrix(y, oof, labels=[0,1])
tn, fp, fn, tp = cm.ravel()
prec = precision_score(y, oof, zero_division=0)
rec  = recall_score(y, oof, zero_division=0)
f1   = f1_score(y, oof, zero_division=0)
fpr  = fp / (fp + tn) if (fp + tn) else float("nan")
try:
    pooled_auc = roc_auc_score(y, oof)
except ValueError:
    pooled_auc = None

print("\nPOOLED OUT-OF-FOLD (primary result):")
print(f"  confusion matrix [[TN={tn} FP={fp}],[FN={fn} TP={tp}]]")
print(f"  precision={prec:.3f}  recall={rec:.3f}  F1={f1:.3f}")
print(f"  FPR={fpr:.3f}  human-accuracy={(tn/(tn+fp)):.3f}")
print(f"  pooled OOF AUC={pooled_auc:.3f}" if pooled_auc else "  AUC not computable")

# Per-fold breakdown of bot recall — where do the misses come from?
print("\nBot recall by held-out group:")
for grp in sorted(set(g[y == 1])):
    mask = (g == grp)
    tn_, fp_, fn_, tp_ = confusion_matrix(y[mask], oof[mask], labels=[0,1]).ravel()
    rec_ = tp_/(tp_+fn_) if (tp_+fn_) else float("nan")
    print(f"  {grp:<40} n={mask.sum():>3}  recall={rec_:.3f}  (TN={tn_} FP={fp_} FN={fn_} TP={tp_})")

final = RandomForestClassifier(n_estimators=200, max_depth=10,
                               class_weight="balanced", random_state=42).fit(X, y)
print("\nTop 10 feature importances:")
print(pd.Series(final.feature_importances_, index=FEATS).sort_values(ascending=False).head(10).to_string())

(BASE / "models").mkdir(exist_ok=True)
joblib.dump({"model": final, "features": FEATS}, BASE / "models/request_rf.joblib")
json.dump({"pooled_precision": float(prec), "pooled_recall": float(rec),
           "pooled_f1": float(f1), "pooled_fpr": float(fpr),
           "pooled_auc": float(pooled_auc) if pooled_auc else None,
           "human_accuracy": float(tn/(tn+fp)),
           "n_human": int((y == 0).sum()), "n_bot": int((y == 1).sum()),
           "n_groups": int(len(set(g)))},
          open(BASE / "models/request_rf_meta.json", "w"), indent=2)
print("\nSaved models/request_rf.joblib and request_rf_meta.json")
