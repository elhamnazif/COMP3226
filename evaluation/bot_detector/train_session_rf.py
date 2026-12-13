"""
COMP3226 - Session-Level Bot Detection
Random Forest training and exploratory evaluation.

Labels:
    0 = Human
    1 = Bot

IMPORTANT:
This is an exploratory offline demonstration.
The available bot sessions come from one bot source group,
so a random train/test split cannot demonstrate generalisation
to previously unseen bot sources.
"""

from pathlib import Path
import sys

import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import train_test_split
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
)


# --------------------------------------------------
# 1. Paths and configuration
# --------------------------------------------------

SCRIPT_DIR = Path(__file__).resolve().parent
DATASET_DIR = SCRIPT_DIR / "datasets" / "session_level"

FEATURE_FILE = DATASET_DIR / "feature_columns.txt"

RANDOM_STATE = 42
TEST_SIZE = 0.30


# --------------------------------------------------
# 2. Load feature names
# --------------------------------------------------

if not FEATURE_FILE.exists():
    raise FileNotFoundError(
        f"Feature list not found: {FEATURE_FILE}"
    )

with open(FEATURE_FILE, "r", encoding="utf-8") as file:
    FEATURE_COLUMNS = [
        line.strip()
        for line in file
        if line.strip()
    ]

print("=" * 60)
print("COMP3226 SESSION-LEVEL RANDOM FOREST")
print("=" * 60)

print("\nFeatures:")
for feature in FEATURE_COLUMNS:
    print(f"- {feature}")


# --------------------------------------------------
# 3. Locate the labelled session dataset
# --------------------------------------------------

required_columns = {
    "session_id",
    "label",
    "group_id",
    *FEATURE_COLUMNS,
}

candidate_files = []

for csv_file in DATASET_DIR.glob("*.csv"):
    try:
        columns = set(pd.read_csv(csv_file, nrows=0).columns)

        if required_columns.issubset(columns):
            candidate_files.append(csv_file)

    except Exception as error:
        print(f"Skipping {csv_file.name}: {error}")

if len(candidate_files) == 0:
    raise FileNotFoundError(
        "No labelled session CSV containing all required "
        f"columns was found in {DATASET_DIR}"
    )

if len(candidate_files) > 1:
    filenames = [file.name for file in candidate_files]
    raise RuntimeError(
        "More than one matching CSV was found. "
        "Please select the labelled dataset explicitly:\n"
        + "\n".join(filenames)
    )

DATA_FILE = candidate_files[0]

print(f"\nDataset: {DATA_FILE.name}")


# --------------------------------------------------
# 4. Load and validate dataset
# --------------------------------------------------

data = pd.read_csv(DATA_FILE)

print(f"Total sessions: {len(data)}")

if data.empty:
    raise ValueError("The dataset is empty.")

if data[FEATURE_COLUMNS + ["label"]].isnull().any().any():
    raise ValueError(
        "Missing values were found in the features or labels."
    )

if not set(data["label"].unique()).issubset({0, 1}):
    raise ValueError("Labels must be 0 (human) or 1 (bot).")

if data["label"].nunique() != 2:
    raise ValueError(
        "Both human and bot sessions are required."
    )

data[FEATURE_COLUMNS] = data[FEATURE_COLUMNS].apply(
    pd.to_numeric,
    errors="raise"
)

print("\nClass distribution:")
print("Human (0):", int((data["label"] == 0).sum()))
print("Bot (1):", int((data["label"] == 1).sum()))


# --------------------------------------------------
# 5. Prepare input features and target labels
# --------------------------------------------------

X = data[FEATURE_COLUMNS]
y = data["label"]

# Check whether both classes have enough samples
class_counts = y.value_counts()

if class_counts.min() < 2:
    raise ValueError(
        "Each class needs at least two sessions for this split."
    )

X_train, X_test, y_train, y_test = train_test_split(
    X,
    y,
    test_size=TEST_SIZE,
    random_state=RANDOM_STATE,
    stratify=y
)

print("\nTraining sessions:", len(X_train))
print("Testing sessions:", len(X_test))


# --------------------------------------------------
# 6. Train Random Forest
# --------------------------------------------------

model = RandomForestClassifier(
    n_estimators=200,
    max_depth=None,
    min_samples_split=2,
    min_samples_leaf=1,
    class_weight="balanced",
    random_state=RANDOM_STATE,
    n_jobs=-1
)

print("\nTraining Random Forest...")

model.fit(X_train, y_train)

print("Training completed.")


# --------------------------------------------------
# 7. Make predictions
# --------------------------------------------------

y_pred = model.predict(X_test)


# --------------------------------------------------
# 8. Evaluate model performance
# --------------------------------------------------

accuracy = accuracy_score(y_test, y_pred)

print("\n" + "=" * 60)
print("MODEL EVALUATION")
print("=" * 60)

print(f"\nAccuracy: {accuracy:.4f} ({accuracy * 100:.2f}%)")

print("\nClassification Report:")
print(
    classification_report(
        y_test,
        y_pred,
        labels=[0, 1],
        target_names=["Human", "Bot"],
        zero_division=0
    )
)

print("Confusion Matrix:")
print("Rows = Actual class; Columns = Predicted class")
print("Order: Human (0), Bot (1)")

matrix = confusion_matrix(
    y_test,
    y_pred,
    labels=[0, 1]
)

print(matrix)

tn, fp, fn, tp = matrix.ravel()

print("\nDetailed results:")
print("True Negatives (TN):", tn)
print("False Positives (FP):", fp)
print("False Negatives (FN):", fn)
print("True Positives (TP):", tp)


# --------------------------------------------------
# 9. Feature importance
# --------------------------------------------------

importance = pd.DataFrame({
    "Feature": FEATURE_COLUMNS,
    "Importance": model.feature_importances_
})

importance = importance.sort_values(
    by="Importance",
    ascending=False
)

print("\nFeature Importance:")
print(importance.to_string(index=False))


# --------------------------------------------------
# 10. Example prediction
# --------------------------------------------------

print("\n" + "=" * 60)
print("EXAMPLE SESSION PREDICTION")
print("=" * 60)

example_session = X_test.iloc[[0]]

prediction = model.predict(example_session)[0]

probabilities = model.predict_proba(example_session)[0]

print("\nExample features:")
print(example_session.to_string(index=False))

print("\nPredicted class:",
      "Bot" if prediction == 1 else "Human")

print(f"Human probability: {probabilities[0]:.4f}")
print(f"Bot probability:   {probabilities[1]:.4f}")


# --------------------------------------------------
# 11. Evaluation limitations
# --------------------------------------------------

print("\n" + "=" * 60)
print("IMPORTANT EVALUATION LIMITATIONS")
print("=" * 60)

print(
    """
1. This is a session-level offline demonstration.
2. The random split may place sessions from the same
   capture group in both training and testing data.
3. The available bot sessions originate from one bot
   source group.
4. Therefore, these results do not demonstrate
   generalisation to unseen bot sources.
5. Session-level features are only fully available
   after a session ends, so this model is not yet
   suitable for live per-request detection.
"""
)

print("\nSession-level Random Forest demonstration finished.")
