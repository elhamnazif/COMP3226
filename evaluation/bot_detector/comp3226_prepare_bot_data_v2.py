"""Prepare clickstream exploration and request features for COMP3226."""

import argparse
import json
import re
from collections import Counter, deque
from pathlib import Path
from statistics import median, pstdev
from urllib.parse import urlsplit

import pandas as pd


KAGGLE_COLUMNS = ["event_time", "event_type", "product_id", "user_id", "user_session"]
EVENT_COLUMNS = ["session_id", "timestamp_utc", "arrival_seq", "action", "route"]
LABEL_COLUMNS = ["session_id", "label", "group_id", "split"]
PROXY_COLUMNS = ["session", "received_at", "arrival_seq", "method", "path"]
ROUTE_COLUMNS = ["method", "path_pattern", "action", "route"]
PARTITIONS = ("train", "validation", "test")
LABELS = {"human": 0, "bot": 1}
ACTIONS = (
    "product_browse",
    "cart_view",
    "cart_add",
    "cart_remove",
    "cart_update",
    "checkout_submit",
    "other_shopping",
)
ACTION_COUNTS = [f"{action}_count" for action in ACTIONS]
BOT_SOURCES = (
    "rapid_cart",
    "same_account_checkout_replay",
    "multi_session_scalping",
    "direct_api_purchase",
    "checkout_abandonment",
    "high_frequency_targeting",
    "reservation_cycling",
    "mouse_bot",
)
LEGACY_ACTIONS = {
    "ADD PRODUCT": "cart_add",
    "INCREASE QUANTITY": "cart_update",
    "DECREASE QUANTITY": "cart_update",
    "REMOVE PRODUCT": "cart_remove",
    "CHECKOUT": "checkout_submit",
}
COUNT_METADATA = ["session_id", "label", "group_id", "source_file", "capture_type", "recorded_rows"]


def explore_kaggle(args):
    """Select complete observed sessions by key while scanning the monthly CSV."""
    if not 1 <= args.sample_bps <= 10000:
        raise ValueError("--sample-bps must be between 1 and 10000.")

    event_counts = Counter()
    samples = []
    scanned = 0
    missing_session = 0
    for chunk in pd.read_csv(
        args.csv, usecols=KAGGLE_COLUMNS, dtype="string", chunksize=250000
    ):
        scanned += len(chunk)
        event_counts.update(chunk["event_type"].fillna("<missing>").value_counts().to_dict())
        valid = chunk.dropna(subset=["user_id", "user_session"])
        missing_session += len(chunk) - len(valid)
        hashes = pd.util.hash_pandas_object(valid[["user_id", "user_session"]], index=False)
        selected = valid.loc[hashes % 10000 < args.sample_bps].copy()
        if not selected.empty:
            selected["source_row"] = selected.index + 2
            samples.append(selected)

    print(f"Scanned {scanned:,} rows. Missing session/user key: {missing_session:,}.")
    print("Event counts:", dict(event_counts.most_common()))
    if not samples:
        raise ValueError("No sessions matched the sample. Increase --sample-bps.")

    sample = pd.concat(samples, ignore_index=True)
    sample["event_time"] = pd.to_datetime(
        sample["event_time"], format="%Y-%m-%d %H:%M:%S UTC", utc=True, errors="coerce"
    )
    incomplete = sample["event_time"].isna() | sample["event_type"].isna()
    bad_keys = sample.loc[incomplete, ["user_id", "user_session"]].drop_duplicates()
    if not bad_keys.empty:
        sample = sample.merge(bad_keys.assign(has_bad_row=True), how="left")
        sample = sample.loc[sample["has_bad_row"].isna()].drop(columns="has_bad_row")
    if sample.empty:
        raise ValueError("All sampled sessions contained invalid event times or missing event types.")

    keys = ["user_id", "user_session"]
    sample = sample.sort_values(keys + ["event_time", "source_row"])
    sessions = sample.groupby(keys, sort=False)
    sample["gap_s"] = sessions["event_time"].diff().dt.total_seconds()
    summary = sessions.agg(
        events=("event_type", "size"),
        first_event_utc=("event_time", "min"),
        last_event_utc=("event_time", "max"),
        unique_products=("product_id", "nunique"),
        median_gap_s=("gap_s", "median"),
    )
    summary["duration_s"] = (summary["last_event_utc"] - summary["first_event_utc"]).dt.total_seconds()
    counts = sample.groupby(keys + ["event_type"]).size().unstack(fill_value=0).add_prefix("events_")
    args.output.mkdir(parents=True, exist_ok=True)
    sample.to_csv(args.output / "kaggle_events_sample.csv", index=False)
    summary.join(counts).to_csv(args.output / "kaggle_session_summary.csv")
    pd.Series(event_counts, name="count").rename_axis("event_type").to_csv(
        args.output / "kaggle_event_type_counts.csv"
    )
    print(f"Exported {len(summary):,} observed sessions. Excluded {len(bad_keys):,} invalid session histories.")


