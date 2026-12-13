"""
Group distribution and group-independent split feasibility analysis.

Dataset:
    datasets/session_level/labelled_session_features.csv

Labels:
    0 = Human
    1 = Bot

Purpose:
    1. Analyse session counts by group_id.
    2. Analyse human/bot distribution across groups.
    3. Check group label consistency.
    4. Determine whether a valid group-independent
       training/testing split is possible.

This script does not train or modify any model or dataset.
"""

from pathlib import Path
from itertools import combinations

import pandas as pd


# ==================================================
# 1. CONFIGURATION
# ==================================================

BASE_DIR = Path(__file__).resolve().parent
DATASET_DIR = BASE_DIR / "datasets" / "session_level"

DATA_FILE = DATASET_DIR / "labelled_session_features.csv"

LABEL_COLUMN = "label"
GROUP_COLUMN = "group_id"

RANDOM_STATE = 42

# Maximum proportion of groups assigned to testing.
# This is an exploratory split feasibility check,
# not a final model evaluation.
TARGET_TEST_GROUP_PROPORTION = 0.30


# ==================================================
# 2. LOAD DATASET
# ==================================================

print("=" * 75)
print("SESSION-LEVEL GROUP DISTRIBUTION ANALYSIS")
print("=" * 75)

if not DATA_FILE.exists():
    raise FileNotFoundError(
        f"Dataset not found: {DATA_FILE}"
    )

df = pd.read_csv(DATA_FILE)

required_columns = [
    LABEL_COLUMN,
    GROUP_COLUMN,
]

missing_columns = [
    column for column in required_columns
    if column not in df.columns
]

if missing_columns:
    raise ValueError(
        f"Missing required columns: {missing_columns}\n"
        "Check the dataset schema before continuing."
    )

if df[required_columns].isnull().any().any():
    raise ValueError(
        "The label or group_id column contains missing values."
    )

if set(df[LABEL_COLUMN].unique()) != {0, 1}:
    raise ValueError(
        "The dataset must contain both labels: "
        "0 = Human and 1 = Bot."
    )

df[GROUP_COLUMN] = df[GROUP_COLUMN].astype(str)

print(f"\nDataset: {DATA_FILE.name}")
print(f"Total sessions: {len(df)}")
print(f"Total independent groups: {df[GROUP_COLUMN].nunique()}")

print("\nOverall label distribution:")
print(
    df[LABEL_COLUMN]
    .value_counts()
    .sort_index()
    .rename(index={0: "Human", 1: "Bot"})
    .to_string()
)


# ==================================================
# 3. GROUP DISTRIBUTION
# ==================================================

print("\n" + "=" * 75)
print("SESSION DISTRIBUTION BY GROUP")
print("=" * 75)

group_summary = (
    df.groupby(GROUP_COLUMN)
    .agg(
        total_sessions=(LABEL_COLUMN, "size"),
        human_sessions=(
            LABEL_COLUMN,
            lambda values: (values == 0).sum()
        ),
        bot_sessions=(
            LABEL_COLUMN,
            lambda values: (values == 1).sum()
        ),
        unique_labels=(LABEL_COLUMN, "nunique"),
    )
    .reset_index()
    .sort_values(GROUP_COLUMN)
)

group_summary["group_type"] = group_summary.apply(
    lambda row:
        "Human only"
        if row["human_sessions"] > 0 and row["bot_sessions"] == 0
        else (
            "Bot only"
            if row["bot_sessions"] > 0 and row["human_sessions"] == 0
            else "Mixed"
        ),
    axis=1,
)

print(group_summary.to_string(index=False))


# ==================================================
# 4. GROUP LABEL CONSISTENCY
# ==================================================

print("\n" + "=" * 75)
print("GROUP LABEL CONSISTENCY")
print("=" * 75)

inconsistent_groups = group_summary[
    group_summary["unique_labels"] > 1
]

if inconsistent_groups.empty:
    print("All groups contain only one label.")
else:
    print("WARNING: Some groups contain both human and bot labels.")
    print(inconsistent_groups.to_string(index=False))

print("\nInterpretation:")
print(
    "Groups with a single label can be assigned to one partition "
    "without mixing that group's sessions across partitions."
)


# ==================================================
# 5. COUNT INDEPENDENT GROUPS PER CLASS
# ==================================================

print("\n" + "=" * 75)
print("INDEPENDENT GROUP COUNTS")
print("=" * 75)

human_groups = sorted(
    df.loc[df[LABEL_COLUMN] == 0, GROUP_COLUMN].unique()
)

bot_groups = sorted(
    df.loc[df[LABEL_COLUMN] == 1, GROUP_COLUMN].unique()
)

print(f"Human source groups: {len(human_groups)}")
for group in human_groups:
    print(f"  - {group}")

print(f"\nBot source groups: {len(bot_groups)}")
for group in bot_groups:
    print(f"  - {group}")


# ==================================================
# 6. CHECK GROUP-INDEPENDENT SPLIT FEASIBILITY
# ==================================================

print("\n" + "=" * 75)
print("GROUP-INDEPENDENT TRAIN/TEST SPLIT FEASIBILITY")
print("=" * 75)

all_groups = sorted(df[GROUP_COLUMN].unique())

number_of_groups = len(all_groups)

valid_splits = []
candidate_splits = 0

