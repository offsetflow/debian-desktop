"""Sample the composited pane, including the frames after GTK has unmapped it."""
import os
from pathlib import Path
import time

from input import Gdk, combo, d, lib, move, root, until, wait

assert os.environ['LAB_DETAILS'] == 'hub_motion'
assert str(Path.home()).startswith('/tmp/lumen-desktop.')
assert (root.get_width(), root.get_height()) == (1280, 800)
root_id = lib.XDefaultRootWindow(d)


def edge(x, y, w, h):
    strip = Gdk.pixbuf_get_from_window(root, x, y, w, h)
    blue = strip.get_pixels()[2::strip.get_n_channels()]
    return blue.index(max(blue)), max(blue)


def frame():
    # Sample two short strips surrounding the left and top glass highlights.
    # Avoid the clock, any changing device state, and the optional hint.
    x, brightness = edge(325, 400, 50, 1)
    y, _ = edge(640, 119, 1, 60)
    return x, y, brightness


def sample():
    end = time.monotonic() + .52
    frames = []
    while time.monotonic() < end:
        point = frame()
        if not frames or frames[-1] != point:
            frames.append(point)
        time.sleep(.008)
    return frames


def input_free():
    # The closing image must no longer intercept keys or pointer clicks.
    if lib.XGrabKeyboard(d, root_id, 0, 1, 1, 0) != 0:
        return False
    lib.XUngrabKeyboard(d, 0)
    if lib.XGrabPointer(d, root_id, 0, 0, 1, 1, 0, 0, 0) != 0:
        return False
    lib.XUngrabPointer(d, 0)
    lib.XSync(d, 0)
    return True


move(190, 450)
wait(.3)
background = frame()[2]
entered = exited = False
for _ in range(2):
    combo('Super_L', 'space')
    opening = sample()
    left, top, full = opening[-1]
    assert full > background + 50, opening
    combo('Escape')
    until(input_free)
    closing = sample()
    assert closing[-1][2] <= background + 3, closing

    def moving(point):
        x, y, value = point
        # A centered scale alone would displace the top less than the left.
        # An extra downward offset at partial opacity proves the lift as well.
        return x-left >= 2 and y-top > x-left and background+6 < value < full-6

    entered |= any(map(moving, opening[:-1]))
    exited |= any(map(moving, closing[:-1]))
    print('hub opening', opening, 'closing after ungrab', closing, flush=True)

assert entered and exited, 'missing intermediate zoom/lift/fade frames'

# Reverse an unfinished exit. No stale timeout may hide the new panel.
combo('Super_L', 'space')
wait(.4)
combo('Escape')
wait(.05)
combo('Super_L', 'space')
wait(.48)
assert abs(frame()[2] - full) < 6
combo('Escape')
until(input_free)
until(lambda: frame()[2] <= background + 3)
print('PASS: composited hub entrance, non-blocking exit and rapid reversal')
