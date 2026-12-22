import argparse
import contextlib
import io
import runpy
import tempfile
import time
import unittest
from collections import defaultdict
from pathlib import Path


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
            )

        rendered = output.getvalue()
        self.assertIn("DATA WATCH", rendered)
        self.assertIn("Brave", rendered)
        self.assertIn("2.0 MiB/s", rendered)
        self.assertIn("HIGH USAGE", rendered)
        self.assertIn("TCP only", rendered)
        self.assertIn("ALL TIME", rendered)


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
            reopened.close()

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