def read_required(path, columns):
    frame = pd.read_csv(path, usecols=columns, dtype="string")
    for column in columns:
        frame[column] = frame[column].str.strip()
        if frame[column].isna().any() or frame[column].eq("").any():
            raise ValueError(f"{path}: missing value in {column}.")
    if frame.empty:
        raise ValueError(f"{path}: expected at least one row.")
    return frame


def read_route_rules(path):
    route_map = read_required(path, ROUTE_COLUMNS)
    rules = {}
    for entry in route_map.itertuples(index=False):
        if entry.action not in ACTIONS:
            raise ValueError(f"Unrecognized action in route map: {entry.action}.")
        rules.setdefault(entry.method.upper(), []).append(
            (re.compile(entry.path_pattern), entry.action, entry.route)
        )
    return rules


def match_route(method, path, rules):
    clean_path = path.split("?", 1)[0]
    matches = [
        (action, route)
        for regex, action, route in rules.get(method.upper(), [])
        if regex.fullmatch(clean_path)
    ]
    if len(matches) > 1:
        raise ValueError("A request matched multiple route rules. Check the route map.")
    return next(iter(matches), None)


def normalize_proxy(args):
    rules = read_route_rules(args.route_map)

    capture_ids = [path.stem for path in args.proxy]
    if len(set(capture_ids)) != len(capture_ids):
        raise ValueError("Give each proxy CSV a unique filename stem to identify the capture.")
    selected_sessions = None
    if args.session_manifest is not None:
        selected_sessions = set(read_required(args.session_manifest, ["session_id"])["session_id"])

    matched = []
    total = 0
    for path in args.proxy:
        raw = read_required(path, PROXY_COLUMNS)
        total += len(raw)
        for request in raw.itertuples(index=False):
            session_id = f"{path.stem}/{request.session}"
            if selected_sessions is not None and session_id not in selected_sessions:
                continue
            result = match_route(request.method, request.path, rules)
            if result:
                action, route = result
                matched.append((session_id, request.received_at, request.arrival_seq, action, route))

    if not matched:
        raise ValueError("No requests matched the route map. Check the recorded methods and paths.")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(matched, columns=EVENT_COLUMNS).to_csv(args.output, index=False)
    print(f"Retained {len(matched):,} of {total:,} proxy rows as shopping requests.")


