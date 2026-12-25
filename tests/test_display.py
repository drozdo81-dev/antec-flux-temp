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
