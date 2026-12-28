"""Exercise the wallpaper picker without a display or the user's gallery."""
from collections import deque
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'polybar/widgets'))
try:
    import gi
except ImportError:
    gi = None
    with patch.dict(sys.modules, {'gi': Mock(), 'gi.repository': Mock()}):
        import hub_walls as hub
    hub.Gio.Cancellable.new.side_effect = Mock
else:
    import hub_walls as hub


class Fixture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = home = Path(temp.name)
        self.gallery = home/'my images/debian-desktop/wallpapers'
        self.gallery.mkdir(parents=True)
        self.saved = home/'state/debian-desktop/wallpaper'
        self.saved.parent.mkdir(parents=True)
        self.mode = self.saved.with_name('wallpaper-mode')
        env = patch.dict(os.environ, HOME=str(home), XDG_DATA_HOME=str(home/'my images'),
                         XDG_RUNTIME_DIR=str(home/'runtime'), XDG_STATE_HOME=str(home/'state'))
        env.start()
        self.addCleanup(env.stop)


class Gallery(Fixture):
    def test_same_gallery_as_selector(self):
        self.assertEqual(hub.catalog(), ([hub.DEFAULT], hub.DEFAULT, False))
        images = [self.gallery/name for name in ('1.JPG', 'a b.jpeg', '12.png', '图.gif', 'b.WebP')]
        for path in images + [self.gallery/'video.mp4', self.gallery/'two\nlines.png']:
            path.touch()
        (self.gallery/'sub.jpg').mkdir()
        (self.gallery/'sub.jpg'/'hidden.jpg').touch()
        (self.gallery/'alias.png').symlink_to(images[0])
        self.saved.write_text(str(images[1])+'\n')
        self.mode.write_text('live\n')
        self.assertEqual(hub.catalog(), (sorted(images + [hub.DEFAULT], key=os.fsencode),
                                         images[1], True))

    def test_external_picture_and_invalid_saved_path(self):
        personal = self.home/'external.png'
        personal.touch()
        self.saved.write_text(str(personal)+'\n')
        paths, current, _ = hub.catalog()
        self.assertEqual(current, personal)
        self.assertIn(current, paths)
        for invalid in ('relative.png', '/missing.jpg', '/broken\0name.gif'):
            self.saved.write_text(invalid+'\n')
            self.assertEqual(hub.catalog(), ([hub.DEFAULT], hub.DEFAULT, False))

    @unittest.skipUnless(gi, 'GdkPixbuf is available on the Debian desktop')
    def test_real_decode_and_cancellation(self):
        token = hub.Gio.Cancellable.new()
        image = hub.load_image(hub.DEFAULT, hub.THUMB, token)
        self.assertLessEqual(image.get_width(), hub.THUMB[0])
        self.assertLessEqual(image.get_height(), hub.THUMB[1])
        token.cancel()
        self.assertIsNone(hub.load_image(hub.DEFAULT, hub.THUMB, token))