def request_features(events):
    for session_id, session in events.groupby("session_id", sort=False):
        first_time = session["timestamp_utc"].iloc[0]
        previous_time = None
        previous_route = None
        recent_10s = deque()
        recent_60s = deque()
        gaps = deque(maxlen=20)
        recent_actions = deque(maxlen=3)
        routes = set()
        action_counts = Counter()
        seen_trigrams = set()
        repeated_trigrams = 0
        repeated_routes = 0

        for position, request in enumerate(session.itertuples(index=False), start=1):
            elapsed = (request.timestamp_utc - first_time).total_seconds()
            recent_10s.append(elapsed)
            recent_60s.append(elapsed)
            while recent_10s[0] <= elapsed - 10:
                recent_10s.popleft()
            while recent_60s[0] <= elapsed - 60:
                recent_60s.popleft()

            if previous_time is not None:
                gaps.append((request.timestamp_utc - previous_time).total_seconds())
            repeated_routes += int(previous_route == request.route)
            routes.add(request.route)
            action_counts[request.action] += 1
            recent_actions.append(request.action)
            if len(recent_actions) == 3:
                trigram = tuple(recent_actions)
                repeated_trigrams += int(trigram in seen_trigrams)
                seen_trigrams.add(trigram)

            features = {
                "session_id": session_id,
                "arrival_seq": request.arrival_seq,
                "timestamp_utc": request.timestamp_utc,
                "requests_last_60s": len(recent_60s),
                "requests_last_10s": len(recent_10s),
                "requests_so_far": position,
                "elapsed_session_s": elapsed,
                "gap_count_last_20": len(gaps),
                "last_gap_s": gaps[-1] if gaps else 0.0,
                "median_gap_last_20_s": median(gaps) if gaps else 0.0,
                "gap_std_last_20_s": pstdev(gaps) if len(gaps) > 1 else 0.0,
                "unique_routes_so_far": len(routes),
                "unique_actions_so_far": len(action_counts),
                "consecutive_route_repeat_ratio": repeated_routes / max(position - 1, 1),
                "action_trigram_repeat_ratio": repeated_trigrams / max(position - 2, 1),
            }
            features.update({f"{action}_count": action_counts[action] for action in ACTIONS})
            yield features
            previous_time, previous_route = request.timestamp_utc, request.route


def load_request_events(path):
    events = read_required(path, EVENT_COLUMNS)
    unknown_actions = set(events["action"]) - set(ACTIONS)
    if unknown_actions:
        raise ValueError(f"Unrecognized action values: {sorted(unknown_actions)}.")
    events["timestamp_utc"] = pd.to_datetime(events["timestamp_utc"], utc=True, format="ISO8601")
    events["arrival_seq"] = events["arrival_seq"].astype("int64")
    if events["arrival_seq"].lt(1).any() or events.duplicated(["session_id", "arrival_seq"]).any():
        raise ValueError("Arrival sequence numbers must be positive and unique per session.")
    events = events.sort_values(["session_id", "arrival_seq"])
    if events.groupby("session_id")["timestamp_utc"].diff().lt(pd.Timedelta(0)).any():
        raise ValueError("Request timestamps move backwards in arrival order within a session.")
    return events


def request_feature_table(events):
    data = pd.DataFrame(request_features(events))
    columns = data.columns.difference(["session_id", "arrival_seq", "timestamp_utc"], sort=False)
    return data, columns


def export_features(args):
    events = load_request_events(args.events)
    data, columns = request_feature_table(events)
    keys = ["session_id", "arrival_seq"]
    data = data.merge(events[keys + ["action", "route"]], on=keys, validate="one_to_one")
    audit_columns = keys + ["timestamp_utc", "action", "route"]
    args.output.mkdir(parents=True, exist_ok=True)
    data[audit_columns + list(columns)].to_csv(args.output / "request_features.csv", index=False)
    (args.output / "feature_columns.txt").write_text("\n".join(columns) + "\n", encoding="utf-8")
    print(f"Exported {len(data):,} request rows across {data['session_id'].nunique():,} sessions.")
    print("Mapped requests by action:")
    print(data["action"].value_counts().to_string())


