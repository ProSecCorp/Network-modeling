"""Voice uplink source model for Homework 1 (standard library only).

Reads data/private/voice_uplink.csv exported by TShark and writes a synthetic
trace, summary, and SVG comparison plots to results/voice/.
"""
from __future__ import annotations

import csv
import io
import math
import random
from pathlib import Path
from xml.sax.saxutils import escape


ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT / "data" / "private" / "voice_uplink.csv"
OUT = ROOT / "results" / "voice"
SEED = 20261019


def read_trace(path: Path):
    raw = path.read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        content = raw.decode("utf-16")
    else:
        content = raw.decode("utf-8-sig")
    rows = list(csv.DictReader(io.StringIO(content, newline=""), delimiter=";"))
    if not rows:
        raise ValueError(f"No packet rows found in {path}")
    times = [float(r["frame.time_relative"]) for r in rows]
    sizes = [int(float(r["frame.len"])) for r in rows]
    order = sorted(range(len(times)), key=times.__getitem__)
    times = [times[i] for i in order]
    sizes = [sizes[i] for i in order]
    t0 = times[0]
    times = [t - t0 for t in times]
    arrivals = [times[i] - times[i - 1] for i in range(1, len(times))]
    return times, sizes, arrivals


def mean(xs):
    return sum(xs) / len(xs) if xs else 0.0


def sd(xs):
    m = mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / len(xs)) if xs else 0.0


def quantile(xs, p):
    a = sorted(xs)
    if len(a) == 1:
        return a[0]
    x = p * (len(a) - 1)
    lo = int(x)
    hi = min(lo + 1, len(a) - 1)
    return a[lo] + (a[hi] - a[lo]) * (x - lo)


def on_runs_and_gaps(arrivals, threshold):
    runs, gaps, current = [], [], 0
    for a in arrivals:
        if a <= threshold:
            current += 1
        else:
            runs.append(max(current, 1))
            current = 0
            gaps.append(a)
    if current:
        runs.append(current)
    return runs or [1], gaps


def generate_trace(duration, arrivals, sizes, threshold, rng):
    on = [x for x in arrivals if x <= threshold]
    off = [x for x in arrivals if x > threshold]
    runs, _ = on_runs_and_gaps(arrivals, threshold)
    mu, sigma = mean(on), sd(on)
    variance = sigma * sigma
    shape = (mu * mu / variance) if variance > 0 else 1e9
    scale = (variance / mu) if mu > 0 and variance > 0 else mu
    times = [0.0]
    while times[-1] < duration:
        run_length = rng.choice(runs)
        for _ in range(run_length):
            step = rng.gammavariate(shape, scale) if scale > 0 else mu
            times.append(times[-1] + step)
            if times[-1] >= duration:
                break
        if times[-1] < duration and off:
            times.append(times[-1] + rng.choice(off))
    times = [t for t in times if t <= duration]
    if len(times) < 2:
        times = [0.0, duration]
    out_sizes = [rng.choice(sizes) for _ in times]
    return times, out_sizes, shape, scale, runs, off


def svg_start(title, width, height):
    return [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
            '<rect width="100%" height="100%" fill="white"/>',
            f'<text x="{width/2}" y="28" text-anchor="middle" font-family="Arial" font-size="18" font-weight="bold">{escape(title)}</text>']


def panel(svg, x, y, w, h, title, xlabel, ylabel):
    svg.extend([f'<text x="{x+w/2}" y="{y+17}" text-anchor="middle" font-family="Arial" font-size="13">{escape(title)}</text>',
                f'<line x1="{x+42}" y1="{y+h-28}" x2="{x+w-8}" y2="{y+h-28}" stroke="#333"/>',
                f'<line x1="{x+42}" y1="{y+28}" x2="{x+42}" y2="{y+h-28}" stroke="#333"/>',
                f'<text x="{x+w/2}" y="{y+h-4}" text-anchor="middle" font-family="Arial" font-size="11">{escape(xlabel)}</text>',
                f'<text x="{x+11}" y="{y+h/2}" text-anchor="middle" transform="rotate(-90 {x+11} {y+h/2})" font-family="Arial" font-size="11">{escape(ylabel)}</text>'])
    return x + 42, y + 28, w - 52, h - 56


