"""Exercise focus animation timing and cancellation without an X server."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'polybar/widgets'))
import focus
from layout import Box


class Tracking(unittest.TestCase):
    def setUp(self):
        self.panel = Mock()
        self.panel.first.return_value = 1
        self.screen = Box(0, 0, 1920, 1080)
        self.other = Box(1920, 0, 3840, 2160)
        self.a = Box(5, 45, 900, 1030)
        self.b = Box(910, 45, 1005, 1030)
        self.blocked = Mock(return_value=False)
        self.clock = Mock(monotonic=Mock(return_value=0))
        self.loop = Mock()
        stubs = patch.multiple(focus, GLib=self.loop, time=self.clock,
                               outputs=lambda: [('a', self.screen), ('b', self.other)],
                               Corner=Mock(side_effect=lambda *_: Mock()),
                               supported=Mock(return_value=True))
        stubs.start()
        self.addCleanup(stubs.stop)
        self.track = focus.Focus(self.panel, self.blocked)
        self.addCleanup(self.track.close)

    def test_retarget_and_idle(self):
        self.track.follow(self.a, self.screen, 1)
        self.clock.monotonic.return_value = 1
        self.track.follow(self.b, self.screen, 1)
        mid, alpha = self.track.sample(1.11)
        self.assertTrue(self.a.x < mid.x < self.b.x)
        self.assertEqual(alpha, 1)
        self.clock.monotonic.return_value = 1.11
        self.track.follow(self.a, self.screen, 1)
        self.assertEqual(self.track.origin, mid)
        self.assertEqual(self.track.alpha, alpha)
        self.assertEqual(len(self.track.corners), 4)
        self.clock.monotonic.return_value = 1.36
        self.assertFalse(self.track.advance(None, None))  # no redraw during hold
        self.assertIsNone(self.track.tick)
        self.track.fade()
        self.assertTrue(0 < self.track.sample(1.58)[1] < 1)
        outgoing = tuple(self.track.corners)
        self.clock.monotonic.return_value = 1.8
        self.assertFalse(self.track.advance(None, None))
        self.assertIsNone(self.track.timer)
        self.assertIsNone(self.track.tick)
        self.assertFalse(self.track.corners)
        for corner in outgoing:
            corner.park.assert_called_once()
            corner.destroy.assert_not_called()
        other = self.other
        self.track.follow(other, other, 2)
        self.assertEqual(self.track.origin, other)
        self.assertEqual(self.track.alpha, 0)

    def test_reuse_per_scale_and_release_on_close(self):
        self.assertEqual(focus.Corner.call_count, 8)
        self.track.follow(self.a, self.screen, 1)
        first = self.track.corners
        self.track.follow(self.other, self.other, 2)
        second = self.track.corners
        self.assertIsNot(first, second)
        self.track.invalidate()
        self.track.follow(self.b, self.screen, 1)
        self.assertIs(self.track.corners, first)
        self.assertEqual(focus.Corner.call_count, 8)
        for corner in first:
            self.assertEqual(corner.get_window().raise_.call_count, 2)
        self.track.close()
        self.assertFalse(self.track.groups)
        for corner in first + second:
            corner.destroy.assert_called_once()

    def test_suppress_repeated_focus_and_ineligible_clients(self):
        self.track.schedule()
        self.track.schedule()
        self.loop.timeout_add.assert_called_once()
        self.track.measure()
        self.panel.numbers.assert_not_called()
        for i, (kind, flags) in enumerate([(5, 0), (6, 0), (7, 0), (2, 1), (1, 4), (8, 0)]):
            self.panel.first.return_value = i + 2
            self.panel.numbers.return_value = [kind, flags, *self.screen, 0]
            self.track.measure()
        self.panel.frame.assert_not_called()
        self.assertFalse(self.track.corners)
        self.panel.first.return_value = 10
        self.panel.numbers.return_value = [1, 0, *self.screen, 0]
        self.panel.frame.return_value = self.b
        self.track.measure()
        self.assertEqual(self.track.target, self.b)
        self.blocked.return_value = True
        self.track.dismiss()
        self.track.schedule()
        self.assertIsNone(self.track.pending)
        self.assertIsNone(self.track.tick)
        self.assertIsNone(self.track.timer)


if __name__ == '__main__':
    unittest.main()
