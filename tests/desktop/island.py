"""Exercise the primary island without opening any real applications or devices."""
import os
from pathlib import Path
import runpy
import subprocess
import sys
import time

from input import (Gdk, active, c, click, combo, d, lib, mod, move, prop, root,
                   shape_rectangles, shot, until, wait, watch_damage, windows)

repo = Path(os.environ['FIXTURE_REPO'])
assert str(repo).startswith('/tmp/lumen-desktop.')
assert os.environ['DBUS_SESSION_BUS_ADDRESS'].startswith('unix:path=/tmp/dbus-')
assert (root.get_width(), root.get_height()) == (1280, 800)
root_id = lib.XDefaultRootWindow(d)
lib.XCreateSimpleWindow.restype = c.c_ulong


def client():
    win = lib.XCreateSimpleWindow(d, root_id, 60, 80, 420, 330, 0, 0, 0xEEEEEE)
    pair = b'island-test\0IslandTest\0'
    lib.XChangeProperty(d, win, lib.XInternAtom(d, b'WM_CLASS', 0),
                        lib.XInternAtom(d, b'STRING', 0), 8, 0, pair, len(pair))
    lib.XMapWindow(d, win)
    wait()
    until(lambda: active() == hex(win), 4)
    return win


def visible():
    for row in windows('LumenIsland'):
        info = subprocess.run(['xwininfo', '-id', row[0]], text=True, capture_output=True)
        if 'IsViewable' in info.stdout and row[3]+row[5] > 0 and row[4]+row[6] > 0:
            return row


def expect(mode):
    until(lambda: visible() and prop(wid, '_LUMEN_ISLAND_STATE').endswith(f'"{mode}"'), 4)
    assert active() == hex(main), 'island took focus'


def pointer_target(y):
    move(640, y)
    parent, child = c.c_ulong(), c.c_ulong()
    fields = [c.c_int() for _ in range(5)]
    assert lib.XQueryPointer(d, root_id, c.byref(parent), c.byref(child),
                             *(c.byref(v) for v in fields))
    return child.value


def elapsed_label():
    # The left time stamp must change independently of the seek bar.
    return Gdk.pixbuf_get_from_window(root, x+26, 82, 39, 22).get_pixels()


def level(kind, value):
    display = os.environ['DISPLAY'].rsplit(':', 1)[1].split('.')[0]
    subprocess.run(['busctl', '--user', 'call', 'org.lumen.Levels.d'+display,
                    '/org/lumen/Levels', 'org.lumen.Levels', 'Show', 'ssu',
                    os.environ['MONITOR'], kind, str(value)], check=True)


def toggle_samples():
    # A white client behind the panel makes the growing dark glass measurable.
    # Count covered pixels below the bar, excluding the clock and its glyphs.
    click(640, 18, 3)
    samples = []
    end = time.monotonic() + .58
    while time.monotonic() < end:
        strip = Gdk.pixbuf_get_from_window(root, 640, 43, 1, 145)
        samples.append(sum(v < 160 for v in strip.get_pixels()[::strip.get_rowstride()]))
        wait(.012)
    return samples


move(640, 18)
main = client()
until(visible, 4)
island = visible()
wid, _, _, x, y, width, height = island
assert abs(x+width/2 - 640) <= 1 and y == 0, island
expect('clock')
wait(.75)
strip = [(0, 0, width, 36)]
assert shape_rectangles(wid) == strip, shape_rectangles(wid)
assert pointer_target(100) == main, 'transparent canvas intercepted the client'
assert pointer_target(18) == int(wid, 16)
shot('island-clock')

# No island damage should be necessary to open and close a second tile. Allow
# one retry if the actual clock minute advanced while taking the measurement.
for attempt in range(2):
    minute = time.localtime().tm_min
    with watch_damage([island]) as changes:
        second = client()
        wait(.4)
        lib.XDestroyWindow(d, second)
        wait(.7)
        changed = changes()
    if not changed or minute == time.localtime().tm_min:
        break
