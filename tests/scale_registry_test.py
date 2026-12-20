"""Application registration and launch contracts; no real user configuration."""
import json
import os
import subprocess
import tempfile
from pathlib import Path
import runpy
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'x11'))
launch = runpy.run_path(str(ROOT / 'x11/app-scale.py'))
command = launch['command']


class LaunchTests(unittest.TestCase):
    def test_explain_does_not_start_a_program(self):
        with tempfile.TemporaryDirectory() as td:
            env = {'HOME': td, 'PATH': '/usr/bin:/bin'}
            for name, adapter in [('google-chrome', 'chromium-monitor'), ('flameshot', 'screenshot'),
                                  ('google-chrome-stable', 'chromium-monitor'), ('not-registered', None)]:
                out = subprocess.check_output([sys.executable, '-B', ROOT/'x11/app-scale.py',
                                               '--explain', name], env=env, text=True)
                plan = json.loads(out)
                self.assertEqual(plan['adapter'], adapter)
                self.assertEqual(plan['scale'], 1)
                self.assertEqual(plan['outputs'], [])
            self.assertEqual(list(Path(td).iterdir()), [])

    def test_overrides_win(self):
        with patch.dict(os.environ, {'DISPLAY': ':99', 'GDK_SCALE': '1'}, clear=True):
            argv, env = command('chatgpt', ['--incognito'], 2)
            self.assertEqual(argv, ['/usr/bin/chatgpt', '--incognito'])
            self.assertEqual(env['GDK_SCALE'], '1')
            self.assertNotIn('GTK3_MODULES', env)
        with patch.dict(os.environ, {'DISPLAY': ':99', 'QT_SCALE_FACTOR': '1.25'}, clear=True):
            _, env = command('vlc', [], 2)
            self.assertEqual(env['QT_SCALE_FACTOR'], '1.25')
            self.assertNotIn('QT_SCREEN_SCALE_FACTORS', env)


if __name__ == '__main__':
    unittest.main()