def prepare_requests(args):
    events = load_request_events(args.events)
    labels = read_required(args.labels, LABEL_COLUMNS)
    if labels["session_id"].duplicated().any():
        raise ValueError("The manifest must have exactly one row per session ID.")
    if set(labels["session_id"]) != set(events["session_id"]):
        raise ValueError("Request events and manifest must contain the same session IDs.")
    if set(labels["label"]) != set(LABELS):
        raise ValueError("The label values must be human and bot, and both must be present.")
    if set(labels["split"]) != set(PARTITIONS):
        raise ValueError("Assign sessions to train, validation and test in the manifest.")
    if labels.groupby("group_id")["split"].nunique().gt(1).any():
        raise ValueError("A group_id appears in more than one split.")
    if labels.groupby("split")["label"].nunique().lt(2).any():
        raise ValueError("Every split must contain both human and bot sessions.")

    data, feature_columns = request_feature_table(events)
    labels["label"] = labels["label"].map(LABELS)
    data = data.merge(labels, on="session_id", validate="many_to_one")
    coverage = data.groupby(["split", "label"]).agg(
        requests=("session_id", "size"), sessions=("session_id", "nunique"), groups=("group_id", "nunique")
    )
    args.output.mkdir(parents=True, exist_ok=True)
    for split in PARTITIONS:
        data.loc[data["split"].eq(split)].to_csv(args.output / f"{split}.csv", index=False)
    (args.output / "feature_columns.txt").write_text("\n".join(feature_columns) + "\n", encoding="utf-8")
    coverage.to_csv(args.output / "split_summary.csv")
    print(coverage.to_string())


def mapped_actions(frame, rules):
    actions = []
    for method, path in frame[["method", "path"]].fillna("").itertuples(index=False, name=None):
        request = match_route(method, urlsplit(path).path, rules)
        if request:
            actions.append(request[0])
    return actions


def count_actions(session_id, group_id, source_file, capture_type, actions, supported, label=1):
    counts = Counter(actions)
    row = {
        "session_id": session_id,
        "label": label,
        "group_id": group_id,
        "source_file": source_file,
        "capture_type": capture_type,
        "recorded_rows": len(actions),
    }
    row.update({f"{action}_count": counts[action] if action in supported else None for action in ACTIONS})
    return row


def recover_bot_csv(path, source, raw, rules, mapped_types):
    # Choose an importer from the file's actual schema and documented scope.
    fields = set(pd.read_csv(path, nrows=0).columns)
    name = path.relative_to(raw).as_posix()
    group = f"bot_{source}"

    if set(PROXY_COLUMNS) <= fields:
        frame = pd.read_csv(path, usecols=PROXY_COLUMNS, dtype="string")
        if frame.empty:
            return []
        if frame[PROXY_COLUMNS].isna().any().any():
            raise ValueError(f"{path}: missing required proxy values.")
        return [
            count_actions(f"{name}/{session_id}", group, name, "proxy_http",
                          mapped_actions(session, rules), mapped_types)
            for session_id, session in frame.groupby("session", sort=False)
        ]

    if source == "direct_api_purchase" and path.name == "requests.csv":
        frame = read_required(path, ["attempt", "method", "path"])
        frame["attempt"] = frame["attempt"].astype(int)
        if frame["attempt"].lt(0).any():
            raise ValueError(f"{path}: expected a non-negative attempt number.")
        return [
            count_actions(f"{name}/attempt-{attempt}", group, name,
                          "client_setup" if attempt == 0 else "client_http",
                          mapped_actions(rows, rules), mapped_types)
            for attempt, rows in frame.groupby("attempt", sort=False)
        ]

    if source == "same_account_checkout_replay":
        frame = read_required(path, ["request_number"])
        if frame["request_number"].duplicated().any():
            raise ValueError(f"{path}: duplicate checkout request numbers.")
        actions = ["checkout_submit"] * len(frame)
        return [count_actions(name, group, name, "checkout_only", actions, {"checkout_submit"})]

    if source in {"rapid_cart", "multi_session_scalping"}:
        multi_session = source == "multi_session_scalping"
        fields = ["action", "session"] if multi_session else ["action"]
        frame = read_required(path, fields)
        frame["action"] = frame["action"].str.upper().map(LEGACY_ACTIONS)
        supported = {"cart_add", "cart_update", "cart_remove"}
        if multi_session:
            supported = {"cart_add"}
            if not path.stem.endswith("_add_only"):
                supported.add("checkout_submit")
        if frame["action"].isna().any() or not set(frame["action"]) <= supported:
            raise ValueError(f"{path}: action outside the documented capture scope.")
        if multi_session:
            return [
                count_actions(f"{name}/{session_id}", group, name, "selected_actions",
                              session["action"], supported)
                for session_id, session in frame.groupby("session", sort=False)
            ]
        return [count_actions(name, group, name, "cart_actions_only", frame["action"], supported)]

    return []


