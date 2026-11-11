"""Convert the Homework 1 Discord voice trace and simulate TBF -> LBF shaping.

Rates and packet sizes use bytes and seconds throughout. The TBF is a FIFO
shaper with finite input buffer Bi; the LBF is a non-preemptive FIFO server
with finite output waiting buffer Bo.
"""
from __future__ import annotations

import argparse
import csv
import importlib.util
import itertools
import random
from collections import deque
from dataclasses import dataclass
from pathlib import Path


HERE = Path(__file__).resolve().parent
WORKSPACE_ROOT = HERE.parents[1]
DEFAULT_SOURCE = (
    WORKSPACE_ROOT / "Homework1-SourceModel" / "Discord (Artusi)"
    / "results" / "voice" / "voice_synthetic_trace.csv"
)
H1_MODEL = WORKSPACE_ROOT / "Homework1-SourceModel" / "Discord (Artusi)" / "scripts" / "voice_model.py"
H1_EMPIRICAL = WORKSPACE_ROOT / "Homework1-SourceModel" / "Discord (Artusi)" / "data" / "private" / "voice_uplink.csv"
INPUT_TRACE = HERE / "Input_Traffic_Trace.txt"
OUTPUT_TRACE = HERE / "Output_Traffic_Trace.txt"

# Initial reproducible operating point; sensitivity analysis will vary these.
DEFAULT_BUCKET_BYTES = 1200.0
DEFAULT_TOKEN_RATE_BPS = 5000.0
DEFAULT_SERVICE_RATE_BPS = 6000.0
DEFAULT_INPUT_BUFFER_BYTES = 2400.0
DEFAULT_OUTPUT_BUFFER_BYTES = 2400.0


@dataclass(frozen=True)
class Packet:
    packet_id: int
    arrival_s: float
    length_bytes: int


@dataclass(frozen=True)
class Result:
    packet: Packet
    tbf_departure_s: float
    lbf_completion_s: float | None
    loss_stage: str | None


def convert_source(source_path: Path, destination: Path) -> list[Packet]:
    """Convert H1's semicolon trace to the assignment's comma CSV format."""
    packets: list[Packet] = []
    with source_path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, delimiter=";")
        required = {"time_from_start_s", "frame_len_W_bytes"}
        if not reader.fieldnames or not required.issubset(reader.fieldnames):
            raise ValueError(f"Unexpected source trace columns: {reader.fieldnames}")
        for packet_id, row in enumerate(reader, start=1):
            timestamp = float(row["time_from_start_s"])
            length = int(float(row["frame_len_W_bytes"]))
            if timestamp < 0 or length <= 0:
                raise ValueError(f"Invalid packet at row {packet_id + 1}")
            packets.append(Packet(packet_id, timestamp, length))
    if not packets:
        raise ValueError(f"No packets found in {source_path}")
    write_input_trace(packets, destination)
    return packets


def write_input_trace(packets: list[Packet], destination: Path) -> None:
    with destination.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["Packet_ID", "Timestamp_relative_seconds", "Packet_length_bytes"])
        writer.writerows((p.packet_id, f"{p.arrival_s:.9f}", p.length_bytes) for p in packets)


def generate_mwpp_trace(duration_s: float, seed: int, destination: Path) -> list[Packet]:
    """Sample a longer trace using Homework 1's fitted MWPP generator."""
    if duration_s <= 0:
        raise ValueError("MWPP duration must be positive")
    if not H1_MODEL.is_file() or not H1_EMPIRICAL.is_file():
        raise FileNotFoundError(
            "Long-trace generation needs Homework 1 voice_model.py and "
            f"data/private/voice_uplink.csv ({H1_EMPIRICAL})"
        )
    spec = importlib.util.spec_from_file_location("homework1_voice_model", H1_MODEL)
    if spec is None or spec.loader is None:
        raise ImportError(f"Could not load Homework 1 source model at {H1_MODEL}")
    model = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(model)
    _, observed_sizes, observed_interarrivals = model.read_trace(H1_EMPIRICAL)
    threshold = 3 * model.quantile(observed_interarrivals, 0.5)
    times, sizes, *_ = model.generate_trace(
        duration_s, observed_interarrivals, observed_sizes, threshold, random.Random(seed)
    )
    packets = [Packet(i, t, int(size)) for i, (t, size) in enumerate(zip(times, sizes), start=1)]
    write_input_trace(packets, destination)
    return packets


