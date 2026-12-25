import ctypes as c
from io import StringIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, call, patch

from src import antec_flux_temp as panel


class DisplayTest(unittest.TestCase):
    def test_known_frame(self):
        self.assertEqual(panel.frame(24000, 16000),
                         bytes.fromhex("55 aa 01 01 06 02 04 00 01 06 00 14"))

    def test_invalid_sensor(self):
        for value in (None, -1, 216000):
            self.assertEqual(panel.digits(value), bytes([238]) * 3)

    def test_rounding(self):
        self.assertEqual(panel.digits(29950), bytes([3, 0, 0]))
        self.assertEqual(panel.digits(125000), bytes([9, 9, 9]))

    def test_overflow_logged_only_on_transition(self):
        with patch("sys.stderr", new_callable=StringIO) as errors:
            state = panel.report(99900, 48000, None)
            state = panel.report(100000, 48000, state)
            panel.report(118000, 48000, state)
        self.assertEqual(errors.getvalue().count("CPU exceeds"), 1)

    def test_refresh(self):
        with patch.multiple(panel, connect=Mock(return_value=1),
                            cpu=Mock(return_value=31000), gpu=Mock(return_value=42000),
                            release=Mock(), close=Mock()), \
             patch.object(panel, "write") as send, \
             patch.object(panel.time, "sleep", side_effect=[None]*3+[KeyboardInterrupt]) as nap:
            panel.display(False)
        self.assertEqual(send.call_count, 5)
        self.assertEqual(nap.call_args_list, [call(0.5)] * 4)
        for args in send.call_args_list[:4]:
            self.assertEqual(args.args, (1, panel.frame(31000, 42000)))
        self.assertEqual(send.call_args.args, (1, panel.frame(None, None)))

    def test_short_transfer(self):
        with patch.object(panel, "send", return_value=0):
            with self.assertRaisesRegex(OSError, "transferred 0"):
                panel.write(1, panel.frame(0, 0))

    def test_transfer_error(self):
        with patch.object(panel, "send", return_value=-4):
            with self.assertRaisesRegex(OSError, "USB error -4"):
                panel.write(1, panel.frame(0, 0))

    def test_reconnect_after_permissions_and_lost_device(self):
        with patch.multiple(panel, connect=Mock(side_effect=[PermissionError("acl"), 1, 2]),
                            cpu=Mock(return_value=31000), gpu=Mock(return_value=42000),
                            release=Mock(), close=Mock(),
                            write=Mock(side_effect=[OSError("lost"), KeyboardInterrupt, None])), \
             patch.object(panel.time, "sleep") as nap:
            panel.display(False)
            self.assertEqual(nap.call_args_list, [call(0.25), call(0.5)])
            self.assertEqual(panel.release.call_args_list, [call(1, 0), call(2, 0)])
            self.assertEqual(panel.close.call_args_list, [call(1), call(2)])

    def test_no_readings_returns_error_without_usb(self):
        with patch.multiple(panel, GPU="auto", cpu=Mock(return_value=None),
                            gpu=Mock(return_value=None), start=Mock()), \
             patch("sys.argv", ["app", "--check"]):
            self.assertEqual(panel.run(), 1)
            panel.cpu.return_value = 42000
            self.assertEqual(panel.run(), 0)
            panel.start.assert_not_called()


