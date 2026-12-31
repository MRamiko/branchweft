"""Crash reports stay off unless asked for, and the demo pages load their monitor lazily."""
import contextlib
import io
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from branchweft import crash_reports  # noqa: E402


def run_cli(args, env):
    full = dict(os.environ, PYTHONPATH=str(ROOT / "src"), **env)
    full.pop("BRANCHWEFT_SENTRY", None)
    full.update(env)
    return subprocess.run([sys.executable, "-m", "branchweft", *args], capture_output=True, text=True, env=full, cwd=ROOT)


class CrashReportDefaultTests(unittest.TestCase):
    def test_not_requested_by_default(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("BRANCHWEFT_SENTRY", None)
            self.assertFalse(crash_reports.requested([]))
            self.assertFalse(crash_reports.requested(["--version"]))
            self.assertFalse(crash_reports.requested(["--", "--report-crashes"]))
            self.assertTrue(crash_reports.requested(["--report-crashes", "--version"]))
            os.environ["BRANCHWEFT_SENTRY"] = "1"
            self.assertTrue(crash_reports.requested([]))
            os.environ["BRANCHWEFT_SENTRY"] = "true"
            self.assertFalse(crash_reports.requested([]))

    def test_default_run_never_imports_sentry_or_changes_the_hook(self):
        argv = ["--version"]
        with mock.patch.dict(os.environ, {}, clear=False), \
                mock.patch.dict(sys.modules, {"sentry_sdk": None}):
            os.environ.pop("BRANCHWEFT_SENTRY", None)
            hook = sys.excepthook
            self.assertIs(crash_reports.install(argv), argv)
            self.assertIs(sys.excepthook, hook)
            self.assertIsNone(sys.modules["sentry_sdk"])

    def test_default_cli_output_matches_with_and_without_the_sdk_blocked(self):
        plain = run_cli(["--version"], {})
        self.assertEqual(plain.returncode, 0, plain.stderr)
        self.assertRegex(plain.stdout, r"^branchweft \d+\.\d+\.\d+")

    def test_flag_without_sdk_behaves_the_same(self):
        plain = run_cli(["--version"], {})
        flagged = run_cli(["--report-crashes", "--version"], {})
        self.assertEqual((flagged.returncode, flagged.stdout, flagged.stderr), (plain.returncode, plain.stdout, plain.stderr))

    def test_scrub_removes_paths_and_user_names(self):
        home = os.path.expanduser("~")
        text = crash_reports.scrub_text(f"cannot read {home}/work/repo/app.py and /srv/git/x user=alice")
        self.assertNotIn(home, text)
        self.assertNotIn("app.py", text)
        self.assertNotIn("/srv/git", text)
        self.assertNotIn("alice", text)

    def test_before_send_drops_machine_details(self):
        event = {
            "server_name": "laptop",
            "user": {"username": "alice"},
            "exception": {"values": [{"value": "failed in /home/alice/repo", "stacktrace": {"frames": [
                {"filename": "/home/alice/.venv/lib/python3.13/site-packages/branchweft/cli.py", "abs_path": "/home/alice/x", "vars": {"repo": "secret"}},
                {"filename": "/home/alice/script.py"},
            ]}}]},
        }
        out = crash_reports.before_send(event, {})
        self.assertNotIn("server_name", out)
        self.assertNotIn("user", out)
        frames = out["exception"]["values"][0]["stacktrace"]["frames"]
        self.assertEqual(frames[0]["filename"], "branchweft/cli.py")
        self.assertNotIn("vars", frames[0])
        self.assertNotIn("abs_path", frames[0])
        self.assertEqual(frames[1]["filename"], "script.py")
        self.assertNotIn("/home/alice", out["exception"]["values"][0]["value"])


class DemoPageMonitoringTests(unittest.TestCase):
    def test_demo_pages_load_the_monitor_and_allow_it_in_the_csp(self):
        from branchweft import __version__

        for name in ("index.html", "review.html", "preflight.html"):
            html = (ROOT / "docs" / name).read_text(encoding="utf-8")
            self.assertEqual(html.count('<script src="./monitoring.js" data-release="' + __version__ + '"></script>'), 1, name)
            csp = re.search(r'Content-Security-Policy" content="([^"]*)"', html).group(1)
            self.assertIn("script-src 'unsafe-inline' 'self';", csp, name)
            self.assertIn("connect-src https://o4512694046031872.ingest.us.sentry.io;", csp, name)
        self.assertTrue((ROOT / "docs/vendor/sentry-browser-11.30.0.min.js").is_file())
        monitor = (ROOT / "docs/monitoring.js").read_text(encoding="utf-8")
        self.assertIn("environment: 'production'", monitor)
        self.assertNotIn("tracesSampleRate", monitor)
        self.assertNotIn("replay", monitor.lower())

    def test_command_line_reports_do_not_load_the_monitor(self):
        for name in ("report.html", "review.html", "preflight.html"):
            self.assertNotIn("monitoring.js", (ROOT / "src/branchweft" / name).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
