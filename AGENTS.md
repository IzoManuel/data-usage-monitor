# AGENTS.md

StructureSpec: v0.2
StructureSpecPath: ./CODE_STRUCTURE.md

When editing or adding code in this repository:

- Follow `StructureSpecPath` for architecture, safety, and testing rules.
- Keep the application dependency-free beyond Python's standard library and the
  documented NetHogs system package unless an explicit design change is agreed.
- Preserve dependency direction: `CLI -> Collection -> Attribution -> Presentation/Logging`.
- Treat Linux interface counters as authoritative for total transferred bytes;
  per-process accounting is an estimate and must be labelled as such.
- Never hide unattributed traffic or substitute attributed totals for exact
  interface totals.
- Persist all-session and local-calendar daily totals transactionally in the
  local SQLite history store; importing or reopening history must never
  double-count a session.
- Keep privilege scope minimal. Only the packet collector may run through
  `sudo`; parsing, rendering, logging, and configuration must run as the user.
- Process actions require a highlighted row plus explicit confirmation. Protect
  monitor/collector PIDs, reject unattributed rows, prefer `SIGTERM`, and expose
  every success or failure in the terminal.
- Do not make background internet requests, upload telemetry, or record packet
  contents, URLs, credentials, or browsing history.
- Prefer a failing executable example before changing behavior. Every bug fix
  must add a regression test when the affected logic can be tested without root.
- Maintain compatibility with Python 3.10 and Linux Mint 21.3 unless the
  documented platform baseline is intentionally changed.
- Keep terminal output usable at 80 columns and avoid high-frequency polling;
  the minimum supported refresh interval remains one second.
- Update `README.md`, `--help`, and tests together when user-facing behavior or
  command-line options change.

Minimum acceptance checks:

```bash
python3 -m unittest discover -s tests -v
python3 -m py_compile data-watch
./data-watch --help
```

For collector or integration changes, also perform a real capture on the active
interface and verify that exact interface totals increase while traffic occurs.
This check requires NetHogs and system packet-capture authorization.
Integration checks must remain passive unless the user explicitly authorizes
generating network traffic.

Overrides:

- None currently.

Change policy:

- If architecture or invariants change, update `CODE_STRUCTURE.md` and bump
  `StructureSpec` in this file.
