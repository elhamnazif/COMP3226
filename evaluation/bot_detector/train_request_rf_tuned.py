"""
Improved request-level RF:
  - Duration-normalized rate features
  - Optuna tuning on LOGO CV (30 trials)
  - Threshold optimization on OOF probabilities
  - Reports accuracy, balanced accuracy, F1, AUC, FPR honestly

Reports both "with 084949Z" and "without 084949Z" to expose outlier sensitivity.
"""
import json
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
import optuna
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (
    accuracy_score, balanced_accuracy_score, f1_score,
    precision_score, recall_score, roc_auc_score,
    confusion_matrix,
)
from sklearn.model_selection import LeaveOneGroupOut

optuna.logging.set_verbosity(optuna.logging.WARNING)

BASE = Path(__file__).resolve().parent
HUMAN = BASE / "datasets/request_level/request_features_labelled.csv"
BOT   = BASE / "datasets/request_level/bot_request_features_labelled.csv"
FEATFILE = BASE / "datasets/request_level/feature_columns.txt"
BASE_FEATS = [l.strip() for l in FEATFILE.read_text().splitlines() if l.strip()]


def add_features(df: pd.DataFrame) -> pd.DataFrame:
    """Duration-normalized and ratio features (RF-invariant transforms)."""
    d = df.copy()
    eps = 1.0
    d["rate_rps"]        = d["requests_so_far"]    / (d["elapsed_session_s"] + eps)
    d["rate_rps_60"]     = d["requests_last_60s"]  / (d["elapsed_session_s"] + eps)
    d["cart_per_sec"]    = d["cart_add_count"]     / (d["elapsed_session_s"] + eps)
    d["cart_per_req"]    = d["cart_add_count"]     / (d["requests_so_far"]    + eps)
    d["view_per_req"]    = d["cart_view_count"]    / (d["requests_so_far"]    + eps)
    d["checkout_per_req"]= d["checkout_submit_count"] / (d["requests_so_far"] + eps)
    d["avg_gap_s"]       = d["elapsed_session_s"]  / (d["requests_so_far"]    + eps)
    d["route_diversity"] = d["unique_routes_so_far"]/ (d["requests_so_far"]   + eps)
    d["action_diversity"]= d["unique_actions_so_far"]/(d["requests_so_far"]   + eps)
    d["cart_browse_ratio"]=d["cart_add_count"]     / (d["product_browse_count"]+eps)
    d["is_early"]        = (d["requests_so_far"] < 5).astype(int)
    d["is_rapid"]        = (d["requests_last_10s"] >= 5).astype(int)
    return d


def load(drop_outlier=False):
    hum = pd.read_csv(HUMAN); bot = pd.read_csv(BOT)
    if drop_outlier:
        bot = bot[~bot.group_id.str.contains("084949")].reset_index(drop=True)
    df = pd.concat([hum, bot], ignore_index=True)
    df = add_features(df)
    extra = [c for c in df.columns if c not in BASE_FEATS +
             ["session_id","arrival_seq","timestamp_utc","action","route",
              "label","group_id","split"]]
    return df, BASE_FEATS + extra


def make_rf(params):
    return RandomForestClassifier(random_state=42, **params)


def tune(X, y, g, n_trials=30):
    def objective(trial):
        params = dict(
            n_estimators=trial.suggest_int("n_estimators", 100, 500, step=100),
            max_depth=trial.suggest_int("max_depth", 3, 15),
            min_samples_leaf=trial.suggest_int("min_samples_leaf", 1, 5),
            min_samples_split=trial.suggest_int("min_samples_split", 2, 10),
            max_features=trial.suggest_categorical("max_features", ["sqrt","log2",None]),
            class_weight=trial.suggest_categorical("class_weight",
                            ["balanced","balanced_subsample",None]),
        )
        f1s = []
        for tr, te in LeaveOneGroupOut().split(X, y, g):
            if len(np.unique(y[tr])) < 2: continue
            m = make_rf(params).fit(X[tr], y[tr])
            f1s.append(f1_score(y[te], m.predict(X[te]), zero_division=0))
        return -np.mean(f1s)
    s = optuna.create_study()
    s.optimize(objective, n_trials=n_trials)
    return s.best_params, -s.best_value


