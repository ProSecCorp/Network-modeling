""" Reproducible one-hour sensitivity sweep. """
import csv
import json
from pathlib import Path

from shaper import read_trace, simulate
from source import generate, load_model

PYTHON_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = PYTHON_DIR.parent
RESULTS_DIR = PYTHON_DIR / "results"
CONFIGS = [
    # (name, rho, b, Bi, mu, Bo); rates are in bytes/s and capacities in bytes.
    ("tight_low_rate", 500_000, 1_250_000, 5_000_000, 600_000, 5_000_000),
    ("tbf_limited", 500_000, 1_250_000, 50_000_000, 2_000_000, 5_000_000),
    ("lbf_limited", 2_000_000, 2_000_000, 50_000_000, 1_000_000, 5_000_000),
    ("balanced_1m", 1_000_000, 1_250_000, 50_000_000, 1_000_000, 5_000_000),
    ("balanced_1_5m", 1_500_000, 2_000_000, 40_000_000, 1_500_000, 3_000_000),
    ("candidate_2m", 2_000_000, 2_000_000, 40_000_000, 2_000_000, 2_000_000),
    ("larger_bucket", 2_000_000, 4_000_000, 40_000_000, 2_000_000, 2_000_000),
    ("fast_3m", 3_000_000, 3_000_000, 20_000_000, 3_000_000, 2_000_000),
]

def percentile(values, p):
    """ Empirical percentile: index floor(p*(n-1)) after sorting. """
    if not values:
        return 0.0
    values.sort()
    return values[min(int(p * (len(values) - 1)), len(values) - 1)]

def main():
    """Read the input trace, run the sweep and replications, and save results."""
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    rows = read_trace(PROJECT_ROOT / "traces" / "Input_Trace_File.txt")
    # Compare configurations under identical traffic.
    gen = {p[0]: p[1] for p in rows}
    total_bytes = sum(p[2] for p in rows)
    result = []
    # Run each configuration and record the results.
    for name, rho, b, bi, mu, bo in CONFIGS:
        output, stats = simulate(rows, rho, b, bi, mu, bo)
        latencies = [completion - gen[pid] for pid, completion, _ in output]
        final_time = max((p[1] for p in output), default=1.0)
        # Mbps is based on delivered frame bytes over the one-hour generation period.
        record = {
            "configuration": name, "rho_bytes_s": rho, "bucket_bytes": b,
            "input_buffer_bytes": bi, "mu_bytes_s": mu, "output_buffer_bytes": bo,
            "offered_Mbps": total_bytes * 8 / (3600 * 1e6),
            "delivered_Mbps": sum(p[2] for p in output) * 8 / (3600 * 1e6),
            "drain_completion_s": final_time,
            "loss_pct": 100 * (1 - len(output) / len(rows)),
            "mean_delay_s": sum(latencies) / len(latencies) if latencies else 0,
            "p95_delay_s": percentile(latencies, .95),
            "p99_delay_s": percentile(latencies, .99),
            "max_input_queue_MiB": stats["max_input_queue_bytes"] / 2**20,
            "max_output_queue_MiB": stats["max_output_queue_bytes"] / 2**20,
        }
        print(name, json.dumps(record))
        result.append(record)
        if name == "candidate_2m":
            with (PROJECT_ROOT / "traces" / "Output_Trace_File.txt").open("w", encoding="utf-8", newline="\n") as f:
                f.write("packet_id timestamp_s length_bytes\n")
                for pid, timestamp, length in output:
                    f.write(f"{pid} {timestamp:.9f} {length}\n")
            (RESULTS_DIR / "candidate_summary.json").write_text(json.dumps(stats | record, indent=2), encoding="utf-8")
    # Save the sensitivity sweep results to a CSV file.
    with (RESULTS_DIR / "sensitivity_results.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=result[0].keys())
        writer.writeheader()
        writer.writerows(result)

    # Independent seeds show how results vary with traffic, while keeping the
    # selected configuration and one-hour duration fixed.
    model = load_model(PYTHON_DIR / "empirical_model.json")
    replication_rows = []
    # Run three independent seeds
    for seed in (42, 43, 44):
        trace = rows if seed == 42 else generate(model, 3600.0, seed)
        out, stats = simulate(trace, 2_000_000, 2_000_000, 40_000_000, 2_000_000, 2_000_000)
        out_32, stats_32 = simulate(trace, 2_000_000, 2_000_000, 32_000_000, 2_000_000, 2_000_000)
        g = {p[0]: p[1] for p in trace}
        delays = [t - g[pid] for pid, t, _ in out]
        offered_bytes = sum(p[2] for p in trace)
        delivered_bytes = sum(p[2] for p in out)
        replication_rows.append({
            "seed": seed, "input_packets": len(trace), "output_packets": len(out),
            "loss_pct": 100 * (1 - len(out) / len(trace)),
            "offered_Mbps": offered_bytes * 8 / (3600 * 1e6),
            "delivered_Mbps": delivered_bytes * 8 / (3600 * 1e6),
            "delivered_frame_bytes_pct": 100 * delivered_bytes / offered_bytes if offered_bytes else 0,
            "loss_pct_input_buffer_32MB": 100 * (1 - stats_32["output_packets"] / len(trace)),
            "mean_delay_s": sum(delays) / len(delays) if delays else 0,
            "p95_delay_s": percentile(delays, .95), "p99_delay_s": percentile(delays, .99),
            "max_input_queue_MiB": stats["max_input_queue_bytes"] / 2**20,
            "max_output_queue_MiB": stats["max_output_queue_bytes"] / 2**20,
        })
    # Save the replication results to a CSV file.
    with (RESULTS_DIR / "replication_results.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=replication_rows[0].keys())
        writer.writeheader()
        writer.writerows(replication_rows)
    print("replications", json.dumps(replication_rows))


if __name__ == "__main__":
    main()
