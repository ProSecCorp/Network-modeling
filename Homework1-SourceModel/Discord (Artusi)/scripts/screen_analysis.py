"""Summarize candidate Discord screen-sharing uplink and packet clusters."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from voice_model import mean, quantile, read_trace, sd  # shared CSV/stat helpers

ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT / "data" / "private" / "screen_uplink.csv"
OUT = ROOT / "results" / "screen" / "full_flow_candidate"


def clusters(times, sizes, delta):
    groups = []
    current = [0]
    for i in range(1, len(times)):
        if times[i] - times[i - 1] <= delta:
            current.append(i)
        else:
            groups.append(current)
            current = [i]
    if current:
        groups.append(current)
    event_times = [times[g[0]] for g in groups]
    batch_sizes = [len(g) for g in groups]
    batch_bytes = [sum(sizes[i] for i in g) for g in groups]
    batch_gaps = [event_times[i] - event_times[i - 1] for i in range(1, len(event_times))]
    return batch_sizes, batch_bytes, batch_gaps


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    times, sizes, gaps = read_trace(INPUT)
    duration = times[-1]
    report = [
        "Discord screen-sharing candidate uplink",
        f"Input: {INPUT.name}",
        "Candidate UDP stream: 150 (local uplink; endpoint identifiers omitted)",
        f"Packets: {len(sizes)}; observed duration: {duration:.6f} s",
        f"Mean bit rate: {sum(sizes)*8/duration/1000:.3f} kbit/s",
        f"Packet size W: mean={mean(sizes):.2f} B, median={quantile(sizes,.5):.2f} B, SD={sd(sizes):.2f} B, range={min(sizes)}-{max(sizes)} B",
        f"Raw packet gaps A: mean={mean(gaps)*1000:.3f} ms, median={quantile(gaps,.5)*1000:.3f} ms, CV={sd(gaps)/mean(gaps):.3f}, p95={quantile(gaps,.95)*1000:.3f} ms, max={max(gaps)*1000:.3f} ms",
        "",
        "Log-gap histogram (ms):",
    ]
    edges = [.01, .03, .1, .3, 1, 3, 10, 30, 100, 300, 1000, 3000, 10000, 30000]
    for lo, hi in zip(edges, edges[1:]):
        count = sum(lo <= g*1000 < hi for g in gaps)
        report.append(f"  [{lo:g}, {hi:g}): {count}")
    report.extend(["", "Batch sensitivity (same-session packets within delta are grouped):"])
    for delta_ms in (1, 3, 5, 10, 20, 50, 100):
        b, byte_totals, a_batch = clusters(times, sizes, delta_ms/1000)
        report.append(
            f"  delta={delta_ms:>3} ms: events={len(b):>3}, mean B={mean(b):.2f}, "
            f"median B={quantile(b,.5):.1f}, p95 B={quantile(b,.95):.1f}, max B={max(b):>3}, "
            f"packets in B>1={sum(v for v in b if v>1)}/{len(sizes)}, "
            f"mean A_batch={mean(a_batch)*1000:.2f} ms, CV A_batch={sd(a_batch)/mean(a_batch):.2f}"
        )
    (OUT / "screen_model_summary.txt").write_text("\n".join(report) + "\n", encoding="utf-8")
    print("\n".join(report))


if __name__ == "__main__":
    main()
