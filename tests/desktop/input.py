"""XTEST helpers for the private, authenticated test server only."""
import ctypes as c
from contextlib import contextmanager
import os
import re
import subprocess
import time
from pathlib import Path
import gi
gi.require_version('Gdk', '3.0')
from gi.repository import Gdk

out = Path(os.environ['OUT'])
if not (re.fullmatch(r':[1-9]\d*', os.environ['DISPLAY'])
        and '/xvfb-run.' in os.environ['XAUTHORITY'] and os.environ.get("LAB_DISPLAY") == "1"):
    raise RuntimeError("requires tests/desktop/run.sh")
lib = c.CDLL("libX11.so.6")
xt = c.CDLL("libXtst.so.6")
lib.XOpenDisplay.restype = c.c_void_p
d = c.c_void_p(lib.XOpenDisplay(None))
lib.XStringToKeysym.restype = c.c_ulong
lib.XKeysymToKeycode.restype = c.c_uint
assert d.value
root = Gdk.get_default_root_window()


def wait(seconds=.025):
    lib.XSync(d, 0)
    time.sleep(seconds)


def key(name, down):
    code = lib.XKeysymToKeycode(d, lib.XStringToKeysym(name.encode()))
    assert code != 0 and xt.XTestFakeKeyEvent(d, code, down, 0)
    wait(.008)


def combo(*keys):
    for name in keys:
        key(name, 1)
    for name in reversed(keys):
        key(name, 0)


def mod(*keys):
    combo('Alt_L', *keys)


def move(x, y, pause=.022):
    assert xt.XTestFakeMotionEvent(d, 0, int(x), int(y), 0)
    wait(pause)


def button(n, down):
    assert xt.XTestFakeButtonEvent(d, n, down, 0)
    wait(.024)


def click(x, y, n=1):
    move(x, y)
    button(n, 1)
    button(n, 0)


def prop(window, name):
    cmd = ['xprop'] + (['-root'] if not window else ['-id', str(window)])
    return subprocess.check_output(cmd + [name], text=True).strip()


def tree():
    # A temporary child (e.g. Chrome's F11 popup) may disappear between
    # XQueryTree and XGetGeometry. Retry only this read, never the input.
    for attempt in range(3):
        query = subprocess.run(['xwininfo', '-root', '-tree'], text=True, capture_output=True)
        if not query.returncode:
            raw = query.stdout
            break
        if attempt == 2 or not re.search(r'Bad (Window|Drawable)', query.stderr):
            raise RuntimeError(query.stderr)
        wait()
    return [ (wid, name, wmclass, *map(int, (x, y, w, h))) for wid, name, wmclass, w, h, x, y in
             re.findall(r'(0x[\da-f]+) (?:"(.*?)"|\(has no name\)): \(".*?" "(.*?)"\)\s+(\d+)x(\d+)\+(-?\d+)\+(-?\d+)', raw)]


def windows(cls=None):
    return [e for e in tree() if cls is None or e[2]==cls]


def shape_rectangles(wid):
    class Rect(c.Structure):
        _fields_ = [('x', c.c_short), ('y', c.c_short), ('w', c.c_ushort), ('h', c.c_ushort)]
    shape = c.CDLL('libXext.so.6')
    shape.XShapeGetRectangles.restype = c.POINTER(Rect)
    count, order = c.c_int(), c.c_int()
    rects = shape.XShapeGetRectangles(d, int(wid, 0), 0, c.byref(count), c.byref(order))
    try:
        return [(r.x, r.y, r.w, r.h) for r in rects[:count.value]]
    finally:
        lib.XFree(rects)


@contextmanager
def watch_damage(windows):
    """NonEmpty damage reports one event per changed drawable per interval."""
    damage = c.CDLL('libXdamage.so.1')
    base, error = c.c_int(), c.c_int()
    assert damage.XDamageQueryExtension(d, c.byref(base), c.byref(error))
    damage.XDamageCreate.restype = c.c_ulong
    handles = [damage.XDamageCreate(d, int(w[0], 0), 3) for w in windows]
    event = (c.c_long * 24)()

    def count():
        # Drain only our Damage events. Geometry and map events stay queued.
        lib.XSync(d, 0)
        n = 0
        while lib.XCheckTypedEvent(d, base.value, c.byref(event)):
            n += 1
        return n

    try:
        assert count() == len(handles), 'missing initial Damage event'
        for handle in handles:
            damage.XDamageSubtract(d, handle, 0, 0)
        lib.XSync(d, 0)
        yield count
    finally:
        for handle in handles:
            damage.XDamageDestroy(d, handle)


def active():
    return prop(None, '_NET_ACTIVE_WINDOW').split()[-1]


def check_focus_border(x11_width, tolerance=0):
    """Check straight edges in the final composited image, away from corners."""
    target = active()
    _, _, _, x, y, width, height = next(w for w in windows() if w[0] == target)
    info = subprocess.check_output(['xwininfo', '-id', target], text=True)
    bw = int(re.search(r'Border width:\s*(\d+)', info)[1])
    assert bw == x11_width, (bw, x11_width)
    right, bottom = x + width + 2*bw - 1, y + height + 2*bw - 1
    cx, cy = (x + right)//2, (y + bottom)//2
    img = Gdk.pixbuf_get_from_window(root, 0, 0, root.get_width(), root.get_height())
    pixels = img.get_pixels()
    def color(i, j):
        offset = j*img.get_rowstride() + i*img.get_n_channels()
        return pixels[offset:offset+3]
    def blue(rgb):
        return all(abs(a-b) <= tolerance for a, b in zip(rgb, bytes.fromhex('0a84ff')))
    for i, j, dx, dy in [(x, cy, 1, 0), (right, cy, -1, 0),
                         (cx, y, 0, 1), (cx, bottom, 0, -1)]:
        stripe = [color(i + k*dx, j + k*dy) for k in range(4)]
        assert list(map(blue, stripe)) == [True, True, True, False], (i, j, stripe)
    print(f'PASS: focused #0A84FF is 3px on all four edges, X11 width {bw}px')


def shot(name):
    img = Gdk.pixbuf_get_from_window(root, 0, 0, root.get_width(), root.get_height())
    img.savev(str(out/(name+'.png')), 'png', [], [])
    print('frame:', name, 'active:', active())
    return img


def until(pred, timeout=2):
    limit = time.monotonic()+timeout
    while time.monotonic() < limit:
        if pred():
            return
        wait()
    raise AssertionError((pred, tree()))
