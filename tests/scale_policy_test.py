"""Geometry rules do not depend on a running X server."""
from pathlib import Path
import subprocess
import tempfile
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'x11'))
from scale_policy import Display, Output, output_scale


class PolicyTests(unittest.TestCase):
    def test_physical_pixels_and_qt_names(self):
        left = Output('HDMI-0', 1920, 1080, 2)
        right = Output('DP-2', 1920, 1080, 1)
        layout = Display((left, right), left)
        self.assertEqual(layout.scale, 2)
        self.assertEqual(layout.qt_factors(), 'HDMI-0=2;DP-2=1')
        self.assertEqual(Display((right, left), right).scale, 1)
        for w, h, factor in [(2160, 3840, 2), (4096, 2160, 2), (5120, 2880, 2),
                             (3840, 1080, 1), (3440, 1440, 1), (3840, 2100, 1)]:
            self.assertEqual(output_scale(w, h), factor, (w, h))

    def test_compiled_policy_matches_launcher(self):
        policy = Path(__file__).resolve().parents[1] / 'x11/scale_policy.py'
        header = subprocess.check_output([sys.executable, '-B', policy, '--header'], text=True)
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d/'desktop-scale.h').write_text(header)
            source = """#include "desktop-scale.h"
#include <stdio.h>
int main(void) {
    int w, h;
    while (scanf("%d%d", &w, &h) == 2) printf("%d ", desktop_output_scale(w,h));
}
"""
            subprocess.run(['cc', '-std=c11', '-x', 'c', '-', '-o', 'policy'],
                           cwd=d, input=source, text=True, check=True)
            cases = [(w, h) for w in (1440, 2160, 3839, 3840, 5120) for h in
                     (1080, 2100, 2159, 2160, 3840, 4096)]
            out = subprocess.check_output([d/'policy'], text=True,
                                          input=' '.join(f'{w} {h}' for w, h in cases))
            self.assertEqual(list(map(int, out.split())), [output_scale(*case) for case in cases])

    def test_fallback(self):
        self.assertEqual(Display().scale, 1)
        self.assertIsNone(Display().qt_factors())
        normal = Output('dp', 1920, 1080)
        for name in ('', None, 'dp', 'HDMI;A', 'HDMI=B'):
            self.assertIsNone(Display((normal, Output(name, 3840, 2160))).qt_factors())
        self.assertIsNone(Display((normal, Output('hdmi', 2560, 1440))).qt_factors())


if __name__ == '__main__':
    unittest.main()
