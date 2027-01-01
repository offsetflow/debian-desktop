"""Mixed-DPI window transfers and shortcuts, only on the private XTEST display."""
import os
from pathlib import Path
import re
import subprocess

from input import Gdk, active, button, c, d, lib, mod, move, out, prop, root, until, wait, windows
from gi.repository import GdkX11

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


def check_terminal_fonts():
    # A late Fontconfig rule mimics the desktop's RGB preference in the private HOME.
    config = home / 'st-rgb.conf'
    config.write_text('''<fontconfig><include>/etc/fonts/fonts.conf</include>
        <match target="font"><edit name="rgba" mode="assign"><const>rgb</const></edit>
        <edit name="antialias" mode="assign"><bool>true</bool></edit></match></fontconfig>''')
    sample = '\033[?25l' + '\r\n'.join(
        f'\033[0;{style};97;40mAeWm中文' for style in ('0', '1', '3', '1;3'))
    focus(left)
    proc = subprocess.Popen(['st', '-e', '/bin/sh', '-c', 'printf %s "$1"; exec sleep 120',
                             'sh', sample], env=dict(os.environ, FONTCONFIG_FILE=str(config),
                                                     LC_ALL='C.UTF-8'))
    until(lambda: windows('st'), 5)
    win = int(windows('st')[0][0], 16)
    # Read the client's opaque black/white text directly, before blur or transitions.
    surface = GdkX11.X11Window.foreign_new_for_display(Gdk.Display.get_default(), win)

    def sample_pixels(size, expected=None):
        until(lambda: f'base size: {size} by {size}' in prop(win, 'WM_NORMAL_HINTS'), 5)
        hints = prop(win, 'WM_NORMAL_HINTS')
        cw, ch = map(int, re.search(r'resize increment: (\d+) by (\d+)', hints).groups())
        pixels = []

        def painted():
            img = Gdk.pixbuf_get_from_window(surface, size//2, size//2, 8*cw, 4*ch)
            if not img:
                return False
            data = img.get_pixels()
            stride, channels = img.get_rowstride(), img.get_n_channels()
            pixels.clear()
            for row in range(4):
                for col in (0, 4):  # Latin and fallback must both have antialiased strokes.
                    start = row*ch*stride + col*cw*channels
                    block = [data[i:i+3] for y in range(start, start+ch*stride, stride)
                             for i in range(y, y+4*cw*channels, channels)]
                    if not any(45 < p[0] < 220 for p in block):
                        return False
                    pixels.extend(block)
            return pixels == expected if expected is not None else True

        until(painted, 5)
        return pixels

    baseline = sample_pixels(16)
    assert any(max(p)-min(p) > 8 for p in baseline), 'no RGB control glyphs'
    send(win, left, right, 1)
    high = sample_pixels(32)
    assert all(max(p)-min(p) <= 1 for p in high), 'colored edge on HiDPI'
    send(win, right, left, 1)
    sample_pixels(16, baseline)
    focus(left)
    mod('Shift_L', 'c')
    proc.wait(timeout=5)
    print('PASS: st RGB / grayscale / RGB, regular, bold, italic and CJK fallback')


check_terminal_fonts()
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


def focus_monitor(name='right', report=False):
    tool = Path(os.environ['DEBIAN_DESKTOP_PREFIX'])/'lib/debian-desktop/desktop-randr'
    args = [tool, '--focus-monitor', name]
    if report:
        args.append('--report')
    return subprocess.check_output(args, text=True, timeout=3).split()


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
assert not focus_monitor('missing', report=True)
assert pointer.get_position()[1:] == (360, 230)
button(1, 1)
try:
    assert not focus_monitor(report=True)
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


def check_pointer(win, desktop, x, y):
    child, root_id = c.c_ulong(), c.c_ulong()
    coords = [c.c_int() for _ in range(5)]
    assert lib.XQueryPointer(d, lib.XDefaultRootWindow(d), c.byref(root_id), c.byref(child),
                             *(c.byref(v) for v in coords))
    # XQueryPointer finds the client below the pulse only with an empty input shape.
    assert child.value == win and active() == hex(win) and current_desktop() == desktop
    assert pointer.get_position()[1:] == (x, y)


def ring_mapped():
    # GTK realizes the XID at (0, 0) before positioning and mapping the popup.
    # The root tree includes unmapped windows, so only read geometry after map.
    rings = windows('LumenPointer')
    if not rings:
        return False
    ring, = rings
    info = subprocess.run(['xwininfo', '-id', ring[0]], capture_output=True, text=True)
    return 'Map State: IsViewable' in info.stdout


def ring_visible():
    capture = Gdk.pixbuf_get_from_window(root, 1920, 300, 123, 240)
    buf = capture.get_pixels()
    return sum(buf[i+2] > 170 and buf[i+1] > 140 and buf[i+2]-buf[i] > 55
               for i in range(0, len(buf)-2, 2*capture.get_n_channels())) > 50


# The warp above may trigger an automatic pulse. Establish the right-hand
# monitor and let that pulse finish before testing the independent KVM helper.
move(2800, 700, .15)
until(lambda: not windows('LumenPointer'), 3)
until(lambda: Gdk.pixbuf_get_from_window(root, 1924, 420, 1, 1).get_pixels()[:3] == b'DDD', 5)
assert not ring_visible()
move(1923, 420, .15)
assert not windows('LumenPointer'), 'same-monitor motion triggered a pulse'
bounds = focus_monitor(report=True)
assert bounds == ['1920', '0', '3840', '2160', '2'], bounds
helper = Path(os.environ['DEBIAN_DESKTOP_ROOT'])/'x11/kvm_follow.py'
with subprocess.Popen(['/usr/bin/python3', '-B', helper, '--rings', str(os.getpid()), *bounds]) as pulse:
    until(ring_mapped)
    popup, = windows('LumenPointer')
    assert popup[3:] == (1920, 300, 123, 240), popup
    check_pointer(outer, 10, 1923, 420)
    until(ring_visible, 2)
    assert pulse.wait(timeout=3) == 0
until(lambda: not windows('LumenPointer') and not ring_visible(), 3)
print('PASS: HiDPI pointer rings stay on one monitor, pass through input and disappear')


def cross_monitor(win, desktop, x, y, size):
    def blue_rings():
        # A ray from the cursor on the solid grey client crosses two blue arcs.
        row = Gdk.pixbuf_get_from_window(root, x, y, size//2, 1)
        data = row.get_pixels()
        blue = [data[i+2]-data[i] > 25 and data[i+2] > 105
                for i in range(0, len(data)-2, row.get_n_channels())]
        return sum(b and not a for a, b in zip([False] + blue, blue))

    lib.XSelectInput(d, win, 1 << 2)  # ButtonPressMask on our test client.
    move(x, y)
    until(ring_mapped)
    popup, = windows('LumenPointer')
    assert popup[3:] == (x-size//2, y-size//2, size, size), popup
    check_pointer(win, desktop, x, y)
    until(lambda: blue_rings() == 2)
    button(1, 1)
    button(1, 0)
    event = (c.c_long * 24)()  # XEvent
    assert lib.XCheckTypedWindowEvent(d, win, 4, c.byref(event)), 'click did not reach client'
    check_pointer(win, desktop, x, y)
    until(lambda: not windows('LumenPointer') and not blue_rings(), 3)


cross_monitor(inner, 2, 360, 230, 120)
print('PASS: focus monitor on empty and occupied tags, no-op guards and manual return')
cross_monitor(outer, 10, 3200, 780, 240)
print('PASS: automatic pointer rings in both directions, exact scale, click-through and cleanup')

# A brief excursion across the seam is not a handoff. On a deliberate
# crossing, move the existing cue instead of starting a second animation.
move(1918, 460, .015)
move(1922, 460, .18)
assert not windows('LumenPointer')
move(420, 400)
until(ring_mapped)
ring, = windows('LumenPointer')
move(920, 500)
until(lambda: any(w[0] == ring[0] and w[3:] == (860, 440, 120, 120)
                  for w in windows('LumenPointer')))
move(1980, 460)
until(lambda: any(w[0] != ring[0] and w[3:] == (1920, 340, 180, 240)
                  for w in windows('LumenPointer')))
assert len(windows('LumenPointer')) == 1
until(lambda: not windows('LumenPointer'))
print('PASS: seam debounce, pointer tracking and one clipped cue on reversal')


def visible_corners():
    # Parked corners remain mapped so the compositor can keep the pixmaps.
    return {w[3:] for w in windows('LumenFocus')
            if w[3]+w[5] > 0 and w[4]+w[6] > 0
            and w[3] < root.get_width() and w[4] < root.get_height()}


def focus_corners(win, area, desktop, scale):
    x, y, width, height, _ = area
    size = 46*scale
    expected = {(u, v, size, size) for u in (x, x+width-size) for v in (y, y+height-size)}
    # Both tags contain a single client. The corner must be input-transparent
    # even when the pointer lands directly on the illuminated stroke.
    px, py = x + 5*scale, y + 21*scale
    move(px, py)
    until(lambda: visible_corners() == expected, 4)
    check_pointer(win, desktop, px, py)
    until(lambda: not visible_corners(), 3)
    cached = windows('LumenFocus')
    assert len(cached) == 8 and all(w[3]+w[5] <= 0 for w in cached), cached
    for w in cached:
        assert 'IsViewable' in subprocess.check_output(['xwininfo', '-id', w[0]], text=True)
    return {w[0] for w in cached}


corners = focus_corners(inner, left, 2, 1)
assert focus_corners(outer, right, 10, 2) == corners
assert focus_corners(inner, left, 2, 1) == corners
print('PASS: focus corners follow DPI, pass through input and reuse parked pixmaps')
