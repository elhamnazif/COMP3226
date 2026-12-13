"""
Optuna hyperparameter tuning for the session-level Random Forest bot detector.

Dataset:
    datasets/session_level/labelled_session_features.csv

Labels:
    0 = Human
    1 = Bot

Important:
    - The baseline train_session_rf.py is not modified.
    - Optuna uses cross-validation on the training split only.
    - The holdout test set is used only for final evaluation.
    - This is exploratory evaluation because the current bot data
      comes from only one independent bot source group.
"""

from pathlib import Path

import optuna
import pandas as pd

from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
)
from sklearn.model_selection import (
    train_test_split,
    StratifiedKFold,
    cross_validate,
)


# --------------------------------------------------
# 1. Configuration
# --------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent
DATASET_DIR = BASE_DIR / "datasets" / "session_level"

DATA_FILE = DATASET_DIR / "labelled_session_features.csv"
FEATURE_FILE = DATASET_DIR / "feature_columns.txt"

RANDOM_STATE = 42
TEST_SIZE = 0.30

N_TRIALS = 25
CV_SPLITS = 3


# --------------------------------------------------
# 2. Load dataset
# --------------------------------------------------

print("=" * 65)
print("OPTUNA RANDOM FOREST - SESSION-LEVEL BOT DETECTOR")
print("=" * 65)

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
    raise ValueError(
        f"Dataset is missing required columns: {missing_columns}"
    )

df = df[required_columns].copy()

if df.isnull().any().any():
    raise ValueError("Dataset contains missing values.")

X = df[feature_columns]
y = df["label"]

if set(y.unique()) != {0, 1}:
    raise ValueError("Labels must contain both 0 (Human) and 1 (Bot).")

if y.value_counts().min() < CV_SPLITS + 1:
    raise ValueError(
        "Not enough samples in the minority class for the selected "
        "holdout split and cross-validation."
    )

print(f"\nDataset: {DATA_FILE.name}")
print(f"Total sessions: {len(df)}")
print(f"Human sessions: {(y == 0).sum()}")
print(f"Bot sessions: {(y == 1).sum()}")
print(f"Features: {len(feature_columns)}")

print("\nFeatures:")
for feature in feature_columns:
    print(f"  - {feature}")


# --------------------------------------------------
# 3. Create one fixed holdout split
# --------------------------------------------------

X_train, X_test, y_train, y_test = train_test_split(
    X,
    y,
    test_size=TEST_SIZE,
    random_state=RANDOM_STATE,
    stratify=y,
)

print("\n" + "-" * 65)
print("HOLDOUT SPLIT")
print("-" * 65)

print(f"Training sessions: {len(X_train)}")
print(f"Testing sessions: {len(X_test)}")

print("\nTraining class distribution:")
print(y_train.value_counts().sort_index())

print("\nTesting class distribution:")
print(y_test.value_counts().sort_index())


# --------------------------------------------------
# 4. Cross-validation setup
# --------------------------------------------------

cv = StratifiedKFold(
    n_splits=CV_SPLITS,
    shuffle=True,
    random_state=RANDOM_STATE,
)


# --------------------------------------------------
# 5. Define Optuna objective
# --------------------------------------------------

def objective(trial):

    params = {
        "n_estimators": trial.suggest_int(
            "n_estimators", 100, 400, step=100
        ),

        "max_depth": trial.suggest_categorical(
            "max_depth", [None, 3, 5, 7, 10]
        ),

        "min_samples_split": trial.suggest_int(
            "min_samples_split", 2, 10
        ),

        "min_samples_leaf": trial.suggest_int(
            "min_samples_leaf", 1, 5
        ),

        "max_features": trial.suggest_categorical(
            "max_features", ["sqrt", "log2", None]
        ),

        "class_weight": trial.suggest_categorical(
            "class_weight", [None, "balanced"]
        ),

        "random_state": RANDOM_STATE,
        "n_jobs": -1,
    }

    model = RandomForestClassifier(**params)

    scores = cross_validate(
        model,
        X_train,
        y_train,
        cv=cv,
        scoring="f1_macro",
        return_train_score=True,
        n_jobs=1,
    )

    mean_validation_f1 = scores["test_score"].mean()

    trial.set_user_attr(
        "validation_f1_std",
        float(scores["test_score"].std()),
    )

    trial.set_user_attr(
        "training_f1_mean",
        float(scores["train_score"].mean()),
    )

    return mean_validation_f1


# --------------------------------------------------
# 6. Run Optuna optimisation
# --------------------------------------------------

print("\n" + "-" * 65)
print("OPTUNA HYPERPARAMETER OPTIMISATION")
print("-" * 65)

sampler = optuna.samplers.TPESampler(seed=RANDOM_STATE)