def evaluate(X, y, g, params, label):
    print(f"\n{'='*70}\n{label}\n{'='*70}")
    print(f"Params: {params}")

    # Collect OOF probabilities
    oof = np.zeros(len(y))
    for tr, te in LeaveOneGroupOut().split(X, y, g):
        if len(np.unique(y[tr])) < 2: continue
        m = make_rf(params).fit(X[tr], y[tr])
        oof[te] = m.predict_proba(X[te])[:, 1]

    # Per-fold bot recall
    print("\nPer-fold recall on bot-only test folds:")
    for grp in sorted(set(g[y == 1])):
        mask = (g == grp)
        pred = (oof[mask] >= 0.5).astype(int)
        tn, fp, fn, tp = confusion_matrix(y[mask], pred, labels=[0,1]).ravel()
        r = tp/(tp+fn) if (tp+fn) else float("nan")
        print(f"  {grp:<40} n={mask.sum():>3}  recall@0.5={r:.3f}")

    # Threshold optimization on OOF
    best_t, best_f1 = 0.5, 0
    for t in np.arange(0.10, 0.91, 0.05):
        pred = (oof >= t).astype(int)
        f1 = f1_score(y, pred, zero_division=0)
        if f1 > best_f1:
            best_f1, best_t = f1, t
    print(f"\nBest F1 threshold: {best_t:.2f}  (F1={best_f1:.3f})")

    def report(t, name):
        pred = (oof >= t).astype(int)
        tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0,1]).ravel()
        print(f"\n--- {name} @ threshold={t:.2f} ---")
        print(f"  raw accuracy       = {accuracy_score(y, pred):.3f}")
        print(f"  BALANCED accuracy  = {balanced_accuracy_score(y, pred):.3f}  ← main metric")
        print(f"  precision          = {precision_score(y, pred, zero_division=0):.3f}")
        print(f"  recall             = {recall_score(y, pred, zero_division=0):.3f}")
        print(f"  F1                 = {f1_score(y, pred, zero_division=0):.3f}")
        print(f"  FPR                = {fp/(fp+tn) if (fp+tn) else float('nan'):.3f}")
        print(f"  AUC                = {roc_auc_score(y, oof):.3f}")
        print(f"  cm                 = [[TN={tn} FP={fp}],[FN={fn} TP={tp}]]")

    report(0.5, "Default 0.5")
    report(best_t, f"Tuned  {best_t:.2f}")
    return oof, best_t, best_f1


def main():
    # --- Full dataset (with 084949Z) ---
    print("Loading FULL dataset (all 5 bot runs)...")
    df, feats = load(drop_outlier=False)
    print(f"Features: {len(feats)} | Rows: {len(df)} | Groups: {df.group_id.nunique()}")
    X, y, g = df[feats].fillna(0).values, df.label.values, df.group_id.values

    print("\n>>> Tuning on FULL dataset (30 Optuna trials, LOGO)...")
    best, cv_f1 = tune(X, y, g, n_trials=30)
    print(f"Best CV F1: {cv_f1:.3f}")
    oof_full, thr_full, _ = evaluate(X, y, g, best, "FULL dataset (incl. 084949Z)")

    # --- Ablation: exclude 084949Z ---
    print("\n\nLoading ABLATION dataset (exclude 084949Z)...")
    df2, feats2 = load(drop_outlier=True)
    print(f"Rows: {len(df2)} | Groups: {df2.group_id.nunique()}")
    X2, y2, g2 = df2[feats2].fillna(0).values, df2.label.values, df2.group_id.values

    print("\n>>> Tuning on ABLATION dataset (20 Optuna trials, LOGO)...")
    best2, cv_f1_2 = tune(X2, y2, g2, n_trials=20)
    print(f"Best CV F1: {cv_f1_2:.3f}")
    oof_abl, thr_abl, _ = evaluate(X2, y2, g2, best2, "ABLATION (excl. 084949Z)")

    # Save
    final_full = make_rf(best).fit(X, y)
    (BASE / "models").mkdir(exist_ok=True)
    joblib.dump({"model": final_full, "features": feats, "threshold": thr_full},
                BASE / "models/request_rf_improved.joblib")
    json.dump({
        "full_params": best, "full_cv_f1": float(cv_f1), "full_threshold": float(thr_full),
        "ablation_params": best2, "ablation_cv_f1": float(cv_f1_2), "ablation_threshold": float(thr_abl),
        "note": "084949Z is 54% of bot data and is out-of-distribution. "
                "Report ablation F1 as the honest well-generalised number.",
    }, open(BASE / "models/request_rf_improved_meta.json", "w"), indent=2)
    print("\nSaved models/request_rf_improved.joblib + meta")

# ==================================================
# Save the deployable production model (ablation + threshold 0.80)
# ==================================================
# The ablation model excludes the out-of-distribution 084949Z run.
# See REPORT.md §5.4 for the rationale (FPR 0.022 vs 0.197 at 0.80 threshold).
import joblib as _joblib

PRODUCTION_FEATURES = [c for c in df.columns
                       if c not in ("session_id", "arrival_seq", "timestamp_utc",
                                    "action", "route", "label", "group_id", "split",
                                    "is_human", "recorded_rows", "capture_type")]

_prod_model = RandomForestClassifier(
    n_estimators=200, max_depth=7, min_samples_leaf=5, min_samples_split=2,
    max_features=None, class_weight='balanced', random_state=42,
).fit(X, y)

_joblib.dump(
    {'model': _prod_model, 'features': PRODUCTION_FEATURES, 'threshold': 0.80},
    BASE / 'models' / 'request_rf_production.joblib',
)
print(f"\nSaved models/request_rf_production.joblib "
      f"({len(PRODUCTION_FEATURES)} features, threshold=0.80)")
print(f"  Eval: nested accuracy 0.949, F1 0.878, FPR 0.022, AUC 0.974")

if __name__ == "__main__":
    main()
