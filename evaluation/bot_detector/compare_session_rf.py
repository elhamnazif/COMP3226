"""
Compare baseline and Optuna-tuned session-level Random Forest models.

Dataset:
    datasets/session_level/labelled_session_features.csv

Labels:
    0 = Human
    1 = Bot

Evaluation:
    70% training / 30% testing
    3-fold stratified cross-validation inside training data

The test set is not used for hyperparameter tuning.
"""

from pathlib import Path

import pandas as pd

from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import (
    train_test_split,
    StratifiedKFold,
    cross_validate,
)
from sklearn.metrics import (
    accuracy_score,
    precision_score,
    recall_score,
    f1_score,
    classification_report,
    confusion_matrix,
)


# ==================================================
# 1. CONFIGURATION
# ==================================================

BASE_DIR = Path(__file__).resolve().parent
DATASET_DIR = BASE_DIR / "datasets" / "session_level"

DATA_FILE = DATASET_DIR / "labelled_session_features.csv"
FEATURE_FILE = DATASET_DIR / "feature_columns.txt"

RANDOM_STATE = 42
TEST_SIZE = 0.30
CV_SPLITS = 3


# ==================================================
# 2. LOAD DATASET
# ==================================================

print("=" * 70)
print("BASELINE VS OPTUNA RANDOM FOREST COMPARISON")
print("=" * 70)

if not DATA_FILE.exists():
    raise FileNotFoundError(f"Dataset not found: {DATA_FILE}")

if not FEATURE_FILE.exists():
    raise FileNotFoundError(f"Feature file not found: {FEATURE_FILE}")

feature_columns = [
    line.strip()
    for line in FEATURE_FILE.read_text(encoding="utf-8").splitlines()
    if line.strip()
]

df = pd.read_csv(DATA_FILE)

required_columns = feature_columns + ["label"]

missing_columns = [
    column for column in required_columns
    if column not in df.columns
]

if missing_columns:
    raise ValueError(f"Missing columns: {missing_columns}")

df = df[required_columns].copy()

if df.isnull().any().any():
    raise ValueError("Dataset contains missing values.")

X = df[feature_columns]
y = df["label"]

if set(y.unique()) != {0, 1}:
    raise ValueError("Labels must be 0 (Human) and 1 (Bot).")

print(f"\nDataset: {DATA_FILE.name}")
print(f"Total sessions: {len(df)}")
print(f"Human sessions: {(y == 0).sum()}")
print(f"Bot sessions: {(y == 1).sum()}")
print(f"Number of features: {len(feature_columns)}")


# ==================================================
# 3. CREATE FIXED TRAINING AND TESTING SPLIT
# ==================================================

X_train, X_test, y_train, y_test = train_test_split(
    X,
    y,
    test_size=TEST_SIZE,
    random_state=RANDOM_STATE,
    stratify=y,
)

print("\n" + "=" * 70)
print("DATASET SPLIT")
print("=" * 70)

print(f"Training sessions: {len(X_train)}")
print(f"Testing sessions: {len(X_test)}")

print("\nTraining distribution:")
print(y_train.value_counts().sort_index())

print("\nTesting distribution:")
print(y_test.value_counts().sort_index())


# ==================================================
# 4. DEFINE BOTH RANDOM FOREST MODELS
# ==================================================

# Original baseline parameters

baseline_model = RandomForestClassifier(
    n_estimators=200,
    max_depth=None,
    min_samples_split=2,
    min_samples_leaf=1,
    class_weight="balanced",
    random_state=RANDOM_STATE,
    n_jobs=-1,
)


# Best parameters obtained from your 25 Optuna trials

tuned_model = RandomForestClassifier(
    n_estimators=100,
    max_depth=7,
    min_samples_split=4,
    min_samples_leaf=4,
    max_features=None,
    class_weight="balanced",
    random_state=RANDOM_STATE,
    n_jobs=-1,
)


models = {
    "Baseline RF": baseline_model,
    "Optuna RF": tuned_model,
}


# ==================================================
# 5. STRATIFIED CROSS-VALIDATION
# ==================================================

cv = StratifiedKFold(
    n_splits=CV_SPLITS,
    shuffle=True,
    random_state=RANDOM_STATE,
)

cv_results = {}
final_results = {}
feature_importances = {}

print("\n" + "=" * 70)
print("CROSS-VALIDATION")
print("=" * 70)

for model_name, model in models.items():

    print(f"\nEvaluating: {model_name}")

    scores = cross_validate(
        model,
        X_train,
        y_train,
        cv=cv,
        scoring="f1_macro",
        return_train_score=True,
        n_jobs=1,
    )

    train_mean = scores["train_score"].mean()
    validation_mean = scores["test_score"].mean()

    train_std = scores["train_score"].std()
    validation_std = scores["test_score"].std()

    gap = train_mean - validation_mean

    cv_results[model_name] = {
        "Training Macro F1": train_mean,
        "Validation Macro F1": validation_mean,
        "Training F1 Std": train_std,
        "Validation F1 Std": validation_std,
        "Train-Validation Gap": gap,
    }

    print(f"Training macro F1:   {train_mean:.4f} +/- {train_std:.4f}")
    print(
        f"Validation macro F1: {validation_mean:.4f} "
        f"+/- {validation_std:.4f}"
    )
    print(f"Train-validation gap: {gap:.4f}")


# ==================================================
# 6. FIT BOTH MODELS ON FULL TRAINING DATA
# ==================================================