study = optuna.create_study(
    direction="maximize",
    sampler=sampler,
    study_name="session_level_random_forest",
)

study.optimize(
    objective,
    n_trials=N_TRIALS,
    show_progress_bar=False,
)

print(f"\nCompleted trials: {len(study.trials)}")

print("\nBest cross-validation macro F1:")
print(f"{study.best_value:.4f}")

print("\nBest hyperparameters:")
for parameter, value in study.best_params.items():
    print(f"  {parameter}: {value}")

best_trial = study.best_trial

print("\nBest trial validation F1 standard deviation:")
print(f"{best_trial.user_attrs['validation_f1_std']:.4f}")

print("\nBest trial training macro F1:")
print(f"{best_trial.user_attrs['training_f1_mean']:.4f}")


# --------------------------------------------------
# 7. Re-evaluate selected parameters using CV
# --------------------------------------------------

print("\n" + "-" * 65)
print("CROSS-VALIDATION RESULTS FOR BEST MODEL")
print("-" * 65)

best_model = RandomForestClassifier(
    **study.best_params,
    random_state=RANDOM_STATE,
    n_jobs=-1,
)

best_cv_results = cross_validate(
    best_model,
    X_train,
    y_train,
    cv=cv,
    scoring="f1_macro",
    return_train_score=True,
    n_jobs=1,
)

train_cv_mean = best_cv_results["train_score"].mean()
validation_cv_mean = best_cv_results["test_score"].mean()

print(
    f"Training macro F1:   "
    f"{train_cv_mean:.4f} "
    f"+/- {best_cv_results['train_score'].std():.4f}"
)

print(
    f"Validation macro F1: "
    f"{validation_cv_mean:.4f} "
    f"+/- {best_cv_results['test_score'].std():.4f}"
)

print(f"Train-validation gap: {train_cv_mean - validation_cv_mean:.4f}")


# --------------------------------------------------
# 8. Train best model on full training split
# --------------------------------------------------

best_model.fit(X_train, y_train)

train_predictions = best_model.predict(X_train)
test_predictions = best_model.predict(X_test)

train_accuracy = accuracy_score(y_train, train_predictions)
test_accuracy = accuracy_score(y_test, test_predictions)

test_macro_f1 = f1_score(
    y_test,
    test_predictions,
    average="macro",
)

print("\n" + "-" * 65)
print("FINAL HOLDOUT EVALUATION")
print("-" * 65)

print(f"Training accuracy: {train_accuracy:.4f}")
print(f"Testing accuracy:  {test_accuracy:.4f}")
print(f"Testing macro F1:  {test_macro_f1:.4f}")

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
print(confusion_matrix(y_test, test_predictions, labels=[0, 1]))

print("\nConfusion matrix interpretation:")
tn, fp, fn, tp = confusion_matrix(
    y_test,
    test_predictions,
    labels=[0, 1],
).ravel()

print(f"True Negatives (Human correctly identified): {tn}")
print(f"False Positives (Human incorrectly flagged): {fp}")
print(f"False Negatives (Bot missed): {fn}")
print(f"True Positives (Bot correctly identified): {tp}")


# --------------------------------------------------
# 9. Feature importance
# --------------------------------------------------

print("\n" + "-" * 65)
print("FEATURE IMPORTANCE")
print("-" * 65)

importance_df = pd.DataFrame({
    "Feature": feature_columns,
    "Importance": best_model.feature_importances_,
})

importance_df = importance_df.sort_values(
    by="Importance",
    ascending=False,
)

print(importance_df.to_string(index=False))


# --------------------------------------------------
# 10. Overfitting and limitations
# --------------------------------------------------

print("\n" + "=" * 65)
print("INTERPRETATION AND LIMITATIONS")
print("=" * 65)

gap = train_accuracy - test_accuracy

print(f"Training-testing accuracy gap: {gap:.4f}")

if gap > 0.15:
    print("Warning: A relatively large accuracy gap may indicate overfitting.")
elif gap < -0.05:
    print(
        "Testing accuracy exceeds training accuracy. "
        "This can happen with a small dataset."
    )
else:
    print("No large training-testing accuracy gap observed.")

print("\nImportant limitations:")
print("1. The dataset contains only 36 labelled sessions.")
print("2. All labelled bot sessions currently come from one source group.")
print("3. Stratified CV does not prevent sessions from the same group")
print("   appearing in both training and validation folds.")
print("4. The holdout split is not a group-independent evaluation.")
print("5. Results do not establish generalisation to unseen bot sources.")
print("6. Session-level features are available after a session ends.")
print("   This model is not a live per-request detector.")

print("\nDo not interpret a high score as proof of robust generalisation.")
print("Collect more independent human and bot groups before making")
print("strong performance claims.")

print("\nOptuna tuning completed.")
