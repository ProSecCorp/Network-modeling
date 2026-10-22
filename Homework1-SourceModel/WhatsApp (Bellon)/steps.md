# Homework 1: workflow

## Capture plan

| Phase | Activity | Planned duration |
|---|---|---:|
| A | WhatsApp open, no messages sent | 60 s |
| B | Send 10 text messages, one every 5 s | 50 s |
| C | Idle interval | 30 s |
| D | Send three files of different sizes (about 30 B, 2 MB, 30 MB) | 60-120 s |
| E | Final idle interval | 30 s |

## Trace selection and model

The capture was exported from Wireshark with display filter `ip.stream==66` to `csv_files/whatsapp_ip.stream=66.tsv`. It contains both directions. The source analysis selects packets from `192.168.2.42` to `31.13.86.51`, uses 100 ms fixed windows, and defines `A_i` as active-window inter-event time, `B_i` as packets per active window, and `W_i,j` as frame length in bytes. Empty windows contribute elapsed time to `A_i` and are not counted as events.

Run the reproducible analysis with `python/analyze.py` (details in `python/README.md`). It creates empirical and synthetic event tables, a synthetic packet trace, summary statistics, and comparison plots under `python/results/`. The report in `report/Homework1.tex` uses these definitions and figures and is limited to two pages.