class USB(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.dev = self.root / "1-1"
        self.dev.mkdir()
        for key, value in {"idVendor": "2022", "idProduct": "0522", "bcdDevice": "0006",
                           "busnum": "1", "devnum": "9"}.items():
            (self.dev / key).write_text(value)
        ep = self.root / "1-1:1.0" / "ep_03"
        ep.mkdir(parents=True)
        (ep / "direction").write_text("out")
        (ep / "type").write_text("Interrupt")
        swap = patch.multiple(panel, USB_SYS=self.root, opening=Mock(return_value=10),
                              device=Mock(return_value=20), get_bus=Mock(return_value=1),
                              get_addr=Mock(return_value=9), claim=Mock(return_value=0),
                              close=Mock())
        swap.start()
        self.addCleanup(swap.stop)
        access = patch.object(panel.os, "access", return_value=True)
        self.access = access.start()
        self.addCleanup(access.stop)

    def test_permissions(self):
        self.access.return_value = False
        with self.assertRaises(PermissionError):
            panel.connect()
        panel.opening.assert_not_called()

    def test_missing_address(self):
        (self.dev / "busnum").write_text("")
        with self.assertRaisesRegex(OSError, "address"):
            panel.connect()
        panel.opening.assert_not_called()

    def test_swapped_device(self):
        panel.get_addr.return_value = 8
        with self.assertRaisesRegex(OSError, "changed"):
            panel.connect()
        panel.claim.assert_not_called()
        panel.close.assert_called_once_with(10)

    def test_invalid_revision(self):
        (self.dev / "bcdDevice").write_text("0005")
        with self.assertRaisesRegex(OSError, "descriptor"):
            panel.connect()
        panel.opening.assert_not_called()

    def test_failed_claim(self):
        panel.claim.return_value = -6
        with self.assertRaisesRegex(OSError, "claim"):
            panel.connect()
        panel.close.assert_called_once_with(10)

    def test_libusb_bindings(self):
        self.assertEqual(panel.send.argtypes[-2], c.POINTER(c.c_int))
        self.assertEqual(panel.send.restype, c.c_int)
        self.assertEqual(panel.release.argtypes, (c.c_void_p, c.c_int))


class Sensors(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        swap = patch.multiple(panel, nv=None, HWMON=self.root, GPU="auto",
                              channels={}, rescan_at=0, gpu_source=None)
        swap.start()
        self.addCleanup(swap.stop)

    def device(self, driver, **channels):
        dev = self.root / ("hwmon" + str(len(list(self.root.iterdir()))))
        dev.mkdir()
        (dev / "name").write_text(driver)
        for key, value in channels.items():
            (dev / key).write_text(str(value))
        return dev

    def test_intel_cpu(self):
        self.device("coretemp", temp1_label="Package id 0", temp1_input=49000,
                    temp2_label="Core 0", temp2_input=51000)
        self.assertEqual(panel.cpu(), 49000)

    def test_core_fallback(self):
        self.device("coretemp", temp1_label="Core 0", temp1_input=44500)
        self.assertEqual(panel.cpu(), 44500)

    def test_renumbered_sensor(self):
        dev = self.device("k10temp", temp1_label="Tctl", temp1_input=38000)
        self.assertEqual(panel.cpu(), 38000)
        (dev / "name").write_text("nvme")
        self.device("k10temp", temp1_label="Tctl", temp1_input=48000)
        self.assertEqual(panel.cpu(), 48000)

    def test_cache_and_refresh(self):
        self.device("i915", temp1_input=45000)
        with patch.object(panel, "discover", wraps=panel.discover) as scan:
            self.assertEqual(panel.gpu(), 45000)
            self.assertEqual(panel.gpu(), 45000)
            self.assertEqual(scan.call_count, 1)
            panel.rescan_at = 0
            panel.gpu()
            self.assertEqual(scan.call_count, 2)

    def test_radeon(self):
        self.device("amdgpu", temp1_label="edge", temp1_input=44000,
                    temp2_label="junction", temp2_input=77000)
        self.assertEqual(panel.gpu(), 44000)

    def test_xe_unlabeled(self):
        self.device("xe", temp2_input=47000, temp3_input=78000)
        self.assertEqual(panel.gpu(), 47000)

    def test_xe_labeled(self):
        self.device("xe", temp2_input=47000, temp2_label="pkg",
                    temp3_input=78000, temp3_label="vram")
        self.assertEqual(panel.gpu(), 47000)

    def test_xe_vram_only(self):
        self.device("xe", temp2_input=78000, temp2_label="vram")
        self.assertIsNone(panel.gpu())

    def test_i915(self):
        self.device("i915", temp1_input=41000)
        self.assertEqual(panel.gpu(), 41000)

    def test_no_gpu(self):
        self.device("k10temp", temp1_label="Tctl", temp1_input=38800)
        self.device("xe", temp3_input=58000)
        self.device("amdgpu", temp1_input="bad")
        self.assertEqual(panel.cpu(), 38800)
        self.assertIsNone(panel.gpu())

    def test_nvidia_priority(self):
        self.device("amdgpu", temp1_input=39000)
        with patch.object(panel, "nvidia", return_value=42000):
            self.assertEqual(panel.gpu(), 42000)

    def test_pci_selection(self):
        panel.GPU = "pci:0000:03:00.0"
        self.device("amdgpu", temp1_input=59000)
        dev = self.device("amdgpu", temp1_input=44000)
        slot = self.root / "0000:03:00.0" / dev.name
        slot.parent.mkdir()
        dev.rename(slot)
        dev.symlink_to(slot)
        self.assertEqual(panel.gpu(), 44000)

    def test_no_fallback_if_pinned(self):
        panel.GPU = "nvidia:1"
        self.device("amdgpu", temp1_input=41000)
        self.assertIsNone(panel.gpu())

    def test_choice_validation(self):
        for valid in ("auto", "nvidia:0", "pci:0000:03:00.0", "none"):
            self.assertTrue(panel.valid_gpu(valid))
        for invalid in ("", "nvidia:-1", "pci:../../", "pci:0020:00:20.8"):
            self.assertFalse(panel.valid_gpu(invalid))


class NVML(unittest.TestCase):
    def setUp(self):
        def count(ptr):
            c.cast(ptr, c.POINTER(c.c_uint))[0] = 2
            return 0

        def handle(index, ptr):
            c.cast(ptr, c.POINTER(c.c_void_p))[0] = index + 10
            return 0

        def temperature(handle, kind, ptr):
            c.cast(ptr, c.POINTER(c.c_uint))[0] = 42
            return 0 if handle.value == 11 else 15

        swap = patch.multiple(panel, create=True, nv=object(), ready=False, GPU="auto",
                              init=Mock(return_value=0), shutdown=Mock(), gpu_source=None,
                              get_count=Mock(side_effect=count),
                              get_gpu=Mock(side_effect=handle),
                              get_temp=Mock(side_effect=temperature))
        swap.start()
        self.addCleanup(swap.stop)

    def test_second_card(self):
        self.assertEqual(panel.gpu(), 42000)
        self.assertEqual(panel.gpu_source, "nvidia:1")
        self.assertEqual(panel.get_gpu.call_count, 2)

    def test_recovery(self):
        panel.GPU = "nvidia:1"
        self.assertEqual(panel.gpu(), 42000)
        panel.get_count.side_effect = None
        panel.get_count.return_value = 15
        self.assertIsNone(panel.gpu())
        self.assertFalse(panel.ready)
        panel.shutdown.assert_called_once()
        panel.get_count.side_effect = lambda ptr: setattr(ptr._obj, "value", 2) or 0
        self.assertEqual(panel.gpu(), 42000)
        self.assertEqual(panel.init.call_count, 2)

    def test_init_failure(self):
        panel.init.return_value = 9
        self.assertIsNone(panel.nvidia())
        panel.get_gpu.assert_not_called()
        self.assertFalse(panel.ready)
