# Code Structure

## Scope

This repository contains a local Linux terminal application for observing live
network usage on a limited data plan. It must remain small, inspectable, and
safe to run continuously.

The application may:

- Read network-interface counters from `/sys/class/net`.
- Read process metadata from `/proc` for local attribution labels.
- Launch NetHogs with the minimum packet-capture privilege required.
- Render local terminal output and write local CSV session logs.
- Send a signal to explicitly selected active PIDs after confirmation.

It must not inspect packet payloads, transmit telemetry, modify network
configuration, signal a process without confirmation, or install packages
automatically.

## Current layout

```text
data-usage-monitor/
├── AGENTS.md
├── CODE_STRUCTURE.md
├── README.md
├── data-watch
├── .gitignore
├── data/                 # Persistent SQLite totals; ignored by Git
├── logs/                 # Runtime output; ignored by Git
└── tests/
    └── test_data_watch.py
```

The application is intentionally a single executable while its behavior fits
comfortably in one module. Split it into a package only when separate modules
make testing or maintenance materially clearer.

## Dependency direction

Code flows in one direction:

```text
CLI/configuration
    -> collection (interface counters and NetHogs stream)
    -> attribution (PID metadata and application labels)
    -> presentation and CSV logging
    -> confirmed process action
```

Presentation must not initiate network capture. Attribution must not mutate
processes. Collection must not format terminal output. Process actions may use
only the PID set attached to the confirmed highlighted row.

## Correctness invariants

1. Interface RX/TX counters are the source of truth for session totals and live
   aggregate rates.
2. NetHogs values are estimates used only for per-process attribution.
3. Unattributed traffic remains visible through exact totals and coverage.
4. Counter deltas never become negative in displayed or logged output.
5. An idle interval displays zero current process activity rather than stale
   rates from a previous interval.
6. Every logged interval includes an `[exact interface total]` row, including
   intervals where no process is attributable.
7. Failure to detect an interface, dependency, or authorization exits with a
   specific actionable message rather than silently reporting zero usage.
8. Application all-time and local-calendar daily totals survive restarts; each
   CSV/live session is included at most once in each aggregate.
9. A selected row is visibly highlighted, and sending a signal requires a
   second explicit confirmation action.
10. Unattributed, non-positive, monitor, and collector PIDs are never signalled.
11. Graceful `SIGTERM` is the default; `SIGKILL` requires a distinct force key.

## Privilege and privacy

- The main Python process runs as the logged-in user.
- `sudo` is used only to start NetHogs after explicit authentication.
- Logs contain timestamps, process labels/PIDs, rates, and byte totals only.
- Do not add destination hosts, URLs, packet payloads, DNS history, credentials,
  or device identifiers to logs without an explicit privacy review.
- Do not add analytics, update checks, or any other application-generated
  internet request.

## Compatibility

- Python: 3.10 or newer.
- Primary platform: Linux Mint 21.3 / Ubuntu 22.04 base.
- Terminal: ANSI-capable terminal, functional at 80 columns.
- Collector: distribution-provided NetHogs; optional flags must be detected at
  runtime before use.

## Testing

Root-free tests cover deterministic logic such as trace parsing, labels,
formatting, interface detection, and rendered status information.

```bash
python3 -m unittest discover -s tests -v
python3 -m py_compile data-watch
./data-watch --help
```

Changes touching collection require an integration smoke test:

1. Start `data-watch` against the active interface.
2. Passively observe existing traffic; do not generate traffic without explicit
   user authorization.
3. When ambient traffic exists, confirm the exact interface rate and session
   byte count increase. When idle, confirm repeated zero-rate refreshes.
4. Confirm at least one process is attributed, or that the coverage/UDP warning
   clearly explains why it is not.
5. Stop with `Ctrl+C` and verify that the CSV includes exact-total rows.

The integration test must not generate transferred data by default because this
application is specifically intended for metered connections.
