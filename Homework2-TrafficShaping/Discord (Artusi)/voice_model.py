"""MWPP source-model functions reused from Homework 1 (standard library only)."""
from __future__ import annotations

import csv
import io
import math
from pathlib import Path


def read_trace(path: Path):
    """Read packet timestamps/sizes and return times, sizes, inter-arrivals."""
    raw = path.read_bytes()
    content = raw.decode("utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig")
    rows = list(csv.DictReader(io.StringIO(content, newline=""), delimiter=";"))
    if not rows:
        raise ValueError(f"No packet rows found in {path}")
    times = [float(row["frame.time_relative"]) for row in rows]
    sizes = [int(float(row["frame.len"])) for row in rows]
    order = sorted(range(len(times)), key=times.__getitem__)
    times = [times[i] for i in order]
    sizes = [sizes[i] for i in order]
    times = [time - times[0] for time in times]
    interarrivals = [times[i] - times[i - 1] for i in range(1, len(times))]
    return times, sizes, interarrivals


def mean(values):
    return sum(values) / len(values) if values else 0.0


def sd(values):
    average = mean(values)
    return math.sqrt(sum((value - average) ** 2 for value in values) / len(values)) if values else 0.0


def quantile(values, probability):
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = probability * (len(ordered) - 1)
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def on_runs_and_gaps(interarrivals, threshold):
    runs, gaps, current = [], [], 0
    for interval in interarrivals:
        if interval <= threshold:
            current += 1
        else:
            runs.append(max(current, 1))
            current = 0
            gaps.append(interval)
    if current:
        runs.append(current)
    return runs or [1], gaps


def generate_trace(duration, interarrivals, sizes, threshold, rng):
    """Sample ON runs, Gamma inter-arrivals, OFF gaps and empirical sizes."""
    on = [interval for interval in interarrivals if interval <= threshold]
    off = [interval for interval in interarrivals if interval > threshold]
    runs, _ = on_runs_and_gaps(interarrivals, threshold)
    average, deviation = mean(on), sd(on)
    variance = deviation * deviation
    shape = average * average / variance if variance > 0 else 1e9
    scale = variance / average if average > 0 and variance > 0 else average

    times = [0.0]
    while times[-1] < duration:
        for _ in range(rng.choice(runs)):
            step = rng.gammavariate(shape, scale) if scale > 0 else average
            times.append(times[-1] + step)
            if times[-1] >= duration:
                break
        if times[-1] < duration and off:
            times.append(times[-1] + rng.choice(off))
    times = [time for time in times if time <= duration]
    if len(times) < 2:
        times = [0.0, duration]
    packet_sizes = [rng.choice(sizes) for _ in times]
    return times, packet_sizes, shape, scale, runs, off
