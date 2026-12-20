"""Verify the quit shortcut only inside the disposable Xvfb session."""
import os
from pathlib import Path

from input import Gdk, combo, mod, move, out, prop, root, until, wait, windows

assert root.get_width() == 5760 and os.environ['MONITOR'] == 'right'
assert str(Path.home()).startswith('/tmp/lumen-desktop.')
assert Path(os.environ['FIXTURE_REPO']).is_relative_to(Path.home())


def request(right):
    move(2400 if right else 450, 350, .15)
    target = 9 if right else 0
    if int(prop(None, '_NET_CURRENT_DESKTOP').split()[-1]) != target:
        mod('period')
    until(lambda: int(prop(None, '_NET_CURRENT_DESKTOP').split()[-1]) == target)
    mod('Shift_L', 'q')
    until(lambda: windows('dmenu'), 4)
    [(_, _, _, x, y, w, h)] = windows('dmenu')
    assert w == (1360 if right else 680) and (x >= 1920) == right, (x, y, w, h)
    name = 'quit-4k.png' if right else 'quit-1080.png'

    def painted():
        # Verify the prompt and the default blue highlight in the same frame.
        frame = Gdk.pixbuf_get_from_window(root, x - 8, y - 8, w + 18, h + 18)
        pixels = frame.get_pixels()
        stride, channels = frame.get_rowstride(), frame.get_n_channels()
        title = pixels[12*stride: (8+h//3)*stride:channels]
        def blue(row):
            i = (8 + row) * stride + (8 + w // 2) * channels
            return pixels[i + 2] - pixels[i]

        if sum(v > 185 for v in title) < 140 or blue(h//2) - blue(5*h//6) < 25:
            return False
        # The space after the prompt should be blank. Keep the count at right.
        for row in range(6, h // 3 - 6):
            i = (8 + row) * stride
            if max(pixels[i+(8+w//3)*channels:i+(8+w*2//3)*channels:channels]) > 180:
                return False
        frame.savev(str(out / name), 'png', [], [])
        return True

    until(painted, 7)


def cancelled():
    until(lambda: not windows('dmenu'), 4)
    wait(.15)
    # A new terminal proves dwm still handles shortcuts and window mapping.
    before = len(windows('st'))
    mod('Shift_L', 'Return')
    until(lambda: len(windows('st')) == before + 1, 4)


request(False)
combo('Return')
cancelled()
request(True)
combo('Down')
combo('Escape')
cancelled()
request(True)
mod('Shift_L', 'q')
wait(.15)
assert len(windows('dmenu')) == 1
combo('Escape')
cancelled()
request(False)
combo('Down')
combo('Control_L', 'Return')
combo('Escape')
cancelled()
request(False)
combo('Down')
until(lambda: not windows('dmenu'), 17)
cancelled()
print('PASS: timeout with exit highlighted', flush=True)
print('PASS: direct Enter, Esc after selection, repeated shortcut and aborted multi-selection', flush=True)
# The helper must also fail closed when not executable.
helper = Path(os.environ['FIXTURE_REPO']) / 'x11/confirm-quit.sh'
helper.chmod(0o644)
mod('Shift_L', 'q')
wait(.3)
cancelled()
helper.chmod(0o755)
print('PASS: unavailable prompt does not end the session', flush=True)
request(True)
combo('Down')
combo('Return')
until(lambda: not windows('dmenu'), 4)
