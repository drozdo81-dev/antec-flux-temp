import json
import os
from io import StringIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from src import antec_flux_temp as panel


UUID = "GPU-12345678-9abc-1234-5678-0123456789ab"


class Fixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(os.environ, XDG_CONFIG_HOME=str(self.root / "user"))
        env.start()
        self.addCleanup(env.stop)
        uid = patch.object(os, "geteuid", return_value=1000)
        uid.start()
        self.addCleanup(uid.stop)
        os.environ.pop("ANTEC_GPU", None)
        mocks = patch.multiple(
            panel, SYSTEM_DIR=self.root / "system", HWMON=self.root, USB_SYS=self.root,
            nv=None, ready=False, channels={}, rescan_at=0, nv_retry_at=0, nv_delay=2,
            GPU="auto", CPU="auto", SAMPLE_INTERVAL=2.0, cpu_source=None, gpu_source=None,
            start=Mock(), opening=Mock(), claim=Mock(), write=Mock(),
            service_status=Mock(return_value="inactive"))
        mocks.start()
        self.addCleanup(mocks.stop)

    def sensor(self, index, location, driver, label, value):
        name = f"hwmon{index}"
        dev = self.root / location / "hwmon" / name
        dev.mkdir(parents=True)
        (dev / "name").write_text(driver)
        (dev / "temp1_label").write_text(label)
        (dev / "temp1_input").write_text(str(value))
        link = self.root / name
        link.symlink_to(dev)
        return link

    def cli(self, *args, status=0):
        with patch("sys.stdout", new_callable=StringIO) as out:
            self.assertEqual(panel.run(args), status, out.getvalue())
        for method in (panel.start, panel.opening, panel.claim, panel.write):
            method.assert_not_called()
        return out.getvalue()


class ConfigTest(Fixture):
    def test_scopes_and_reset_broken_config(self):
        self.assertEqual(panel.load_config(), dict(cpu="auto", gpu="auto", sample_interval=2))
        path = panel.config_path(True)
        path.parent.mkdir()
        path.write_text('gpu = "none"\nsample_interval = 5\n')
        self.assertEqual(panel.load_config(True)["sample_interval"], 5)
        self.assertEqual(panel.load_config()["gpu"], "auto")
        user = panel.config_path(False)
        user.parent.mkdir(parents=True)
        user.write_text("[broken")
        self.assertIn("error", json.loads(self.cli("--doctor", "--json", status=2)))
        self.cli("--reset-config")
        self.assertFalse(user.exists())
        self.assertTrue(path.exists())
        self.assertEqual(panel.load_config(True)["gpu"], "none")

    def test_service_switch_validates_only_target_system_config(self):
        path = panel.config_path(True)
        path.parent.mkdir()
        path.write_text('sample_interval = "broken"')
        module = Mock(switch_mode=Mock(return_value=0))
        with patch.dict(panel.sys.modules, service_mode=module), \
             patch.object(panel.sys, "path", list(panel.sys.path)), \
             patch.object(panel.sys, "dont_write_bytecode", True), \
             patch.object(os, "geteuid", return_value=0), \
             patch("sys.stderr", new_callable=StringIO):
            with self.assertRaises(SystemExit) as exc:
                self.cli("--service-mode", "system")
            self.assertEqual(exc.exception.code, 2)
            module.switch_mode.assert_not_called()
            self.cli("--service-mode", "user")
            module.switch_mode.assert_called_once_with("user")

    def test_invalid_toml_and_values(self):
        path = panel.config_path(False)
        path.parent.mkdir(parents=True)
        for setting in ('gpu = "nvidia:GPU-123"', 'cpu = "hwmon:xe:platform:temp1"',
                        'gpu = "hwmon:amdgpu:platform:junction"', 'gpu = false',
                        "sample_interval = nan", "sample_interval = inf",
                        "sample_interval = 0.49", "sample_interval = 61",
                        "sample_interval = true", 'interval = "2"', "unclosed = ["):
            with self.subTest(setting=setting):
                path.write_text(setting)
                with self.assertRaises(ValueError):
                    panel.load_config()

    def test_interactive_save_and_cancel(self):
        self.sensor(1, "0000:01:00.0", "k10temp", "Tctl", 44000)
        with patch("builtins.input", side_effect=["x", "2", "2", "bad", "61", "3.5", "y"]):
            self.cli("--configure")
        saved = panel.load_config()
        self.assertEqual(saved, dict(cpu="hwmon:k10temp:0000:01:00.0:tctl",
                                    gpu="none", sample_interval=3.5))
        self.assertEqual(panel.config_path(False).stat().st_mode & 0o777, 0o600)
        with patch("builtins.input", side_effect=["1", "1", "2", "n"]):
            self.cli("--configure")
        self.assertEqual(panel.load_config(), saved)

    def test_env_override(self):
        path = panel.config_path(False)
        path.parent.mkdir(parents=True)
        path.write_text('gpu = "none"\n')
        self.sensor(1, "0000:01:00.0", "amdgpu", "edge", 44000)
        self.assertIn("GPU=None", self.cli("--check", status=1))
        with patch.dict(os.environ, ANTEC_GPU="AUTO"):
            self.assertIn("GPU=44000", self.cli("--check"))
        self.assertEqual(panel.load_config()["gpu"], "none")


