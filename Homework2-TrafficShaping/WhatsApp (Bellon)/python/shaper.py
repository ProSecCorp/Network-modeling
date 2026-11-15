""" Run a discrete-event simulation of a Token Bucket Filter followed by a FIFO Leaky Bucket Filter."""
import argparse
from collections import deque
from pathlib import Path


PYTHON_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = PYTHON_DIR.parent


def read_trace(path):
    """ Convert each line to (ID, generation time, packet length in bytes). """
    rows = []
    with open(path, encoding="utf-8") as f:
        next(f)
        for line in f:
            packet_id, timestamp, length = line.split()
            rows.append((int(packet_id), float(timestamp), int(length)))
    return rows


def simulate(rows, rho, bucket, input_buffer, mu, output_buffer):
    """Buffers count waiting bytes; an LBF packet in service is not in Bo."""
    if bucket <= 0 or rho <= 0 or mu <= 0 or input_buffer < 0 or output_buffer < 0:
        raise ValueError("Rates and bucket must be positive; buffers must be non-negative")
    max_len = max((p[2] for p in rows), default=0)
    if bucket < max_len:
        raise ValueError(f"Token bucket b={bucket} is below largest packet ({max_len} bytes)")

    # Start with a full bucket; now is the simulation's logical clock.
    tokens = float(bucket)
    now = 0.0
    in_q = deque()
    in_bytes = 0
    out_q = deque()
    out_bytes = 0
    active = None
    completion = float("inf")
    output = []
    drops_in = drops_out = 0
    max_in = max_out = 0
    i = 0
    steps = 0

    while i < len(rows) or in_q or active is not None or out_q:
        steps += 1
        if steps > 5 * len(rows) + 100:
            raise RuntimeError(f"Simulation stalled at t={now}; packet={i}/{len(rows)}, input_q={len(in_q)}, output_q={len(out_q)}, active={active}, tokens={tokens}, head={in_q[0] if in_q else None}, completion={completion}, next_arrival={rows[i][1] if i < len(rows) else None}")
        # The next event may be a packet arrival, enough tokens for the FIFO
        # head, or completion of the packet currently being transmitted.
        next_arrival = rows[i][1] if i < len(rows) else float("inf")
        head_ready = float("inf")
        if in_q:
            need = in_q[0][2]
            head_ready = now if tokens + 1e-6 >= need else now + (need - tokens) / rho
        event_time = min(next_arrival, head_ready, completion)
        if event_time == float("inf"):
            break
        # Between events, tokens accumulate at rho bytes/s, up to the bucket limit b.
        tokens = min(float(bucket), tokens + (event_time - now) * rho)
        now = event_time

        # Complete service before processing arrivals at the same timestamp.
        if completion <= now + 1e-12:
            output.append((active[0], completion, active[2]))
            active = None
            completion = float("inf")
            if out_q:
                active = out_q.popleft()
                out_bytes -= active[2]
                completion = now + active[2] / mu

        # Enqueue all simultaneous arrivals in their original trace order.
        while i < len(rows) and rows[i][1] <= now + 1e-12:
            packet = rows[i]
            i += 1
            if not in_q and tokens + 1e-6 >= packet[2]:
                tokens = max(0.0, tokens - packet[2])
                if active is None:
                    active = packet
                    completion = now + packet[2] / mu
                elif out_bytes + packet[2] <= output_buffer:
                    out_q.append(packet)
                    out_bytes += packet[2]
                    max_out = max(max_out, out_bytes)
                else:
                    drops_out += 1
            elif in_bytes + packet[2] <= input_buffer:
                in_q.append(packet)
                in_bytes += packet[2]
                max_in = max(max_in, in_bytes)
            else:
                drops_in += 1

        # Drain every input head whose full packet has enough tokens. FIFO is strict.
        # The TBF serves the FIFO head only when enough tokens are available
        # for the entire packet.
        while in_q and tokens + 1e-6 >= in_q[0][2]:
            packet = in_q[0]
            if active is not None and out_bytes + packet[2] > output_buffer:
                # This packet is discarded at the TBF/LBF interface; it consumed tokens.
                in_q.popleft()
                in_bytes -= packet[2]
                tokens = max(0.0, tokens - packet[2])
                drops_out += 1
                continue
            in_q.popleft()
            in_bytes -= packet[2]
            tokens = max(0.0, tokens - packet[2])
            if active is None:
                active = packet
                completion = now + packet[2] / mu
            else:
                out_q.append(packet)
                out_bytes += packet[2]
                max_out = max(max_out, out_bytes)

    # This keeps output ordering deterministic when timestamps are equal.
    output.sort(key=lambda r: (r[1], r[0]))
    return output, {"input_packets": len(rows), "output_packets": len(output),
                    "input_drops": drops_in, "output_drops": drops_out,
                    "max_input_queue_bytes": max_in, "max_output_queue_bytes": max_out,
                    "rho_bytes_s": rho, "bucket_bytes": bucket, "input_buffer_bytes": input_buffer,
                    "mu_bytes_s": mu, "output_buffer_bytes": output_buffer}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=PROJECT_ROOT / "traces" / "Input_Trace_File.txt")
    parser.add_argument("--output", type=Path, default=PROJECT_ROOT / "traces" / "Output_Trace_File.txt")
    parser.add_argument("--rho", type=float, default=2_000_000, help="tokens/s = bytes/s")
    parser.add_argument("--bucket", type=int, default=2_000_000, help="tokens/bytes")
    parser.add_argument("--input-buffer", type=int, default=40_000_000, help="bytes")
    parser.add_argument("--mu", type=float, default=2_000_000, help="bytes/s")
    parser.add_argument("--output-buffer", type=int, default=2_000_000, help="bytes")
    args = parser.parse_args()
    rows = read_trace(args.input)
    output, stats = simulate(rows, args.rho, args.bucket, args.input_buffer,
                             args.mu, args.output_buffer)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8", newline="\n") as f:
        f.write("packet_id timestamp_s length_bytes\n")
        for packet_id, timestamp, length in output:
            f.write(f"{packet_id} {timestamp:.9f} {length}\n")
    # Delay statistics include delivered packets only; dropped packets have no delay.
    loss = 1 - len(output) / len(rows) if rows else 0
    delays = {p[0]: p[1] for p in output}
    generation = {p[0]: p[1] for p in rows}
    values = sorted(delays[k] - generation[k] for k in delays)
    import json
    stats.update({"loss_rate": loss, "mean_delay_s": sum(values) / len(values) if values else 0,
                  "p95_delay_s": values[int(.95 * (len(values)-1))] if values else 0,
                  "p99_delay_s": values[int(.99 * (len(values)-1))] if values else 0})
    # Save a summary of the simulation run, including the configuration and the measured statistics.
    results_dir = PYTHON_DIR / "results"
    results_dir.mkdir(parents=True, exist_ok=True)
    (results_dir / "run_summary.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
