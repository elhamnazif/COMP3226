"""Analyse real harness CSVs; never label synthetic workloads as actual humans/bots."""
import argparse
import csv
import json
import math
import statistics
from collections import defaultdict
from pathlib import Path

from benchmark import percentile


def save_csv(path, rows):
    if not rows:
        return
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", required=True)
    args = p.parse_args()
    root = Path(args.input)
    files = sorted(root.glob("*/requests.csv"))
    if not files:
        p.error("No run subdirectories containing requests.csv found")
    summaries, all_rows, audit = [], [], []
    for file in files:
        with file.open(newline="", encoding="utf-8") as stream:
            rows = list(csv.DictReader(stream))
        if not rows:
            continue
        with file.with_name("server_requests.csv").open(newline="", encoding="utf-8-sig") as stream:
            server_rows = list(csv.DictReader(stream))
        server_by_id = {r["request_id"]: r for r in server_rows}
        # utf-8-sig is not sufficient for Windows PowerShell Set-Content JSON: use BOM auto handling.
        policy_bytes = file.with_name("server_policy.json").read_bytes()
        policy_text = policy_bytes.decode("utf-16") if policy_bytes.startswith((b"\xff\xfe", b"\xfe\xff")) else policy_bytes.decode("utf-8-sig")
        policy = json.loads(policy_text)
        expected_rl = rows[0]["mode"] in ("rate_only", "combined")
        expected_captcha = rows[0]["mode"] in ("captcha_only", "combined")
        flags_ok = (bool(policy["RATE_LIMIT"]) == expected_rl
            and bool(policy["CAPTCHA"]) == expected_captcha
            and not any(policy[n] for n in ("SCORING", "RL_ADAPTIVE", "BLOCK", "CHECKOUT_GUARD"))
            and float(policy["RATE"]) == float(rows[0]["policy_rate"])
            and int(policy["BURST"]) == int(rows[0]["burst"])
            and policy["EVIDENCE_RUN_ID"] == rows[0]["run_id"])
        missing = mismatches = 0
        for row in rows:
            status = int(row["status"])
            if status:
                server = server_by_id.get(row["request_id"])
                if server is None:
                    missing += 1
                elif (int(server["status"]) != status
                        or row["response_request_id"] != row["request_id"]):
                    mismatches += 1
        audit.append({"run_id": rows[0]["run_id"], "policy_matches": flags_ok,
            "client_attempts": len(rows), "server_rows": len(server_rows),
            "missing_server_response_records": missing, "status_or_id_mismatches": mismatches,
            "captcha_verifications": sum(r.get("captcha_verified", "") != "" for r in server_rows)})
        status = [int(r["status"]) for r in rows]
        latencies = [float(r["latency_ms"]) for r in rows if int(r["status"])]
        success_latencies = [float(r["latency_ms"]) for r in rows if 200 <= int(r["status"]) < 300]
        elapsed = max(float(r["finished_s"]) for r in rows)-min(float(r["started_s"]) for r in rows)
        summary = {k: rows[0][k] for k in ("run_id", "mode", "repeat", "workload", "policy_rate", "burst")}
        summary.update({"attempts": len(rows), "http_responses": sum(s > 0 for s in status),
            "success_2xx": sum(200 <= s < 300 for s in status), "rejected_429": status.count(429),
            "other_4xx": sum(400 <= s < 500 and s != 429 for s in status),
            "server_5xx": sum(s >= 500 for s in status), "transport_errors": status.count(0),
            "elapsed_s": elapsed, "attempt_completion_rps": len(rows)/max(elapsed, .001),
            "success_rps": sum(200 <= s < 300 for s in status)/max(elapsed, .001),
            "rejection_percent": 100*status.count(429)/len(rows),
            "success_percent": 100*sum(200 <= s < 300 for s in status)/len(rows),
            "response_p50_ms": percentile(latencies, .5), "response_p95_ms": percentile(latencies, .95),
            "response_p99_ms": percentile(latencies, .99),
            "success_p50_ms": percentile(success_latencies, .5), "success_p95_ms": percentile(success_latencies, .95),
            "start_lateness_p95_ms": percentile([float(r["start_lateness_ms"]) for r in rows], .95)})
        summaries.append(summary)
        all_rows.extend(rows)
    save_csv(root/"run_summary.csv", summaries)
    save_csv(root/"evidence_audit.csv", audit)
    if any(not r["policy_matches"] or r["missing_server_response_records"] or r["status_or_id_mismatches"] for r in audit):
        raise SystemExit("Evidence audit failed. Inspect evidence_audit.csv; do not report these as verified results.")
    groups = defaultdict(list)
    for row in summaries:
        groups[(row["mode"], row["workload"], row["policy_rate"], row["burst"])].append(row)
    # Student t critical values for 95% CI of replicate means, small n.
    t_values = {1:12.706,2:4.303,3:3.182,4:2.776,5:2.571,6:2.447,7:2.365,8:2.306,9:2.262,
                10:2.228,11:2.201,12:2.179,13:2.160,14:2.145,15:2.131,16:2.120,17:2.110,
                18:2.101,19:2.093,20:2.086,21:2.080,22:2.074,23:2.069,24:2.064,25:2.060,
                26:2.056,27:2.052,28:2.048,29:2.045,30:2.042}
    aggregated = []
    for key, runs in sorted(groups.items()):
        result = dict(zip(("mode", "workload", "policy_rate", "burst"), key))
        result["replicates"] = len(runs)
        for metric in ("rejection_percent", "success_percent", "success_rps", "success_p95_ms", "response_p95_ms", "start_lateness_p95_ms"):
            values = [r[metric] for r in runs if r[metric] is not None]
            result[metric+"_mean"] = statistics.mean(values) if values else None
            result[metric+"_sd"] = statistics.stdev(values) if len(values) > 1 else None
            # Conservative t=2.042 for df>30 rather than a too-narrow normal CI.
            result[metric+"_ci95_halfwidth"] = (t_values.get(len(values)-1, 2.042)*statistics.stdev(values)/math.sqrt(len(values))) if len(values)>1 else None
        aggregated.append(result)
    save_csv(root/"group_summary.csv", aggregated)
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 10, "svg.fonttype": "none"})
    def save(fig, name):
        fig.tight_layout()
        fig.savefig(root/(name+".svg"))
        fig.savefig(root/(name+".png"), dpi=300)
        plt.close(fig)
    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    for ax, workload in zip(axes, ("normal", "burst")):
        selected = [r for r in aggregated if r["workload"] == workload]
        labels = [r["mode"] for r in selected]
        ax.bar(labels, [r["rejection_percent_mean"] for r in selected],
            yerr=[r["rejection_percent_ci95_halfwidth"] or 0 for r in selected], capsize=4)
        ax.set(title=workload+" workload", ylabel="HTTP 429 / all attempts (%)")
        ax.set_ylim(0, 105)
        ax.tick_params(axis="x", labelrotation=20)
    save(fig, "rejection_rates")
    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    for ax, workload in zip(axes, ("normal", "burst")):
        selected = [r for r in aggregated if r["workload"] == workload]
        ax.bar([r["mode"] for r in selected], [r["success_rps_mean"] for r in selected],
            yerr=[r["success_rps_ci95_halfwidth"] or 0 for r in selected], capsize=4)
        ax.set(title=workload+" workload", ylabel="Successful responses / second")
        ax.tick_params(axis="x", labelrotation=20)
    save(fig, "successful_throughput")
    fig, axes = plt.subplots(2, 2, figsize=(10, 8))
    for row_index, workload in enumerate(("normal", "burst")):
        for col_index, only_success in enumerate((False, True)):
            ax = axes[row_index][col_index]
            for mode in sorted({r["mode"] for r in all_rows}):
                values = sorted(float(r["latency_ms"]) for r in all_rows
                    if r["workload"] == workload and r["mode"] == mode
                    and (200 <= int(r["status"]) < 300 if only_success else int(r["status"]) > 0))
                if values:
                    ax.step(values, [(i+1)/len(values) for i in range(len(values))], where="post", label=mode)
            ax.set(title=workload+("; 2xx responses only" if only_success else "; all HTTP responses"),
                   xlabel="Client latency (ms)", ylabel="Empirical CDF", ylim=(0,1.02))
            if ax.lines:
                ax.legend()
    save(fig, "latency_cdf")
    # A workload decision table, deliberately NOT described as human/bot accuracy.
    matrix = []
    for mode in sorted({r["mode"] for r in all_rows}):
        for workload in ("normal", "burst"):
            selected = [r for r in all_rows if r["mode"] == mode and r["workload"] == workload]
            matrix.append({"mode": mode, "synthetic_workload": workload,
                "success_2xx": sum(200 <= int(r["status"]) < 300 for r in selected),
                "rate_rejected_429": sum(int(r["status"]) == 429 for r in selected),
                "other_http_response": sum(int(r["status"]) > 0 and not (200 <= int(r["status"]) < 300 or int(r["status"]) == 429) for r in selected),
                "transport_error": sum(int(r["status"]) == 0 for r in selected)})
    save_csv(root/"workload_decisions.csv", matrix)
    (root/"INTERPRETATION.txt").write_text(
        "These are synthetic read-only API workloads, not real human/bot labels.\n"
        "CAPTCHA is not exercised by these GETs; see captcha_verifications in evidence_audit.csv.\n"
        "429 is a rate-policy rejection, not proof of malicious intent.\n"
        "Report failures and scheduler lateness; high lateness means offered load was not achieved.\n"
        "Report successful-request latency separately: fast rejection can lower all-response latency.\n"
        "Confidence intervals use replicate means; they do not treat correlated requests as independent runs.\n"
        "Do not claim checkout prevention, human usability or distributed-bot resistance from these results.\n",
        encoding="utf-8")
    print(f"Analysed {len(summaries)} runs. Evidence audit passed. Outputs: {root}")


if __name__ == "__main__":
    main()