class SystemScopeTest(Fixture):
    def setUp(self):
        super().setUp()
        panel.SYSTEM_DIR.mkdir()
        self.marker = panel.SYSTEM_DIR / "system-mode"
        self.marker.touch()
        panel.config_path(True).write_text('gpu = "none"\nsample_interval = 7\n')
        user = panel.config_path(False)
        user.parent.mkdir(parents=True)
        user.write_text('gpu = "auto"\nsample_interval = 4\n')

    def reject(self, args, expected):
        with patch("sys.stderr", new_callable=StringIO) as error, \
             patch.object(panel, "drive") as drive, \
             patch.object(panel, "configure") as configure:
            with self.assertRaises(SystemExit) as exc:
                self.cli(*args)
            self.assertEqual(exc.exception.code, 2)
            self.assertIn(expected, error.getvalue())
            drive.assert_not_called()
            configure.assert_not_called()

    def test_marker_selects_system_for_both_diagnostics(self):
        self.sensor(1, "0000:01:00.0", "amdgpu", "edge", 44000)
        with patch.dict(os.environ, ANTEC_GPU="invalid"):
            result = json.loads(self.cli("--doctor", "--json", status=1))
            self.assertEqual(result["config"], "system")
            self.assertEqual(result["sample_interval"], 7)
            self.assertEqual(result["gpu"]["selector"], "none")
            self.assertFalse(result["ANTEC_GPU"])
            self.assertIn("GPU=None", self.cli("--check", status=1))
            self.marker.unlink()
            self.assertIn("GPU=None", self.cli("--system", "--check", status=1))
        self.assertIn("GPU=44000", self.cli("--check"))

    def test_configuration_requires_explicit_scope_and_appropriate_uid(self):
        for option in ("--configure", "--reset-config"):
            self.reject([option], f"sudo antec-flux-temp {option} --system")
            self.reject([option, "--system"], "sudo")
            with patch.object(os, "geteuid", return_value=0):
                self.reject([option], "--system")
                self.marker.unlink()
                self.reject([option], "without sudo")
                self.marker.touch()
        self.assertEqual(panel.load_config()["sample_interval"], 4)
        self.assertEqual(panel.load_config(True)["sample_interval"], 7)
        with patch.object(os, "geteuid", return_value=0), \
             patch("builtins.input", side_effect=["", "", "8", "y"]):
            self.cli("--configure", "--system")
            self.assertEqual(panel.load_config(True)["sample_interval"], 8)
            self.cli("--reset-config", "--system")
        self.assertFalse(panel.config_path(True).exists())
        self.assertEqual(panel.load_config()["sample_interval"], 4)
        self.assertTrue(self.marker.exists())

    def test_manual_display_cannot_claim_lock_in_system_mode(self):
        with patch.object(panel.pwd, "getpwnam", return_value=Mock(pw_uid=999)):
            self.reject([], "system mode is active")
            self.reject(["--once"], "system mode is active")
            self.reject(["--system"], "service account")
            self.reject(["--once", "--system"], "service account")
            with patch.object(os, "geteuid", return_value=0):
                self.reject(["--system"], "service account")
                self.reject(["--once"], "system mode is active")

    def test_service_uid_and_root_one_shot(self):
        with patch.object(panel, "drive") as drive, \
             patch.object(panel.pwd, "getpwnam", return_value=Mock(pw_uid=999)) as lookup, \
             patch.object(os, "geteuid", return_value=999), \
             patch.dict(os.environ, ANTEC_GPU="invalid"):
            self.cli("--system")
            drive.assert_called_once_with(False)
            lookup.assert_called_once_with("antec-flux-temp")
            self.assertEqual(panel.GPU, "none")
            with patch.object(os, "geteuid", return_value=0):
                self.cli("--system", "--once")
                drive.assert_called_with(True)


