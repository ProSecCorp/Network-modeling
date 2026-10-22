"""Build and compare empirical and synthetic WhatsApp source traces.

The source model uses independent empirical resampling of inter-event 
times A, batch counts B, and packet lengths W, with 100 ms windows 
defining the batches.
"""

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT / "csv_files" / "whatsapp_ip.stream=66.tsv"
OUT = Path(__file__).resolve().parent / "results"
BIN_WIDTH = 0.100
LOCAL_IP = "192.168.2.42"
REMOTE_IP = "31.13.86.51"
SEED = 42

# Load the input packet trace.
def load_packets():
    df = pd.read_csv(INPUT, sep="\t", dtype=str)
    
    # Some Wireshark exports quote values inconsistently; normalize either form.
    for col in df.select_dtypes(include=["object", "str"]):
        df[col] = df[col].str.strip().str.strip('"')
    required = {"frame.time_epoch", "frame.len", "ip.src", "ip.dst"}
    missing = required.difference(df.columns)
    if missing:
        raise ValueError(f"Missing TSV columns: {', '.join(sorted(missing))}")
    
    # Store required columns
    df["frame.time_epoch"] = pd.to_numeric(df["frame.time_epoch"], errors="coerce")
    df["frame.len"] = pd.to_numeric(df["frame.len"], errors="coerce")
    df = df.dropna(subset=["frame.time_epoch", "frame.len"])
    df = df[(df["frame.len"] > 0) & (df["ip.src"] == LOCAL_IP) & (df["ip.dst"] == REMOTE_IP)]
    if len(df) < 20:
        raise ValueError(f"Only {len(df)} uplink packets found; check the input trace and endpoint settings.")
    return df.sort_values("frame.time_epoch").reset_index(drop=True)

# Compute the empirical CDF of a 1D array of values.
def empirical_cdf(values):
    x = np.sort(np.asarray(values))
    return x, np.arange(1, len(x) + 1) / len(x)

# Compute basic descriptive statistics for a 1D array of values.
def describe(values):
    x = np.asarray(values, dtype=float)
    mean = x.mean()
    std = x.std(ddof=1)
    return {"n": len(x), "mean": mean, "std": std, "cv": std / mean if mean else np.nan,
            "median": np.median(x), "min": x.min(), "max": x.max()}