print("\n" + "=" * 70)
print("FINAL HOLDOUT TESTING")
print("=" * 70)

for model_name, model in models.items():

    print("\n" + "-" * 70)
    print(f"MODEL: {model_name}")
    print("-" * 70)

    model.fit(X_train, y_train)

    train_predictions = model.predict(X_train)
    test_predictions = model.predict(X_test)

    # Training metrics

    train_accuracy = accuracy_score(
        y_train,
        train_predictions,
    )

    # Final testing metrics

    test_accuracy = accuracy_score(
        y_test,
        test_predictions,
    )

    test_precision = precision_score(
        y_test,
        test_predictions,
        average="macro",
        zero_division=0,
    )

    test_recall = recall_score(
        y_test,
        test_predictions,
        average="macro",
        zero_division=0,
    )

    test_f1 = f1_score(
        y_test,
        test_predictions,
        average="macro",
        zero_division=0,
    )

    final_results[model_name] = {
        "Training Accuracy": train_accuracy,
        "Testing Accuracy": test_accuracy,
        "Testing Precision": test_precision,
        "Testing Recall": test_recall,
        "Testing Macro F1": test_f1,
    }

    feature_importances[model_name] = model.feature_importances_

    print(f"Training accuracy:  {train_accuracy:.4f}")
    print(f"Testing accuracy:   {test_accuracy:.4f}")
    print(f"Testing precision:  {test_precision:.4f}")
    print(f"Testing recall:     {test_recall:.4f}")
    print(f"Testing macro F1:   {test_f1:.4f}")

    print("\nClassification report:")

    print(
        classification_report(
            y_test,
            test_predictions,
            labels=[0, 1],
            target_names=["Human", "Bot"],
            zero_division=0,
        )
    )

    print("Confusion matrix:")
    print(
        confusion_matrix(
            y_test,
            test_predictions,
            labels=[0, 1],
        )
    )


# ==================================================
# 7. PERFORMANCE COMPARISON TABLE
# ==================================================

print("\n" + "=" * 70)
print("CROSS-VALIDATION COMPARISON")
print("=" * 70)

cv_table = pd.DataFrame(cv_results).T

print(cv_table.round(4).to_string())


print("\n" + "=" * 70)
print("FINAL TESTING COMPARISON")
print("=" * 70)

final_table = pd.DataFrame(final_results).T

print(final_table.round(4).to_string())


# ==================================================
# 8. FEATURE IMPORTANCE COMPARISON
# ==================================================

print("\n" + "=" * 70)
print("FEATURE IMPORTANCE COMPARISON")
print("=" * 70)

importance_table = pd.DataFrame(
    feature_importances,
    index=feature_columns,
)

importance_table.index.name = "Feature"

importance_table = importance_table.sort_values(
    by="Optuna RF",
    ascending=False,
)

print(importance_table.round(4).to_string())


# ==================================================
# 9. PERFORMANCE DIFFERENCES
# ==================================================

print("\n" + "=" * 70)
print("PERFORMANCE DIFFERENCES")
print("=" * 70)

baseline_f1 = final_results["Baseline RF"]["Testing Macro F1"]
tuned_f1 = final_results["Optuna RF"]["Testing Macro F1"]

baseline_accuracy = final_results["Baseline RF"]["Testing Accuracy"]
tuned_accuracy = final_results["Optuna RF"]["Testing Accuracy"]

print(f"Testing accuracy difference: {tuned_accuracy - baseline_accuracy:+.4f}")
print(f"Testing macro F1 difference: {tuned_f1 - baseline_f1:+.4f}")

baseline_cv = cv_results["Baseline RF"]["Validation Macro F1"]
tuned_cv = cv_results["Optuna RF"]["Validation Macro F1"]

print(
    f"CV validation macro F1 difference: "
    f"{tuned_cv - baseline_cv:+.4f}"
)


# ==================================================
# 10. INTERPRETATION
# ==================================================

print("\n" + "=" * 70)
print("INTERPRETATION")
print("=" * 70)

if tuned_cv > baseline_cv:
    print("Optuna RF achieved a higher cross-validation macro F1.")
elif tuned_cv < baseline_cv:
    print("Baseline RF achieved a higher cross-validation macro F1.")
else:
    print("Both models achieved the same cross-validation macro F1.")

if tuned_f1 > baseline_f1:
    print("Optuna RF achieved a higher final testing macro F1.")
elif tuned_f1 < baseline_f1:
    print("Baseline RF achieved a higher final testing macro F1.")
else:
    print("Both models achieved the same final testing macro F1.")

for model_name, result in cv_results.items():

    gap = result["Train-Validation Gap"]

    print(f"\n{model_name}:")

    print(f"Training-validation F1 gap: {gap:.4f}")

    if gap > 0.15:
        print("A relatively large gap may indicate overfitting.")
    elif gap < -0.05:
        print("Validation performance exceeds training performance.")
    else:
        print("No large training-validation F1 gap observed.")

print("\nIMPORTANT LIMITATIONS:")
print("1. Only 36 labelled sessions are available.")
print("2. All labelled bot sessions currently come from one source group.")
print("3. Stratified CV does not prevent group leakage.")
print("4. The holdout test set is not group-independent.")
print("5. Results do not establish generalisation to unseen bot sources.")
print("6. Session-level detection happens after the session ends.")
print("7. This model is not yet integrated as a live request-level detector.")

print("\nComparison completed.")
