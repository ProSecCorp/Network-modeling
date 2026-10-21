
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from pathlib import Path

# ---------- Configuration ----------
INPUT = "../csv_files/whatsapp_ip.stream=66.tsv"
BIN_WIDTH = 0.100  # 100 ms

# Optional: set an observed IP to restrict the trace.
# Leave as None to use all exported packets.
LOCAL_IP = None
REMOTE_IP = None

OUT = Path("results")
OUT.mkdir(exist_ok=True)

rng = np.random.default_rng(42)

# ---------- Load packet trace ----------
df = pd.read_csv(INPUT, sep="\t")

required = ["frame.time_epoch", "frame.len"]
missing = [c for c in required if c not in df.columns]
if missing:
    raise ValueError(f"Missing columns: {missing}. Check TSV headers.")

df["frame.time_epoch"] = pd.to_numeric(
    df["frame.time_epoch"], errors="coerce"
)
df["frame.len"] = pd.to_numeric(df["frame.len"], errors="coerce")
df = df.dropna(subset=required)
df = df[df["frame.len"] > 0].copy()

if LOCAL_IP is not None:
    df = df[
        (df["ip.src"] == LOCAL_IP) |
        (df["ip.dst"] == LOCAL_IP)
    ]

if REMOTE_IP is not None:
    df = df[
        (df["ip.src"] == REMOTE_IP) |
        (df["ip.dst"] == REMOTE_IP)
    ]

if len(df) < 20:
    raise ValueError(
        "Too few packets. Check the capture and endpoint filters."
    )

df = df.sort_values("frame.time_epoch").reset_index(drop=True)
df["t"] = df["frame.time_epoch"] - df["frame.time_epoch"].iloc[0]
df["W"] = df["frame.len"].astype(int)

# ---------- Build 100 ms packet batches ----------
df["bin"] = np.floor(df["t"] / BIN_WIDTH).astype(int)

groups = list(df.groupby("bin", sort=True))
event_times = np.array([
    g["t"].iloc[0] for _, g in groups
])
B = np.array([len(g) for _, g in groups], dtype=int)
W_batches = [g["W"].to_numpy() for _, g in groups]

# A: intervals between non-empty batch events
A = np.diff(event_times)

if len(A) < 5:
    raise ValueError(
        "Too few non-empty windows for meaningful inter-arrival analysis."
    )

# Flatten packet sizes; each observed packet is one workload unit.
W = df["W"].to_numpy()

# ---------- Descriptive statistics ----------
def describe(name, x, unit):
    x = np.asarray(x)
    print(f"\n{name} ({unit}), n={len(x)}")
    print(f"mean={np.mean(x):.6g}")
    print(f"std={np.std(x, ddof=1):.6g}")
    print(f"median={np.median(x):.6g}")
    print(f"min={np.min(x):.6g}, max={np.max(x):.6g}")

describe("A: inter-event times", A, "s")
describe("B: batch sizes", B, "packets / 100 ms event")
describe("W: frame lengths", W, "bytes")

print(f"\nPackets: {len(df)}")
print(f"Non-empty bins: {len(B)}")
print(f"Observation duration: {df['t'].iloc[-1]:.3f} s")
print(f"Mean observed frame rate: "
      f"{W.sum() * 8 / max(df['t'].iloc[-1], 1e-9):.2f} bit/s")

# ---------- Synthetic trace ----------
# Empirical bootstrap: resample A, B and W independently.
# This preserves marginal distributions, not temporal dependence.
n_events = len(B)
A_syn = rng.choice(A, size=n_events - 1, replace=True)
B_syn = rng.choice(B, size=n_events, replace=True)
event_times_syn = np.r_[0, np.cumsum(A_syn)]

synthetic_times = []
synthetic_sizes = []

for i, count in enumerate(B_syn):
    # Resample observed frame sizes.
    sizes = rng.choice(W, size=count, replace=True)
    # Spread packets uniformly within the 100 ms batch window.
    offsets = rng.uniform(0, BIN_WIDTH, size=count)
    synthetic_times.extend(event_times_syn[i] + offsets)
    synthetic_sizes.extend(sizes)

syn = pd.DataFrame({
    "time_s": synthetic_times,
    "frame_len_bytes": synthetic_sizes
}).sort_values("time_s")

syn.to_csv(OUT / "synthetic_trace.csv", index=False)

# ---------- CDF helper ----------
def plot_cdf(real, synthetic, xlabel, filename):
    real = np.sort(np.asarray(real))
    synthetic = np.sort(np.asarray(synthetic))
    yr = np.arange(1, len(real) + 1) / len(real)
    ys = np.arange(1, len(synthetic) + 1) / len(synthetic)

    plt.figure()
    plt.step(real, yr, where="post", label="Observed")
    plt.step(synthetic, ys, where="post", label="Synthetic")
    plt.xlabel(xlabel)
    plt.ylabel("Empirical CDF")
    plt.grid(True, alpha=0.3)
    plt.legend()
    plt.tight_layout()
    plt.savefig(OUT / filename, dpi=160)
    plt.close()

# Compare marginal distributions
plot_cdf(A, A_syn, "Inter-event time A (s)", "cdf_A.png")
plot_cdf(B, B_syn, "Batch size B (packets)", "cdf_B.png")
plot_cdf(W, syn["frame_len_bytes"], "Frame length W (bytes)", "cdf_W.png")

# Packet size over time: observed vs synthetic
plt.figure()
plt.scatter(df["t"], df["W"], s=8, alpha=0.6, label="Observed")
plt.scatter(syn["time_s"], syn["frame_len_bytes"],
            s=8, alpha=0.5, label="Synthetic")
plt.xlabel("Time from capture start (s)")
plt.ylabel("Frame length (bytes)")
plt.legend()
plt.grid(True, alpha=0.3)
plt.tight_layout()
plt.savefig(OUT / "packet_sizes_over_time.png", dpi=160)
plt.close()

# Boxplots of observed and synthetic packet sizes
plt.figure()
plt.boxplot(
    [W, syn["frame_len_bytes"].to_numpy()],
    tick_labels=["Observed", "Synthetic"]
)
plt.ylabel("Frame length (bytes)")
plt.tight_layout()
plt.savefig(OUT / "boxplot_W.png", dpi=160)
plt.close()

# Inter-event time QQ plot
q = np.linspace(0.01, 0.99, 99)
real_q = np.quantile(A, q)
syn_q = np.quantile(A_syn, q)

plt.figure()
plt.scatter(real_q, syn_q, s=18)
lo = min(real_q.min(), syn_q.min())
hi = max(real_q.max(), syn_q.max())
plt.plot([lo, hi], [lo, hi], "--")
plt.xlabel("Observed A quantiles (s)")
plt.ylabel("Synthetic A quantiles (s)")
plt.grid(True, alpha=0.3)
plt.tight_layout()
plt.savefig(OUT / "qq_A.png", dpi=160)
plt.close()

# Export event-level observations for reproducibility
events = pd.DataFrame({
    "event_time_s": event_times,
    "A_s": np.r_[np.nan, A],
    "B_packets": B
})
events.to_csv(OUT / "observed_events.csv", index=False)

print(f"\nResults saved in: {OUT.resolve()}")