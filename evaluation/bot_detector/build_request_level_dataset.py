"""
Convert per-request bot CSVs AND human pilot proxy captures into the
events format required by comp3226_prepare_bot_data_v2.py features.

Maps (method, path) -> (action, route) using route_map.csv, so the
output columns match EVENT_COLUMNS exactly.

Bot families (label = 1):
  - direct_api_purchase: 5 independent runs (5 groups)
  - mouse_bot: 20 sessions from one execution (1 group)
  - checkout_replay: 1 session (1 group)

Human pilot captures (label = 0, NEW):
  - 20261210T120633Z.csv  (users 25, 27, 28, 29)
  - 20261211T020756Z.csv  (users 25, 26, 27)
  - 20261211T031601Z.csv  (users 25, 26, 27)

Grouping by USER ID, not by file — because the same user (e.g. user-25)
appears across all three files. Grouping by file would leak that user's
requests between train and test in Leave-One-Group-Out CV.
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

# --------------------------------------------------
# Family 1: direct_api_purchase (5 independent runs → 5 groups)
# --------------------------------------------------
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
            "group_id": f"direct_api_{run_dir.name}",
            "split": "train",
        })

# --------------------------------------------------
# Family 2: mouse_bot (20 sessions from one execution → 1 group)
# --------------------------------------------------
MOUSE_CSV = RAW / "proxy" / "20261209T040947Z.csv"
if MOUSE_CSV.exists():
    m = pd.read_csv(MOUSE_CSV)
    m = m[m.session.str.startswith("user-")].copy()
    m = m.sort_values(["session", "time"]).reset_index(drop=True)
    mouse_sessions = 0
    for sess, grp in m.groupby("session", sort=False):
        sid = f"mouse_{sess}"
        grp = grp.reset_index(drop=True)
        mapped_count = 0
        for i, r in grp.iterrows():
            action, route = map_route(r.method, r.path)
            if action is None:
                unmapped += 1
                continue
            rows.append({
                "session_id": sid,
                "timestamp_utc": r.time,
                "arrival_seq": i + 1,
                "action": action,
                "route": route,
            })
            mapped_count += 1
        if mapped_count:
            mouse_sessions += 1
            labels.append({
                "session_id": sid,
                "label": 1,
                "group_id": "mouse_bot",
                "split": "train",
            })
    print(f"Mouse-bot: {mouse_sessions} sessions mapped")

# --------------------------------------------------
# Family 3: checkout_replay (1 session → 1 group)
# --------------------------------------------------
CHECKOUT_CSV = RAW / "proxy" / "20261214T060433231155Z_d712c085.csv"
if CHECKOUT_CSV.exists():
    c = pd.read_csv(CHECKOUT_CSV)
    c = c[c.session == "user-25"].copy()
    c = c.sort_values("time").reset_index(drop=True)
    checkout_mapped = 0
    for i, r in c.iterrows():
        action, route = map_route(r.method, r.path)
        if action is None:
            unmapped += 1
            continue
        rows.append({
            "session_id": "checkout_replay_user25",
            "timestamp_utc": r.time,
            "arrival_seq": i + 1,
            "action": action,
            "route": route,
        })
        checkout_mapped += 1
    if checkout_mapped:
        labels.append({
            "session_id": "checkout_replay_user25",
            "label": 1,
            "group_id": "checkout_replay",
            "split": "train",
        })
    print(f"Checkout-replay: {checkout_mapped} requests mapped")

# --------------------------------------------------
# Family 4 (NEW): Human pilot captures (label = 0)
# --------------------------------------------------
HUMAN_PILOT_FILES = [
    ("20261210T120633Z.csv", "hp_dec10"),
    ("20261211T020756Z.csv", "hp_dec11a"),
    ("20261211T031601Z.csv", "hp_dec11b"),
]

hp_events = 0
hp_sessions = set()
hp_groups = set()

for fname, tag in HUMAN_PILOT_FILES:
    path = RAW / "proxy" / fname
    if not path.exists():
        print(f"WARNING: human pilot file missing: {path}")
        continue
    h = pd.read_csv(path)
    h = h[h.session.str.startswith("user-")].copy()
    if h.empty:
        print(f"WARNING: {fname} has no user sessions")
        continue
    h = h.sort_values(["session", "time"]).reset_index(drop=True)

    for sess, grp in h.groupby("session", sort=False):
        sid = f"{tag}_{sess}"             # e.g. hp_dec10_user-25
        gid = f"human_pilot_{sess}"       # e.g. human_pilot_user-25 (shared across files)

        grp = grp.reset_index(drop=True)
        mapped = 0
        for i, r in grp.iterrows():
            action, route = map_route(r.method, r.path)
            if action is None:
                unmapped += 1
                continue
            rows.append({
                "session_id": sid,
                "timestamp_utc": r.time,
                "arrival_seq": i + 1,
                "action": action,
                "route": route,
            })
            mapped += 1

        if mapped:
            hp_events += mapped
            hp_sessions.add(sid)
            hp_groups.add(gid)
            labels.append({
                "session_id": sid,
                "label": 0,               # HUMAN
                "group_id": gid,
                "split": "train",
            })

print(f"Human pilot: {hp_events} requests across {len(hp_sessions)} sessions, {len(hp_groups)} groups")

# --------------------------------------------------
# Write outputs
# --------------------------------------------------
events = pd.DataFrame(rows, columns=EVENT_COLS)
labels_df = pd.DataFrame(labels)

out_events = BASE / "datasets" / "request_level" / "bot_events.csv"
out_labels = BASE / "datasets" / "request_level" / "bot_labels.csv"
events.to_csv(out_events, index=False)
labels_df.to_csv(out_labels, index=False)

print(f"\nCombined events: {len(events)} rows, {events.session_id.nunique()} sessions")
print("\nBy session family:")
family = events.session_id.str.extract(r'^(mouse_|bot_direct_api_|checkout_replay_|hp_dec10_|hp_dec11a_|hp_dec11b_)')[0]
print(family.value_counts().to_string())
print(f"\nUnmapped rows skipped: {unmapped}")
print(f"\nLabels ({len(labels_df)} groups):")
print(labels_df.groupby(['label', 'group_id']).size().to_string())
print(f"\nWrote:\n  {out_events}\n  {out_labels}")