class Setter(Fixture):
    def setUp(self):
        super().setUp()
        self.chosen = self.gallery/'$(ignored) space.png'
        self.chosen.touch()
        self.previous = self.gallery/'previous.jpg'
        self.previous.touch()
        self.saved.write_text(str(self.previous)+'\n')
        self.mode.write_text('live\n')
        self.calls = self.home/'calls'
        self.calls.touch()
        self.script = self.home/'set-wallpaper.sh'
        self.script.symlink_to(hub.WALLS/self.script.name)
        self.default = self.home/hub.DEFAULT.name
        self.default.symlink_to(hub.DEFAULT)
        # Exercise the real setter while isolating both playback and the X root.
        for name in ('mkdir', 'dirname', 'cat'):
            (self.home/name).symlink_to(shutil.which(name))
        os.environ['PATH'] = str(self.home)
        self.stub('live-wallpaper.sh', 'echo "$1" >> "$HOME/calls"')
        scripts = patch.object(hub, 'WALLS', self.home)
        scripts.start()
        self.addCleanup(scripts.stop)

    def stub(self, name, body):
        path = self.home/name
        path.write_text('#!/bin/sh\n'+body+'\n')
        path.chmod(0o755)

    def assert_live(self):
        self.assertEqual(self.saved.read_text(), str(self.previous)+'\n')
        self.assertEqual(self.mode.read_text(), 'live\n')
        self.assertNotIn('stop', self.calls.read_text().splitlines())

    def test_successful_fill_precedes_video_stop(self):
        self.stub('feh', 'printf "%s\\n" "$@" >> "$HOME/calls"')
        self.assertTrue(hub.set_wallpaper(self.chosen))
        self.assertEqual(self.calls.read_text().splitlines(),
                         ['--no-fehbg', '--bg-fill', str(self.chosen), 'stop'])
        self.assertEqual(self.saved.read_text(), str(self.chosen)+'\n')
        self.assertEqual(self.mode.read_text(), 'static\n')

    def test_feh_decode_failure_keeps_video_and_saved_selection(self):
        self.stub('feh', 'echo failed >> "$HOME/calls"\nexit 1')
        self.assertFalse(hub.set_wallpaper(self.chosen))
        self.assert_live()
        self.assertEqual(self.calls.read_text(), 'failed\n')

    def test_missing_feh_rejects_explicit_choice_but_allows_login(self):
        attempt = subprocess.run([self.script, self.chosen], stderr=subprocess.PIPE)
        self.assertNotEqual(attempt.returncode, 0)
        subprocess.run([self.script], check=True)
        self.assert_live()
        self.assertEqual(self.calls.read_text(), 'start\n')

    def test_invalid_explicit_path_never_falls_back(self):
        self.stub('feh', 'echo unexpected >> "$HOME/calls"')
        multiline = self.gallery/'two\nlines.png'
        multiline.touch()
        for invalid in ('', self.gallery/'missing.png', self.gallery, multiline):
            attempt = subprocess.run([self.script, invalid], stderr=subprocess.PIPE)
            self.assertNotEqual(attempt.returncode, 0)
            self.assert_live()
        self.assertEqual(self.calls.read_text(), '')

    def test_login_restores_saved_or_default_without_writing_state(self):
        self.stub('feh', 'echo "$3" >> "$HOME/calls"')
        subprocess.run([self.script], check=True)
        self.assert_live()
        self.mode.write_text('static\n')
        self.saved.write_text('/missing.jpg\n')
        subprocess.run([self.script], check=True)
        self.assertEqual(self.calls.read_text().splitlines(),
                         ['start', str(self.previous), str(self.default)])
        self.assertEqual(self.saved.read_text(), '/missing.jpg\n')


