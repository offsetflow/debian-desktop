"""No session bus or live audio server. Use real GVariants for Dunst replies."""
import os
from pathlib import Path
import runpy
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1] / 'polybar'
popup = runpy.run_path(str(ROOT / 'notification-center.py'), run_name='notification_center_test')
History = popup['History']
Center = popup['NotificationCenter']
GLib = popup['GLib']
Volume = runpy.run_path(str(ROOT / 'widgets/volume.py'))['Volume']


class Notifications(unittest.TestCase):
    def setUp(self):
        self.update = Mock()
        self.dismiss = Mock()
        self.bus = Mock()
        self.bus.call_finish.side_effect = lambda reply: reply
        gio = Mock(wraps=popup['Gio'])
        gio.bus_get.return_value = None
        gio.bus_get_finish.return_value = self.bus
        with patch.dict(History.__init__.__globals__, Gio=gio), patch.dict(os.environ, DUNSTCTL_BIN=''):
            self.store = History(self.update, self.dismiss, archive=True)
            self.store.connected(None, None)

    def reply(self, method, response, signature=None):
        call = self.bus.call.call_args.args
        self.assertEqual(call[3], method)
        if signature:
            self.assertEqual(call[4].get_type_string(), signature)
        self.bus.call.reset_mock()
        call[-2](self.bus, response, call[-1])

    def count(self, n):
        self.reply('Get', GLib.Variant('(v)', (GLib.Variant('u', n),)), '(ss)')

    def history(self):
        self.reply('NotificationListHistory', GLib.Variant('(aa{sv})', ([{
            'id': GLib.Variant('u', 31),
            'summary': GLib.Variant('s', '<b>Test</b>'),
            'timestamp': GLib.Variant('x', 42),
        }],)))

    def test_archive_serialization_and_redisplay(self):
        self.count(1)
        self.reply('NotificationCloseLast', GLib.Variant('()', ()))
        self.count(0)
        self.store.request()
        self.assertEqual(self.bus.call.call_count, 1)
        self.history()
        self.assertEqual(self.update.call_args.args[0][0].summary, 'Test')
        self.store.request('history-rm', 31)
        self.store.request('history-clear')
        self.assertEqual(self.bus.call.call_count, 1)
        self.reply('NotificationRemoveFromHistory', GLib.Variant('()', ()), '(u)')
        self.reply('NotificationClearHistory', GLib.Variant('()', ()))
        self.history()
        self.store.request('history-pop', 31)
        self.reply('NotificationPopHistory', GLib.Variant('()', ()), '(u)')
        self.dismiss.assert_called_once_with()
        self.bus.call.assert_not_called()

    def test_destroy_cancels_queued_refresh(self):
        self.count(0)
        self.store.cancel.cancel()
        self.history()
        self.update.assert_not_called()

    def test_redraw_only_visible_changes_or_elapsed_time(self):
        items = popup['demo_notifications']()
        state = SimpleNamespace(area=Mock(), notifications=items, offset=0, load_error='')
        state.display_state = lambda: Center.display_state(state)
        with patch.dict(Center.display_state.__globals__, relative_time=lambda _: 'now'):
            state.last_drawn = state.display_state()
            Center.update_history(state, items, '')
            state.area.queue_draw.assert_not_called()
        with patch.dict(Center.display_state.__globals__, relative_time=lambda _: 'later'):
            Center.update_history(state, items, '')
            state.area.queue_draw.assert_called_once_with()


class Sound(unittest.TestCase):
    def test_shared_debounce_dedup_and_recovery(self):
        published = []
        pulse, loop, gio = Mock(), Mock(), Mock()
        with patch.dict(Volume.__init__.__globals__, Pulse=pulse, GLib=loop, Gio=gio):
            gio.SubprocessFlags.STDOUT_PIPE = 1
            gio.SubprocessFlags.STDERR_SILENCE = 2
            v = Volume(published.append)
            pulse.return_value.connect.assert_called_once_with()
            v.changed()
            v.changed()
            loop.timeout_add.assert_called_once()
            v.read()
            v.changed()
            proc = gio.Subprocess.new.return_value
            proc.communicate_utf8_finish.return_value = True, '  61%\n', None
            v.received(proc, None)
            self.assertEqual(loop.timeout_add.call_count, 2)
            v.read()
            v.received(proc, None)
            self.assertEqual(published, ['  61%'])
            v.failed()
            v.failed()
            loop.timeout_add_seconds.assert_called_once_with(5, v.connect)
            v.close()
            pulse.return_value.close.assert_called_once_with()
            proc.communicate_utf8_finish.return_value = True, '  muted\n', None
            v.received(proc, None)
            self.assertEqual(published, ['  61%'])


if __name__ == '__main__':
    unittest.main()
