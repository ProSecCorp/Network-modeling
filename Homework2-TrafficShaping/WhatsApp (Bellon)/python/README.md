# Homework 2: Token Bucket and Leaky Bucket Instructions

Follow these steps from the Homework2 project root to run the python programs, preferably in a python virtual environment. We will refer to *Token Bucket Filter* as **TBF** and *Leaky Bucket Filter* as **LBF**.

## 1. Install the requirements

Install Python 3.10 or later, then run:

```bash
python -m pip install -r python/requirements.txt
```

This installs **NumPy** and **Matplotlib**. NumPy is needed for *traffic generation*; Matplotlib is needed only for the *plot*.

## 2. Generate the input trace

Run the source generator:

```bash
python python/source.py --duration 3600 --seed 42
```

The script reads `python/empirical_model.json` which represents the **traffic model** derived in Homework 1 and writes `traces/Input_Trace_File.txt`. The command generates one hour of traffic with seed 42. To use another model, duration, seed, or output path, pass `--model`, `--duration`, `--seed`, or `--output`.

## 3. Simulate the selected shaper

Run the TBF followed by the FIFO LBF:

```bash
python python/shaper.py --rho 2000000 --bucket 2000000 --input-buffer 40000000 --mu 2000000 --output-buffer 2000000
```

The script reads `traces/Input_Trace_File.txt` and writes:

- `traces/Output_Trace_File.txt` — packets delivered by the *shaper*.
- `python/results/run_summary.json` — configuration, packet counts, losses, queue peaks, and delay statistics. Not needed but useful.

Change the command-line values to configure the token rate `rho`, token bucket `b`, input buffer `Bi`, LBF service rate `mu`, and output waiting buffer `Bo`. Rates are in bytes/s; bucket and buffer capacities are in bytes. The token bucket must hold at least the largest packet in the input trace.

## 4. Run the sensitivity sweep and replications

Run:

```bash
python python/experiments.py
```

Before running this step, make sure step 2 produced the one-hour seed-42 *input trace*. The script **reads** that trace, **compares** eight shaper configurations on identical traffic, then **generates** and simulates source seeds 43 and 44 for the selected configuration. It writes:

- `python/results/sensitivity_results.csv` — metrics for the eight shaper configurations.
- `python/results/replication_results.csv` — metrics for seeds 42, 43, and 44, including the 32 MB input-buffer comparison.
- `python/results/candidate_summary.json` — detailed summary for the selected configuration on seed 42. Not needed but useful.
- `traces/Output_Trace_File.txt` — selected configuration's seed-42 output trace (this replaces the file from step 3).

## 5. Regenerate the plot

After step 4, run:

```bash
python python/plot_sensitivity.py
```

The script reads `python/results/sensitivity_results.csv` and saves `report/figure/sensitivity_plot.png`.

## Trace format and model

Both trace files contain whitespace-separated columns `packet_id timestamp_s length_bytes`. The input timestamp is the packet generation time; the output timestamp is its completion time at the LBF. Packet IDs are preserved, and dropped packets do not appear in the output trace.

The source independently resamples the Homework 1 empirical marginals: 43 occupied-bin inter-batch gaps `A`, 44 batch sizes `B`, and packet lengths `W`. It uses the Homework 1 fixed 100 ms batch definition, so packets in each batch share a generation timestamp. Packet lengths are Ethernet frame lengths; throughput is therefore measured in frame bytes, not application payload. Results remain conditional on the limited Homework 1 sample.

Buffer capacities count bytes waiting in queues. The packet currently in LBF service is excluded from `Bo`. A packet that cannot fit in the TBF input buffer is dropped there. A token-eligible packet that cannot fit in the LBF waiting buffer is dropped after consuming its tokens.