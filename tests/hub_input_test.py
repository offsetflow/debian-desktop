"""Drive registered GTK callbacks with synthetic events. No grabs or real input."""
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'polybar/widgets'))
from hub_input import Gdk, Keyboard, M, Wheel


class KeysTest(unittest.TestCase):
    def setUp(self):
        self.window = Mock(page='home')
        self.window.get_visible.return_value = True
        with patch('hub_input.Gtk.IMMulticontext') as im, patch('hub_input.keycode', lambda key: key):
            self.keys = Keyboard(self.window, lambda code: True)
            self.im = im.return_value
        self.im.filter_keypress.return_value = False
        self.events = {args[0]: args[1] for args, _ in self.window.connect.call_args_list}
        self.signals = {args[0]: args[1:] for args, _ in self.im.connect.call_args_list}

    def send(self, key, state=0, release=False):
        event = SimpleNamespace(keyval=key, hardware_keycode=key, state=state)
        callback = self.events['key-release-event' if release else 'key-press-event']
        self.assertTrue(callback(self.window, event))

    def emit(self, name, *args):
        callback, user_data = self.signals[name]
        callback(self.im, *args, user_data)

    def test_hold_switch_and_dismiss_only_on_release(self):
        self.keys.shortcut(self.window, Gdk.KEY_space)
        self.keys.shortcut(self.window, Gdk.KEY_space)
        self.window.toggle.assert_called_once_with('home')
        self.send(Gdk.KEY_space, M.MOD4_MASK)
        self.send(Gdk.KEY_space, release=True)
        self.window.dismiss.assert_not_called()
        self.send(Gdk.KEY_y, M.MOD4_MASK)
        self.window.page = 'walls'
        self.send(Gdk.KEY_y, M.MOD4_MASK)
        self.send(Gdk.KEY_y, release=True)
        self.window.visit.assert_called_once_with('walls')
        self.window.dismiss.assert_not_called()
        for _ in range(4):
            self.send(Gdk.KEY_y, M.SUPER_MASK)
        self.window.dismiss.assert_not_called()
        self.send(Gdk.KEY_y, release=True)
        self.window.dismiss.assert_called_once()
        self.window.navigate.assert_not_called()

    def test_search_candidate_gets_enter_first_and_cannot_commit_after_blur(self):
        self.window.page = 'search'
        self.keys.focus(self.window, 2.25)
        rect = self.im.set_cursor_location.call_args.args[0]
        self.assertEqual((rect.x, rect.y), (round(130*2.25), round(98*2.25)))
        self.im.get_preedit_string.return_value = ('zhong', None, 5)
        self.emit('preedit-changed')
        self.assertEqual(self.keys.text, 'zhong')
        self.window.search.assert_not_called()
        self.im.filter_keypress.return_value = True
        self.send(Gdk.KEY_Return)
        self.window.navigate.assert_not_called()
        self.im.get_preedit_string.return_value = ('', None, 0)
        self.emit('preedit-changed')
        self.emit('commit', '中')
        self.assertEqual(self.keys.text, '中')
        self.im.filter_keypress.return_value = False
        self.send(Gdk.KEY_Return)
        self.window.navigate.assert_called_once_with(Gdk.KEY_Return)
        self.im.reset.side_effect = lambda: self.emit('commit', '迟')
        self.keys.blur()
        self.emit('commit', '晚')
        self.window.search.assert_called_once_with('中')
        self.assertEqual(self.keys.text, '')

    def test_lock_and_shortcuts_precede_ime_and_reset_releases_pending_close(self):
        self.window.page = 'search'
        self.keys.focus(self.window, 1.25)
        self.im.filter_keypress.return_value = True
        self.send(Gdk.KEY_space, M.MOD4_MASK)
        self.send(Gdk.KEY_L, M.MOD1_MASK | M.SHIFT_MASK)
        self.window.lock_screen.assert_called_once()
        self.keys.reset()
        self.send(Gdk.KEY_space, release=True)
        self.window.dismiss.assert_not_called()
        self.im.filter_keypress.assert_not_called()

    def test_unhandled_printable_input_backspace_clear_and_limit(self):
        self.window.page = 'search'
        self.keys.focus(self.window, 1.25)
        self.send(Gdk.KEY_A)
        self.emit('commit', '应用')
        self.send(Gdk.KEY_BackSpace)
        self.assertEqual(self.keys.text, 'A应')
        self.send(Gdk.KEY_u, M.CONTROL_MASK)
        self.assertEqual(self.keys.text, '')
        self.emit('commit', '中'*130)
        self.window.search.assert_called_with('中'*100)


class WheelTest(unittest.TestCase):
    def test_fractional_scroll_is_local_to_one_target_and_expires(self):
        wheel = Wheel()
        event = SimpleNamespace(direction=Gdk.ScrollDirection.SMOOTH,
                                get_scroll_deltas=lambda: (True, 0, .6))
        with patch('hub_input.time.monotonic', side_effect=[1., 1.1, 1.5, 1.6]):
            self.assertEqual(wheel.step(event, 'audio', False), 0)
            self.assertEqual(wheel.step(event, 'brightness', False), 0)
            self.assertEqual(wheel.step(event, 'brightness', False), 0)
            self.assertEqual(wheel.step(event, 'brightness', False), 1)

    def test_horizontal_gallery_scroll_ignores_card_changes_and_limits_bursts(self):
        wheel = Wheel()
        event = SimpleNamespace(direction=Gdk.ScrollDirection.SMOOTH,
                                get_scroll_deltas=lambda: (True, -.5, .1))
        self.assertEqual(wheel.step(event, 'audio', False), 0)
        self.assertEqual(wheel.step(event, 'pic12', True), 0)
        self.assertEqual(wheel.step(event, 'pic11', True), -1)
        event.get_scroll_deltas = lambda: (True, 9, 0)
        self.assertEqual(wheel.step(event, 'pic11', True), 3)
        event.direction = Gdk.ScrollDirection.RIGHT
        self.assertEqual(wheel.step(event, 'pic11', True), 1)
        self.assertEqual(wheel.step(event, 'audio', False), 0)


if __name__ == '__main__':
    unittest.main()