class SelectionTest(Fixture):
    def test_renumbering_and_manual_channel(self):
        dev = self.sensor(1, "0000:00:18.3", "k10temp", "Tccd1", 55000)
        self.sensor(2, "0000:00:18.3", "k10temp", "Tctl", 42000)
        self.assertEqual(panel.cpu(), 42000)
        sensors = json.loads(self.cli("--list-sensors", "--json"))["sensors"]
        manual = next(item for item in sensors if not item["automatic"])
        self.assertEqual(manual["selector"], "hwmon:k10temp:0000:00:18.3:tccd1")
        panel.CPU = manual["selector"]
        self.assertEqual(panel.cpu(), 55000)
        dev.resolve().rename(dev.resolve().with_name("hwmon30"))
        dev.unlink()
        moved = self.sensor(20, "0000:00:18.3", "k10temp", "Tccd1", 51000)
        self.assertEqual(panel.cpu(), 51000)
        (moved / "temp1_label").write_text("Tdie")
        self.assertIsNone(panel.cpu())

    def test_ambiguous_pin_does_not_choose_hottest(self):
        self.sensor(1, "coretemp.0", "coretemp", "Package id 0", 40000)
        self.sensor(2, "coretemp.0", "coretemp", "Package id 0", 52000)
        panel.CPU = "hwmon:coretemp:coretemp.0:package-id-0"
        self.assertIsNone(panel.cpu())
        self.assertIn("ambiguous", self.cli("--list-sensors"))

    def test_gpu_pin(self):
        self.sensor(0, "0000:01:00.0", "amdgpu", "edge", 37000)
        self.sensor(1, "0000:04:00.0", "amdgpu", "edge", 80000)
        panel.GPU = "hwmon:amdgpu:0000:01:00.0:edge"
        self.assertEqual(panel.gpu(), 37000)
        panel.GPU = "hwmon:amdgpu:0000:03:00.0:edge"
        self.assertIsNone(panel.gpu())

    def test_nvml_uuid(self):
        ids = ["GPU-00000000-0000-0000-0000-000000000000", UUID]

        def identity(handle, buf, size):
            buf.value = ids[handle.value - 1].encode("ascii")
            return 0

        def fill(ptr, value):
            ptr._obj.value = value
            return 0

        with patch.multiple(
                panel, create=True, nv=object(), init=lambda: 0, shutdown=Mock(),
                get_count=lambda ptr: fill(ptr, 2), get_gpu=lambda i, ptr: fill(ptr, i + 1),
                get_uuid=identity, get_temp=lambda h, k, ptr: fill(ptr, h.value + 40)):
            self.assertIn("nvidia:" + UUID, self.cli("--list-sensors"))
            panel.GPU = "nvidia:" + UUID.lower()
            self.assertEqual(panel.gpu(), 42000)
            ids.reverse()
            self.assertEqual(panel.gpu(), 41000)
            ids[0] = ids[1]
            self.assertIsNone(panel.gpu())


class DiagnosticsTest(Fixture):
    def test_usb_status_is_read_only(self):
        self.sensor(0, "coretemp.0", "coretemp", "Package id 0", 42000)
        self.sensor(1, "0000:01:00.0", "amdgpu", "edge", 37000)
        report = json.loads(self.cli("--doctor", "--json", status=1))
        self.assertEqual(report["usb"]["count"], 0)
        dev = self.root / "1-1"
        dev.mkdir()
        for key, value in dict(idVendor="2022", idProduct="0522", bcdDevice="0006",
                               busnum="1", devnum="9").items():
            (dev / key).write_text(value)
        ep = self.root / "1-1:1.0" / "ep_03"
        ep.mkdir(parents=True)
        (ep / "direction").write_text("out")
        (ep / "type").write_text("interrupt")
        with patch.object(os, "access", return_value=True):
            report = json.loads(self.cli("--doctor", "--json"))
        self.assertEqual(report["cpu"]["millidegrees"], 42000)
        self.assertEqual(report["usb"]["revision"], "0006")
        self.assertTrue(report["usb"]["read_write"])
        with patch.object(os, "access", return_value=False):
            self.assertIn("No read/write access", self.cli("--doctor", status=1))
        (dev / "bcdDevice").write_text("0005")
        self.assertIn("Unexpected USB descriptor", self.cli("--doctor", status=1))

    def test_duplicate_instance_blocked_before_libusb(self):
        fd = os.open(Path(panel.__file__).resolve().parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            panel.fcntl.flock(fd, panel.fcntl.LOCK_EX | panel.fcntl.LOCK_NB)
            with self.assertRaisesRegex(OSError, "another"):
                panel.drive(False)
            panel.start.assert_not_called()
        finally:
            os.close(fd)


class SamplingTest(unittest.TestCase):
    def test_separate_schedules_and_resume(self):
        clock = Mock(return_value=100.0)
        samples, sends = [], []

        def advance(duration):
            clock.return_value += duration
            if clock.return_value >= 102.5:
                raise KeyboardInterrupt

        def reading():
            samples.append(clock.return_value)
            return 42000 + len(samples) * 1000

        with patch.multiple(panel, SAMPLE_INTERVAL=0.75, connect=Mock(return_value=1),
                            cpu=reading, gpu=Mock(return_value=45000), release=Mock(),
                            close=Mock(), reset_sensors=Mock(),
                            suspended_time=lambda: 60 if clock.return_value >= 102 else 0,
                            write=lambda h, data: sends.append((clock.return_value, data))), \
             patch.object(panel.time, "monotonic", clock), \
             patch.object(panel.time, "sleep", side_effect=advance):
            panel.display(False)
            panel.reset_sensors.assert_called_once()
        self.assertEqual(samples, [100, 100.75, 101.5, 102])
        self.assertEqual([t for t, _ in sends[:-1]], [100, 100.5, 101, 101.5, 102])
        self.assertEqual(sends[-2][1], panel.frame(46000, 45000))
        self.assertEqual(sends[-1][1], panel.frame(None, None))
