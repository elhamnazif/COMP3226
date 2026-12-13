from pathlib import Path
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "datasets" / "session_level"

SOURCE = DATA_DIR / "labelled_session_features.csv"
CANDIDATES = DATA_DIR / "human_http_candidates_dec2026.csv"
OUTPUT = DATA_DIR / "http_rf_existing_only.csv"

FEATURES = [
    "product_browse_count",
    "cart_view_count",
    "cart_add_count",
    "cart_remove_count",
    "cart_update_count",
    "checkout_submit_count",
]

COLUMNS = [
    "session_id",
    "label",
    "group_id",
    "capture_type",
    "recorded_rows",
    *FEATURES,
]

existing = pd.read_csv(SOURCE)

# Exclude mouse-derived bot sessions.
http_data = existing[
    existing["group_id"] != "bot_mouse_bot"
].copy()

http_data = http_data[COLUMNS]

# Validate the dataset.
if http_data["session_id"].duplicated().any():
    raise ValueError("Duplicate session IDs detected.")

if http_data[FEATURES].isnull().any().any():
    raise ValueError("Missing feature values detected.")

mismatch = http_data["recorded_rows"] != http_data[FEATURES].sum(axis=1)
if mismatch.any():
    print(f"WARNING: {mismatch.sum()} rows have recorded_rows != feature sum.")
    print(http_data.loc[mismatch, ["session_id","recorded_rows"]].to_string(index=False))

http_data.to_csv(OUTPUT, index=False)

print("HTTP RF dataset created:", OUTPUT)
print("Total sessions:", len(http_data))
print("Human sessions:", (http_data["label"] == 0).sum())
print("Bot sessions:", (http_data["label"] == 1).sum())
print("Groups:", http_data["group_id"].nunique())
print("\nGroup distribution:")
print(http_data.groupby(["label", "group_id"]).size().to_string())
