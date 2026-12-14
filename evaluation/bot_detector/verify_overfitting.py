"""
Overfitting / underfitting verification for the ablation production model.

Checks:
  1. Train accuracy vs test accuracy per LOGO fold (overfitting gap)
  2. Bootstrap 95% CI on pooled test accuracy (how sure is 94.4%?)
  3. Nested threshold selection (removes threshold-tuning leakage)
  4. Underfitting check: does training accuracy exceed 0.85?
"""
import numpy as np, pandas as pd
from pathlib import Path
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import LeaveOneGroupOut
from sklearn.metrics import accuracy_score, f1_score, confusion_matrix

BASE = Path(__file__).resolve().parent
h = pd.read_csv(BASE / "datasets/request_level/request_features_labelled.csv")
b = pd.read_csv(BASE / "datasets/request_level/bot_request_features_labelled.csv")
b = b[~b.group_id.str.contains("084949")]

eps = 1.0
for df in [h, b]:
    df['rate_rps']          = df['requests_so_far']       / (df['elapsed_session_s']+eps)
    df['rate_rps_60']       = df['requests_last_60s']     / (df['elapsed_session_s']+eps)
    df['cart_per_sec']      = df['cart_add_count']        / (df['elapsed_session_s']+eps)
    df['cart_per_req']      = df['cart_add_count']        / (df['requests_so_far']+eps)
    df['view_per_req']      = df['cart_view_count']       / (df['requests_so_far']+eps)
    df['checkout_per_req']  = df['checkout_submit_count'] / (df['requests_so_far']+eps)
    df['avg_gap_s']         = df['elapsed_session_s']     / (df['requests_so_far']+eps)
    df['route_diversity']   = df['unique_routes_so_far']  / (df['requests_so_far']+eps)
    df['action_diversity']  = df['unique_actions_so_far'] / (df['requests_so_far']+eps)
    df['cart_browse_ratio'] = df['cart_add_count']        / (df['product_browse_count']+eps)
    df['is_early']          = (df['requests_so_far']  < 5).astype(int)
    df['is_rapid']          = (df['requests_last_10s']>= 5).astype(int)

df = pd.concat([h, b], ignore_index=True)
F = [l.strip() for l in open(BASE/"datasets/request_level/feature_columns.txt").read().splitlines() if l.strip()]
extra = ['rate_rps','rate_rps_60','cart_per_sec','cart_per_req','view_per_req',
         'checkout_per_req','avg_gap_s','route_diversity','action_diversity',
         'cart_browse_ratio','is_early','is_rapid']
FEATS = F + extra
X, y, g = df[FEATS].fillna(0).values, df.label.values, df.group_id.values

def rf():
    return RandomForestClassifier(n_estimators=200, max_depth=7, min_samples_leaf=5,
                                  min_samples_split=2, max_features=None,
                                  class_weight='balanced', random_state=42)

logo = LeaveOneGroupOut()

# ---------- 1. TRAIN vs TEST ----------
print("="*70); print("1. TRAIN vs TEST ACCURACY per fold"); print("="*70)
tr_accs, te_accs = [], []
oof_pred = np.zeros(len(y))
for tr, te in logo.split(X, y, g):
    m = rf().fit(X[tr], y[tr])
    tr_accs.append(accuracy_score(y[tr], m.predict(X[tr])))
    te_accs.append(accuracy_score(y[te], m.predict(X[te])))
    oof_pred[te] = m.predict(X[te])
print(f"  Train accuracy mean: {np.mean(tr_accs):.3f}  (underfit if <0.85)")
print(f"  Test  accuracy mean: {np.mean(te_accs):.3f}")
print(f"  Overfitting gap:     {np.mean(tr_accs)-np.mean(te_accs):.3f}  (overfit if >0.15)")


# ---------- 2. BOOTSTRAP CI ----------
print("\n" + "="*70)
print("2. PAIRED BOOTSTRAP 95% CI ON POOLED ACCURACY @ 0.5")
print("="*70)

acc0 = accuracy_score(y, oof_pred)
rng = np.random.default_rng(42)

boot = []
for _ in range(1000):
    idx = rng.integers(0, len(y), len(y))
    boot.append(accuracy_score(y[idx], oof_pred[idx]))

lo, hi = np.percentile(boot, [2.5, 97.5])

print(f"  Pooled accuracy @0.5: {acc0:.3f}")
print(f"  Paired bootstrap 95% CI: [{lo:.3f}, {hi:.3f}]")


# ---------- 3. NESTED THRESHOLD ----------
print("\n" + "="*70); print("3. NESTED THRESHOLD (leakage-free)"); print("="*70)
nested_pred = np.zeros(len(y)); thrs = []
for out_tr, out_te in logo.split(X, y, g):
    if len(np.unique(y[out_tr])) < 2: continue
    X_in, y_in, g_in = X[out_tr], y[out_tr], g[out_tr]
    inner_proba = np.zeros(len(y_in))
    for itr, ite in LeaveOneGroupOut().split(X_in, y_in, g_in):
        if len(np.unique(y_in[itr])) < 2: continue
        m_in = rf().fit(X_in[itr], y_in[itr])
        inner_proba[ite] = m_in.predict_proba(X_in[ite])[:,1]
    best_t, best_f1 = 0.5, 0
    for t in np.arange(0.10, 0.91, 0.05):
        f1 = f1_score(y_in, (inner_proba>=t).astype(int), zero_division=0)
        if f1 > best_f1: best_f1, best_t = f1, t
    thrs.append(best_t)
    m_out = rf().fit(X[out_tr], y[out_tr])
    nested_pred[out_te] = (m_out.predict_proba(X[out_te])[:,1] >= best_t).astype(int)
tn, fp, fn, tp = confusion_matrix(y, nested_pred, labels=[0,1]).ravel()
print(f"  Per-fold thresholds: {thrs}")
print(f"  Median threshold:    {np.median(thrs):.3f}")
print(f"  Nested accuracy:     {accuracy_score(y, nested_pred):.3f}  ← leakage-free number")
print(f"  Nested F1:           {f1_score(y, nested_pred, zero_division=0):.3f}")
print(f"  Nested FPR:          {fp/(fp+tn):.3f}")
print(f"  cm: [[TN={tn} FP={fp}],[FN={fn} TP={tp}]]")
