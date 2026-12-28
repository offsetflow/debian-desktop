"""Exercise the wallpaper palette without needing a display or desktop modules."""
import colorsys
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'polybar/widgets'))
import accent


def luminance(rgb):
    linear = [v/12.92 if v <= .04045 else ((v+.055)/1.055)**2.4 for v in rgb]
    return sum(a*b for a, b in zip(linear, (.2126, .7152, .0722)))


class Accent(unittest.TestCase):
    def tearDown(self):
        accent.apply(accent.DEFAULT)

    def test_grayscale_and_isolated_noise_fall_back(self):
        self.assertEqual(accent.extract([]), accent.DEFAULT)
        self.assertEqual(accent.extract([0x030000, 0xc8c8c8, 0xffffff]*400 + [0xff0000]),
                         accent.DEFAULT)

    def test_dominant_family_wraps_at_red(self):
        # The reds together should beat the smaller patch of green.
        red = accent.extract([0xff0024]*38+[0xff2400]*38+[0x00ff00]*49)
        self.assertEqual(red, accent.extract([0xff0000]))
        self.assertNotEqual(red, accent.extract([0x00ff00]))
        self.assertNotEqual(red, accent.DEFAULT)

    def test_highlight_and_control_glyph_contrast_across_the_hue_wheel(self):
        for degree in range(0, 360, 10):
            rgb = colorsys.hsv_to_rgb(degree/360, .91, .76)
            pixel = int.from_bytes(bytes(round(255*v) for v in rgb), 'big')
            color = accent.extract([pixel])
            self.assertRegex(color, '^#[0-9A-F]{6}$')
            accent.apply(color)
            for bg in ((.055, .16, .26), (.072, .137, .235)):
                contrast = (luminance(accent.ice)+.05)/(luminance(bg)+.05)
                self.assertGreaterEqual(contrast, 4.5, (degree, color))

    def test_aliases_update_without_replacing_surfaces(self):
        ice, blue = accent.ice, accent.blue
        self.assertTrue(accent.apply('#FFAD89'))
        self.assertFalse(accent.apply('#ffad89'))
        self.assertGreater(blue[0], blue[2])
        self.assertGreater(ice[0], ice[2])
        self.assertEqual(len(set(accent.ramp)), 5)
        self.assertTrue(accent.apply('#notrgb'))
        self.assertIsNone(accent.ramp)
        self.assertEqual(accent.current, accent.DEFAULT)
        self.assertGreater(blue[2], blue[0])
        self.assertGreater(ice[2], ice[0])

    @patch('accent.subprocess.check_output')
    def test_standalone_ring_restore(self, query):
        query.return_value = b'_DWM_LUMEN_ACCENT = "#AA88FF"'
        accent.restore()
        self.assertEqual(accent.current, '#AA88FF')
        query.return_value = b'_DWM_LUMEN_ACCENT: no such atom'
        accent.restore()
        query.side_effect = OSError
        accent.restore()
        self.assertEqual(accent.current, '#AA88FF')


if __name__ == '__main__':
    unittest.main()
