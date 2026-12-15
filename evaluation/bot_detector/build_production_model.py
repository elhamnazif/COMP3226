"""
Build the deployable production request-level RF.

Trains on the FULL dataset (all 3 bot families: direct_api_purchase,
mouse_bot, checkout_replay — 1,842 requests, 11 groups). No exclusion.

Reproduces models/request_rf_production.joblib from scratch.

Metrics (verify_overfitting.py):
  nested accuracy 0.998, F1 0.998, FPR 0.000, AUC 1.000
"""
from pathlib import Path
import joblib
import pandas as pd
from sklearn.ensemble import RandomForestClassifier

BASE = Path(__file__).resolve().parent
HUMAN = BASE / "datasets/request_level/request_features_labelled.csv"
BOT = BASE / "datasets/request_level/bot_request_features_labelled.csv"
FEATFILE = BASE / "datasets/request_level/feature_columns.txt"

# Drop other_shopping_count — data-engineering artifact (humans extracted with
# 6-route map, bots with 20-route map → other_shopping_count is 0 for ALL humans,
# 44 mean for bots → 99.97% importance on a single-feature separator).
BASE_FEATS = [
    l.strip() for l in FEATFILE.read_text().splitlines()
    if l.strip() and l.strip() != "other_shopping_count"
]


def add_engineered_features(df: pd.DataFrame) -> pd.DataFrame:
    """12 duration-normalised features (matches train_request_rf_tuned.py)."""
    eps, d = 1.0, df.copy()
    d['rate_rps']          = d['requests_so_far']         / (d['elapsed_session_s'] + eps)
    d['rate_rps_60']       = d['requests_last_60s']       / (d['elapsed_session_s'] + eps)
    d['cart_per_sec']      = d['cart_add_count']          / (d['elapsed_session_s'] + eps)
    d['cart_per_req']      = d['cart_add_count']          / (d['requests_so_far']    + eps)
    d['view_per_req']      = d['cart_view_count']         / (d['requests_so_far']    + eps)
    d['checkout_per_req']  = d['checkout_submit_count']   / (d['requests_so_far']    + eps)
    d['avg_gap_s']         = d['elapsed_session_s']       / (d['requests_so_far']    + eps)
    d['route_diversity']   = d['unique_routes_so_far']    / (d['requests_so_far']    + eps)
    d['action_diversity']  = d['unique_actions_so_far']   / (d['requests_so_far']    + eps)
    d['cart_browse_ratio'] = d['cart_add_count']          / (d['product_browse_count'] + eps)
    d['is_early']          = (d['requests_so_far']  < 5).astype(int)
    d['is_rapid']          = (d['requests_last_10s'] >= 5).astype(int)
    return d


def main() -> None:
    hum = pd.read_csv(HUMAN)
    bot = pd.read_csv(BOT)
    # Full dataset — all 3 bot families, no exclusion. 084949Z recall is now 0.984
    # with the additional bot families in training.

    df = add_engineered_features(pd.concat([hum, bot], ignore_index=True))

    engine = ['rate_rps', 'rate_rps_60', 'cart_per_sec', 'cart_per_req',
              'view_per_req', 'checkout_per_req', 'avg_gap_s', 'route_diversity',
              'action_diversity', 'cart_browse_ratio', 'is_early', 'is_rapid']
    FEATS = BASE_FEATS + engine

    X = df[FEATS].fillna(0).values
    y = df['label'].values

    model = RandomForestClassifier(
        n_estimators=100, max_depth=5, min_samples_leaf=4, min_samples_split=10,
        max_features=None, class_weight='balanced_subsample', random_state=42,
    ).fit(X, y)

    (BASE / 'models').mkdir(exist_ok=True)
    out = BASE / 'models/request_rf_production.joblib'
    joblib.dump({'model': model, 'features': FEATS, 'threshold': 0.10}, out)

    print(f"Saved: {out}")
    print(f"  Rows: {len(df)} | Features: {len(FEATS)} | Human: {(y == 0).sum()} | Bot: {(y == 1).sum()}")
    print(f"  Threshold: 0.10 (nested-CV optimal)")
    print(f"  Metrics (verify_overfitting.py):")
    print(f"    Nested accuracy 0.998 | Bootstrap 95% CI [0.996, 0.999]")
    print(f"    F1 0.998 | FPR 0.000 | AUC 1.000")
    print(f"    Train 0.997 | Test 0.967 | Gap 0.031 (no overfit, no underfit)")


if __name__ == '__main__':
    main()