def read_input(path: Path) -> list[Packet]:
    packets: list[Packet] = []
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        expected = ["Packet_ID", "Timestamp_relative_seconds", "Packet_length_bytes"]
        if reader.fieldnames != expected:
            raise ValueError(f"Input must have columns {expected}")
        for row in reader:
            packets.append(Packet(int(row[expected[0]]), float(row[expected[1]]), int(row[expected[2]])))
    if not packets:
        raise ValueError(f"No packets found in {path}")
    if any(p.length_bytes <= 0 or p.arrival_s < 0 for p in packets):
        raise ValueError("Packet lengths must be positive and arrival times nonnegative")
    if any(packets[i].arrival_s > packets[i + 1].arrival_s for i in range(len(packets) - 1)):
        raise ValueError("Input packets must be ordered by arrival timestamp")
    return packets


def simulate(
    packets: list[Packet], bucket_bytes: float, token_rate_Bps: float,
    input_buffer_bytes: float, service_rate_Bps: float, output_buffer_bytes: float,
) -> list[Result]:
    """Apply finite FIFO TBF input and LBF output buffers in simulated time.

    Bi and Bo count packets waiting in their respective buffers; a packet
    already being serialized on the LBF link is in service, not in Bo.
    """
    if min(bucket_bytes, token_rate_Bps, service_rate_Bps) <= 0:
        raise ValueError("Bucket and rates must be positive")
    if min(input_buffer_bytes, output_buffer_bytes) < 0:
        raise ValueError("Buffer capacities cannot be negative")

    # TBF: tokens accrue continuously and a FIFO head packet leaves as soon as
    # the bucket has enough tokens. Bi stores packets waiting for those tokens.
    tokens = bucket_bytes  # lecture/task full-bucket initial condition
    token_time_s = 0.0
    tbf_queue: deque[Packet] = deque()
    tbf_queued_bytes = 0
    tbf_events: list[tuple[Packet, float, str | None]] = []

    def refill(to_time_s: float) -> None:
        nonlocal tokens, token_time_s
        tokens = min(bucket_bytes, tokens + max(0.0, to_time_s - token_time_s) * token_rate_Bps)
        token_time_s = to_time_s

    def drain_tbf(until_s: float) -> None:
        nonlocal tokens, token_time_s, tbf_queued_bytes
        while tbf_queue:
            head = tbf_queue[0]
            ready_s = token_time_s + max(0.0, head.length_bytes - tokens) / token_rate_Bps
            if ready_s > until_s + 1e-12:
                refill(until_s)
                return
            refill(ready_s)
            tokens -= head.length_bytes
            tbf_queue.popleft()
            tbf_queued_bytes -= head.length_bytes
            tbf_events.append((head, ready_s, None))

    for packet in packets:
        drain_tbf(packet.arrival_s)
        refill(packet.arrival_s)
        if packet.length_bytes > bucket_bytes:
            # Such a packet can never collect enough tokens; discard explicitly.
            tbf_events.append((packet, packet.arrival_s, "TBF_BUCKET_TOO_SMALL"))
        elif tbf_queue:
            if tbf_queued_bytes + packet.length_bytes <= input_buffer_bytes:
                tbf_queue.append(packet)
                tbf_queued_bytes += packet.length_bytes
            else:
                tbf_events.append((packet, packet.arrival_s, "TBF_INPUT_BUFFER"))
        elif packet.length_bytes <= tokens:
            tokens -= packet.length_bytes
            tbf_events.append((packet, packet.arrival_s, None))
        elif packet.length_bytes <= input_buffer_bytes:
            tbf_queue.append(packet)
            tbf_queued_bytes += packet.length_bytes
        else:
            tbf_events.append((packet, packet.arrival_s, "TBF_INPUT_BUFFER"))

    drain_tbf(float("inf"))
    tbf_events.sort(key=lambda event: (event[1], event[0].packet_id))

    # LBF: a non-preemptive FIFO server with a finite waiting buffer Bo.
    active_completion_s: float | None = None
    waiting: deque[tuple[Packet, float]] = deque()
    waiting_bytes = 0
    results: list[Result] = []
    for packet, tbf_departure_s, tbf_loss in tbf_events:
        if tbf_loss:
            results.append(Result(packet, tbf_departure_s, None, tbf_loss))
            continue

        while active_completion_s is not None and active_completion_s <= tbf_departure_s + 1e-12:
            if waiting:
                queued_packet, _ = waiting.popleft()
                waiting_bytes -= queued_packet.length_bytes
                active_completion_s += queued_packet.length_bytes / service_rate_Bps
            else:
                active_completion_s = None

        if active_completion_s is None:
            completion_s = tbf_departure_s + packet.length_bytes / service_rate_Bps
            active_completion_s = completion_s
            results.append(Result(packet, tbf_departure_s, completion_s, None))
        elif waiting_bytes + packet.length_bytes <= output_buffer_bytes:
            completion_s = active_completion_s + (waiting_bytes + packet.length_bytes) / service_rate_Bps
            waiting.append((packet, completion_s))
            waiting_bytes += packet.length_bytes
            results.append(Result(packet, tbf_departure_s, completion_s, None))
        else:
            results.append(Result(packet, tbf_departure_s, None, "LBF_OUTPUT_BUFFER"))
    return sorted(results, key=lambda result: result.packet.packet_id)


