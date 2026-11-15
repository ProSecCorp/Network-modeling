""" Generate a packet trace from an empirical model and save it to a text file. """
import argparse
import json
from pathlib import Path

import numpy as np


PYTHON_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = PYTHON_DIR.parent


def load_model(path):
    """ Load the empirical distributions estimated from the Homework 1 data. """
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def generate(model, duration_s, seed):
    """ Generate a packet trace from an empirical model. """
    # The seed makes this source realization reproducible.
    rng = np.random.default_rng(seed)
    # A: inter-batch gap; B: packets per batch; W: packet length in bytes.
    gaps = np.asarray(model["A_s"], dtype=float)
    batch_sizes = np.asarray(model["B_packets"], dtype=int)
    sizes = np.asarray(model["W_bytes"], dtype=int)
    weights = np.asarray(model["W_prob"], dtype=float)
    rows = []
    t = 0.0
    packet_id = 1
    # All packets in a batch share one timestamp; continue while the next
    # batch timestamp is within the requested duration.
    while t < duration_s:
        count = int(rng.choice(batch_sizes))
        packet_sizes = rng.choice(sizes, size=count, p=weights)
        rows.extend((packet_id + j, t, int(length)) for j, length in enumerate(packet_sizes))
        packet_id += count
        t += float(rng.choice(gaps))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, default=PYTHON_DIR / "empirical_model.json")
    parser.add_argument("--duration", type=float, default=3600.0, help="experiment duration in seconds")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--output", type=Path, default=PROJECT_ROOT / "traces" / "Input_Trace_File.txt")
    args = parser.parse_args()
    # Load the empirical model derived from Homework 1, generate a packet trace,
    # and write it to a text file.
    rows = generate(load_model(args.model), args.duration, args.seed)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8", newline="\n") as f:
        f.write("packet_id timestamp_s length_bytes\n")
        for packet_id, timestamp, length in rows:
            f.write(f"{packet_id} {timestamp:.9f} {length}\n")
    print(f"Wrote {len(rows):,} packets through {rows[-1][1]:.3f} s to {args.output}")


if __name__ == "__main__":
    main()