def recover_mouse_windows(files, raw, rules, mapped_types):
    legacy_columns = ["time", "session", "method", "path"]
    captures = []
    for path in sorted((raw / "proxy").glob("*.csv")):
        if set(legacy_columns) <= set(pd.read_csv(path, nrows=0).columns):
            captures.append(pd.read_csv(path, usecols=legacy_columns, dtype="string"))
    proxy = pd.concat(captures, ignore_index=True) if captures else pd.DataFrame(columns=legacy_columns)
    proxy["time"] = pd.to_datetime(proxy["time"], format="ISO8601", utc=True)
    claimed = set()
    recovered = []
    for path in files:
        name = path.relative_to(raw).as_posix()
        windows = pd.DataFrame(json.loads(path.read_text(encoding="utf-8-sig"))["sessions"])
        if not {"session", "start", "end"} <= set(windows.columns):
            raise ValueError(f"{path}: expected session, start and end for each window.")
        for field in ("start", "end"):
            windows[field] = pd.to_datetime(windows[field], format="ISO8601", utc=True)
        if windows[["session", "start", "end"]].isna().any().any() or windows["start"].gt(windows["end"]).any():
            raise ValueError(f"{path}: invalid session window.")
        for number, window in enumerate(windows.itertuples(index=False), start=1):
            observed = proxy.loc[
                proxy["session"].eq(window.session) & proxy["time"].between(window.start, window.end)
            ]
            if observed.empty:
                continue
            if claimed.intersection(observed.index):
                raise ValueError(f"{path}: an HTTP request matches multiple mouse session windows.")
            claimed.update(observed.index)
            recovered.append(count_actions(f"{name}/window-{number}", "bot_mouse_bot", name,
                                           "proxy_http", mapped_actions(observed, rules), mapped_types))
    return recovered


def current_session_counts(events_path, labels_path, mapped_types):
    events = load_request_events(events_path)
    labels = read_required(labels_path, ["session_id", "label", "group_id"])
    if labels["session_id"].duplicated().any():
        raise ValueError("The manifest must have exactly one row per session ID.")
    if not set(events["action"]) <= mapped_types:
        raise ValueError("The supplied events contain actions missing from this route map.")
    labelled = events.merge(labels, on="session_id", how="left", validate="many_to_one")
    labelled["label"] = labelled["label"].map(LABELS)
    if labelled[["label", "group_id"]].isna().any().any():
        raise ValueError("Every current session needs a valid human/bot label and group in the manifest.")
    return [
        count_actions(session_id, rows["group_id"].iloc[0], events_path.name,
                      "proxy_http", rows["action"], mapped_types, int(rows["label"].iloc[0]))
        for session_id, rows in labelled.groupby("session_id", sort=False)
    ]


