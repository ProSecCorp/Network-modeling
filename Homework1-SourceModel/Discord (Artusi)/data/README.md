# Data

Local packet captures, TShark exports, and capture notes belong in `private/`. That directory is excluded by the parent `.gitignore` because packet-level data can expose network identifiers and activity timing. To reproduce the scripts, keep `voice_uplink.csv` there; the optional screen-sharing scripts also read `screen_uplink.csv`.
