"""Read-only, scheduled HTTP workload against the local Juice Shop testbed.

No retries: offered attempts, HTTP responses and transport failures remain separate.
No CAPTCHA solving or checkout: this measures HTTP API rate enforcement only.
"""
import argparse
import concurrent.futures
import csv
import json
import math
import platform
import statistics
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

FIELDS = ["run_id", "mode", "repeat", "workload", "index", "request_id",
          "response_request_id", "scheduled_s", "started_s", "finished_s",
          "start_lateness_ms", "latency_ms", "status", "retry_after",
          "error", "response_bytes", "offered_rps", "workers", "policy_rate", "burst"]


def percentile(values, q):
    if not values:
        return None
    values = sorted(values)
    pos = (len(values)-1)*q
    lo = math.floor(pos)
    hi = math.ceil(pos)
    return values[lo] + (values[hi]-values[lo])*(pos-lo)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base-url", default="http://127.0.0.1:8080")
    p.add_argument("--path", default="/rest/admin/application-version")
    p.add_argument("--requests", type=int, default=200)
    p.add_argument("--rps", type=float, default=50)
    p.add_argument("--workers", type=int, default=20)
    p.add_argument("--timeout", type=float, default=10)
    p.add_argument("--mode", default="rate_only")
    p.add_argument("--workload", choices=["normal", "burst"], default="burst")
    p.add_argument("--repeat", type=int, default=1)
    p.add_argument("--policy-rate", type=float, default=5)
    p.add_argument("--burst", type=int, default=20)
    p.add_argument("--run-id", default=None)
    p.add_argument("--output", required=True)
    args = p.parse_args()
    parsed = urllib.parse.urlsplit(args.base_url)
    if parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost", "::1"):
        p.error("This harness is restricted to your local HTTP testbed")
    if not args.path.startswith("/rest/") or "?" in args.path or "#" in args.path:
        p.error("Use a read-only /rest/ path without query strings")
    if args.requests < 1 or args.workers < 1 or args.rps <= 0 or args.timeout <= 0:
        p.error("requests, workers, rps and timeout must be positive")
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    args.run_id = args.run_id or datetime.now(timezone.utc).strftime("manual_%Y%m%dT%H%M%S%fZ")
    # Readiness on the static root does not consume API tokens.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    ready = False
    for _ in range(60):
        try:
            with opener.open(args.base_url.rstrip("/")+"/", timeout=2) as response:
                ready = response.status == 200
            if ready:
                break
        except (OSError, urllib.error.URLError):
            pass
        time.sleep(0.5)
    if not ready:
        raise SystemExit("Proxy root was not ready; no workload was run")
    origin = time.perf_counter()+0.1
    url = args.base_url.rstrip("/")+args.path

    def send(index):
        planned = index/args.rps
        pause = origin+planned-time.perf_counter()
        if pause > 0:
            time.sleep(pause)
        started = time.perf_counter()
        request_id = str(uuid.uuid4())
        status, retry, response_id, size, error = 0, "", "", 0, ""
        request = urllib.request.Request(url, headers={"X-Request-ID": request_id})
        local_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            try:
                response = local_opener.open(request, timeout=args.timeout)
            except urllib.error.HTTPError as http_error:
                response = http_error
            with response:
                status = response.code
                retry = response.headers.get("Retry-After", "")
                response_id = response.headers.get("X-Request-ID", "")
                size = len(response.read())
        except (OSError, urllib.error.URLError) as exc:
            error = type(exc).__name__
        finished = time.perf_counter()
        return dict(zip(FIELDS, [args.run_id, args.mode, args.repeat, args.workload,
            index, request_id, response_id, planned, started-origin, finished-origin,
            max(0, started-origin-planned)*1000, (finished-started)*1000,
            status, retry, error, size, args.rps, args.workers, args.policy_rate, args.burst]))

    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as executor:
        rows = list(executor.map(send, range(args.requests)))
    with (output/"requests.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    manifest = vars(args).copy()
    manifest.update({"recorded_at_utc": datetime.now(timezone.utc).isoformat(),
        "python": platform.python_version(), "platform": platform.platform(),
        "purpose": "synthetic read-only API rate-enforcement workload; not human/bot ground truth",
        "actual_request_count": len(rows)})
    (output/"manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    counts = {str(status): sum(row["status"] == status for row in rows)
              for status in sorted({r["status"] for r in rows})}
    print(json.dumps({"run_id": args.run_id, "statuses": counts,
        "p95_start_lateness_ms": percentile([r["start_lateness_ms"] for r in rows], .95)}, indent=2))


if __name__ == "__main__":
    main()
