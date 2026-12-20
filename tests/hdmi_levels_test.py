"""Exercise the HDMI gamma path without a physical mode change or an X server."""
import ctypes as C
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'x11'))
import hdmi_levels as levels


SCREEN = """HDMI-0 connected primary 3840x2160+1920+0 (0x1c0) normal
    Timestamp:  5500
    CRTC:   2
    EDID:
        00ffffffffffff005a633f9300000000
  3840x2160 (0x1c0) 593.410MHz *current
        h: width 3840
        v: height 2160 clock  59.94Hz
DP-2 connected 1920x1080+0+0 (0x1e0) normal
    CRTC:   0
"""


class Levels(unittest.TestCase):
    def test_target(self):
        self.assertEqual(levels.target(SCREEN), (2, 5500))
        for before, after in [('HDMI-0', 'DP-1'), ('5a633f93', '5a630000'),
                              ('59.94', '60.00'), ('*current', '+preferred'),
                              ('CRTC:   0', 'CRTC:   2'), ('connected', 'disconnected')]:
            with self.subTest(before=before):
                self.assertIsNone(levels.target(SCREEN.replace(before, after)))

    def test_neutral_monotone_and_reversible(self):
        for size in (256, 1024):
            original = levels.ramp(size, None)
            for percent in range(40, 101, 5):
                table = levels.ramp(size, percent)
                self.assertEqual(table, sorted(table))
                self.assertEqual(table[:size // 2 + 1], original[:size // 2 + 1])
                self.assertEqual(levels.calibrated_level(table), percent)
            self.assertEqual(table[-1], 237 * 257)
            self.assertGreater(table[-1] - table[-6], original[-1] - original[-6])
        self.assertTrue(levels.is_default(original))
        original[500] += 8
        self.assertFalse(levels.is_default(original))

    def test_apply_scroll_reset_and_guards(self):
        x, rr = Mock(), Mock()
        x.XOpenDisplay.return_value = 1
        x.XDefaultRootWindow.return_value = 11
        resources = levels.Resources(5500, 0, 3, (C.c_ulong * 3)(27, 29, 51))
        rr.XRRGetScreenResourcesCurrent.return_value = C.pointer(resources)
        linear = levels.ramp(1024, None)
        g = levels.Gamma(1024, *((C.c_ushort * 1024)(*linear) for _ in range(3)))
        rr.XRRGetCrtcGamma.return_value = C.pointer(g)
        with (patch.object(C, 'CDLL', side_effect=lambda lib: x if 'X11' in lib else rr),
              patch.object(levels.subprocess, 'check_output', return_value=SCREEN),
              patch.object(levels, 'limited_420', return_value=True) as limited):
            self.assertTrue(levels.run('apply'))
            self.assertEqual(rr.XRRSetCrtcGamma.call_args.args[1].value, 51)
            self.assertTrue(levels.run('apply'))
            self.assertEqual(rr.XRRSetCrtcGamma.call_count, 1)
            for action, pct in [('down', 95), ('apply', 95), ('up', 100), ('up', 100)]:
                self.assertTrue(levels.run(action))
                for channel in (g.red, g.green, g.blue):
                    self.assertEqual(channel[:1024], levels.ramp(1024, pct))
            limited.return_value = False
            self.assertTrue(levels.run('apply'))
            self.assertEqual(g.red[:1024], linear)
            self.assertFalse(levels.run('apply'))
            limited.return_value = True
            g.blue[700] -= 40
            self.assertFalse(levels.run('apply'))
            self.assertFalse(levels.run('reset'))
            self.assertEqual(g.blue[700], linear[700] - 40)
            resources.timestamp += 1
            with self.assertRaises(RuntimeError):
                levels.run('apply')


if __name__ == '__main__':
    unittest.main()
