"""
Fully nested Leave-One-Group-Out evaluation.

For each outer fold (hold out one group):
  1. Inner LOGO: run Optuna to select hyperparameters on remaining groups
  2. Inner LOGO: select classification threshold on inner OOF
  3. Train final model on all remaining groups with best params
  4. Evaluate on outer held-out group

This is slower than non-nested evaluation but produces defensible estimates:
no information from the held-out group leaks into model or threshold selection.
"""
import warnings
warnings.filterwarnings("ignore")

from pathlib import Path
import json
import numpy as np
import pandas as pd
import optuna
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (
    accuracy_score, balanced_accuracy_score, precision_score, recall_score,
    f1_score, confusion_matrix, roc_auc_score,
)
from sklearn.model_selection import LeaveOneGroupOut

optuna.logging.set_verbosity(optuna.logging.WARNING)

BASE = Path(__file__).resolve().parent
HUMAN = BASE / "datasets/request_level/request_features_labelled.csv"
BOT   = BASE / "datasets/request_level/bot_request_features_labelled.csv"
FEATFILE = BASE / "datasets/request_level/feature_columns.txt"

BASE_FEATS = [l.strip() for l in FEATFILE.read_text().splitlines() if l.strip()]

ENGINEERED = ['rate_rps', 'rate_rps_60', 'cart_per_sec', 'cart_per_req',
              'view_per_req', 'checkout_per_req', 'avg_gap_s', 'route_diversity',
              'action_diversity', 'cart_browse_ratio', 'is_early', 'is_rapid']


def add_engineered_features(df):
    eps, d = 1.0, df.copy()
    d['rate_rps'] = d['requests_so_far'] / (d['elapsed_session_s'] + eps)
    d['rate_rps_60'] = d['requests_last_60s'] / (d['elapsed_session_s'] + eps)
    d['cart_per_sec'] = d['cart_add_count'] / (d['elapsed_session_s'] + eps)
    d['cart_per_req'] = d['cart_add_count'] / (d['requests_so_far'] + eps)
    d['view_per_req'] = d['cart_view_count'] / (d['requests_so_far'] + eps)
    d['checkout_per_req'] = d['checkout_submit_count'] / (d['requests_so_far'] + eps)
    d['avg_gap_s'] = d['elapsed_session_s'] / (d['requests_so_far'] + eps)
    d['route_diversity'] = d['unique_routes_so_far'] / (d['requests_so_far'] + eps)
    d['action_diversity'] = d['unique_actions_so_far'] / (d['requests_so_far'] + eps)
    d['cart_browse_ratio'] = d['cart_add_count'] / (d['product_browse_count'] + eps)
    d['is_early'] = (d['requests_so_far'] < 5).astype(int)
    d['is_rapid'] = (d['requests_last_10s'] >= 5).astype(int)
    return d


def make_rf(params):
    return RandomForestClassifier(random_state=42, **params)


def inner_tune(X, y, g, n_trials=8):
    """Inner Optuna tuning on the outer-training groups only."""
    def objective(trial):
        params = dict(
            n_estimators=trial.suggest_categorical('n_estimators', [50, 100, 200]),
            max_depth=trial.suggest_int('max_depth', 3, 10),
            min_samples_leaf=trial.suggest_int('min_samples_leaf', 2, 6),
            min_samples_split=trial.suggest_int('min_samples_split', 2, 10),
            class_weight=trial.suggest_categorical('class_weight',
                                                   ['balanced', 'balanced_subsample', None]),
        )
        f1s = []
        for tr, te in LeaveOneGroupOut().split(X, y, g):
            if len(np.unique(y[tr])) < 2:
                continue
            m = make_rf(params).fit(X[tr], y[tr])
            f1s.append(f1_score(y[te], m.predict(X[te]), zero_division=0))
        return -np.mean(f1s) if f1s else 1.0
    study = optuna.create_study()
    study.optimize(objective, n_trials=n_trials, show_progress_bar=False)
    return study.best_params


def inner_threshold(X, y, g, params):
    """Select threshold on inner OOF probabilities only."""
    oof_p = np.zeros(len(y))
    for tr, te in LeaveOneGroupOut().split(X, y, g):
        if len(np.unique(y[tr])) < 2:
            continue
        m = make_rf(params).fit(X[tr], y[tr])
        oof_p[te] = m.predict_proba(X[te])[:, 1]
    best_t, best_f1 = 0.5, 0.0
    for t in np.arange(0.1, 0.9, 0.05):
        f1 = f1_score(y, (oof_p >= t).astype(int), zero_division=0)
        if f1 > best_f1:
            best_f1, best_t = f1, float(t)
    return best_t