def recover_legacy(args):
    if not args.raw.is_dir():
        raise ValueError("--raw must be the existing evaluation/results/raw directory.")
    if (args.events is None) != (args.labels is None):
        raise ValueError("Supply --events and --labels together to include current captures.")
    rules = read_route_rules(args.route_map)
    mapped_types = {action for entries in rules.values() for _, action, _ in entries}
    eligible_types = {"proxy_http", "client_http"} if args.include_client_http else {"proxy_http"}
    evidence, outcomes, summary = [], [], []
    outcome_fields = ["attempt", "cart_quantity", "elapsed_seconds", "result"]
    for source in BOT_SOURCES:
        files = sorted(path for path in (args.raw / source).rglob("*") if path.suffix in {".csv", ".json"})
        units = []
        outcome_count = 0
        for path in files:
            if path.suffix != ".csv":
                continue
            if source == "checkout_abandonment" and path.name.startswith("attempts-"):
                attempts = read_required(path, outcome_fields)
                attempts.insert(0, "source_file", path.relative_to(args.raw).as_posix())
                outcomes.append(attempts)
                outcome_count += len(attempts)
            else:
                units.extend(recover_bot_csv(path, source, args.raw, rules, mapped_types))
        if source == "mouse_bot":
            units.extend(recover_mouse_windows([path for path in files if path.suffix == ".json"],
                                               args.raw, rules, mapped_types))
        evidence.extend(units)
        summary.append({
            "bot": source,
            "files": len(files),
            "action_count_rows": len(units),
            "mapped_or_recorded_actions": sum(row["recorded_rows"] for row in units),
            "outcome_rows": outcome_count,
            "eligible_model_rows": sum(row["capture_type"] in eligible_types and row["recorded_rows"] > 0
                                       for row in units),
        })

    comparison = [row for row in evidence if row["capture_type"] in eligible_types and row["recorded_rows"] > 0]
    if args.events is not None:
        comparison.extend(current_session_counts(args.events, args.labels, mapped_types))
    model_columns = [f"{action}_count" for action in ACTIONS if action in mapped_types]
    features = pd.DataFrame(comparison, columns=COUNT_METADATA + model_columns)
    if features["session_id"].duplicated().any():
        raise ValueError("The reduced dataset contains duplicate session IDs.")

    args.output.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(evidence, columns=COUNT_METADATA + ACTION_COUNTS).to_csv(
        args.output / "legacy_bot_session_counts.csv", index=False)
    attempt_table = pd.concat(outcomes, ignore_index=True) if outcomes else pd.DataFrame(
        columns=["source_file"] + outcome_fields)
    attempt_table.to_csv(args.output / "checkout_attempt_outcomes.csv", index=False)
    coverage = pd.DataFrame(summary)
    coverage.to_csv(args.output / "recovery_summary.csv", index=False)
    features.to_csv(args.output / "labelled_session_features.csv", index=False)
    (args.output / "feature_columns.txt").write_text("\n".join(model_columns) + "\n", encoding="utf-8")
    print(coverage.to_string(index=False))
    print(f"Exported {len(features):,} labelled session rows for the reduced comparison.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    kaggle = commands.add_parser("kaggle", help="Audit one Kaggle CSV and sample whole session keys.")
    kaggle.add_argument("--csv", required=True, type=Path)
    kaggle.add_argument("--output", required=True, type=Path)
    kaggle.add_argument("--sample-bps", type=int, default=25, help="Sample basis points (25 = 0.25%%).")
    kaggle.set_defaults(run=explore_kaggle)
    normalize = commands.add_parser("normalize", help="Apply the shopping route map to proxy CSVs.")
    normalize.add_argument("--proxy", required=True, type=Path, nargs="+")
    normalize.add_argument("--route-map", required=True, type=Path)
    normalize.add_argument("--session-manifest", type=Path, help="Include only sessions listed in the manifest.")
    normalize.add_argument("--output", required=True, type=Path)
    normalize.set_defaults(run=normalize_proxy)
    features = commands.add_parser("features", help="Extract request features before labelling or splitting.")
    features.add_argument("--events", required=True, type=Path)
    features.add_argument("--output", required=True, type=Path)
    features.set_defaults(run=export_features)
    recover = commands.add_parser("recover", help="Recover action counts from saved bot results.")
    recover.add_argument("--raw", required=True, type=Path, help="Existing repository evaluation/results/raw directory.")
    recover.add_argument("--route-map", required=True, type=Path)
    recover.add_argument("--events", type=Path, help="Optional current normalized proxy request events.")
    recover.add_argument("--labels", type=Path, help="Optional current session label manifest.")
    recover.add_argument("--include-client-http", action="store_true",
                         help="Include old client HTTP attempts in an exploratory counts-only comparison.")
    recover.add_argument("--output", required=True, type=Path)
    recover.set_defaults(run=recover_legacy)
    requests = commands.add_parser("requests", help="Extract causal features and export the assigned splits.")
    requests.add_argument("--events", required=True, type=Path)
    requests.add_argument("--labels", required=True, type=Path)
    requests.add_argument("--output", required=True, type=Path)
    requests.set_defaults(run=prepare_requests)
    arguments = parser.parse_args()
    try:
        arguments.run(arguments)
    except (OSError, ValueError, re.error) as error:
        parser.exit(1, f"Error: {error}\n")


if __name__ == "__main__":
    main()
