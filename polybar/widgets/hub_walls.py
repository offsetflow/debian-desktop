"""Read-only wallpaper browsing. Only Apply invokes the desktop setter."""
import os
from pathlib import Path
import subprocess
import threading
import time

import gi
gi.require_version('GdkPixbuf', '2.0')
from gi.repository import GdkPixbuf, Gio, GLib


WALLS = Path(__file__).resolve().parents[2]/'wallpapers'
DEFAULT = WALLS/'wallhaven-o5zmwm_1920x1080.png'
EXTENSIONS = {'.jpg', '.jpeg', '.png', '.gif', '.webp'}
THUMB = (360, 216)
PREVIEW = (2560, 1440)
CACHE_LIMIT = 9
SCROLL_TIME = .38


def state(name):
    root = Path(os.environ.get('XDG_STATE_HOME') or Path.home()/'.local/state')
    try:
        with (root/'debian-desktop'/name).open() as file:
            return file.readline(4096).rstrip('\n')
    except (OSError, UnicodeError):
        return ''


def catalog():
    # Match select-wallpaper.sh's one-level gallery and bytewise ordering.
    root = Path(os.environ.get('XDG_DATA_HOME') or Path.home()/'.local/share')
    gallery = root.absolute()/'debian-desktop/wallpapers'
    paths = {DEFAULT}
    try:
        for path in gallery.iterdir():
            if (path.suffix.lower() in EXTENSIONS and '\n' not in path.name
                    and not path.is_symlink() and path.is_file()):
                paths.add(path)
    except OSError:
        pass
    current = Path(state('wallpaper'))
    if current not in paths:
        # A previous desktop release can point to a second copy of the default.
        old_default = current.name == DEFAULT.name and os.path.isfile(current.with_name('set-wallpaper.sh'))
        if (old_default or not current.is_absolute() or current.suffix.lower() not in EXTENSIONS
                or not os.path.isfile(current)):
            current = DEFAULT
    paths.add(current)
    return sorted(paths, key=os.fsencode), current, state('wallpaper-mode') == 'live'


def load_image(path, size, cancel):
    try:
        stream = Gio.File.new_for_path(str(path)).read(cancel)
        try:
            image = GdkPixbuf.Pixbuf.new_from_stream_at_scale(stream, *size, True, cancel)
            return image.apply_embedded_orientation()
        finally:
            stream.close(None)
    except (GLib.Error, OSError, ValueError):
        return None


def set_wallpaper(path):
    try:
        subprocess.run([WALLS/'set-wallpaper.sh', path], check=True, timeout=20,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return False
    return state('wallpaper') == str(path) and state('wallpaper-mode') == 'static'


def background(work, done):
    def worker():
        GLib.idle_add(done, work())
    threading.Thread(target=worker, daemon=True, name='hub-walls').start()


class Walls:
    def __init__(self, changed, notify):
        self.changed, self.notify = changed, notify
        self.applied = lambda: None
        self.applying = False
        self._session = None
        self.hide()

    def hide(self):
        if self._session:
            self._session.cancel()
        self._session = None
        self.items, self.index = [], 0
        self.current, self.live = None, False
        self.preview_requested = False
        self.preview = self._wanted = self._loaded = None
        self._cache, self._busy = {}, False
        self._distance = self._when = 0
        self.direction = 1

    def show(self, preview=False, index=None):
        self.preview_requested = preview
        if self._session:
            if preview and self.items:
                self.select(self.index if index is None else index)
            return
        session = self._session = Gio.Cancellable.new()

        def ready(result):
            if self._session is session:
                self.items, self.current, self.live = result
                self.index = self.items.index(self.current)
                if self.preview_requested:
                    self._wanted = self.current
                self._load()
                self.changed()

        if not self.applying:
            background(catalog, ready)

    def thumbnails(self):
        count = len(self.items)
        radius = 2 if self.preview_requested else 1
        indices = ([(self.index + i) % count for i in range(-radius, radius+1)]
                   if count > radius*2 else range(count))
        return [(i, self.thumbnail(i)) for i in indices]

    def thumbnail(self, index):
        return self._cache.get(self.items[index])

    def offset(self, now=None):
        if not self._distance:
            return 0
        elapsed = (time.monotonic() if now is None else now) - self._when
        return self._distance * max(0, 1-elapsed/SCROLL_TIME)**3

    def move(self, delta):
        if self.items:
            self.select((self.index + delta) % len(self.items), delta)

    def select(self, index, delta=None):
        if self.applying or not 0 <= index < len(self.items):
            return
        if index != self.index:
            count = len(self.items)
            step = index - self.index
            if delta is None:
                delta = step if abs(step)*2 <= count else step - count*(1 if step > 0 else -1)
            self.direction = 1 if delta > 0 else -1
            # Keep the current fractional position through quick reversals.
            # Small galleries are displayed in fixed order without wrapping.
            now = time.monotonic()
            remaining = self.offset(now) + (step if count < 5 else delta)
            self._distance = max(-3, min(3, remaining))
            self._when = now
        self.index = index
        self._wanted = self.items[index]
        if self._loaded != self._wanted:
            self._loaded = self.preview = None
        self._load()
        self.changed()

    def _load(self):
        # Only one decode in flight. After each result consult the latest
        # selection, never queue every intermediate key repeat.
        if self._busy or not self.items:
            return
        session = self._session
        large = self._wanted != self._loaded
        if large:
            path = self._wanted
        else:
            visible = [self.items[self.index]] + [self.items[i] for i, _ in self.thumbnails()]
            path = next((p for p in visible if p not in self._cache), None)
            if path is None:
                return

        def ready(image):
            if self._session is not session:
                return
            self._busy = False
            if large:
                if path == self._wanted:
                    self._loaded, self.preview = path, image
                    if image is None:
                        self.notify('无法预览这张壁纸')
            else:
                self._cache[path] = image
                if len(self._cache) > CACHE_LIMIT:
                    visible = {self.items[i] for i, _ in self.thumbnails()}
                    del self._cache[next(p for p in self._cache if p not in visible)]
            self._load()
            self.changed()

        self._busy = True
        background(lambda: load_image(path, PREVIEW if large else THUMB, session), ready)

    @property
    def failed(self):
        return self._loaded is not None and self.preview is None

    def apply(self):
        if self.applying or self.preview is None:
            return False
        session, path = self._session, self._loaded

        def finished(ok):
            self.applying = False
            if self._session is not session:
                # Reopened during a confirmed write. Read the new state once.
                if self._session:
                    preview = self.preview_requested
                    self.hide()
                    self.show(preview)
                return
            if ok:
                self.current, self.live = path, False
                self.applied()
            else:
                self.notify('壁纸应用失败')
            self.changed()

        self.applying = True
        background(lambda: set_wallpaper(path), finished)
        self.changed()
        return True