def write_output(results: list[Result], destination: Path) -> None:
    """Write successful packets; timestamp is completion of LBF transmission."""
    with destination.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        # The assignment requires the same schema as the input; only timestamp
        # semantics differ (generation at input, successful completion here).
        writer.writerow(["Packet_ID", "Timestamp_relative_seconds", "Packet_length_bytes"])
        for result in results:
            if result.lbf_completion_s is not None:
                writer.writerow((result.packet.packet_id, f"{result.lbf_completion_s:.9f}", result.packet.length_bytes))


def quantile(values: list[float], probability: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    position = probability * (len(ordered) - 1)
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def calculate_metrics(packets: list[Packet], results: list[Result]) -> dict[str, float]:
    accepted = [r for r in results if r.lbf_completion_s is not None]
    forwarded_bytes = sum(r.packet.length_bytes for r in accepted)
    input_span = packets[-1].arrival_s - packets[0].arrival_s
    output_span = (accepted[-1].lbf_completion_s - packets[0].arrival_s) if accepted else 0.0
    delays = [r.lbf_completion_s - r.packet.arrival_s for r in accepted]
    delay_variation = [abs(delays[i] - delays[i - 1]) for i in range(1, len(delays))]
    loss_count = len(results) - len(accepted)
    tbf_input_drops = sum(r.loss_stage == "TBF_INPUT_BUFFER" for r in results)
    tbf_bucket_drops = sum(r.loss_stage == "TBF_BUCKET_TOO_SMALL" for r in results)
    lbf_output_drops = sum(r.loss_stage == "LBF_OUTPUT_BUFFER" for r in results)
    offered_rate_Bps = sum(p.length_bytes for p in packets) / input_span if input_span > 0 else 0.0
    throughput_Bps = forwarded_bytes / output_span if output_span > 0 else 0.0
    return {
        "input_packets": len(packets),
        "forwarded_packets": len(accepted),
        "loss_packets": loss_count,
        "tbf_input_buffer_drops": tbf_input_drops,
        "tbf_bucket_size_drops": tbf_bucket_drops,
        "lbf_output_buffer_drops": lbf_output_drops,
        "loss_rate_percent": 100 * loss_count / len(packets),
        "forwarded_bytes": forwarded_bytes,
        "throughput_kbit_s": 8 * throughput_Bps / 1000,
        "offered_kbit_s": 8 * offered_rate_Bps / 1000,
        "throughput_percent_offered": 100 * throughput_Bps / offered_rate_Bps if offered_rate_Bps > 0 else 0.0,
        "delay_mean_ms": 1000 * (sum(delays) / len(delays)) if delays else 0.0,
        "delay_p95_ms": 1000 * quantile(delays, 0.95),
        "delay_p99_ms": 1000 * quantile(delays, 0.99),
        "jitter_mean_abs_ms": 1000 * (sum(delay_variation) / len(delay_variation)) if delay_variation else 0.0,
        "jitter_p95_abs_ms": 1000 * quantile(delay_variation, 0.95),
    }


def parse_grid(value: str) -> list[float]:
    try:
        values = [float(part.strip()) for part in value.split(",") if part.strip()]
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Grid values must be comma-separated numbers") from exc
    if not values or any(v < 0 for v in values):
        raise argparse.ArgumentTypeError("Grid values must be nonnegative")
    return values


def parse_positive_grid(value: str) -> list[float]:
    values = parse_grid(value)
    if any(v <= 0 for v in values):
        raise argparse.ArgumentTypeError("These grid values must all be positive")
    return values


def run_sensitivity(packets: list[Packet], args: argparse.Namespace, destination: Path) -> dict[str, float] | None:
    axes = [args.bucket_grid, args.token_rate_grid, args.input_buffer_grid,
            args.service_rate_grid, args.output_buffer_grid]
    rows: list[dict[str, float | int | bool]] = []
    for bucket, token_rate, input_buffer, service_rate, output_buffer in itertools.product(*axes):
        results = simulate(packets, bucket, token_rate, input_buffer, service_rate, output_buffer)
        metrics = calculate_metrics(packets, results)
        feasible = (
            metrics["delay_p95_ms"] <= args.qos_delay_p95_ms
            and metrics["jitter_mean_abs_ms"] <= args.qos_jitter_ms
            and metrics["loss_rate_percent"] <= args.qos_loss_percent
            and metrics["throughput_percent_offered"] >= args.qos_throughput_percent
        )
        rows.append({
            "bucket_bytes": bucket, "token_rate_bytes_s": token_rate,
            "input_buffer_bytes": input_buffer, "service_rate_bytes_s": service_rate,
            "output_buffer_bytes": output_buffer,
            **metrics, "qos_feasible": feasible,
            "capacity_bytes_sum": bucket + input_buffer + output_buffer,
            "rate_bytes_s_sum_tiebreak": token_rate + service_rate,
        })
    fields = list(rows[0]) if rows else []
    with destination.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    feasible_rows = [row for row in rows if row["qos_feasible"]]
    if not feasible_rows:
        return None
    # Minimum total configured storage first; minimum configured rates break ties.
    best = min(feasible_rows, key=lambda r: (r["capacity_bytes_sum"], r["rate_bytes_s_sum_tiebreak"]))
    return {key: float(value) for key, value in best.items() if key != "qos_feasible"}


def write_summary(results: list[Result], packets: list[Packet], path: Path, args: argparse.Namespace,
                  best: dict[str, float] | None, sensitivity_path: Path | None) -> None:
    m = calculate_metrics(packets, results)
    lines = [
        "Homework 2 TBF -> LBF simulation",
        f"Input packets: {int(m['input_packets'])}",
        f"Forwarded packets: {int(m['forwarded_packets'])}",
        f"Total losses: {int(m['loss_packets'])}",
        f"Packet loss rate: {m['loss_rate_percent']:.6f}%",
        f"TBF input-buffer drops: {int(m['tbf_input_buffer_drops'])}",
        f"TBF bucket-too-small drops: {int(m['tbf_bucket_size_drops'])}",
        f"LBF output-buffer drops: {int(m['lbf_output_buffer_drops'])}",
        f"Offered throughput: {m['offered_kbit_s']:.3f} kbit/s",
        f"Forwarded throughput: {m['throughput_kbit_s']:.3f} kbit/s ({m['throughput_percent_offered']:.2f}% of offered)",
        f"Mean end-to-end shaper delay: {m['delay_mean_ms']:.3f} ms",
        f"Delay p95 / p99: {m['delay_p95_ms']:.3f} / {m['delay_p99_ms']:.3f} ms",
        f"Mean absolute consecutive-packet delay variation: {m['jitter_mean_abs_ms']:.3f} ms",
        f"TBF bucket: {args.bucket_bytes:g} bytes; token rate: {args.token_rate:g} bytes/s",
        f"TBF input buffer: {args.input_buffer_bytes:g} bytes",
        f"LBF service rate: {args.service_rate:g} bytes/s; output buffer: {args.output_buffer_bytes:g} bytes",
    ]
    if sensitivity_path:
        lines.extend([
            "",
            f"Sensitivity results: {sensitivity_path.name}",
            "QoS design targets: delay p95 <= " + f"{args.qos_delay_p95_ms:g} ms, mean delay variation <= {args.qos_jitter_ms:g} ms, loss <= {args.qos_loss_percent:g}%, throughput >= {args.qos_throughput_percent:g}% of offered.",
            "Resource ranking: minimum (b + Bi + Bo) storage bytes, then minimum sum of configured rates.",
        ])
        if best is None:
            lines.append("No grid configuration meets all stated targets.")
        else:
            lines.append(
                "Lowest-resource feasible grid point: "
                f"b={best['bucket_bytes']:g} B, rho={best['token_rate_bytes_s']:g} B/s, "
                f"Bi={best['input_buffer_bytes']:g} B, mu={best['service_rate_bytes_s']:g} B/s, "
                f"Bo={best['output_buffer_bytes']:g} B."
            )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE, help="Homework 1 synthetic trace")
    parser.add_argument("--mwpp-duration-seconds", type=float, help="Generate a longer trace directly from the Homework 1 MWPP model")
    parser.add_argument("--source-seed", type=int, default=20261111, help="Fixed seed for extended MWPP trace generation")
    parser.add_argument("--input", type=Path, default=INPUT_TRACE, help="Formatted Homework 2 input trace")
    parser.add_argument("--output", type=Path, default=OUTPUT_TRACE)
    parser.add_argument("--summary", type=Path, help="Summary output path (defaults beside the output trace)")
    parser.add_argument("--bucket-bytes", type=float, default=DEFAULT_BUCKET_BYTES)
    parser.add_argument("--token-rate", type=float, default=DEFAULT_TOKEN_RATE_BPS, help="TBF token rate in bytes/s")
    parser.add_argument("--service-rate", type=float, default=DEFAULT_SERVICE_RATE_BPS, help="LBF service rate in bytes/s")
    parser.add_argument("--input-buffer-bytes", type=float, default=DEFAULT_INPUT_BUFFER_BYTES)
    parser.add_argument("--output-buffer-bytes", type=float, default=DEFAULT_OUTPUT_BUFFER_BYTES)
    parser.add_argument("--reuse-input", action="store_true", help="Use existing Input_Traffic_Trace.txt without reconverting")
    parser.add_argument("--no-sensitivity", action="store_true", help="Skip the parameter grid")
    parser.add_argument("--bucket-grid", type=parse_positive_grid, default=parse_grid("116,150,200,250"), help="TBF capacities (bytes), comma separated; should be at least the largest packet")
    parser.add_argument("--token-rate-grid", type=parse_positive_grid, default=parse_grid("4000,4250,4500,4750,5000,5250"), help="TBF rates (bytes/s), comma separated")
    parser.add_argument("--input-buffer-grid", type=parse_grid, default=parse_grid("0,100,150,200,300"), help="TBF input buffer capacities Bi (bytes), comma separated")
    parser.add_argument("--service-rate-grid", type=parse_positive_grid, default=parse_grid("4500,4750,5000,5250,5500"), help="LBF service rates mu (bytes/s), comma separated")
    parser.add_argument("--output-buffer-grid", type=parse_grid, default=parse_grid("0,100,150,200,300"), help="LBF output buffer capacities Bo (bytes), comma separated")
    parser.add_argument("--qos-delay-p95-ms", type=float, default=150.0)
    parser.add_argument("--qos-jitter-ms", type=float, default=30.0, help="Maximum mean absolute consecutive-packet delay variation")
    parser.add_argument("--qos-loss-percent", type=float, default=1.0)
    parser.add_argument("--qos-throughput-percent", type=float, default=95.0, help="Minimum forwarded throughput as percent of offered")
    args = parser.parse_args()

    if args.reuse_input and args.mwpp_duration_seconds is not None:
        parser.error("--reuse-input and --mwpp-duration-seconds cannot be used together")
    if args.mwpp_duration_seconds is not None:
        packets = generate_mwpp_trace(args.mwpp_duration_seconds, args.source_seed, args.input)
        print(f"Generated {len(packets)} MWPP packets over {args.mwpp_duration_seconds:g} s (seed {args.source_seed})")
    elif not args.reuse_input:
        convert_source(args.source, args.input)
        packets = read_input(args.input)
    else:
        packets = read_input(args.input)
    results = simulate(packets, args.bucket_bytes, args.token_rate, args.input_buffer_bytes,
                       args.service_rate, args.output_buffer_bytes)
    write_output(results, args.output)
    summary_path = args.summary or args.output.with_name("Simulation_Summary.txt")
    sensitivity_path = None if args.no_sensitivity else args.output.with_name("Sensitivity_Analysis.csv")
    best = run_sensitivity(packets, args, sensitivity_path) if sensitivity_path else None
    write_summary(results, packets, summary_path, args, best, sensitivity_path)
    print(f"Converted {len(packets)} packets to {args.input}")
    print(f"Wrote forwarded packets to {args.output}")
    print(f"Wrote run summary to {summary_path}")
    if sensitivity_path:
        print(f"Wrote sensitivity grid to {sensitivity_path}")


if __name__ == "__main__":
    main()
