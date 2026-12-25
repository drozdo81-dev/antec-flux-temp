import unittest
from unittest.mock import patch

with patch("ctypes.CDLL"):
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

    def test_refresh(self):
        with patch.object(panel, "start", return_value=0), \
             patch.object(panel, "connect", return_value=1), \
             patch.object(panel, "cpu", return_value=31000), \
             patch.object(panel, "gpu", return_value=42000), \
             patch.object(panel, "write") as send, \
             patch.object(panel.signal, "signal"), \
             patch.object(panel.time, "sleep", side_effect=[None]*3+[KeyboardInterrupt]):
            panel.run()
        self.assertEqual(send.call_count, 5)
        for call in send.call_args_list[:4]:
            self.assertEqual(call.args, (1, panel.frame(31000, 42000)))
        self.assertEqual(send.call_args.args, (1, panel.frame(None, None)))


class Sensors(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for key, value in (("nv", None), ("HWMON", self.root)):
            swap = patch.object(panel, key, value)
            swap.start()
            self.addCleanup(swap.stop)

    def device(self, driver, **channels):
        dev = self.root / ("hwmon" + str(len(list(self.root.iterdir()))))
        dev.mkdir()
        (dev / "name").write_text(driver)
        for key, value in channels.items():
            (dev / key).write_text(str(value))

    def test_intel_cpu(self):
        self.device("coretemp", temp1_label="Package id 0", temp1_input=49000,
                    temp2_label="Core 0", temp2_input=51000)
        self.assertEqual(panel.cpu(), 49000)

    def test_core_fallback(self):
        self.device("coretemp", temp1_label="Core 0", temp1_input=44500)
        self.assertEqual(panel.cpu(), 44500)

    def test_radeon(self):
        self.device("amdgpu", temp1_label="edge", temp1_input=44000,
                    temp2_label="junction", temp2_input=77000)
        self.assertEqual(panel.gpu(), 44000)

    def test_xe(self):
        self.device("xe", temp2_input=47000, temp3_input=78000)
        self.assertEqual(panel.gpu(), 47000)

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
