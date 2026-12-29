"""No GTK, desktop or session bus. Drive the real async callbacks and GVariants."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

from gi.repository import Gio, GLib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'polybar/widgets'))
import notification_history as history


class Notifications(unittest.TestCase):
    def setUp(self):
        self.update = Mock()
        self.dismiss = Mock()
        self.bus = Mock()
        self.bus.call_finish.side_effect = lambda reply: reply
        self.gio = Mock(spec=Gio)
        self.gio.bus_get.return_value = None
        self.gio.bus_get_finish.return_value = self.bus
        self.gio.dbus_error_quark = Gio.dbus_error_quark
        self.gio.Cancellable = Gio.Cancellable
        self.gio.BusType = Gio.BusType
        self.gio.DBusCallFlags = Gio.DBusCallFlags
        self.gio.DBusError = Gio.DBusError
        self.gio.SubprocessFlags = Gio.SubprocessFlags
        self.enterContext(patch.object(history, 'Gio', self.gio))
        self.enterContext(patch.dict(os.environ, DUNSTCTL_BIN=''))
        self.timer = self.enterContext(patch.object(GLib, 'timeout_add_seconds', return_value=23))
        self.remove = self.enterContext(patch.object(GLib, 'source_remove'))
        self.store = history.History(self.update, self.dismiss, archive=True)
        self.addCleanup(self.store.close)
        connected = self.gio.bus_get.call_args.args[-1]
        connected(None, None)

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
        self.store.refresh()
        self.assertEqual(self.bus.call.call_count, 1)
        self.history()
        self.assertEqual(self.update.call_args.args[0][0].summary, 'Test')
        self.store.remove(31)
        self.store.clear()
        self.assertEqual(self.bus.call.call_count, 1)
        self.reply('NotificationRemoveFromHistory', GLib.Variant('()', ()), '(u)')
        self.reply('NotificationClearHistory', GLib.Variant('()', ()))
        self.history()
        self.store.redisplay(31)
        self.reply('NotificationPopHistory', GLib.Variant('()', ()), '(u)')
        self.dismiss.assert_called_once_with()
        self.bus.call.assert_not_called()

    def test_destroy_cancels_queued_refresh(self):
        self.count(0)
        self.store.close()
        self.history()
        self.update.assert_not_called()

    def test_refresh_coalesces_and_close_cancels_timer_and_queued_changes(self):
        self.timer.assert_called_once()
        seconds, poll = self.timer.call_args.args
        self.assertEqual(seconds, 2)
        self.count(0)
        self.assertTrue(poll())
        self.assertEqual(self.bus.call.call_count, 1)
        self.history()
        self.assertTrue(poll())
        self.store.remove(31)
        self.store.clear()
        self.store.close()
        self.store.close()
        self.remove.assert_called_once_with(23)
        self.assertFalse(poll())
        self.history()
        self.store.refresh()
        self.bus.call.assert_not_called()
        self.update.assert_called_once()
        self.dismiss.assert_not_called()

    def test_late_unsupported_method_cannot_remove_a_notification_after_close(self):
        self.count(0)
        self.history()
        self.store.remove(31)
        self.store.close()
        self.bus.call_finish.side_effect = GLib.Error.new_literal(
            Gio.dbus_error_quark(), "unsupported", Gio.DBusError.UNKNOWN_METHOD)
        self.reply("NotificationRemoveFromHistory", None, "(u)")
        self.gio.Subprocess.new.assert_not_called()

    def test_unsupported_method_falls_back_but_timeout_does_not_repeat_a_write(self):
        self.count(0)
        self.history()
        self.store.remove(31)
        self.bus.call_finish.side_effect = GLib.Error.new_literal(
            Gio.dbus_error_quark(), "timeout", Gio.DBusError.TIMEOUT)
        self.reply("NotificationRemoveFromHistory", None, "(u)")
        self.gio.Subprocess.new.assert_not_called()
        self.bus.call_finish.side_effect = GLib.Error.new_literal(
            Gio.dbus_error_quark(), "unsupported", Gio.DBusError.UNKNOWN_METHOD)
        self.reply("NotificationListHistory", None)
        proc = self.gio.Subprocess.new
        self.assertEqual(proc.call_args.args[0], ["timeout", "2", "/usr/bin/dunstctl", "history"])
        proc.return_value.communicate_utf8_finish.return_value = True, '{"data":[[{"id":12}]]}', ''
        _, _, done, action = proc.return_value.communicate_utf8_async.call_args.args
        done(proc.return_value, None, action)
        self.assertEqual(self.update.call_args.args[0][0].notification_id, 12)


if __name__ == '__main__':
    unittest.main()
