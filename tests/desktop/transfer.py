"""Mixed-DPI window transfers and shortcuts, only on the private XTEST display."""
import os
from pathlib import Path
import re
import subprocess

from input import Gdk, active, button, c, d, lib, mod, move, out, prop, root, until, wait

home = Path.home()
assert str(home).startswith('/tmp/lumen-desktop.') and root.get_width() == 5760
# Never launch a real proxy. Capture only explicit invocations of the user launcher.
launcher = home / '.local/bin/FlClash'
launcher.write_text('#!/bin/sh\nprintf "FlClash %s\\n" "$#" >> "$HOME/launches"\n')
launcher.chmod(0o755)
log = home / 'launches'
left = (0, 40, 1920, 1040, 0)
right = (1920, 60, 3840, 2100, 0)


def current_desktop():
    return int(prop(None, '_NET_CURRENT_DESKTOP').split()[-1])


def focus(area):
    move(area[0] + 300, 240, .1)
    desktop = 9 if area == right else 0
    if current_desktop() != desktop:
        mod('period')
    until(lambda: current_desktop() == desktop)


def window(area=None, clash=False):
    if area is not None:
        focus(area)
    x = area[0] + 90 if area else 90
    lib.XCreateSimpleWindow.restype = c.c_ulong
    win = lib.XCreateSimpleWindow(d, lib.XDefaultRootWindow(d), x, 120,
                                  900, 640, 0, 0, 0x444444)
    if clash:
        pair = b'com.follow.clash\0Com.follow.clash\0'
        lib.XChangeProperty(d, win, lib.XInternAtom(d, b'WM_CLASS', 0),
                            lib.XInternAtom(d, b'STRING', 0), 8, 0, pair, len(pair))
        normal = c.c_ulong(lib.XInternAtom(d, b'_NET_WM_WINDOW_TYPE_NORMAL', 0))
        lib.XChangeProperty(d, win, lib.XInternAtom(d, b'_NET_WM_WINDOW_TYPE', 0),
                            lib.XInternAtom(d, b'ATOM', 0), 32, 0, c.byref(normal), 1)
    lib.XMapWindow(d, win)
    wait()
    until(lambda: active() == hex(win))
    return win


def geometry(win):
    info = subprocess.check_output(['xwininfo', '-id', str(win)], text=True)
    return tuple(int(re.search(field + r':\s*(-?\d+)', info)[1])
                 for field in ('Absolute upper-left X', 'Absolute upper-left Y',
                               'Width', 'Height', 'Border width'))


def expect(win, area, kind):
    until(lambda: f' = {kind}, ' in prop(win, '_DWM_LUMEN_V1'))
    actual = geometry(win)
    assert actual == area, (hex(win), actual, area)


def send(win, source, target, kind):
    focus(source)
    assert active() == hex(win)
    mod('Shift_L', 'period')
    until(lambda: geometry(win)[0] == target[0])
    expect(win, target, kind)


def marker(area, save=False):
    x, _, _, _, _ = area
    img = Gdk.pixbuf_get_from_window(root, x, 0, 180, area[1])
    rgb = img.get_pixels()
    if save:
        img.savev(str(out / f'layout-{x}.png'), 'png', [], [])
    # Only the floating-layout mark uses amber on this part of the panel.
    return sum(rgb[i] > 230 and 150 < rgb[i+1] < 215 and rgb[i+2] < 130
               for i in range(0, len(rgb)-2, img.get_n_channels())) > 8


def request(win, w, h):
    lib.XResizeWindow(d, win, w, h)
    wait(.15)


