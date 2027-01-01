"""Unit checks for the guards around real process replacement."""
from pathlib import Path
import os
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import reload


class Reload(unittest.TestCase):
    def test_groups_and_protocol_compatibility(self):
        def fixture(dwm='v1', protocol='abc', **files):
            return dict(versions=dict(protocol=protocol), artifacts={'bin/dwm': dwm, **files})

        old = fixture()
        self.assertTrue(reload.compatible(old, fixture(dwm='v2')))
        self.assertFalse(reload.compatible(old, fixture(protocol='other')))
        self.assertFalse(reload.compatible(old, fixture(dwm='v2', protocol=None)))
        self.assertTrue(reload.compatible(old, fixture(protocol=None)))
        for changed, expected in [
                ('bin/dwm', set()), ('bin/st', set()),
                ('share/debian-desktop/polybar/widgets/details.py', {'panel'}),
                ('share/debian-desktop/x11/display-events.py', {'panel'}),
                ('lib/debian-desktop/desktop-randr', {'panel'}),
                ('share/debian-desktop/picom/picom.conf', {'lumen'}),
                ('share/debian-desktop/picom/chatgpt.glsl', {'lumen'}),
                ('bin/lumen-dwm-compositor', {'lumen'})]:
            new = fixture(**{changed: 'edited'})
            self.assertEqual({g for g in reload.GROUPS if reload.changed(old, new, g)}, expected)

    def test_default_is_preview(self):
        with patch.dict(os.environ, DESKTOP_RELOAD_APPLY='', DESKTOP_RELOAD_COMPONENT=''), \
                patch.object(reload, 'reload_session') as action, patch.object(reload.release, 'exclusive') as lock:
            reload.main()
            action.assert_called_once_with('auto', False)
            lock.assert_not_called()
            os.environ['DESKTOP_RELOAD_APPLY'] = 'yes'
            with self.assertRaises(ValueError):
                reload.main()
            action.assert_called_once()

    def test_inactive_and_locked_sessions_stop_before_any_signal(self):
        env = {'XDG_SESSION_ID': '1', 'DISPLAY': ':0'}
        with patch.object(reload.doctor, 'query') as query, \
                patch.object(reload.subprocess, 'run') as scan:
            for flags in ('Active=no\nLockedHint=no', 'Active=yes\nLockedHint=yes', ''):
                query.return_value = flags
                with self.assertRaises(RuntimeError):
                    reload.unlocked(env)
            scan.assert_not_called()
            query.return_value = 'Active=yes\nLockedHint=no'
            scan.return_value = subprocess.CompletedProcess([], 0, stdout='123\n')
            with patch.object(reload, 'environment', return_value={'DISPLAY': ':1'}):
                reload.unlocked(env)
            with patch.object(reload, 'environment', return_value={'DISPLAY': ':0.0'}):
                with self.assertRaisesRegex(RuntimeError, '锁屏'):
                    reload.unlocked(env)
        task = Mock()
        with patch.object(reload, 'unlocked', side_effect=RuntimeError('locked')):
            with self.assertRaisesRegex(RuntimeError, 'locked'):
                reload.switch([task], Path('/target'), env)
            task.stop.assert_not_called()
            task.launch.assert_not_called()

    def test_partial_stop_restores_only_stopped_processes(self):
        watcher, bar, lumen = Mock(), Mock(), Mock()
        bar.stop.side_effect = RuntimeError('changed')
        with patch.object(reload, 'unlocked'), patch.object(reload, 'ready') as ready:
            with self.assertRaisesRegex(RuntimeError, '已恢复'):
                reload.switch([watcher, bar, lumen], Path('/new'), {})
        watcher.launch.assert_called_once_with(watcher.prefix)
        bar.launch.assert_not_called()
        lumen.stop.assert_not_called()
        ready.assert_called_once_with([watcher, bar, lumen], {watcher: watcher.launch.return_value}, None, {})


if __name__ == '__main__':
    unittest.main()
