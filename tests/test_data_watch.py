import argparse
import contextlib
import io
import os
import pty
import runpy
import select
import subprocess
import tempfile
import time
import unittest
from collections import defaultdict
from pathlib import Path
from unittest import mock


APP_PATH = Path(__file__).resolve().parents[1] / "data-watch"
APP = runpy.run_path(str(APP_PATH), run_name="data_watch_tests")
Rate = APP["Rate"]
Usage = APP["Usage"]


class TraceParsingTests(unittest.TestCase):
    def test_parses_program_pid_uid_and_rates(self):
        parsed = APP["parse_nethogs_line"](
            "/opt/brave.com/brave/brave/1234/1000 12.500 250.250"
        )

        self.assertIsNotNone(parsed)
        program, pid, rate = parsed
        self.assertEqual(program, "/opt/brave.com/brave/brave")
        self.assertEqual(pid, 1234)
        self.assertEqual(rate.upload_kib, 12.5)
        self.assertEqual(rate.download_kib, 250.25)

    def test_parses_unattributed_udp(self):
        program, pid, rate = APP["parse_nethogs_line"](
            "unknown UDP/0/0 1.000 2.000"
        )

        self.assertEqual((program, pid), ("unknown UDP", 0))
        self.assertEqual((rate.upload_kib, rate.download_kib), (1.0, 2.0))

    def test_ignores_refresh_and_malformed_lines(self):
        self.assertIsNone(APP["parse_nethogs_line"]("Refreshing:"))
        self.assertIsNone(APP["parse_nethogs_line"]("not a trace record"))


class AttributionTests(unittest.TestCase):
    def test_unknown_traffic_is_explicit(self):
        self.assertEqual(APP["process_label"]("unknown TCP", 0), "Unattributed TCP")
        self.assertEqual(APP["process_label"]("unknown UDP", 0), "Unattributed UDP")

    def test_browser_program_is_grouped(self):
        label = APP["process_label"]("/opt/brave.com/brave/brave", -1)
        self.assertEqual(label, "Brave")


class FormattingTests(unittest.TestCase):
    def test_binary_units(self):
        self.assertEqual(APP["human_bytes"](1024), "1.0 KiB")
        self.assertEqual(APP["human_bytes"](1024**3), "1.0 GiB")

    def test_render_contains_exact_and_attributed_information(self):
        args = argparse.Namespace(
            interval=2.0,
            top=15,
            budget_mb=1024.0,
            warn_kib=1024.0,
        )
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            APP["draw"](
                args,
                "wlp2s0",
                time.monotonic() - 10,
                2.0,
                Rate(upload_kib=25.0, download_kib=2048.0),
                Usage(upload_bytes=256000, download_bytes=10485760),
                {("Brave", 1234): Rate(upload_kib=10.0, download_kib=1900.0)},
                defaultdict(
                    Usage,
                    {"Brave": Usage(upload_bytes=102400, download_bytes=9437184)},
                ),
                defaultdict(
                    Usage,
                    {"Brave": Usage(upload_bytes=204800, download_bytes=18874368)},
                ),
                False,
                Path("/tmp/example.csv"),
                "Brave",
                "Brave",
            )

        rendered = output.getvalue()
        self.assertIn("DATA WATCH", rendered)
        self.assertIn("Brave", rendered)
        self.assertIn("2.0 MiB/s", rendered)
        self.assertIn("HIGH USAGE", rendered)
        self.assertIn("TCP only", rendered)
        self.assertIn("TODAY", rendered)
        self.assertIn(APP["ANSI_REVERSE"], rendered)
        self.assertIn("CONFIRM", rendered)
        self.assertIn("Enter = SIGTERM", rendered)
        self.assertIn("Controls:", rendered)
        self.assertIn("Controls:", rendered.rstrip().splitlines()[-1])


