"""Compare popup paints and exercise the volume listener without live devices."""
import sys
from pathlib import Path
import runpy
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1] / 'polybar'
sys.path.insert(0, str(ROOT))
popup = runpy.run_path(str(ROOT / 'notification-center.py'), run_name='notification_center_test')
Center = popup['NotificationCenter']
Volume = runpy.run_path(str(ROOT / 'widgets/volume.py'))['Volume']


class Notifications(unittest.TestCase):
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

    def test_hover_clips_keep_hit_regions_and_match_full_paint(self):
        cairo = popup['cairo']
        for scale in (1, 1.5):
            w, h = int(470*scale), int(700*scale)
            area = Mock()
            state = SimpleNamespace(area=area, notifications=popup['demo_notifications']()*2,
                                    offset=1, load_error='', clear_region=(348, 17, 104, 67),
                                    clear_hovered=False, hovered_card=None,
                                    point_in_region=Center.point_in_region)
            state.display_state = lambda: Center.display_state(state)
            state.set_hover = lambda *args: Center.set_hover(state, *args)
            state.draw_notification_card = Mock(
                side_effect=lambda *args: Center.draw_notification_card(state, *args))
            image = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
            full = image.create_similar_image(cairo.FORMAT_ARGB32, w, h)
            with patch.dict(Center.on_draw.__globals__, SCALE=scale, PIXEL_WIDTH=w, PIXEL_HEIGHT=h,
                            relative_time=lambda _: 'now'):
                for surface in (image, full):
                    Center.on_draw(state, None, cairo.Context(surface))
                regions = state.card_regions.copy()
                for pos, expected in [((110, 130), [1]), ((110, 555), [1, 4]),
                                      ((380, 40), [4]), (None, [])]:
                    area.reset_mock()
                    if pos:
                        event = SimpleNamespace(x=pos[0]*scale, y=pos[1]*scale)
                        Center.on_motion(state, None, event)
                    else:
                        Center.on_leave(state, None, None)
                    area.queue_draw.assert_not_called()
                    self.assertTrue(area.queue_draw_area.called)
                    ctx = cairo.Context(image)
                    for call in area.queue_draw_area.call_args_list:
                        ctx.rectangle(*call.args)
                    ctx.clip()
                    state.draw_notification_card.reset_mock()
                    Center.on_draw(state, None, ctx)
                    self.assertEqual([c.args[2] for c in state.draw_notification_card.call_args_list],
                                     expected)
                    self.assertEqual(state.card_regions, regions)
                    Center.on_draw(state, None, cairo.Context(full))
                    self.assertEqual(image.get_data(), full.get_data())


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
