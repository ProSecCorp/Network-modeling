# Homework 3 — Discord Call Admission Control

This self-contained, standard-library Python implementation includes local copies of the Homework 1 MWPP source model and its empirical samples. It applies the Homework 2 TBF → LBF shaper independently to each call before multiplexing into a finite FIFO bottleneck. It does not need the Homework 1 or Homework 2 folders at runtime.

## Included source data

- `voice_model.py`: local copy of the HW1 MWPP model functions.
- `voice_model_samples.csv`: empirical packet-size/inter-arrival input used to fit and sample the source.

## Run

From this directory, run:

```powershell
python .\cac.py
```

Edit `config.json` to change simulated duration, warm-up, replication count, link capacity, queue sizes, TBF/LBF parameters, slot size, and target outage probabilities. No third-party packages are needed for simulation. The script writes vector PDF plots using the standard library and adds PNG copies if matplotlib is installed.

## Outputs

- `dimensioning.csv`: P1 peak-rate, P2 token-bucket, and P3 statistical maximum populations versus buffer size.
- `validation.csv`: independent replications below/at/above each policy's configured maximum; includes utilization, packet loss, delay statistics, and largest observed queue.
- `stress.csv`: independent-phase versus synchronized-phase validation at the P3 population.
- `occupancy_ccdf.csv`: empirical exceedance probability from an unbounded shadow FIFO at P3's limit and one call above it; samples are taken every 20 ms to match the analytical slot duration.
- `run_parameters.json`: resolved run parameters, including measured 100 ms peak rate.
- `nmax_vs_buffer.pdf`: analytical dimensioning curve.
- `occupancy_ccdf.pdf`: empirical queue occupancy CCDF with target levels.

P1's peak is defined as maximum bytes in a trailing 100 ms interval over a 600 s MWPP realization divided by 0.1 s. This measured finite trace is not a hard source envelope. P2 uses the HW2 TBF settings, $\rho=5000$ B/s and $b=1200$ B. P3 implements the lecture's stationary effective-bandwidth Chernoff queue-occupancy bound, optimizing over a positive-$\theta$ grid using the empirical per-call slot MGF from the shaped calibration trace. It assumes independent calls and i.i.d. slots; ON–OFF temporal dependence and finite-trace estimation make the bound an approximation.

## Report

`Report.pdf` is provided already compiled.