def line_plot(svg, rect, series, colors, y_max=None, dots=False):
    x, y, w, h = rect
    n = max(len(s) for s in series)
    ymax = y_max or max(max(s) for s in series if s) * 1.05 or 1
    for k in range(5):
        yy = y + h - h * k / 4
        svg.append(f'<line x1="{x}" y1="{yy:.2f}" x2="{x+w}" y2="{yy:.2f}" stroke="#ddd"/>')
    for data, color in zip(series, colors):
        if len(data) < 2:
            continue
        pts = []
        for i, val in enumerate(data):
            px = x + w * i / max(len(data) - 1, 1)
            py = y + h - h * min(val, ymax) / ymax
            pts.append(f"{px:.2f},{py:.2f}")
        if dots:
            for p in pts[::max(1, len(pts)//600)]:
                px, py = p.split(",")
                svg.append(f'<circle cx="{px}" cy="{py}" r="1.8" fill="{color}"/>')
        else:
            svg.append(f'<polyline points="{" ".join(pts)}" fill="none" stroke="{color}" stroke-width="1.5"/>')


def cdf(xs):
    a = sorted(xs)
    return [(x, (i + 1) / len(a)) for i, x in enumerate(a)]


def scatter_cdf(svg, rect, a, b, x_max=None):
    x, y, w, h = rect
    xmax = x_max or max(max(a), max(b))
    for k in range(5):
        yy = y + h - h * k / 4
        svg.append(f'<line x1="{x}" y1="{yy:.2f}" x2="{x+w}" y2="{yy:.2f}" stroke="#ddd"/>')
    for data, color in [(a, "#1769aa"), (b, "#d1495b")]:
        for vx, vy in cdf(data)[::max(1, len(data)//800)]:
            px = x + w * min(vx / xmax, 1)
            py = y + h * (1 - vy)
            svg.append(f'<circle cx="{px:.2f}" cy="{py:.2f}" r="1.8" fill="{color}"/>')


def box_panel(svg, rect, groups, labels, scale=1.0):
    x, y, w, h = rect
    vals = [v for g in groups for v in g]
    lo, hi = 0.0, max(vals) * 1.05
    for k in range(5):
        yy = y + h - h * k / 4
        svg.append(f'<line x1="{x}" y1="{yy:.2f}" x2="{x+w}" y2="{yy:.2f}" stroke="#ddd"/>')
    for i, (data, label) in enumerate(zip(groups, labels)):
        cx = x + w * (i + .5) / len(groups)
        q1, med, q3 = quantile(data, .25), quantile(data, .5), quantile(data, .75)
        mn, mx = quantile(data, .05), quantile(data, .95)
        yy = lambda v: y + h - h * (v - lo) / max(hi - lo, 1e-12)
        svg.extend([f'<line x1="{cx}" y1="{yy(mx)}" x2="{cx}" y2="{yy(mn)}" stroke="#333"/>',
                    f'<rect x="{cx-18}" y="{yy(q3)}" width="36" height="{max(1,yy(q1)-yy(q3))}" fill="#b8d8e8" stroke="#1769aa"/>',
                    f'<line x1="{cx-18}" y1="{yy(med)}" x2="{cx+18}" y2="{yy(med)}" stroke="#d1495b" stroke-width="2"/>',
                    f'<text x="{cx}" y="{y+h+15}" text-anchor="middle" font-family="Arial" font-size="10">{escape(label)}</text>'])


def bitrate(times, sizes, duration, window):
    count = max(1, math.ceil(duration / window))
    bins = [0] * count
    for t, size in zip(times, sizes):
        i = min(int(t / window), count - 1)
        bins[i] += size * 8
    return [x / window / 1000 for x in bins]


def write_svg(path, svg):
    svg.append("</svg>")
    path.write_text("\n".join(svg), encoding="utf-8")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    times, sizes, arrivals = read_trace(INPUT)
    duration = times[-1] - times[0]
    med_a = quantile(arrivals, .5)
    threshold = 3 * med_a
    on = [a for a in arrivals if a <= threshold]
    off = [a for a in arrivals if a > threshold]
    rng = random.Random(SEED)
    syn_t, syn_w, shape, scale, run_lengths, _ = generate_trace(duration, arrivals, sizes, threshold, rng)
    syn_a = [syn_t[i] - syn_t[i-1] for i in range(1, len(syn_t))]

    with (OUT / "voice_synthetic_trace.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow(["time_from_start_s", "batch_size_B", "frame_len_W_bytes"])
        writer.writerows((f"{t:.9f}", 1, w) for t, w in zip(syn_t, syn_w))

    mean_w, sd_w = mean(sizes), sd(sizes)
    mean_a, sd_a = mean(arrivals), sd(arrivals)
    # The observation window is exactly the empirical duration. The last packet
    # naturally occurs before its right boundary, just as in a real trace.
    syn_last_packet_time = syn_t[-1] - syn_t[0]
    syn_bitrate = sum(syn_w) * 8 / duration / 1000
    sensitivity = []
    for factor in (2, 3, 4):
        cut = factor * med_a
        active = [a for a in arrivals if a <= cut]
        pauses = [a for a in arrivals if a > cut]
        sensitivity.append(
            f"{factor}x median ({cut*1000:.3f} ms): {len(active)} ON gaps, "
            f"CV_ON={sd(active)/mean(active):.4f}, {len(pauses)} long gaps, "
            f"sum={sum(pauses):.6f} s"
        )
    report = [
        "Discord voice uplink source model", "",
        "Input: data/private/voice_uplink.csv", f"Empirical packets: {len(sizes)}", f"Empirical duration: {duration:.6f} s",
        f"Empirical uplink bitrate: {sum(sizes)*8/duration/1000:.3f} kbit/s", "",
        f"A: n={len(arrivals)}, mean={mean_a*1000:.4f} ms, median={med_a*1000:.4f} ms, SD={sd_a*1000:.4f} ms, CV={sd_a/mean_a:.4f}",
        f"On-Off threshold: {threshold*1000:.4f} ms (3 x empirical median)",
        f"On intervals: {len(on)}, mean={mean(on)*1000:.4f} ms, CV={sd(on)/mean(on):.4f}",
        f"Long gaps: {len(off)}, total={sum(off):.6f} s, max={max(off) if off else 0:.6f} s",
        f"On Gamma moment fit: shape={shape:.4f}, scale={scale*1000:.6f} ms",
        "Off gaps: empirical resampling (small sample; no parametric fit)", "",
        "Threshold sensitivity:", *sensitivity, "",
        f"W: mean={mean_w:.4f} bytes, median={quantile(sizes,.5):.4f} bytes, SD={sd_w:.4f} bytes, min={min(sizes)}, max={max(sizes)}",
        "W model: empirical resampling", "B model: degenerate at 1 UDP datagram per event", "",
        f"Synthetic packets: {len(syn_w)}", f"Synthetic observation window: {duration:.6f} s",
        f"Last synthetic packet time: {syn_last_packet_time:.6f} s",
        f"Synthetic uplink bitrate over observation window: {syn_bitrate:.3f} kbit/s", f"Random seed: {SEED}",
        "Caveat: synthetic sizes are independently resampled; correlations and codec internals are not inferred."
    ]
    (OUT / "voice_model_summary.txt").write_text("\n".join(report) + "\n", encoding="utf-8")

    # Figure 1: temporal packets and empirical CDF comparisons.
    s = svg_start("Voice uplink: temporal marks and empirical distributions", 1000, 700)
    r = panel(s, 15, 42, 470, 285, "Packet inter-arrival A_i", "Packet index", "ms")
    line_plot(s, r, [[a*1000 for a in arrivals], [a*1000 for a in syn_a]], ["#1769aa", "#d1495b"], y_max=max(120, quantile(arrivals,.99)*1000), dots=True)
    r = panel(s, 505, 42, 470, 285, "Packet size W_i", "Packet index", "bytes")
    line_plot(s, r, [sizes, syn_w], ["#1769aa", "#d1495b"], y_max=max(max(sizes), max(syn_w))*1.05, dots=True)
    r = panel(s, 15, 365, 470, 285, "CDF of A_i", "Inter-arrival (ms)", "CDF")
    scatter_cdf(s, r, [a*1000 for a in arrivals], [a*1000 for a in syn_a], max(120, quantile(arrivals,.99)*1000))
    r = panel(s, 505, 365, 470, 285, "CDF of W_i", "Frame length (bytes)", "CDF")
    scatter_cdf(s, r, sizes, syn_w, max(max(sizes), max(syn_w))*1.05)
    s.append('<circle cx="420" cy="674" r="4" fill="#1769aa"/><text x="430" y="678" font-family="Arial" font-size="11">Empirical</text><circle cx="520" cy="674" r="4" fill="#d1495b"/><text x="530" y="678" font-family="Arial" font-size="11">Synthetic</text>')
    write_svg(OUT / "voice_temporal_cdf.svg", s)

    # Figure 2: QQ and box plots.
    s = svg_start("Voice uplink: Q-Q and box-plot comparisons", 1000, 700)
    for idx, (emp, syn, title, unit, x, y) in enumerate([
        (arrivals, syn_a, "A_i Q-Q plot", "seconds", 15, 42),
        (sizes, syn_w, "W_i Q-Q plot", "bytes", 505, 42),
    ]):
        r = panel(s, x, y, 470, 285, title, f"Empirical quantile ({unit})", f"Synthetic quantile ({unit})")
        n = min(len(emp), len(syn), 500)
        xx = [quantile(emp, (i+.5)/n) for i in range(n)]
        yy = [quantile(syn, (i+.5)/n) for i in range(n)]
        mx = max(max(xx), max(yy))
        s.append(f'<line x1="{r[0]}" y1="{r[1]+r[3]}" x2="{r[0]+r[2]}" y2="{r[1]}" stroke="#777" stroke-dasharray="4 4"/>')
        for a, b in zip(xx, yy):
            px = r[0] + r[2] * a / mx
            py = r[1] + r[3] * (1 - b / mx)
            s.append(f'<circle cx="{px:.2f}" cy="{py:.2f}" r="1.7" fill="#1769aa"/>')
    r = panel(s, 15, 365, 470, 285, "A_i box plot", "Trace", "ms")
    box_panel(s, r, [[x*1000 for x in arrivals], [x*1000 for x in syn_a]], ["Empirical", "Synthetic"])
    r = panel(s, 505, 365, 470, 285, "W_i box plot", "Trace", "bytes")
    box_panel(s, r, [sizes, syn_w], ["Empirical", "Synthetic"])
    write_svg(OUT / "voice_qq_box.svg", s)

    # Figure 3: throughput on 20 ms, 100 ms, and 1 s windows.
    s = svg_start("Voice uplink: bitrate over time", 1000, 970)
    for i, win in enumerate((.020, .100, 1.0)):
        y = 42 + i*305
        r = panel(s, 15, y, 960, 285, f"Window = {win*1000:g} ms", "Window index", "kbit/s")
        e = bitrate(times, sizes, duration, win)
        z = bitrate(syn_t, syn_w, duration, win)
        line_plot(s, r, [e, z], ["#1769aa", "#d1495b"], y_max=max(10, quantile(e,.98)*1.2, quantile(z,.98)*1.2))
    s.append('<circle cx="420" cy="958" r="4" fill="#1769aa"/><text x="430" y="962" font-family="Arial" font-size="11">Empirical</text><circle cx="520" cy="958" r="4" fill="#d1495b"/><text x="530" y="962" font-family="Arial" font-size="11">Synthetic</text>')
    write_svg(OUT / "voice_bitrate_windows.svg", s)

    print("Created:")
    for p in sorted(OUT.iterdir()):
        print(f"  {p.name} ({p.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