assert not changed, 'island repainted during ordinary split / restore'
assert visible() == island
expect('clock')
print('PASS: clock centred, transparent input and no island damage during a split and restore')

opening = toggle_samples()
expect('player')
assert shape_rectangles(wid) == [(0, 0, width, height)]
assert opening[-1] > 70 and any(8 < n < opening[-1]-8 for n in opening), opening
assert pointer_target(100) == int(wid, 16)
shot('island-player')
closing = toggle_samples()
expect('clock')
assert shape_rectangles(wid) == strip
assert closing[-1] < 4 and any(8 < n < opening[-1]-8 for n in closing), closing
assert pointer_target(100) == main
assert visible() == island, 'animation changed the native window or its geometry'
click(640, 18)
until(lambda: windows('DesktopCalendar'), 4)
combo('Escape')
until(lambda: not windows('DesktopCalendar'))
expect('clock')
print('PASS: intermediate player frames, stable X window, focus and calendar')

for control, mode in [('audio', 'volume'), ('brightness', 'brightness')]:
    subprocess.run([repo/'polybar/level.sh', control, 'up'], check=True)
    expect(mode)
    wait(.32)
    assert shape_rectangles(wid) == strip
    shot('island-'+mode)
for i in range(12):
    level('brightness' if i < 3 else 'audio', 89+i)
    wait(.035)
expect('volume')
wait(.4)
with watch_damage([island]) as changes:
    for _ in range(14):
        level('audio', 100)
        wait(.025)
    wait(.1)
    assert changes() == 0, 'repeated identical readings restarted the animation'
expect('clock')
wait(.45)
assert visible() == island
print('PASS: meter bursts stay in the bar, identical readings do not repaint')

subprocess.run(['dunstify', '-a', 'IslandTest', '-t', '500', '测试通知'], check=True)
expect('notification')
until(lambda: subprocess.check_output(['dunstctl', 'count', 'history']).strip() == b'1')
expect('clock')
print('PASS: notification event shown and original retained in Dunst history')

player = subprocess.Popen([sys.executable, Path(__file__).with_name('mpris_fixture.py')])
actions = Path.home()/'actions'
try:
    until(actions.is_file)
    subprocess.run(['busctl', '--user', 'call', 'org.mpris.MediaPlayer2.spotify.fixture',
                    '/org/mpris/MediaPlayer2', 'org.mpris.MediaPlayer2.Player', 'PlayPause'],
                   check=True)
    expect('mini')
    wait(.45)
    assert shape_rectangles(wid) == strip
    shot('island-mini')
    click(640, 18)
    expect('player')
    wait(.45)
    label = elapsed_label()
    until(lambda: elapsed_label() != label, 3)
    click(702, 135)
    until(lambda: 'Next Playing 1' in actions.read_text())
    click(640, 93)
    until(lambda: 'SetPosition Playing 1' in actions.read_text())
    assert 116000000 < int(actions.read_text().split()[-1]) < 120000000
    expect('player')
    click(640, 18)
    expect('mini')
finally:
    player.terminate()
    player.wait(timeout=3)
expect('clock')
print('PASS: private MPRIS playback, track change, seek, collapse and service shutdown')

# Reuse CAVA's real EWMH fullscreen request on our own X11 client.
os.environ['WINDOWID'] = hex(main)
with runpy.run_path(str(repo/'cava/start'))['fullscreen_terminal']():
    until(lambda: '_NET_WM_STATE_FULLSCREEN' in prop(hex(main), '_NET_WM_STATE'))
    until(lambda: not visible())
    assert pointer_target(18) == main
until(lambda: '_NET_WM_STATE_FULLSCREEN' not in prop(hex(main), '_NET_WM_STATE'))
expect('clock')
mod('b')
until(lambda: not visible())
mod('b')
expect('clock')
assert shape_rectangles(wid) == strip
lib.XDestroyWindow(d, main)
wait()
print('PASS: fullscreen and hidden bar suppress the island and restore it on exit')
