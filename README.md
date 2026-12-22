# Data Usage Monitor

`data-watch` is a low-overhead terminal monitor for finding applications that
are consuming a limited mobile-data connection.

It displays:

- Exact live download/upload speed for the active network interface.
- Exact downloaded/uploaded data for the current session and local calendar day.
- Ranked per-application rates with estimated session and daily totals.
- Process IDs for investigating or stopping a specific process.
- Separate labels for browser renderers, browser extensions, VS Code extension
  processes, language servers, Codex Desktop, and ordinary applications when
  Linux exposes enough information.
- Optional session-budget tracking and a high-usage warning.
- A timestamped CSV log for reviewing what consumed data later.
- Persistent daily and all-time per-application totals across restarts.

## Collector dependency

The script uses NetHogs to associate network packets with processes. Install it
from the distribution package. On Linux Mint 21.3, the NetHogs 0.8.6-3 package
download is about 32 KiB and its installed size is about 82 KiB:

```bash
sudo apt update
sudo apt install nethogs
```

`apt update` can download several megabytes of package indexes, so try the
install command alone first on a metered connection:

```bash
sudo apt install nethogs
```

## Run

```bash
git clone https://github.com/IzoManuel/data-usage-monitor.git
cd data-usage-monitor
./data-watch
```

NetHogs needs packet-capture permission, so the monitor asks for the sudo
password once. Stop it with `Ctrl+C`.

The active interface is detected automatically. To select a Wi-Fi interface
explicitly:

```bash
./data-watch --interface wlp2s0
```

Track consumption against a newly purchased 1 GiB bundle:

```bash
./data-watch --budget-mb 1024
```

Show totals for every application across all recorded sessions without starting
packet capture or requiring sudo:

```bash
./data-watch --summary
```

Refresh every five seconds, display the top 25 entries, and warn above 500
KiB/s:

```bash
./data-watch --interval 5 --top 25 --warn-kib 500
```

Disable CSV logging:

```bash
./data-watch --no-log
```

See every option:

```bash
./data-watch --help
```

## Interactive controls

The selected application row is highlighted across the full terminal width.
The controls are repeated at the bottom of every refreshed screen.

- `↑` / `↓` or `k` / `j`: move the highlighted selection.
- `Enter`: choose the selected row and show its exact active PID set.
- `Enter` again: send `SIGTERM` for a graceful shutdown.
- `Shift+K` after confirmation: send `SIGKILL` when graceful shutdown fails.
- `Esc`: cancel the pending action.
- `q` or `Ctrl+C`: exit the monitor.

No process is signalled from a single accidental key press. Unattributed rows
cannot be terminated because they have no PID. The monitor and collector PIDs
are protected, and permission/already-exited failures are displayed instead of
being hidden.

## Reading the display

- **NOW** comes directly from the Wi-Fi interface and is the authoritative
  current rate.
- **SESSION** beside NOW is the authoritative amount transferred since startup.
- **TODAY** is the authoritative interface total for the current local calendar
  day. It is stored in SQLite and continues across monitor restarts.
- Application rows are NetHogs estimates. They identify the likely consumer.
- **SESSION** is that application's estimated total in the current run.
- **TODAY** is that application's estimated total for the current local day,
  including earlier monitor sessions from the same day.
- `./data-watch --summary` shows all-time totals across every recorded session.
- **Per-app estimate coverage** compares attributed application data with the
  exact interface total. Low coverage means some traffic could not be assigned.
- Logs are saved under `logs/`. Every interval includes an `[exact interface
  total]` row, even if no process was attributable. Logs contain no packet
  contents, URLs, passwords, or browsing data.

The exact aggregate across all applications is shown at the top of the live
screen as the session download/upload total. For example, if Brave downloads 10
MiB and VS Code downloads 10 MiB, their rows show 10 MiB each and the exact
session total is approximately 20 MiB plus any background or protocol traffic.

If data starts disappearing quickly, leave the monitor running and inspect the
first row. A rate of 10 MiB/s can consume 1 GiB in roughly 1 minute 42 seconds.

## Browser and VS Code limits

Linux usually attributes Chromium-family traffic to a shared browser network
process. The monitor may distinguish a renderer or extension process, but it
cannot reliably name the exact browser tab or website. Use the browser's own
task manager (`Shift+Esc` in Brave/Chrome) after the monitor identifies the
browser. Terminating a browser network-service process may cause the browser to
restart that subprocess; close or terminate the full browser when appropriate.

VS Code extensions that run their own executable under
`~/.vscode/extensions/` are labelled by extension ID. Extensions sharing VS
Code's extension-host process cannot be separated. In VS Code, use **Developer:
Show Running Extensions** or **Help: Open Process Explorer** for the next level
of detail.

Linux Mint 21.3 supplies NetHogs 0.8.6-3, whose `-C` option captures TCP and UDP.
The monitor detects and enables that option automatically. Some short-lived,
shared-process, or otherwise unmapped traffic can still be unattributed. The
monitor never substitutes the incomplete per-process sum for exact interface
counters.

## Logs and data use

CSV logs are small text files in:

```text
data-usage-monitor/logs/
```

All-session totals are stored locally in:

```text
data-usage-monitor/data/usage.sqlite3
```

Existing CSV session logs are imported once automatically. A live session's log
path is registered in the database so it cannot later be counted twice.

List them by size:

```bash
du -h logs/* 2>/dev/null | sort -h
```

Delete old logs:

```bash
rm logs/data-usage-YYYYMMDD-HHMMSS.csv
```

The monitor itself does not make internet requests. NetHogs passively observes
existing traffic, while interface totals are read from Linux's local `/sys`
counters.

## Troubleshooting

If the interface cannot be detected:

```bash
ip -brief link
./data-watch --interface wlp2s0
```

If all traffic is unattributed, confirm that the script was allowed to run
NetHogs through sudo. Very short connections can also finish before NetHogs maps
them to a process.

If the display is interrupted, press `Ctrl+C` and run the command again. Each
run begins a new session total and CSV log.
