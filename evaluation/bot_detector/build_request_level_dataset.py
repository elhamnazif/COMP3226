"""
Convert per-request bot CSVs into the events format required by
comp3226_prepare_bot_data_v2.py requests.

Maps (method, path) -> (action, route) using route_map.csv, so the
output columns match EVENT_COLUMNS exactly.
"""
from pathlib import Path
import re
import pandas as pd

BASE = Path(__file__).resolve().parent
RAW = BASE.parents[1] / "results" / "raw"
ROUTE_MAP = pd.read_csv(BASE / "route_map.csv")
EVENT_COLS = ["session_id", "timestamp_utc", "arrival_seq", "action", "route"]


def map_route(method: str, path: str):
    """Return (action, route) for a request, or (None, None) if unmapped."""
    clean = path.split("?", 1)[0]
    for r in ROUTE_MAP.itertuples(index=False):
        if r.method != method:
            continue
        try:
            if re.fullmatch(r.path_pattern, clean):
                return r.action, r.route
        except re.error:
            if r.path_pattern == clean:
                return r.action, r.route
    return None, None


rows, labels = [], []
unmapped = 0

for run_dir in sorted((RAW / "direct_api_purchase").glob("*")):
    req = run_dir / "requests.csv"
    if not req.exists():
        continue
    df = pd.read_csv(req)
    session = f"bot_direct_api_{run_dir.name}"
    mapped_count = 0
    for i, r in enumerate(df.itertuples(index=False), start=1):
        action, route = map_route(r.method, r.path)
        if action is None:
            unmapped += 1
            continue
        rows.append({
            "session_id": session,
            "timestamp_utc": r.utc,
            "arrival_seq": i,
            "action": action,
            "route": route,
        })
        mapped_count += 1
    if mapped_count:
        labels.append({
            "session_id": session,
            "label": 1,
            # Each capture run is its own group. This gives >=3 independent
            # bot groups at request level, which is what Task 6 needs.
            "group_id": f"direct_api_{run_dir.name}",
            "split": "train",
        })

events = pd.DataFrame(rows, columns=EVENT_COLS)
labels_df = pd.DataFrame(labels)

out_events = BASE / "datasets" / "request_level" / "bot_events.csv"
out_labels = BASE / "datasets" / "request_level" / "bot_labels.csv"
events.to_csv(out_events, index=False)
labels_df.to_csv(out_labels, index=False)

print(f"Bot events: {len(events)} rows, {events.session_id.nunique()} sessions")
print(events.groupby('session_id').size().to_string())
print(f"\nUnmapped rows skipped: {unmapped}")
print(f"\nLabels ({len(labels_df)} groups):")
print(labels_df.to_string(index=False))
print(f"\nWrote:\n  {out_events}\n  {out_labels}")
