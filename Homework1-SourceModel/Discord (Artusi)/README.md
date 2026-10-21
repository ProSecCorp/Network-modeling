# Discord traffic source modeling

This directory contains the analysis for the Discord traffic source modeling homework. The main reported model describes one selected voice-call uplink; the screen-sharing analysis is exploratory and uses a candidate flow over a broader interval.

## Structure

- `data/private/`: local packet capture, TShark exports, and capture notes. These files are excluded from Git because they contain packet timing and network metadata.
- `scripts/`: analysis and synthetic-trace generation scripts.
- `results/voice/`: voice model summary, synthetic trace, and comparison figures used by the report.
- `results/screen/full_flow_candidate/`: exploratory screen-sharing candidate-flow analysis. Its full-flow statistics are not the phase-restricted screen-sharing figures discussed in the report.
- `Report/`: LaTeX source, final PDF, and the PNG figure-generation helper.

## Reproducing the analysis

Place the locally exported `voice_uplink.csv` and, if needed, `screen_uplink.csv` in `data/private/`. The scripts expect semicolon-separated CSV files with the columns produced by the capture workflow. From this directory, run:

```powershell
python .\scripts\voice_model.py
python .\scripts\screen_analysis.py
python .\scripts\screen_model.py
python .\Report\make_report_figure.py
```

The report figure helper requires Pillow. The screen-sharing scripts produce exploratory artifacts; the report's conclusions should continue to be based on the exact phase-selected data described in its methodology.

## Before making a public repository

`data/private/` is ignored by Git. Review the report source and PDF before publishing: they may contain the author's identifying details and selected flow identifiers. Check the final staged files before committing so that no capture or exported packet-level data is included intentionally or accidentally.
