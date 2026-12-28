"""Exercise the actual launcher scripts without an X server or a session bus."""
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest


BAR = Path(__file__).resolve().parents[1]/'polybar'


class PopupStart(unittest.TestCase):
    def test_single_interpreter_and_missing_bindings(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Simulate an older installation without GTK. Never start the
            # user's calendar, even when gsimplecal is installed.
            (root/'gi.py').write_text('raise ImportError("no GTK in fixture")\n')
            for name, command in (
                ('python-probe', 'echo "$1" >>"$XDG_RUNTIME_DIR/calls"\nexec /usr/bin/python3 "$@"'),
                ('gsimplecal', 'echo fallback >"$XDG_RUNTIME_DIR/calendar"'),
            ):
                path = root/name
                path.write_text('#!/bin/sh\n' + command + '\n')
                path.chmod(0o700)
            env = dict(os.environ, XDG_RUNTIME_DIR=tmp, PYTHONPATH=tmp,
                       PYTHON_BIN=str(root/'python-probe'), PATH=tmp+':'+os.environ['PATH'])
            calls = root/'calls'
            for popup, marker, text in (
                ('calendar-popup', root/'calendar', 'fallback'),
                ('notification-center', root/f'dwm-lumen-notification-center-{os.getuid()}.log',
                 'python3-gi'),
            ):
                calls.write_text('')
                subprocess.run([BAR/(popup+'.sh'), 'toggle'], env=env, check=True, timeout=4)
                deadline = time.monotonic()+3
                while not (marker.exists() and text in marker.read_text()):
                    self.assertLess(time.monotonic(), deadline, popup)
                    time.sleep(.02)
                self.assertEqual(calls.read_text().splitlines(), ['-B'])


if __name__ == '__main__':
    unittest.main()
