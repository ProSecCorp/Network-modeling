# Homework 2 — Discord traffic shaping

This folder starts Homework 2 from the synthetic Discord voice trace produced
by Homework 1. The simulator uses only the Python standard library.

## Files

- `Input_Traffic_Trace.txt`: packet arrivals in the assignment's CSV format.
- `Output_Traffic_Trace.txt`: forwarded packets, timestamped at completion of
  LBF transmission. Packets dropped at either stage are omitted.
- `Simulation_Summary.txt`: counts, loss, throughput, delay, jitter, run
  parameters, and (when enabled) the lowest-resource feasible grid point.
- `Sensitivity_Analysis.csv`: one row for each parameter combination, with
  its KPIs and whether it meets the stated design targets.
- `source_module.py`: converts the Homework 1 synthetic trace or generates a
  longer MWPP realization, then writes the Homework 2 input format.
- `simulate_shaper.py`: applies the TBF → LBF discrete-event shaper and runs
  the optional sensitivity analysis.
- `voice_model.py`, `voice_model_samples.csv`, and
  `voice_synthetic_trace.csv`: local copies of the Homework 1 model and its
  input/output data needed to reproduce source generation. The samples file
  contains only relative time and frame length, without IP addresses or ports.

## Run

From this directory:

```powershell
python .\simulate_shaper.py
```

By default, the script reads the local `voice_synthetic_trace.csv`, converts it
to `Input_Traffic_Trace.txt`, simulates the initial parameter set, and evaluates
the sensitivity grid. To use an already converted input trace, pass
`--reuse-input`. Parameters can be changed from
the command line; rates are in bytes/s and capacities are in bytes. For example:

```powershell
python .\simulate_shaper.py --bucket-bytes 1200 --token-rate 5000 --input-buffer-bytes 2400 --service-rate 6000 --output-buffer-bytes 2400
```

The five grid axes can be changed independently with `--bucket-grid`,
`--token-rate-grid`, `--input-buffer-grid`, `--service-rate-grid`, and
`--output-buffer-grid`, each taking a comma-separated list. Use
`--no-sensitivity` to run only one configuration.

For the longer statistical experiment, generate a 600 s MWPP trace directly
from the local Homework 1 model and compare the two leading grid candidates on
that same trace. All inputs needed for this command are included in this folder.
The fixed seed makes the generated trace repeatable:

```powershell
python .\simulate_shaper.py --mwpp-duration-seconds 600 --source-seed 20261111 --no-sensitivity --bucket-bytes 116 --token-rate 4750 --input-buffer-bytes 0 --service-rate 4750 --output-buffer-bytes 100 --output Output_MinResource.txt --summary Summary_MinResource.txt
python .\simulate_shaper.py --reuse-input --no-sensitivity --bucket-bytes 116 --token-rate 5250 --input-buffer-bytes 0 --service-rate 5250 --output-buffer-bytes 100 --output Output_ZeroLossCandidate.txt --summary Summary_ZeroLossCandidate.txt
```

The first command creates the long input trace and runs the minimum-rate
candidate; the second reuses that exact input for the low-loss candidate.
The source module can also be run by itself to generate only an input trace:

```powershell
python .\source_module.py --duration-seconds 600 --seed 20261111
```

The two Python modules use only the Python standard library and files in this
folder; no Homework 1 directory or third-party package is needed at run time.

## Model and initial operating point

The Homework 1 voice source has one packet per event (`batch_size_B = 1`), so
its event timestamps and packet lengths map directly to the Homework 2 packet
trace. The converter assigns sequential IDs starting at 1. The initial
operating point uses a 1200 B full TBF bucket, a 5000 B/s token rate (40 kbit/s),
a 2400 B TBF input buffer, a 6000 B/s LBF service rate (48 kbit/s), and a
2400 B LBF output buffer. These are explicit starting values for exercising
the model, not an optimized or QoS-validated configuration.

The TBF is a FIFO shaper with a finite input buffer `Bi`: packets wait there
when the bucket lacks enough tokens. It starts full; tokens accrue at rate `rho`
and are capped at `b`. A packet larger than `b` is discarded explicitly, as
allowed by the assignment. `Bi` counts packets waiting for tokens. The LBF is a
non-preemptive, constant-rate FIFO server with finite output waiting buffer
`Bo`; `Bo` excludes the packet currently being transmitted. A packet is lost
when it cannot fit in either stage's buffer. The output timestamp is completion
of LBF transmission, so delay includes TBF waiting, LBF queueing, and packet
transmission. Propagation delay and link overhead are outside this model.

The default input is a fixed, finite realization (about 31 s), so the refined
grid is a boundary-finding run, not by itself the statistically long experiment
required for final conclusions. The optional extended generator uses the same
Homework 1 fitted On-Off/Gamma/empirical-size model for a longer run. QoS targets and sensitivity analysis
are explicit design assumptions that can be changed with `--qos-delay-p95-ms`,
`--qos-jitter-ms`, `--qos-loss-percent`, and `--qos-throughput-percent`. Defaults
are p95 delay ≤ 150 ms, mean absolute packet delay variation ≤ 30 ms, packet
loss ≤ 1%, and forwarded throughput ≥ 95% of offered throughput. Jitter is
calculated as the mean absolute difference between delays of consecutive
forwarded packets. Throughput is measured from the first input arrival through
the last successful LBF completion; offered throughput uses the first and last
input arrival. These are project targets, not claims of measured end-to-end
Discord QoS. The grid's resource ranking minimizes `b + Bi + Bo` bytes, then
uses the sum of configured rates as a tie-breaker; report this choice when
interpreting the selected point.
