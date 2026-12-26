"""Match the original, device-tested curves. No live display or physical writes."""
from pathlib import Path
import subprocess
import tempfile
import unittest


def ramp(size, percent):
    """The tested curve at 100%. Keep the neutral midpoint fixed when dimming."""
    values = []
    for i in range(size):
        raw = i * 65535 // (size - 1)
        if percent is None:  # Restore the original linear NVIDIA ramp.
            values.append(raw)
            continue
        x = raw / 257
        t = min(1, max(0, (x - 150) / 64))
        # Ease into the correction, then increase contrast in the lightest fills.
        y = x - 24 * t * t * (3 - 2 * t) + 0.25 * max(0, x - 231)
        if y > 128:
            y = 128 + (y - 128) * (percent / 100)
        values.append(round(y * 257))
    return values


class Levels(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.test = Path(tmp.name)/'test'
        subprocess.run(['cc', '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror',
                        str(Path(__file__).with_suffix('.c')), '-o', cls.test,
                        '-lXrandr', '-lXNVCtrl', '-lXext', '-lX11', '-lm'], check=True)

    def test_hardware_guards_and_mock_gamma_writes(self):
        output = subprocess.check_output([self.test], text=True)
        self.assertEqual(output.splitlines(), ['☀ 95%', '☀ 95%'])

    def test_direct_rgb_round_trip_and_guards(self):
        levels = [100, 100, *range(95, 39, -5), 40, *range(45, 101, 5), 95]
        output = subprocess.check_output([self.test, 'rgb'], text=True)
        self.assertEqual(output.splitlines(), [f'☀ {n}%' for n in levels] * 2)

    def test_every_supported_percentage_matches_original(self):
        for size in (256, 1024):
            for percent in [0, *range(40, 101)]:
                with self.subTest(size=size, percent=percent):
                    data = subprocess.check_output([self.test, str(size), str(percent)])
                    self.assertEqual(list(map(int, data.split())), ramp(size, percent or None))


if __name__ == '__main__':
    unittest.main()