class Picker(Fixture):
    def setUp(self):
        super().setUp()
        self.jobs, self.messages = deque(), []
        self.walls = hub.Walls(Mock(), self.messages.append)
        self.walls.applied = Mock()
        self.decode = Mock(side_effect=lambda path, size, token: (path, size))
        self.setter = Mock(return_value=True)
        stubs = patch.multiple(hub, background=self.enqueue, load_image=self.decode,
                               set_wallpaper=self.setter)
        stubs.start()
        self.addCleanup(stubs.stop)

    def enqueue(self, work, done):
        self.jobs.append(lambda: done(work()))

    def drain(self):
        for _ in range(20):
            if not self.jobs:
                return
            self.jobs.popleft()()
        self.fail('wallpaper jobs did not settle')

    def test_large_gallery_fast_navigation_and_cancel(self):
        for i in range(132):
            (self.gallery/f'{i}.jpg').touch()
        current = self.gallery/'66.jpg'
        self.saved.write_text(str(current)+'\n')
        self.mode.write_text('live\n')
        w = self.walls
        w.show()
        self.assertFalse(w.items)
        self.drain()
        self.assertEqual(len(w.items), 133)
        self.assertEqual(w.items[w.index], current)
        self.assertTrue(w.live)
        self.assertIsNone(w.preview)
        self.assertEqual(self.decode.call_count, 3)
        self.assertEqual(w.thumbnails()[1], (w.index, (current, hub.THUMB)))
        start = w.index
        for _ in range(101):
            w.move(1)
        self.assertEqual(len(self.jobs), 1)
        self.assertFalse(w.apply())
        self.drain()
        self.assertEqual(w.index, (start + 101) % len(w.items))
        self.assertEqual(w.preview, (w.items[w.index], hub.PREVIEW))
        self.assertEqual(self.decode.call_count, 8)
        for _ in range(20):
            w.move(-1)
            self.drain()
        self.assertLessEqual(len(w._cache), hub.CACHE_LIMIT)
        w.move(1)
        w.hide()
        self.drain()
        self.assertIsNone(w.preview)
        self.assertFalse(w.thumbnails())
        self.assertFalse(w.apply())
        self.setter.assert_not_called()
        self.assertEqual(self.mode.read_text(), 'live\n')
        self.assertEqual(self.saved.read_text(), str(current)+'\n')

    def test_preview_requested_before_catalog_arrives(self):
        w = self.walls
        w.show()
        w.show(preview=True)
        self.assertFalse(w.apply())
        self.drain()
        self.assertEqual(w.preview, (hub.DEFAULT, hub.PREVIEW))
        self.assertFalse(w.failed)
        self.setter.assert_not_called()

    def test_five_cards_wrap_and_keep_motion_on_reversal(self):
        for i in range(16):
            (self.gallery/f'{i}.jpg').touch()
        w = self.walls
        w.show(preview=True)
        self.drain()
        self.assertEqual(len(w.thumbnails()), 5)
        self.assertEqual(w.thumbnails()[2], (w.index, (hub.DEFAULT, hub.THUMB)))
        with patch('time.monotonic', return_value=1.) as now:
            w.move(1)
            self.assertEqual(w.offset(), 1)
            now.return_value += hub.SCROLL_TIME/2
            self.assertAlmostEqual(w.offset(), .125)
            w.move(-1)
            self.assertAlmostEqual(w.offset(), -.875)
            self.assertEqual(w.direction, -1)
            self.assertEqual(len(self.jobs), 1)
            self.drain()
            self.assertEqual(w.preview, (hub.DEFAULT, hub.PREVIEW))
            for _ in range(24):
                now.return_value += .1
                w.move(1)
                self.drain()
                self.assertTrue(all(image for _, image in w.thumbnails()))
                self.assertLessEqual(len(w._cache), hub.CACHE_LIMIT)
            now.return_value += hub.SCROLL_TIME + .02
            self.assertEqual(w.offset(), 0)
            w.move(1)
            w.hide()
            self.assertEqual(w.offset(), 0)
            self.drain()
            self.setter.assert_not_called()

    def test_only_explicit_confirm_after_successful_preview(self):
        self.mode.write_text('live\n')
        w = self.walls
        w.show()
        self.drain()
        self.assertEqual(len(w.thumbnails()), 1)
        self.assertFalse(w.apply())
        w.select(0)
        self.drain()
        self.setter.assert_not_called()
        self.assertTrue(w.apply())
        self.assertFalse(w.apply())
        self.assertTrue(w.applying)
        self.drain()
        self.setter.assert_called_once_with(hub.DEFAULT)
        self.assertFalse(w.live)
        self.assertFalse(w.applying)
        w.applied.assert_called_once_with()

    def test_reopen_before_confirmation_completes(self):
        w = self.walls
        w.show()
        self.drain()
        w.select(0)
        self.drain()
        w.apply()
        w.hide()
        w.show()
        self.drain()
        self.setter.assert_called_once_with(hub.DEFAULT)
        w.applied.assert_not_called()
        self.assertEqual(w.items, [hub.DEFAULT])
        self.assertFalse(w.applying)
        self.assertIsNone(w.preview)
        self.assertFalse(self.messages)

    def test_failed_decode_and_failed_commit(self):
        w = self.walls
        w.show()
        w.hide()
        w.show()
        self.decode.side_effect = None
        self.decode.return_value = None
        self.drain()
        w.select(0)
        self.drain()
        self.assertFalse(w.apply())
        self.setter.assert_not_called()
        self.assertEqual(len(self.messages), 1)
        w.hide()
        self.decode.return_value = Mock()
        self.setter.return_value = False
        w.show()
        self.drain()
        w.select(0)
        self.drain()
        self.assertTrue(w.apply())
        self.drain()
        w.applied.assert_not_called()
        self.assertFalse(w.applying)
        self.assertEqual(len(self.messages), 2)


if __name__ == '__main__':
    unittest.main()