# Summarize ON/OFF gaps based on a threshold.
def onoff_summary(gaps, threshold):
    gaps = np.asarray(gaps, dtype=float)
    on_mask = gaps <= threshold
    on_gaps, off_gaps = gaps[on_mask], gaps[~on_mask]
    padded = np.r_[False, on_mask, False].astype(int)
    starts = np.flatnonzero(np.diff(padded) == 1)
    ends = np.flatnonzero(np.diff(padded) == -1)
    run_lengths = ends - starts
    on_stats = describe(on_gaps)
    off_stats = describe(off_gaps) if len(off_gaps) else {"mean": np.nan, "median": np.nan, "max": np.nan}
    return {
        "threshold_ms": threshold * 1000,
        "on_gaps": len(on_gaps),
        "off_gaps": len(off_gaps),
        "on_mean_ms": on_stats["mean"] * 1000,
        "on_cv": on_stats["cv"],
        "gamma_shape_mom": (on_stats["mean"] / on_stats["std"]) ** 2 if on_stats["std"] else np.inf,
        "gamma_scale_ms_mom": (on_stats["std"] ** 2 / on_stats["mean"]) * 1000 if on_stats["mean"] else np.nan,
        "off_mean_s": off_stats["mean"],
        "off_median_s": off_stats["median"],
        "off_max_s": off_stats["max"],
        "on_runs": len(run_lengths),
        "median_run_gaps": float(np.median(run_lengths)) if len(run_lengths) else 0,
        "max_run_gaps": int(np.max(run_lengths)) if len(run_lengths) else 0,
    }


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(SEED)
    packets = load_packets()
    packets["time_s"] = packets["frame.time_epoch"] - packets["frame.time_epoch"].iloc[0]
    packets["W_bytes"] = packets["frame.len"].round().astype(int)
    packets["window"] = np.floor(packets["time_s"] / BIN_WIDTH).astype(int)

    # One event per occupied 100 ms window, timestamped at its first packet.
    groups = list(packets.groupby("window", sort=True))
    event_times = np.array([g["time_s"].iloc[0] for _, g in groups])
    B = np.array([len(g) for _, g in groups], dtype=int)
    A = np.diff(event_times)
    W = packets["W_bytes"].to_numpy()
    A_packet = np.diff(packets["time_s"].to_numpy())
    if len(A) < 5:
        raise ValueError("Too few active windows for inter-event analysis.")

    # Non-parametric iid source model: independently bootstrap each marginal.
    duration = float(packets["time_s"].iloc[-1])
    A_syn = []
    t_syn = [0.0]
    while True:
        next_gap = float(rng.choice(A))
        next_time = t_syn[-1] + next_gap
        if next_time >= duration:
            break
        A_syn.append(next_gap)
        t_syn.append(next_time)
    A_syn = np.asarray(A_syn)
    t_syn = np.asarray(t_syn)
    n_events = len(t_syn)
    B_syn = rng.choice(B, size=n_events, replace=True)
    syn_times, syn_sizes = [], []
    for i, count in enumerate(B_syn):
        sizes = rng.choice(W, size=count, replace=True)
        # Keep synthetic packets within the event's 100 ms slot and before the
        # next event, so the generated event sequence remains well-defined.
        remaining = duration - t_syn[i]
        span = min(BIN_WIDTH, remaining) if i == n_events - 1 else min(BIN_WIDTH, A_syn[i], remaining)
        offsets = np.sort(rng.uniform(0, max(span, 1e-9), size=count))
        syn_times.extend(t_syn[i] + offsets)
        syn_sizes.extend(sizes)

    # Save the synthetic trace and event summaries.
    synthetic = pd.DataFrame({"time_s": syn_times, "frame_len_bytes": syn_sizes}).sort_values("time_s")
    synthetic.to_csv(OUT / "synthetic_trace.csv", index=False)
    events = pd.DataFrame({"event_time_s": event_times, "A_s": np.r_[np.nan, A], "B_packets": B})
    events.to_csv(OUT / "observed_events.csv", index=False)
    synthetic_events = pd.DataFrame({"event_time_s": t_syn, "A_s": np.r_[np.nan, A_syn], "B_packets": B_syn})
    synthetic_events.to_csv(OUT / "synthetic_events.csv", index=False)
    synthetic_rate_bps = synthetic["frame_len_bytes"].sum() * 8 / duration
    pd.DataFrame([{
        "observation_window_s": duration,
        "events": n_events,
        "packets": len(synthetic),
        "last_packet_time_s": synthetic["time_s"].max(),
        "mean_rate_bps": synthetic_rate_bps,
    }]).to_csv(OUT / "synthetic_summary.csv", index=False)

    # Compute summary statistics for the observed data.
    stats = {
        "packets": len(packets),
        "events": len(B),
        "duration_s": packets["time_s"].iloc[-1],
        "A": describe(A), "B": describe(B), "W": describe(W),
        "empty_windows": int(packets["window"].max() + 1 - len(B)),
        "mean_rate_pps": len(packets) / max(packets["time_s"].iloc[-1], 1e-12),
        "mean_rate_bps": W.sum() * 8 / max(packets["time_s"].iloc[-1], 1e-12),
    }
    pd.DataFrame([
        {"variable": name, **values} for name, values in
        [(k, stats[k]) for k in ("A", "B", "W")]
    ]).to_csv(OUT / "summary_statistics.csv", index=False)

    # Save packet-level statistics and ON/OFF gap summaries.
    packet_rows = []
    for name, values, unit in [
        ("Packet inter-arrival A", A_packet, "s"),
        ("Active-window inter-arrival A", A, "s"),
        ("100 ms batch size B", B, "packets"),
        ("Frame length W", W, "bytes"),
    ]:
        packet_rows.append({"variable": name, **describe(values), "unit": unit})
    pd.DataFrame(packet_rows).to_csv(OUT / "packet_level_statistics.csv", index=False)

    # Compute ON/OFF gap summaries for several thresholds.
    default_threshold = 0.060
    thresholds = [3 * np.median(A_packet), 0.040, default_threshold, 0.080]
    onoff = pd.DataFrame([onoff_summary(A_packet, threshold) for threshold in thresholds])
    onoff["threshold_rule"] = ["3 x packet-gap median", "40 ms", "60 ms", "80 ms"]
    onoff.to_csv(OUT / "onoff_sensitivity.csv", index=False)

    # Create and save comparison plots.
    fig, axes = plt.subplots(1, 3, figsize=(12, 3.6))
    for ax, real, synth, title, xlabel in [
        (axes[0], A, A_syn, "Inter-event time A", "Seconds"),
        (axes[1], B, B_syn, "Batch size B", "Packets per 100 ms"),
        (axes[2], W, synthetic["frame_len_bytes"], "Packet size W", "Bytes"),
    ]:
        xr, yr = empirical_cdf(real)
        xs, ys = empirical_cdf(synth)
        ax.step(xr, yr, where="post", label="Observed")
        ax.step(xs, ys, where="post", linestyle="--", label="Synthetic")
        ax.set(title=title, xlabel=xlabel, ylabel="Empirical CDF")
        ax.grid(alpha=.25)
    axes[0].legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(OUT / "cdf_comparison.png", dpi=180)
    plt.close(fig)

    q = np.linspace(.01, .99, 99)
    fig, axes = plt.subplots(1, 2, figsize=(8, 3.3))
    for ax, real, synth, title in [
        (axes[0], A, A_syn, "A (s)"), (axes[1], B, B_syn, "B (packets)"),
    ]:
        xr, xs = np.quantile(real, q), np.quantile(synth, q)
        ax.scatter(xr, xs, s=10)
        lo, hi = min(xr.min(), xs.min()), max(xr.max(), xs.max())
        ax.plot([lo, hi], [lo, hi], "k--", linewidth=1)
        ax.set(title=title, xlabel="Observed quantile", ylabel="Synthetic quantile")
        ax.grid(alpha=.25)
    fig.tight_layout()
    fig.savefig(OUT / "qq_comparison.png", dpi=180)
    plt.close(fig)

    fig = plt.figure(figsize=(10, 6.2))
    grid = fig.add_gridspec(2, 2, height_ratios=[1, 1.15])
    ax_box = fig.add_subplot(grid[0, 0])
    ax_time = fig.add_subplot(grid[0, 1])
    ax_freq = fig.add_subplot(grid[1, :])
    ax_box.boxplot([B, B_syn], tick_labels=["Observed", "Synthetic"])
    ax_box.set(title="Batch size B", ylabel="Packets per 100 ms")
    ax_box.grid(axis="y", alpha=.25)
    ax_time.scatter(packets["time_s"], W, s=3, alpha=.45, label="Observed")
    ax_time.scatter(synthetic["time_s"], synthetic["frame_len_bytes"], s=3, alpha=.35, label="Synthetic")
    ax_time.set(title="Packet sizes over time", xlabel="Seconds from trace start", ylabel="Bytes")
    ax_time.legend(fontsize=8)
    ax_time.grid(alpha=.25)

    # W has a large point mass at the full frame size. A discrete frequency
    # plot on a log count axis shows this mass and the less common sizes.
    w_counts = pd.Series(W).value_counts().sort_values(ascending=False)
    top = w_counts.iloc[:10]
    other = int(w_counts.iloc[10:].sum())
    labels = [str(int(value)) for value in top.index] + (["Other"] if other else [])
    counts = top.to_list() + ([other] if other else [])
    ax = ax_freq
    ax.bar(np.arange(len(labels)), counts, color="#4c78a8")
    ax.set_yscale("log")
    ax.set_xticks(np.arange(len(labels)), labels, rotation=35, ha="right")
    ax.set(title="Frame-size frequencies W (top 10; remainder combined)", xlabel="Frame length (bytes)", ylabel="Packets (log scale)")
    ax.grid(axis="y", alpha=.25)
    ax.text(.98, .92, f"1294 B: {(W == 1294).mean():.1%} of packets", transform=ax.transAxes, ha="right", va="top", fontsize=8)
    fig.tight_layout()
    fig.savefig(OUT / "trace_comparison.png", dpi=180)
    plt.close(fig)

    # Print summary statistics to the console.
    print(f"Packets (uplink): {stats['packets']}")
    print(f"Active 100 ms windows: {stats['events']}; empty windows: {stats['empty_windows']}")
    print(f"Observation duration: {stats['duration_s']:.3f} s")
    print(f"Mean rate: {stats['mean_rate_pps']:.3f} packets/s; {stats['mean_rate_bps']:.2f} bit/s")
    print(f"Synthetic ({duration:.3f} s horizon): {n_events} events, {len(synthetic)} packets, {synthetic_rate_bps:.2f} bit/s")
    packet_a = describe(A_packet)
    print(f"Packet inter-arrival A: mean={packet_a['mean']:.6g} s; median={packet_a['median']:.6g} s; sd={packet_a['std']:.6g} s; CV={packet_a['cv']:.3f}")
    for rule in ("3 x packet-gap median", "40 ms", "60 ms", "80 ms"):
        row = onoff.loc[onoff["threshold_rule"] == rule].iloc[0]
        print(f"ON/OFF {rule}: ON gaps={int(row['on_gaps'])}, OFF gaps={int(row['off_gaps'])}, ON CV={row['on_cv']:.3f}, OFF mean={row['off_mean_s']:.6g} s")
    for name in ("A", "B", "W"):
        s = stats[name]
        unit = {"A": "s", "B": "packets", "W": "bytes"}[name]
        print(f"{name} ({unit}), n={s['n']}: mean={s['mean']:.6g}, sd={s['std']:.6g}, median={s['median']:.6g}, range=[{s['min']:.6g}, {s['max']:.6g}]")
    print(f"Outputs: {OUT}")


if __name__ == "__main__":
    main()
