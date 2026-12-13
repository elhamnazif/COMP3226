"""
Request-level Random Forest.
Human: 183 requests, 4 groups (group_001..004).
Bot  : 112 requests, 5 groups (direct_api_<run>).
Group-disjoint CV via LeaveOneGroupOut.
"""
import json
from pathlib import Path
import joblib, numpy as np, pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import f1_score, roc_auc_score, confusion_matrix
from sklearn.model_selection import LeaveOneGroupOut

BASE = Path(__file__).resolve().parent
HUMAN = BASE / "datasets/request_level/request_features_labelled.csv"
BOT = BASE / "datasets/request_level/bot_request_features_labelled.csv"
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
                     "f1": None, "auc": None, "note": "single-class train"})
        continue
    m = RandomForestClassifier(n_estimators=200, max_depth=10,
                               class_weight="balanced", random_state=42)
    m.fit(X[tr], y[tr]); p = m.predict(X[te]); pr = m.predict_proba(X[te])[:, 1]
    oof[te] = p
    rows.append({"group": g[te][0], "n_test": len(te),
                 "f1": f1_score(y[te], p, zero_division=0),
                 "auc": roc_auc_score(y[te], pr) if len(np.unique(y[te])) > 1 else None})
res = pd.DataFrame(rows)
print("\nLOGO per-fold:")
print(res.to_string(index=False))
v = res[res.f1.notna()]
print(f"\nLOGO F1  mean={v.f1.mean():.3f}  min={v.f1.min():.3f}  max={v.f1.max():.3f}")
print(f"LOGO AUC mean={v.auc.mean():.3f}" if v.auc.notna().any() else "")

cm = confusion_matrix(y, oof)
print("\nPooled OOF confusion matrix [[TN FP],[FN TP]]:")
print(cm)
tn, fp, fn, tp = cm.ravel()
fpr = fp / (fp + tn) if (fp + tn) else float("nan")
prec = tp / (tp + fp) if (tp + fp) else 0.0
rec = tp / (tp + fn) if (tp + fn) else 0.0
print(f"Precision={prec:.3f}  Recall={rec:.3f}  F1={2*prec*rec/(prec+rec) if (prec+rec) else 0:.3f}  FPR={fpr:.3f}")

final = RandomForestClassifier(n_estimators=200, max_depth=10,
                               class_weight="balanced", random_state=42).fit(X, y)
print("\nTop 10 feature importances:")
print(pd.Series(final.feature_importances_, index=FEATS).sort_values(ascending=False).head(10).to_string())

(BASE / "models").mkdir(exist_ok=True)
joblib.dump({"model": final, "features": FEATS}, BASE / "models/request_rf.joblib")
json.dump({"logo_f1_mean": float(v.f1.mean()), "logo_f1_min": float(v.f1.min()),
           "logo_f1_max": float(v.f1.max()), "pooled_precision": float(prec),
           "pooled_recall": float(rec), "pooled_fpr": float(fpr),
           "n_human": int((y == 0).sum()), "n_bot": int((y == 1).sum()),
           "n_groups": int(len(set(g)))},
          open(BASE / "models/request_rf_meta.json", "w"), indent=2)
print("\nSaved models/request_rf.joblib and request_rf_meta.json")