class InteractionTests(unittest.TestCase):
    def test_decodes_navigation_and_action_keys(self):
        keys = APP["decode_terminal_keys"](b"\x1b[A\x1b[Bjk\rKq\x1b")

        self.assertEqual(
            keys,
            ["up", "down", "down", "up", "enter", "force", "quit", "escape"],
        )

    def test_signals_only_unprotected_positive_pids(self):
        with mock.patch.object(APP["os"], "kill") as kill:
            signalled, errors = APP["signal_processes"](
                {0, 101, 202}, APP["signal"].SIGTERM, {202}
            )

        self.assertEqual(signalled, [101])
        self.assertEqual(errors, {0: "protected", 202: "protected"})
        kill.assert_called_once_with(101, APP["signal"].SIGTERM)

    def test_unattributed_rows_have_no_actionable_pid(self):
        _rates, pids = APP["aggregate_processes"](
            {("Unattributed UDP", 0): Rate(upload_kib=1, download_kib=2)}
        )

        self.assertEqual(pids["Unattributed UDP"], set())


class InteractiveIntegrationTests(unittest.TestCase):
    @staticmethod
    def read_until(fd, expected, timeout=5):
        deadline = time.monotonic() + timeout
        output = bytearray()
        while time.monotonic() < deadline:
            ready, _write, _error = select.select([fd], [], [], 0.1)
            if ready:
                try:
                    output.extend(os.read(fd, 65536))
                except OSError:
                    break
            if expected in output:
                return bytes(output)
        raise AssertionError(
            f"Timed out waiting for {expected!r}; output was {bytes(output)!r}"
        )

    def test_enter_confirmation_terminates_selected_disposable_process(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fake_bin = root / "bin"
            fake_bin.mkdir()
            fake_sudo = fake_bin / "sudo"
            fake_sudo.write_text(
                "#!/bin/sh\n"
                "if [ \"$1\" = \"-v\" ]; then exit 0; fi\n"
                "if [ \"$1\" = \"-n\" ]; then shift; fi\n"
                "exec \"$@\"\n",
                encoding="utf-8",
            )
            fake_sudo.chmod(0o755)
            fake_nethogs = fake_bin / "nethogs"
            fake_nethogs.write_text(
                "#!/usr/bin/env python3\n"
                "import os, sys, time\n"
                "if '-h' in sys.argv:\n"
                "    print('-C : capture TCP and UDP')\n"
                "    raise SystemExit(0)\n"
                "pid = os.environ['DATA_WATCH_TEST_PID']\n"
                "uid = os.getuid()\n"
                "while True:\n"
                "    print('Refreshing:', flush=True)\n"
                "    print(f'/usr/bin/sleep/{pid}/{uid} 0.000 10.000', flush=True)\n"
                "    time.sleep(0.1)\n",
                encoding="utf-8",
            )
            fake_nethogs.chmod(0o755)

            target = subprocess.Popen(["sleep", "30"])
            master, slave = pty.openpty()
            environment = os.environ.copy()
            environment["PATH"] = f"{fake_bin}:{environment['PATH']}"
            environment["DATA_WATCH_TEST_PID"] = str(target.pid)
            monitor = subprocess.Popen(
                [
                    str(APP_PATH),
                    "--interface", "lo",
                    "--interval", "1",
                    "--no-log",
                    "--log-dir", str(root / "logs"),
                    "--history-db", str(root / "usage.sqlite3"),
                ],
                stdin=slave,
                stdout=slave,
                stderr=slave,
                env=environment,
                close_fds=True,
            )
            os.close(slave)
            try:
                initial = self.read_until(
                    master, APP["ANSI_REVERSE"].encode() + b"> sleep"
                )
                self.assertIn(b"sleep", initial)
                self.assertIn(APP["ANSI_REVERSE"].encode(), initial)

                os.write(master, b"\r")
                confirmation = self.read_until(master, b"CONFIRM:")
                self.assertIn(str(target.pid).encode(), confirmation)

                os.write(master, b"\r")
                target.wait(timeout=5)
                self.assertEqual(target.returncode, -APP["signal"].SIGTERM)

                action = self.read_until(master, b"Sent SIGTERM")
                self.assertIn(str(target.pid).encode(), action)
                os.write(master, b"q")
                monitor.wait(timeout=5)
                self.assertEqual(monitor.returncode, 0)
            finally:
                if target.poll() is None:
                    target.terminate()
                    target.wait(timeout=2)
                if monitor.poll() is None:
                    monitor.terminate()
                    monitor.wait(timeout=2)
                os.close(master)


class HistoryTests(unittest.TestCase):
    def test_totals_survive_database_reopen(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "usage.sqlite3"
            store = APP["HistoryStore"](database)
            session_id = store.start_session("wlp2s0", None)
            store.record_sample(
                session_id,
                Usage(upload_bytes=5, download_bytes=20),
                {"Brave": Usage(upload_bytes=4, download_bytes=10)},
            )
            store.finish_session(session_id)
            store.close()

            reopened = APP["HistoryStore"](database)
            totals = reopened.totals()
            self.assertEqual(reopened.session_count(), 1)
            self.assertEqual(totals["Brave"].download_bytes, 10)
            self.assertEqual(totals["Brave"].upload_bytes, 4)
            self.assertEqual(
                totals[APP["HistoryStore"].EXACT_LABEL].download_bytes, 20
            )
            daily = reopened.daily_totals()
            self.assertEqual(daily["Brave"].download_bytes, 10)
            self.assertEqual(daily["Brave"].upload_bytes, 4)
            self.assertEqual(
                daily[APP["HistoryStore"].EXACT_LABEL].download_bytes, 20
            )
            second_session = reopened.start_session("wlp2s0", None)
            reopened.record_sample(
                second_session,
                Usage(upload_bytes=2, download_bytes=10),
                {"Brave": Usage(upload_bytes=1, download_bytes=5)},
            )
            accumulated = reopened.daily_totals()
            self.assertEqual(accumulated["Brave"].download_bytes, 15)
            self.assertEqual(
                accumulated[APP["HistoryStore"].EXACT_LABEL].download_bytes, 30
            )
            reopened.close()

    def test_daily_totals_are_separated_at_local_date_rollover(self):
        with tempfile.TemporaryDirectory() as directory:
            store = APP["HistoryStore"](Path(directory) / "usage.sqlite3")
            session_id = store.start_session("wlp2s0", None)
            with mock.patch.object(
                store, "timestamp", return_value="2026-12-22T23:59:59+03:00"
            ):
                store.record_sample(
                    session_id,
                    Usage(download_bytes=20),
                    {"Brave": Usage(download_bytes=10)},
                )
            with mock.patch.object(
                store, "timestamp", return_value="2026-12-23T00:00:01+03:00"
            ):
                store.record_sample(
                    session_id,
                    Usage(download_bytes=8),
                    {"Brave": Usage(download_bytes=4)},
                )

            self.assertEqual(
                store.daily_totals("2026-12-22")["Brave"].download_bytes, 10
            )
            self.assertEqual(
                store.daily_totals("2026-12-23")["Brave"].download_bytes, 4
            )
            store.close()

    def test_existing_csv_is_imported_only_once(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            logs = root / "logs"
            logs.mkdir()
            log = logs / "data-usage-20261222-120000.csv"
            log.write_text(
                "timestamp,interface,application,pid,download_KiB_s,upload_KiB_s,"
                "estimated_session_download_bytes,estimated_session_upload_bytes,"
                "interface_session_download_bytes,interface_session_upload_bytes\n"
                "2026-12-22T12:00:01+03:00,wlp2s0,[exact interface total],0,1,1,,,20,5\n"
                "2026-12-22T12:00:01+03:00,wlp2s0,Brave,123,1,1,10,4,20,5\n",
                encoding="utf-8",
            )
            store = APP["HistoryStore"](root / "usage.sqlite3")
            self.assertEqual(store.import_csv_logs(logs), 1)
            self.assertEqual(store.import_csv_logs(logs), 0)
            self.assertEqual(store.session_count(), 1)
            self.assertEqual(store.totals()["Brave"].download_bytes, 10)
            daily = store.daily_totals("2026-12-22")
            self.assertEqual(daily["Brave"].download_bytes, 10)
            self.assertEqual(
                daily[APP["HistoryStore"].EXACT_LABEL].download_bytes, 20
            )
            store.close()


class LocalSystemTests(unittest.TestCase):
    def test_active_interface_has_readable_counters(self):
        interface = APP["active_interface"]()
        received, sent = APP["interface_bytes"](interface)

        self.assertTrue(interface)
        self.assertGreaterEqual(received, 0)
        self.assertGreaterEqual(sent, 0)


if __name__ == "__main__":
    unittest.main()
