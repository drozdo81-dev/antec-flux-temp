"""Simulate switches without root, a real user bus or access to USB."""
from contextlib import ExitStack, redirect_stderr, redirect_stdout
import io
from pathlib import Path
import signal
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from src import service_mode as service


class ServiceModeTest(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.marker = Path(stack.enter_context(tempfile.TemporaryDirectory())) / "system-mode"
        self.calls = []
        self.failure = None
        self.system_state = "active"
        self.wait = stack.enter_context(patch.object(service.time, "sleep"))
        self.managers = ("1000", "1001", "1002")
        self.errors = io.StringIO()
        stack.enter_context(patch.object(service, "MARKER", self.marker))
        stack.enter_context(patch.object(service.os, "geteuid", return_value=0))
        stack.enter_context(patch.object(service.subprocess, "run", self.run_command))
        stack.enter_context(redirect_stdout(io.StringIO()))
        stack.enter_context(redirect_stderr(self.errors))

    def run_command(self, command, **kwargs):
        self.calls.append(command)
        self.assertIn(command[0], (service.SYSTEMCTL, service.UDEVADM))
        self.assertIn("env", kwargs)
        out, code = "", 0
        if self.failure in command:
            code = 1
        elif "list-units" in command:
            out = "\n".join(f"user@{uid}.service loaded active running User"
                            for uid in self.managers)
        elif "is-active" in command:
            if "--user" not in command:
                out = self.system_state
                code = 0 if out == "active" else 3
            elif command[-1] == "graphical-session.target" and "--machine=1002@" in command:
                out, code = "inactive", 3
            else:
                out = "active"
        elif "is-enabled" in command:
            out, code = ("masked" if "--machine=1001@" in command else "disabled"), 1
        elif "stop" in command or "enable" in command:
            self.assertTrue(self.marker.exists())
        elif "start" in command:
            self.assertFalse(self.marker.exists())
        return subprocess.CompletedProcess(command, code, out)

    def test_require_root(self):
        with patch.object(service.os, "geteuid", return_value=1000):
            self.assertEqual(service.switch_mode("system"), 2)
        self.assertFalse(self.marker.exists())
        self.assertIn("sudo", self.errors.getvalue())
        self.assertEqual(self.calls, [])

    def test_switch_both_ways(self):
        self.assertEqual(service.switch_mode("system"), 0)
        self.assertTrue(self.marker.exists())
        stops = [i for i, c in enumerate(self.calls) if "stop" in c]
        enabled = (service.SYSTEMCTL, "enable", "--now", service.UNIT)
        self.assertEqual(len(stops), 3)
        self.assertLess(max(stops), self.calls.index(enabled))
        trigger, = [c for c in self.calls if "trigger" in c]
        self.assertIn("--attr-match=idVendor=2022", trigger)
        self.assertIn("--attr-match=idProduct=0522", trigger)
        self.assertIn("--attr-match=bcdDevice=0006", trigger)
        self.calls.clear()
        self.assertEqual(service.switch_mode("user"), 0)
        self.assertFalse(self.marker.exists())
        self.assertEqual(self.calls[0], (service.SYSTEMCTL, "disable", "--now", service.UNIT))
        # One graphical session, one masked session and one lingering manager.
        starts = [c for c in self.calls if "start" in c]
        self.assertEqual(starts, [(service.SYSTEMCTL, "--user", "--machine=1000@",
                                   "start", service.UNIT)])

    def test_no_logged_in_users(self):
        self.managers = ()
        for mode in ("system", "system", "user", "user"):
            self.assertEqual(service.switch_mode(mode), 0)
            self.assertEqual(self.marker.exists(), mode == "system")
        self.assertFalse(any("--user" in c for c in self.calls))

    def test_early_daemon_exit_restores_login(self):
        for state in ("activating", "failed", "inactive"):
            with self.subTest(state):
                self.system_state = state
                self.assertEqual(service.switch_mode("system"), 1)
                self.wait.assert_called_with(2)
                self.assertIn("did not stay active", self.errors.getvalue())
                self.assertFalse(self.marker.exists())

    def test_interrupted_switch_restores_login_and_signal_handlers(self):
        for sig in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):
            with self.subTest(sig):
                original = signal.getsignal(sig)

                def interrupt(seconds):
                    handler = signal.getsignal(sig)
                    if self.marker.exists():
                        self.assertTrue(callable(handler))
                        handler(sig, None)
                    else:
                        self.assertEqual(handler, signal.SIG_IGN)

                self.wait.side_effect = interrupt
                self.wait.reset_mock()
                with self.assertRaises(KeyboardInterrupt):
                    service.switch_mode("system")
                self.assertEqual(self.wait.call_count, 2)
                self.assertFalse(self.marker.exists())
                self.assertEqual(signal.getsignal(sig), original)

    def test_failed_switch_restores_login(self):
        for failure in ("stop", "trigger", "enable"):
            with self.subTest(failure):
                self.calls.clear()
                self.failure = failure
                self.assertEqual(service.switch_mode("system"), 1)
                self.assertFalse(self.marker.exists())
                if failure == "stop":
                    self.assertFalse(any("enable" in c for c in self.calls))
                self.assertTrue(any("start" in c for c in self.calls))

    def test_failed_system_stop_keeps_login_blocked(self):
        self.marker.touch()
        self.failure = "disable"
        self.assertEqual(service.switch_mode("user"), 1)
        self.assertTrue(self.marker.exists())
        self.assertFalse(any("start" in c for c in self.calls))
