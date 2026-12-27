"""Exercise hub lists with fake app metadata, Dunst and radio commands only."""
from collections import deque
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'polybar/widgets'))
with patch.dict(sys.modules, {'gi.repository': Mock()}):
    import hub_lists as hub


class ListsTest(unittest.TestCase):
    def setUp(self):
        self.jobs = deque()
        self.notify, self.dismiss = Mock(), Mock()
        self.lists = hub.Lists(Mock(), self.notify, self.dismiss)
        self.run, self.gio, self.glib = Mock(), Mock(), Mock()
        self.gio.SubprocessFlags = SimpleNamespace(STDOUT_SILENCE=1, STDERR_SILENCE=2)
        self.tools = {'st', 'nmtui', 'bluetoothctl'}
        self.history = Mock()
        module = {'History': self.history, 'relative_time': lambda t: '刚刚'}
        for name, value in [('run', self.run), ('Gio', self.gio), ('GLib', self.glib),
                            ('which', self.tools.__contains__),
                            ('history_module', lambda: module),
                            ('background', lambda work, done: self.jobs.append(lambda: done(work())))]:
            stub = patch.object(hub, name, value)
            stub.start()
            self.addCleanup(stub.stop)

    def drain(self):
        while self.jobs:
            self.jobs.popleft()()

    def test_search_before_loaded_alias_and_desktop_launch(self):
        app, hidden = Mock(), Mock()
        hidden.should_show.return_value = False
        app.get_name.return_value = app.get_display_name.return_value = 'File Manager'
        app.get_executable.return_value = '/usr/bin/thunar'
        app.get_id.return_value = 'thunar.desktop'
        self.tools.add('thunar')
        self.gio.AppInfo.get_all.return_value = [hidden, app]
        self.lists.show('search')
        self.lists.filter('文件')
        self.gio.AppInfo.get_all.assert_not_called()
        self.drain()
        self.assertEqual([r.title for r in self.lists.items], ['File Manager'])
        for query in ('THUNAR', ' file MAN '):
            self.lists.filter(query)
            self.assertEqual([r.detail for r in self.lists.items], ['thunar'])
        self.lists.activate(0)
        self.drain()
        context = self.gio.AppLaunchContext.new.return_value
        app.launch.assert_not_called()
        app.launch_uris_as_manager_with_fds.assert_called_once()
        args = app.launch_uris_as_manager_with_fds.call_args.args
        self.assertEqual(args[:7], ([], context, self.glib.SpawnFlags.SEARCH_PATH,
                                    None, None, None, None))
        self.assertEqual(len(set(args[7:])), 1)
        self.assertGreater(args[7], 2)
        self.assertIn(call('GDK_SCALE'), context.unsetenv.call_args_list)
        self.dismiss.assert_called_once()

    def test_desktop_fds_point_to_devnull_and_failure_keeps_launcher_open(self):
        def failed(*args):
            for fd in args[-3:]:
                self.assertTrue(os.path.samestat(os.fstat(fd), os.stat(os.devnull)))
            return False

        app = Mock()
        app.launch_uris_as_manager_with_fds.side_effect = failed
        self.lists.show('search')
        self.lists.items = [hub.Row('App', '', 'app', target=app)]
        self.jobs.clear()
        self.lists.activate(0)
        self.drain()
        self.dismiss.assert_not_called()
        self.notify.assert_called_once_with('无法打开应用')

    def test_only_installed_fallback_not_arbitrary_input(self):
        self.gio.AppInfo.get_all.return_value = []
        self.lists.show('search')
        self.drain()
        self.lists.filter('st; id')
        self.assertFalse(self.lists.items)
        self.assertTrue(self.lists.message)
        self.lists.activate(0)
        self.lists.filter('终端')
        self.lists.activate(-1)
        self.lists.activate(0)
        self.drain()
        self.gio.SubprocessLauncher.new.assert_called_once_with(3)
        self.gio.SubprocessLauncher.new.return_value.spawnv.assert_called_once_with(('st',))
        self.run.assert_not_called()

    def test_history_explicit_single_removal_and_cancel(self):
        self.lists.show('notes')
        self.history.assert_called_once_with(self.lists.notes, self.dismiss)
        notes = [SimpleNamespace(summary='Note', body='正文', timestamp=1,
                                 appname='Mail', notification_id=n) for n in [11, 25]]
        self.lists.notes(notes, '')
        self.assertIn('正文', self.lists.items[0].detail)
        self.lists.activate(1)
        self.lists.remove(-1)
        store = self.history.return_value
        store.request.assert_not_called()
        self.lists.remove(1)
        store.request.assert_called_once_with('history-rm', 25)
        self.lists.hide()
        store.cancel.cancel.assert_called_once()
        self.lists.notes(notes, '')
        self.assertFalse(self.lists.items)

    def test_visible_history_refreshes_only_changed_rows_and_stops_on_hide(self):
        self.lists.show('notes')
        self.glib.timeout_add_seconds.assert_called_once_with(2, self.lists.refresh_history)
        callback = self.glib.timeout_add_seconds.call_args.args[1]
        self.lists.notes([], '')
        self.lists.changed.reset_mock()
        self.assertTrue(callback())
        self.history.return_value.request.assert_called_once_with()
        self.lists.notes([], '')
        self.lists.changed.assert_not_called()
        new = SimpleNamespace(summary='Update', body='Done', appname='Mail',
                              timestamp=1, notification_id=3)
        self.lists.notes([new], '')
        self.lists.notes([new], '')
        self.lists.changed.assert_called_once_with()
        self.lists.show('search')
        self.glib.source_remove.assert_called_once_with(self.glib.timeout_add_seconds.return_value)
        self.assertFalse(callback())
        self.history.return_value.request.assert_called_once_with()

    def test_wifi_read_then_connect_only_by_saved_uuid(self):
        uuid = '12345678-1111-2222-3333-000000000000'
        data = (f'{uuid}:802-11-wireless::Home\\: $(cmd)\n'
                '11111111-1111-1111-1111-111111111111:wifi:wlan0:Office\n'
                f'{uuid}:ethernet:eth0:Ethernet\ninvalid:wifi::Bad')
        self.run.side_effect = [data, '', data]
        self.lists.show('wifi', True)
        self.drain()
        self.assertEqual([r.title for r in self.lists.items[:2]], ['Office', 'Home: $(cmd)'])
        self.assertEqual(len(self.lists.items), 3)
        self.lists.activate(0)
        self.run.assert_called_once_with('nmcli', '-t', '-f', 'UUID,TYPE,DEVICE,NAME',
                                         'connection', 'show')
        self.lists.activate(1)
        self.lists.activate(1)
        self.drain()
        self.assertEqual(self.run.call_args_list[1], call(
            'nmcli', '--wait', '8', 'connection', 'up', 'uuid', uuid, timeout=10))
        self.assertEqual(self.run.call_count, 3)

    def test_bluetooth_fails_without_retrying_or_pairing(self):
        address = 'AA:BB:CC:DD:EE:FF'
        active = 'Device 00:11:22:33:44:55 Mouse'
        data = f'Device {address} Keyboard\n{active}\nDevice bogus Speaker'
        self.run.side_effect = [data, active, None, '', '']
        self.lists.show('bluetooth', True)
        self.drain()
        self.assertTrue(self.lists.items[0].active)
        self.assertEqual(self.lists.items[1].title, 'Keyboard')
        self.assertEqual(self.run.call_args_list, [
            call('bluetoothctl', 'devices', 'Paired'),
            call('bluetoothctl', 'devices', 'Connected')])
        self.lists.activate(1)
        self.drain()
        self.assertEqual(self.run.call_args_list[2], call(
            'bluetoothctl', '--timeout', '8', 'connect', address, timeout=10))
        self.assertIn('失败', self.notify.call_args.args[0])
        self.assertEqual(self.run.call_count, 4)
        self.assertEqual(len(self.lists.items), 1)
        self.lists.activate(0)
        self.drain()
        self.gio.SubprocessLauncher.new.return_value.spawnv.assert_called_once_with(
            ('st', '-e', 'bluetoothctl'))

    def test_radios_refuse_connections_and_discard_pre_toggle_queries(self):
        for page in ('wifi', 'bluetooth'):
            with self.subTest(page=page):
                self.run.reset_mock()
                self.lists.show(page)
                self.lists.set_radio(page, False)
                self.lists.activate(0)
                self.drain()
                self.run.assert_not_called()
                self.assertIn('已关闭', self.lists.message)
                stale = hub.Row('Old', '', page, target=('unexpected',))
                current = hub.Row('New', '', page, target=('unexpected',))
                with patch.object(hub, 'connections', side_effect=[([current], ''), ([stale], '')]):
                    self.lists.set_radio(page, True)
                    self.lists.set_radio(page, True)
                    self.assertEqual(len(self.jobs), 1)
                    self.lists.set_radio(page, False)
                    self.lists.set_radio(page, True)
                    self.jobs.pop()()  # New session finishes first.
                    self.drain()
                self.assertEqual(self.lists.items, [current])
                self.lists.set_radio(page, False)
                self.lists.activate(0)
                self.drain()
                self.assertFalse(self.lists.items)
                self.run.assert_not_called()

    def test_toggle_during_connection_does_not_restore_old_state(self):
        row = hub.Row('Entry', '', 'wifi', target=('connect',))
        with patch.object(hub, 'connections', return_value=([row], '')) as load:
            self.lists.show('wifi', True)
            self.drain()
            self.lists.activate(0)
            self.lists.set_radio('wifi', False)
            self.drain()
            self.assertFalse(self.lists.items)
            self.assertIn('已关闭', self.lists.message)
            load.assert_called_once_with('wifi')

    def test_page_switch_discards_old_results_and_handles_missing_tools(self):
        self.run.return_value = None
        self.tools.clear()
        self.lists.show('wifi', True)
        self.lists.show('notes')
        self.drain()
        self.assertFalse(self.lists.items)
        self.lists.show('wifi', True)
        self.drain()
        self.assertFalse(self.lists.items)
        self.assertIn('无法读取', self.lists.message)
        self.dismiss.assert_not_called()


if __name__ == '__main__':
    unittest.main()
