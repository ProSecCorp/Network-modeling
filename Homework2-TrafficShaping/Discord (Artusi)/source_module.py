"""Generate the Homework 2 input trace from the Discord source model.

Author disclosure: I adapted some implementation ideas from online examples
and used ChatGPT for coding assistance. I reviewed and adapted the code for
this assignment.
"""
from __future__ import annotations

import argparse
import csv
import importlib.util
import random
from dataclasses import dataclass
from pathlib import Path


HERE = Path(__file__).resolve().parent
DEFAULT_SOURCE = HERE / "voice_synthetic_trace.csv"
H1_MODEL = HERE / "voice_model.py"
H1_EMPIRICAL = HERE / "voice_model_samples.csv"
INPUT_TRACE = HERE / "Input_Traffic_Trace.txt"


@dataclass(frozen=True)
class Packet:
    packet_id: int
    arrival_s: float
    length_bytes: int


def write_input_trace(packets: list[Packet], destination: Path) -> None:
    with destination.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["Packet_ID", "Timestamp_relative_seconds", "Packet_length_bytes"])
        writer.writerows((p.packet_id, f"{p.arrival_s:.9f}", p.length_bytes) for p in packets)


def convert_source(source_path: Path = DEFAULT_SOURCE, destination: Path = INPUT_TRACE) -> list[Packet]:
    """Convert the Homework 1 synthetic MWPP trace to the required CSV schema."""
    packets: list[Packet] = []
    with source_path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, delimiter=";")
        required = {"time_from_start_s", "batch_size_B", "frame_len_W_bytes"}
        if not reader.fieldnames or not required.issubset(reader.fieldnames):
            raise ValueError(f"Unexpected source trace columns: {reader.fieldnames}")
        for row_number, row in enumerate(reader, start=2):
            timestamp = float(row["time_from_start_s"])
            batch_size = int(float(row["batch_size_B"]))
            length = int(float(row["frame_len_W_bytes"]))
            if timestamp < 0 or batch_size <= 0 or length <= 0:
                raise ValueError(f"Invalid source event at row {row_number}")
            # Homework 1's Discord model has B_i = 1. For a larger batch, this
            # trace supplies one W_i, so the same length is assigned to each
            # packet and all packets retain the event's timestamp.
            for _ in range(batch_size):
                packets.append(Packet(len(packets) + 1, timestamp, length))
    if not packets:
        raise ValueError(f"No source packets found in {source_path}")
    write_input_trace(packets, destination)
    return packets


def generate_mwpp_trace(
    duration_s: float, seed: int = 20261111, destination: Path = INPUT_TRACE
) -> list[Packet]:
    """Generate a longer realization with the Homework 1 fitted MWPP model."""
    if duration_s <= 0:
        raise ValueError("MWPP duration must be positive")
    for required_file in (H1_MODEL, H1_EMPIRICAL):
        if not required_file.is_file():
            raise FileNotFoundError(f"Required local source file is missing: {required_file.name}")

    spec = importlib.util.spec_from_file_location("homework1_voice_model", H1_MODEL)
    if spec is None or spec.loader is None:
        raise ImportError(f"Could not load source model {H1_MODEL.name}")
    model = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(model)

    _, observed_sizes, observed_interarrivals = model.read_trace(H1_EMPIRICAL)
    threshold = 3 * model.quantile(observed_interarrivals, 0.5)
    times, sizes, *_ = model.generate_trace(
        duration_s,
        observed_interarrivals,
        observed_sizes,
        threshold,
        random.Random(seed),
    )
    packets = [
        Packet(packet_id, timestamp, int(length))
        for packet_id, (timestamp, length) in enumerate(zip(times, sizes), start=1)
    ]
    write_input_trace(packets, destination)
    return packets


def read_input(path: Path = INPUT_TRACE) -> list[Packet]:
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
    if any(packet.length_bytes <= 0 or packet.arrival_s < 0 for packet in packets):
        raise ValueError("Packet lengths must be positive and arrival times nonnegative")
    if any(packets[i].arrival_s > packets[i + 1].arrival_s for i in range(len(packets) - 1)):
        raise ValueError("Input packets must be ordered by arrival timestamp")
    return packets


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE, help="Homework 1 synthetic trace")
    parser.add_argument("--output", type=Path, default=INPUT_TRACE, help="Generated Homework 2 input trace")
    parser.add_argument("--duration-seconds", type=float, help="Generate a new MWPP realization of this duration")
    parser.add_argument("--seed", type=int, default=20261111, help="Random seed for MWPP generation")
    args = parser.parse_args()
    if args.duration_seconds is None:
        packets = convert_source(args.source, args.output)
        print(f"Converted {len(packets)} source packets to {args.output}")
    else:
        packets = generate_mwpp_trace(args.duration_seconds, args.seed, args.output)
        print(f"Generated {len(packets)} MWPP packets over {args.duration_seconds:g} s (seed {args.seed})")


if __name__ == "__main__":
    main()
