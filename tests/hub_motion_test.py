"""Deterministic page and meter transitions, without GTK, X11 or sleeps."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'polybar/widgets'))
from hub_motion import HubMotion
from layout import Box

HOME = {'clock': Box(46, 64, 202, 202), 'nav': Box(40, 391, 440, 68)}
CLOCK = {'clock': Box(84, 76, 352, 352)}
STRIP = {'strip': Box(30, 20, 640, 115)}


class MotionTest(unittest.TestCase):
    def setUp(self):
        self.motion = HubMotion()
        self.motion.show(HOME, 0, animate=False)

    def test_composited_open_is_ready_and_fallback_lifts_and_fades(self):
        layers, opacity = self.motion.sample(0)
        self.assertFalse(self.motion.active)
        self.assertEqual(opacity, 1)
        self.assertEqual(list(layers), ['nav', 'clock'])
        self.assertEqual(layers['clock'], (HOME['clock'], 1))
        self.assertIs(self.motion.sample(1)[0], layers)
        fallback = HubMotion()
        fallback.show(HOME, 0, animate=True)
        layers, opacity = fallback.sample(.13)
        self.assertAlmostEqual(opacity, .875)
        self.assertAlmostEqual(layers['clock'][0].y, 65.25)
        self.assertEqual(layers['clock'][1], opacity)
        fallback.advance(.26)
        self.assertFalse(fallback.active)
        self.assertEqual(fallback.sample(.26), self.motion.sample(0))

    def test_zoom_reversal_preserves_visible_card_positions_and_alpha(self):
        self.motion.show(CLOCK, 1, animate=True)
        before = self.motion.sample(1.13)
        box, alpha = before[0]['clock']
        self.assertAlmostEqual(box.w, 333.25)
        self.assertEqual(alpha, 1)
        self.assertAlmostEqual(before[0]['nav'][1], .125)
        self.motion.show(HOME, 1.13, animate=True)
        self.assertEqual(self.motion.sample(1.13), before)
        self.motion.advance(1.5)
        self.assertFalse(self.motion.active)
        self.assertEqual(self.motion.sample(1.5)[0]['nav'], (HOME['nav'], 1))

    def test_gallery_never_interpolates_from_another_coordinate_system(self):
        self.motion.show(CLOCK, 1, animate=True)
        self.motion.show(STRIP, 1.1, animate=True, relocate=True)
        layers, opacity = self.motion.sample(1.1)
        self.assertEqual(list(layers), ['strip'])
        self.assertEqual(opacity, 0)
        self.motion.advance(2)
        self.assertEqual(self.motion.sample(2), ({'strip': (STRIP['strip'], 1)}, 1))

    def test_meters_reverse_retire_independently_and_keep_last_frame(self):
        values = dict(audio=80, brightness=65, wifi=True)
        self.assertEqual(self.motion.update(values, 0), set(values))
        values['audio'] = 30
        self.assertAlmostEqual(self.motion.level('audio', .075), 70)
        self.assertEqual(self.motion.update(values, .075), {'audio'})
        self.assertAlmostEqual(self.motion.level('audio', .075), 70)
        self.assertEqual(self.motion.update(values, .125), set())
        self.assertEqual(set(self.motion.advance(.15)), {'audio', 'brightness'})
        self.assertEqual(self.motion.level('brightness', .15), 65)
        self.assertTrue(self.motion.active)
        self.assertEqual(self.motion.advance(.5), ('audio',))
        self.assertEqual(self.motion.level('audio', .5), 30)
        self.assertFalse(self.motion.active)
        self.assertEqual(self.motion.advance(.6), ())

    def test_missing_device_stops_its_animation_while_page_continues(self):
        self.motion.show(CLOCK, 0, animate=True)
        self.motion.update({'brightness': 90}, 0)
        self.assertEqual(self.motion.update({'brightness': None}, .1), {'brightness'})
        self.assertEqual(self.motion.level('brightness', .1), 0)
        self.assertEqual(self.motion.advance(.2), ())
        self.assertTrue(self.motion.active)
        self.motion.advance(.26)
        self.assertFalse(self.motion.active)
        self.assertEqual(self.motion.sample(.26)[0], {'clock': (CLOCK['clock'], 1)})


if __name__ == '__main__':
    unittest.main()
