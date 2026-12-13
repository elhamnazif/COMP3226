"""
Rule-based baseline detector.

Rule: flag as bot if
    (cart_add_count >= 3 AND checkout_submit_count == 0)
    OR
    (cart_view_count >= 9 AND checkout_submit_count == 0)

Rationale: bots repeatedly add to cart without ever completing checkout,
which distinguishes them from genuine shoppers who either check out or
browse without adding to cart.

Reports the same metrics as evaluate_group_split_rf.py for direct comparison.
"""

import pandas as pd
from sklearn.metrics import (
    accuracy_score, precision_score, recall_score,
    f1_score, confusion_matrix, classification_report,
)

DATA = "datasets/session_level/labelled_session_features.csv"

SPLITS = [
    {"name": "S1  train=mouse+3human  test=checkout+1human",
     "test": ["bot_checkout_abandonment", "group_001"]},
    {"name": "S2  train=mouse+3human  test=checkout+1human (rotate)",
     "test": ["bot_checkout_abandonment", "group_002"]},
    {"name": "S3  train=checkout+3human  test=mouse+1human  [HARDEST]",
     "test": ["bot_mouse_bot", "group_001"]},
]


def rule_predict(df: pd.DataFrame) -> pd.Series:
    cond_a = (df["cart_add_count"] >= 3) & (df["checkout_submit_count"] == 0)
    cond_b = (df["cart_view_count"] >= 9) & (df["checkout_submit_count"] == 0)
    return (cond_a | cond_b).astype(int)


def main() -> None:
    df = pd.read_csv(DATA)

    print("=" * 90)
    print("RULE-BASED BASELINE EVALUATION")
    print("=" * 90)
    print("Rule: (cart_add>=3 OR cart_view>=9) AND checkout_submit==0")
    print()

    print(f"{'Split':<52} {'acc':>5} {'prec':>5} {'rec':>5} {'f1':>5} {'fpr':>5}")
    print("-" * 90)

    for spec in SPLITS:
        te = df[df.group_id.isin(spec["test"])].copy()
        pred = rule_predict(te)

        cm = confusion_matrix(te.label, pred, labels=[0, 1])
        tn, fp, fn, tp = cm.ravel()
        fpr = fp / (fp + tn) if (fp + tn) else float("nan")

        print(f"{spec['name']:<52} "
              f"{accuracy_score(te.label, pred):>5.3f} "
              f"{precision_score(te.label, pred, zero_division=0):>5.3f} "
              f"{recall_score(te.label, pred, zero_division=0):>5.3f} "
              f"{f1_score(te.label, pred, zero_division=0):>5.3f} "
              f"{fpr:>5.3f}")
        print(f"  confusion: TN={tn} FP={fp} FN={fn} TP={tp}")
        print()

    # Whole-dataset rule performance (no split — for context)
    print("=" * 90)
    print("WHOLE-DATASET RULE PERFORMANCE (no split, context only)")
    print("=" * 90)
    pred_all = rule_predict(df)
    print(classification_report(df.label, pred_all,
                                target_names=["human", "bot"],
                                zero_division=0))
    print("Confusion matrix:")
    print(confusion_matrix(df.label, pred_all, labels=[0, 1]))
    print("\nNote: no-split metrics are optimistic. Use the S1/S2/S3 table")
    print("      above for the RF-vs-rule comparison in the report.")


if __name__ == "__main__":
    main()