a = window(right)
b = window(left)
expect(a, right, 1)
expect(b, left, 1)
mod('f')
request(a, 960, 540)
expect(a, right, 1)
focus(right)
request(b, 820, 590)
expect(b, (0, 40, 820, 590, 3), 4)
print('PASS: each client obeys its own monitor layout with focus on the other one')
until(lambda: marker(left), 5)
assert not marker(right)
marker(left, True)
mod('f')
until(lambda: marker(right), 5)
assert marker(left)
marker(right, True)
mod('space')
until(lambda: not marker(right), 5)
assert marker(left)
focus(left)
mod('t')
until(lambda: not marker(left), 5)
print('PASS: per-screen floating indicator, including Alt+Space')
lib.XDestroyWindow(d, a)
wait(.2)
send(b, left, right, 1)
mod('f')  # left, now empty, has a floating layout
until(lambda: marker(left), 5)
send(b, right, left, 4)
mod('f')  # both heads now float
send(b, left, right, 4)
mod('t')
send(b, right, left, 1)
mod('t')
focus(left)
# Polybar redraws asynchronously. Start the individual-float check only
# after both bars have rendered the switch back to tiled layout.
until(lambda: not marker(right) and not marker(left), 5)
mod('Shift_L', 'f')
expect(b, left, 4)
send(b, left, right, 4)
assert not marker(right) and not marker(left)
send(b, right, left, 4)
print('PASS: both transfer directions, empty destination, floating layout and individual float')
request(b, 960, 540)
send(b, left, (1920, 60, 960, 540, 5), 4)
send(b, right, (0, 40, 960, 540, 3), 4)
send(b, left, (1920, 60, 960, 540, 5), 4)
request(b, 2600, 1600)
send(b, right, (0, 40, 1914, 1034, 3), 4)
send(b, left, (1920, 60, 1914, 1034, 5), 4)
lib.XDestroyWindow(d, b)
wait(.15)
print('PASS: small and clamped floats retain their size with the destination border')

mod('Shift_L', 'p')
until(log.exists)
assert log.read_text() == 'FlClash 0\n'
app = window(right, True)
mod('2')
until(lambda: active() != hex(app))
move(420, 240, .15)
mod('Shift_L', 'p')
until(lambda: active() == hex(app))
assert log.read_text() == 'FlClash 0\n'
expect(app, (2811, 425, 2048, 1360, 5), 4)
print('PASS: FlClash launches through PATH, then focuses its existing window across tags')


def focus_monitor(name='right'):
    tool = Path(os.environ['DEBIAN_DESKTOP_PREFIX'])/'lib/debian-desktop/desktop-randr'
    subprocess.run([tool, '--focus-monitor', name], check=True, timeout=3)


# Distinct non-default tags make a workspace reset visible on either monitor.
mod('2')
until(lambda: current_desktop() == 10)
focus(left)
mod('3')
until(lambda: current_desktop() == 2)
inner = window()
expect(inner, left, 1)
pointer = Gdk.Display.get_default().get_default_seat().get_pointer()
move(360, 230)
focus_monitor('missing')
assert pointer.get_position()[1:] == (360, 230)
button(1, 1)
try:
    focus_monitor()
    assert pointer.get_position()[1:] == (360, 230)
finally:
    button(1, 0)
assert active() == hex(inner) and current_desktop() == 2

# No client to enter on the right. Verify dwm's selection without focus()'s
# keyboard fallback, then map a plain window whose initial coordinates are left.
focus_monitor()
assert pointer.get_position()[1:] == (3840, 1080)
until(lambda: current_desktop() == 10)
# Leave the pointer over empty root on the right and move keyboard focus
# back to the left. Only the synthetic EnterNotify can restore it here.
move(2500, 470)
mod('comma')
until(lambda: current_desktop() == 2 and active() == hex(inner))
focus_monitor()
assert pointer.get_position()[1:] == (2500, 470)
until(lambda: current_desktop() == 10)
outer = window()
expect(outer, right, 1)
move(360, 230)
until(lambda: current_desktop() == 2 and active() == hex(inner))
focus_monitor()
until(lambda: current_desktop() == 10 and active() == hex(outer))
assert pointer.get_position()[1:] == (3840, 1080)
expect(inner, left, 1)
expect(outer, right, 1)
move(360, 230)
until(lambda: current_desktop() == 2 and active() == hex(inner))
print('PASS: focus monitor on empty and occupied tags, no-op guards and manual return')
