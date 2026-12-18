import argparse
import csv
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument("--run-id", required=True)
p.add_argument("--output", required=True)
args = p.parse_args()
rows = []
fields = None
for path in Path("evaluation/results/raw/proxy").glob("*.csv"):
    with path.open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        selected = [r for r in reader if r.get("run_id") == args.run_id]
        if selected:
            fields = reader.fieldnames
            rows.extend(selected)
if not rows:
    raise SystemExit("No server rows for this run ID. Check evaluation/results/raw/proxy volume and deployed code.")
with Path(args.output).open("w", newline="", encoding="utf-8") as stream:
    writer = csv.DictWriter(stream, fields)
    writer.writeheader()
    writer.writerows(rows)
print(f"Captured {len(rows)} server requests")
