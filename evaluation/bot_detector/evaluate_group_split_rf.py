"""
Group-independent Random Forest evaluation.

Trains the tuned RF on three valid group-disjoint splits identified by
evaluate_group_split.py, then reports accuracy / precision / recall /
FPR / F1 on the held-out groups.

Split S3 (train on checkout bots, test on mouse bots) is the honest
generalisation test — it holds out the entire dominant bot family.
"""

import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (
    accuracy_score, precision_score, recall_score,
    f1_score, confusion_matrix, classification_report,
)

DATA = "datasets/session_level/labelled_session_features.csv"
FEATS = [
    "product_browse_count", "cart_view_count", "cart_add_count",
    "cart_remove_count", "cart_update_count", "checkout_submit_count",
]

# Three valid group-independent splits (from evaluate_group_split.py output)
SPLITS = [
    {
        "name": "S1  train=mouse+3human  test=checkout+1human",
        "train": ["bot_mouse_bot", "group_002", "group_003", "group_004"],
        "test":  ["bot_checkout_abandonment", "group_001"],
    },
    {
        "name": "S2  train=mouse+3human  test=checkout+1human (rotate)",
        "train": ["bot_mouse_bot", "group_001", "group_003", "group_004"],
        "test":  ["bot_checkout_abandonment", "group_002"],
    },
    {
        "name": "S3  train=checkout+3human  test=mouse+1human  [HARDEST]",
        "train": ["bot_checkout_abandonment", "group_002", "group_003", "group_004"],
        "test":  ["bot_mouse_bot", "group_001"],
    },
]


def build_rf():
    # Tuned hyperparameters from tune_session_rf.py (Optuna trial 1)
    return RandomForestClassifier(
        n_estimators=100, max_depth=7,
        min_samples_split=4, min_samples_leaf=4,
        class_weight="balanced", random_state=42,
    )


def main() -> None:
    df = pd.read_csv(DATA)

    print("=" * 90)
    print("GROUP-INDEPENDENT RANDOM FOREST EVALUATION")
    print("=" * 90)
    print(f"Total sessions: {len(df)} | Groups: {df.group_id.nunique()}")
    print(f"Hyperparameters: n=100, depth=7, msl=4, msplit=4, balanced")
    print()

    header = f"{'Split':<52} {'acc':>5} {'prec':>5} {'rec':>5} {'f1':>5} {'fpr':>5}"
    print(header)
    print("-" * 90)

    for spec in SPLITS:
        tr = df[df.group_id.isin(spec["train"])].copy()
        te = df[df.group_id.isin(spec["test"])].copy()

        if tr.label.nunique() < 2 or te.label.nunique() < 2:
            print(f"{spec['name']:<52}  single-class side, skipped")
            continue

        model = build_rf()
        model.fit(tr[FEATS], tr.label)
        pred = model.predict(te[FEATS])

        cm = confusion_matrix(te.label, pred, labels=[0, 1])
        tn, fp, fn, tp = cm.ravel()
        fpr = fp / (fp + tn) if (fp + tn) else float("nan")

        acc  = accuracy_score(te.label, pred)
        prec = precision_score(te.label, pred, zero_division=0)
        rec  = recall_score(te.label, pred, zero_division=0)
        f1   = f1_score(te.label, pred, zero_division=0)

        print(f"{spec['name']:<52} {acc:>5.3f} {prec:>5.3f} {rec:>5.3f} {f1:>5.3f} {fpr:>5.3f}")
        print(f"  confusion:  TN={tn}  FP={fp}  FN={fn}  TP={tp}  "
              f"(n_train={len(tr)}, n_test={len(te)})")
        print("  " + classification_report(te.label, pred,
                                            target_names=["human", "bot"],
                                            zero_division=0).replace("\n", "\n  "))
        print()

    print("=" * 90)
    print("INTERPRETATION")
    print("=" * 90)
    print("S1/S2: model sees mouse bots during training, tested on checkout bots.")
    print("S3:    model NEVER sees mouse bots during training. This is the")
    print("       honest generalisation number — quote it in the report.")
    print()


if __name__ == "__main__":
    main()
