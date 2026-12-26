"""Observe real dwm layout changes and Lumen frames on the private XTEST server."""
from pathlib import Path
import re
import subprocess
import time

from input import Gdk, active, c, combo, d, lib, mod, move, prop, root, until, wait, windows

assert (root.get_width(), root.get_height()) == (1280, 800)
log = Path.home()/'.cache/picom/picom.log'
colors = {}


def client(name, rgb):
    lib.XCreateSimpleWindow.restype = c.c_ulong
    win = lib.XCreateSimpleWindow(d, lib.XDefaultRootWindow(d), 40, 70, 480, 320, 0, 0, rgb)
    lib.XStoreName(d, win, name.encode())
    pair = b'motion-lab\0MotionLab\0'
    lib.XChangeProperty(d, win, lib.XInternAtom(d, b'WM_CLASS', 0),
                        lib.XInternAtom(d, b'STRING', 0), 8, 0, pair, len(pair))
    lib.XMapWindow(d, win)
    wait()
    until(lambda: active() == hex(win), 5)
    colors[hex(win)] = rgb.to_bytes(3, 'big')
    return hex(win)


def visible():
    return {w[0]: w[3:] for w in windows('MotionLab') if w[3] >= 0}


def hint(win):
    return [int(v, 0) for v in prop(win, '_DWM_LUMEN_V1').split(' = ')[1].split(', ')]


def events(start):
    with log.open('rb') as stream:
        stream.seek(start)
        return stream.read().decode(errors='replace')


def path(trace, win, kind):
    box = r'\((-?\d+),(-?\d+) (\d+)x(\d+)\)'
    match = re.search(rf'dwm motion {win} {kind} \d+ms {box} -> {box}', trace)
    assert match, (win, kind, [s for s in trace.splitlines() if 'dwm motion' in s][-12:])
    values = tuple(map(int, match.groups()))
    return values[:4], values[4:]


def matches(pixel, win):
    # The unfocused window is still composited at 95% opacity.
    return all(abs(a-b) < 20 for a, b in zip(pixel, colors[win]))


def stripe(y):
    row = Gdk.pixbuf_get_from_window(root, 0, y, 1280, 1)
    data, channels = row.get_pixels(), row.get_n_channels()
    return [data[i:i+3] for i in range(0, 1280*channels, 8*channels)]


def settled(master, stack):
    until(lambda: visible() == {master: left, stack: right}, 5)

    def clean():
        for y in (84, 245, 415, 594, 760):
            pixels = stripe(y)
            for win, (x, _, width, _) in ((master, left), (stack, right)):
                if not all(matches(pixel, win) for pixel in pixels[x//8+3:(x+width)//8-2]):
                    return False
        return True

    until(clean, 5)
    wait(.3)
    assert clean(), ('stale surface after settling', master, stack)


def switch(tag, outgoing, incoming, direction):
    start = log.stat().st_size
    mod(str(tag))
    settled(green, incoming)
    trace = events(start)
    for win, kind in ((outgoing, 'tag-out'), (incoming, 'tag-in')):
        src, dst = path(trace, win, kind)
        assert (dst[0] - src[0])*direction > 0, (kind, src, dst)
        assert abs(dst[0] - src[0]) < right[2] // 3, (kind, src, dst)
    assert f'dwm motion {green} tag-' not in trace
    assert not hint(green)[1] & 1 and hint(outgoing)[1] & 1 and not hint(incoming)[1] & 1


def overview(select=None):
    previous = active()
    start = log.stat().st_size
    mod('a')
    until(lambda: len(windows('DwmOverviewCard')) == 3, 5)
    cards = {hex(hint(w[0])[-1]): w for w in windows('DwmOverviewCard')}
    assert cards.keys() == colors.keys()

    def selected():
        return [win for win, card in cards.items() if hint(card[0])[1] & 8]

    def thumbnail(win, card):
        x, y, w, h = card[3:]
        image = Gdk.pixbuf_get_from_window(root, x+w//2, y+h//2, 1, 1)
        return matches(image.get_pixels()[:3], win)

    until(lambda: all(thumbnail(win, card) for win, card in cards.items()), 5)
    until(lambda: selected() == [previous])
    wait(.3)
    if select:
        for _ in range(len(cards)):
            old = selected()
            if old == [select]:
                break
            combo('Right')
            until(lambda: len(selected()) == 1 and selected() != old)
        assert selected() == [select]
        wait(.2)
    combo('Return' if select else 'Escape')
    until(lambda: not windows('DwmOverviewCard') and not windows('DwmOverviewBackdrop'), 5)
    until(lambda: active() == (select or previous))
    settled(green, select or red)
    trace = events(start)
    final = visible()
    for win, card in cards.items():
        path(trace, card[0], 'overview-in')
        _, dst = path(trace, card[0], 'overview-out')
        if win in final:
            # XGetGeometry excludes both borders from the width and height.
            x, y, width, height = final[win]
            info = subprocess.check_output(['xwininfo', '-id', win], text=True)
            extra = 2 * int(re.search(r'Border width:\s*(\d+)', info)[1])
            expected = x, y, width+extra, height+extra
            assert all(abs(a-b) <= 1 for a, b in zip(dst, expected)), (win, dst, expected)


move(640, 15)  # Keep pointer focus off all moving clients.
red = client('Red', 0xE42222)
green = client('Green', 0x22E422)
until(lambda: len(visible()) == 2)
left, right = visible()[red], visible()[green]
assert left[0] < 100 and right[0] > 640 and left[2] > right[2]
settled(red, green)

# Observe a moving edge rather than assuming a particular frame number or duration.
# Three swaps allow a slow software renderer to miss a sample during one transition.
intermediate = False
for master, stack in ((green, red), (red, green), (green, red)):
    start = log.stat().st_size
    mod('Return')
    end = time.monotonic() + .4
    while time.monotonic() < end and not intermediate:
        edge = next((8*i for i, p in enumerate(stripe(380)) if matches(p, master)), None)
        intermediate = edge is not None and left[0]+20 < edge < right[0]-20
        wait(.006)
    settled(master, stack)
    assert active() == master
    trace = events(start)
    src, dst = path(trace, master, 'swap')
    back_src, back_dst = path(trace, stack, 'swap')
    assert src[0] > dst[0] and (src, dst) == (back_dst, back_src)
assert intermediate, 'master change jumped directly between endpoints'
print('PASS: master swap moves through an intermediate frame and settles cleanly')

mod('Control_L', 'Shift_L', '2')  # Green belongs to both tags.
mod('2')
until(lambda: set(visible()) == {green})
blue = client('Blue', 0x2238E4)
settled(green, blue)
switch(1, blue, red, 1)
switch(2, red, blue, -1)
switch(1, blue, red, 1)
start = log.stat().st_size
mod('2')
until(lambda: f'dwm motion {blue} tag-in' in events(start))
mod('1')  # Interrupt the transition and check for stale content on both tiles.
settled(green, red)
print('PASS: forward, backward and reversed tag switches preserve a shared client')

overview()
overview(blue)
assert prop(None, '_NET_CURRENT_DESKTOP').split()[-1] == '1'
print('PASS: overview thumbnails, cancellation and activation of an off-tag client')