# Enumerate every possible non-empty test-group subset.
# Every group is assigned entirely to either training or testing.

for test_group_count in range(1, number_of_groups):

    for test_group_tuple in combinations(
        all_groups,
        test_group_count,
    ):

        candidate_splits += 1

        test_groups = set(test_group_tuple)
        train_groups = set(all_groups) - test_groups

        train_df = df[
            df[GROUP_COLUMN].isin(train_groups)
        ]

        test_df = df[
            df[GROUP_COLUMN].isin(test_groups)
        ]

        train_labels = set(train_df[LABEL_COLUMN].unique())
        test_labels = set(test_df[LABEL_COLUMN].unique())

        # Both classes must exist in both partitions.
        if train_labels != {0, 1}:
            continue

        if test_labels != {0, 1}:
            continue

        # Record group overlap check.
        overlap = train_groups.intersection(test_groups)

        if overlap:
            continue

        test_group_proportion = (
            len(test_groups) / number_of_groups
        )

        valid_splits.append({
            "train_groups": sorted(train_groups),
            "test_groups": sorted(test_groups),
            "train_sessions": len(train_df),
            "test_sessions": len(test_df),
            "train_humans": int(
                (train_df[LABEL_COLUMN] == 0).sum()
            ),
            "train_bots": int(
                (train_df[LABEL_COLUMN] == 1).sum()
            ),
            "test_humans": int(
                (test_df[LABEL_COLUMN] == 0).sum()
            ),
            "test_bots": int(
                (test_df[LABEL_COLUMN] == 1).sum()
            ),
            "test_group_proportion": test_group_proportion,
        })


print(f"Possible non-empty group partitions examined: {candidate_splits}")
print(f"Valid group-independent splits: {len(valid_splits)}")

if valid_splits:

    print("\nValid split examples:")

    # Show up to 10 examples closest to the target group proportion.
    valid_splits.sort(
        key=lambda item: abs(
            item["test_group_proportion"]
            - TARGET_TEST_GROUP_PROPORTION
        )
    )

    for index, split in enumerate(valid_splits[:10], start=1):

        print(f"\nExample {index}")

        print(f"Training groups: {split['train_groups']}")
        print(f"Testing groups:  {split['test_groups']}")

        print(
            f"Training sessions: {split['train_sessions']} "
            f"(Human: {split['train_humans']}, "
            f"Bot: {split['train_bots']})"
        )

        print(
            f"Testing sessions: {split['test_sessions']} "
            f"(Human: {split['test_humans']}, "
            f"Bot: {split['test_bots']})"
        )

        print(
            f"Testing group proportion: "
            f"{split['test_group_proportion']:.2%}"
        )

else:

    print("\nNO VALID GROUP-INDEPENDENT SPLIT FOUND.")

    print(
        "\nA valid split requires both human and bot sessions "
        "in training and testing."
    )

    print(
        "Every group must remain entirely within one partition."
    )

    print(
        "\nIf all bot sessions belong to one source group, "
        "placing that group in testing leaves no bot sessions "
        "for training."
    )

    print(
        "Keeping that bot group in training leaves no bot "
        "sessions in testing."
    )


# ==================================================
# 7. CHECK GROUP OVERLAP IN THE EXISTING RANDOM SPLIT
# ==================================================

print("\n" + "=" * 75)
print("EXISTING RANDOM SPLIT GROUP-OVERLAP CHECK")
print("=" * 75)

from sklearn.model_selection import train_test_split

train_df, test_df = train_test_split(
    df,
    test_size=0.30,
    random_state=RANDOM_STATE,
    stratify=df[LABEL_COLUMN],
)

train_group_set = set(train_df[GROUP_COLUMN])
test_group_set = set(test_df[GROUP_COLUMN])

overlapping_groups = sorted(
    train_group_set.intersection(test_group_set)
)

print(f"Training groups: {len(train_group_set)}")
print(f"Testing groups: {len(test_group_set)}")

print(f"Groups appearing in both partitions: {len(overlapping_groups)}")

if overlapping_groups:
    print("\nOverlapping group IDs:")
    for group in overlapping_groups:
        print(f"  - {group}")

    print(
        "\nThe existing random split is not group-independent."
    )

else:
    print(
        "\nNo group overlap was found in this particular random split."
    )


# ==================================================
# 8. FINAL SUMMARY
# ==================================================

print("\n" + "=" * 75)
print("FINAL GROUP DISTRIBUTION ANALYSIS")
print("=" * 75)

print(f"Total sessions: {len(df)}")
print(f"Total groups: {number_of_groups}")
print(f"Human groups: {len(human_groups)}")
print(f"Bot groups: {len(bot_groups)}")
print(f"Valid group-independent splits: {len(valid_splits)}")

if len(bot_groups) < 2:
    print(
        "\nCRITICAL LIMITATION: Fewer than two independent bot "
        "groups are available."
    )

    print(
        "Collect additional bot sessions from independent "
        "capture groups before attempting group-independent "
        "train/test evaluation."
    )

elif not valid_splits:
    print(
        "\nA group-independent split containing both classes "
        "in both partitions is not currently possible."
    )

else:
    print(
        "\nAt least one group-independent split is possible. "
        "Inspect the group composition before selecting one."
    )

print("\nNo model was trained.")
print("No dataset files were modified.")
print("\nGroup analysis completed.")
