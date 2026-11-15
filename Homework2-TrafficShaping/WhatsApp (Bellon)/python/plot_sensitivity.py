""" Plot delay/loss trade-offs from sensitivity_results.csv. """
import csv
from pathlib import Path

import matplotlib.pyplot as plt

PYTHON_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = PYTHON_DIR.parent
with (PYTHON_DIR / "results" / "sensitivity_results.csv").open(encoding="utf-8", newline="") as f:
    # Plot the computed results: x-axis is p95 delay and y-axis is packet loss.
    rows = list(csv.DictReader(f))
fig, ax = plt.subplots(figsize=(7.0, 3.8), constrained_layout=True)
for row in rows:
    x = float(row["p95_delay_s"])
    y = float(row["loss_pct"])
    ax.scatter(x, y, s=48)
    name = row["configuration"]
    # Label points outside the targets and the configuration selected in the report.
    if y > 1 or name == "candidate_2m":
        # Map configuration names to more readable labels.
        labels = {"tight_low_rate": "tight, low rate", "lbf_limited": "LBF limited",
                  "larger_bucket": "larger bucket", "fast_3m": "fast, 3 MB/s",
                  "candidate_2m": "selected"}
        ax.annotate(labels[name], (x, y), xytext=(5, 5), textcoords="offset points", fontsize=7)
# Dashed lines mark the QoS thresholds used for this assignment's comparison.
ax.axvline(15, color="#777777", linestyle="--", linewidth=1, label="p95 target: 15 s")
ax.axhline(1, color="#a33d32", linestyle="--", linewidth=1, label="loss target: 1%")
ax.set_xlabel("Packet delay, 95th percentile (s)")
ax.set_ylabel("Packet loss (%)")
ax.set_title("One-hour shaper sensitivity (seed 42)")
ax.grid(alpha=.2)
# Add a legend.
ax.legend(frameon=False, fontsize=8, loc="upper right")
figure_dir = PROJECT_ROOT / "report" / "figure"
figure_dir.mkdir(parents=True, exist_ok=True)
fig.savefig(figure_dir / "sensitivity_plot.png", dpi=180)
