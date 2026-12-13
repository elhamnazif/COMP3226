"""
Convert per-request bot CSVs into the request-level events format and
merge with the 183 labelled human requests to produce a training set
with human and bot sessions.
"""
from pathlib import Path
import pandas as pd

BASE = Path(__file__).resolve().parent
RAW = BASE.parents[1] / "results" / "raw"     # COMP3226/results/raw

EVENT_COLS = ["session", "received_at", "arrival_seq", "method", "path"]

rows = []

# --- direct_api_purchase (two independent runs) ---
for run_dir in sorted((RAW / "direct_api_purchase").glob("*")):
    req = run_dir / "requests.csv"
    if not req.exists():
        continue
    df = pd.read_csv(req)
    session = f"bot_direct_api_{run_dir.name}"
    for i, r in enumerate(df.itertuples(index=False), start=1):
        rows.append({
            "session": session,
            "received_at": r.utc,
            "arrival_seq": i,
            "method": r.method,
            "path": r.path,
        })

events = pd.DataFrame(rows, columns=EVENT_COLS)
out_events = BASE / "datasets" / "request_level" / "bot_events.csv"
events.to_csv(out_events, index=False)
print(f"Bot events: {len(events)} rows, {events.session.nunique()} sessions")
print(events.groupby('session').size().to_string())

# --- labels file for comp3226_prepare_bot_data_v2.py requests ---
labels = pd.DataFrame([
    {"session_id": s, "label": 1, "group_id": "direct_api_purchase", "split": "train"}
    for s in events.session.unique()
])
out_labels = BASE / "datasets" / "request_level" / "bot_labels.csv"
labels.to_csv(out_labels, index=False)
print(f"\nLabels: {len(labels)} rows")
print(labels.to_string(index=False))
print(f"\nWrote:\n  {out_events}\n  {out_labels}")
print("\nNext: python comp3226_prepare_bot_data_v2.py requests "
      f"--events {out_events} --labels {out_labels} "
      f"--output datasets/request_level/bot_request_features/")