def main():
    print("=" * 70)
    print("FULLY NESTED LOGO EVALUATION")
    print("  outer folds = final test | inner folds = Optuna + threshold")
    print("=" * 70)

    hum = pd.read_csv(HUMAN)
    bot = pd.read_csv(BOT)
    df = add_engineered_features(pd.concat([hum, bot], ignore_index=True))
    FEATS = BASE_FEATS + ENGINEERED

    X = df[FEATS].fillna(0).values
    y = df['label'].values
    g = df['group_id'].values

    print(f"Total rows: {len(df)} | Groups: {len(set(g))}")
    print(f"Class balance: human={(y==0).sum()}, bot={(y==1).sum()}\n")

    outer_proba = np.zeros(len(y))
    outer_pred = np.zeros(len(y), dtype=int)
    fold_records = []
    fold_thresholds = []

    outer = LeaveOneGroupOut()
    n_outer = len(set(g))
    for i, (tr, te) in enumerate(outer.split(X, y, g)):
        test_group = g[te][0]
        print(f"  Fold {i+1}/{n_outer}: hold out {test_group} (n_test={len(te)})")

        best_params = inner_tune(X[tr], y[tr], g[tr], n_trials=8)
        best_t = inner_threshold(X[tr], y[tr], g[tr], best_params)

        final = make_rf(best_params).fit(X[tr], y[tr])
        p = final.predict_proba(X[te])[:, 1]
        pred = (p >= best_t).astype(int)

        outer_proba[te] = p
        outer_pred[te] = pred
        fold_thresholds.append(float(best_t))

        tn, fp, fn, tp = confusion_matrix(y[te], pred, labels=[0, 1]).ravel()
        fold_records.append({
            'group': str(test_group), 'n_test': int(len(te)),
            'threshold': float(best_t),
            'tn': int(tn), 'fp': int(fp), 'fn': int(fn), 'tp': int(tp),
            'recall': float(tp / (tp + fn)) if (tp + fn) else float('nan'),
        })
        print(f"    params={best_params}")
        print(f"    threshold={best_t}  TN={tn} FP={fp} FN={fn} TP={tp}")

    cm = confusion_matrix(y, outer_pred, labels=[0, 1])
    tn, fp, fn, tp = cm.ravel()
    fpr = fp / (fp + tn) if (fp + tn) else float('nan')
    prec = precision_score(y, outer_pred, zero_division=0)
    rec = recall_score(y, outer_pred, zero_division=0)
    f1 = f1_score(y, outer_pred, zero_division=0)
    acc = accuracy_score(y, outer_pred)
    bal = balanced_accuracy_score(y, outer_pred)
    try:
        auc = roc_auc_score(y, outer_proba)
    except ValueError:
        auc = None

    print("\n" + "=" * 70)
    print("POOLED OUTER-FOLD METRICS (fully nested — defensible estimate)")
    print("=" * 70)
    print(f"  Accuracy:          {acc:.3f}")
    print(f"  Balanced accuracy: {bal:.3f}")
    print(f"  Precision:         {prec:.3f}")
    print(f"  Recall:            {rec:.3f}")
    print(f"  F1:                {f1:.3f}")
    print(f"  FPR:               {fpr:.3f}")
    if auc:
        print(f"  AUC:               {auc:.3f}")
    print(f"  CM:                [[TN={tn} FP={fp}], [FN={fn} TP={tp}]]")
    print(f"  Fold thresholds:   {[round(t,2) for t in fold_thresholds]}")

    out = BASE / 'models/nested_logo_results.json'
    out.parent.mkdir(exist_ok=True)
    json.dump({
        'pooled_accuracy': float(acc),
        'pooled_balanced_accuracy': float(bal),
        'pooled_precision': float(prec),
        'pooled_recall': float(rec),
        'pooled_f1': float(f1),
        'pooled_fpr': float(fpr),
        'pooled_auc': float(auc) if auc else None,
        'cm': {'tn': int(tn), 'fp': int(fp), 'fn': int(fn), 'tp': int(tp)},
        'n_rows': int(len(y)),
        'n_groups': int(n_outer),
        'fold_thresholds': fold_thresholds,
        'folds': fold_records,
    }, open(out, 'w'), indent=2)
    print(f"\nSaved: {out}")


if __name__ == '__main__':
    main()
