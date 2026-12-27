"""Control centre integration on private Xvfb, device fixtures and Dunst."""
import ctypes as ct
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace

import cairo
from input import Gdk, button, click, combo, d, key, lib, move, out, root, until, wait, windows

home = Path.home()
assert str(home).startswith('/tmp/lumen-desktop.') and root.get_width() == 5760
assert os.environ['DBUS_SYSTEM_BUS_ADDRESS'] == f'unix:path={home}/no-system-bus'
for command in ('nmcli', 'bluetoothctl', 'pamixer', 'systemd-inhibit'):
    assert Path(shutil.which(command)).resolve() == home/'.local/bin/hub-device'

# Small deterministic gallery, generated from the packaged album-art fallback.
sys.path.insert(0, str(Path(os.environ['FIXTURE_REPO'])/'polybar/widgets'))
from cover import landscape
from hub import Hub

gallery = Path(os.environ['XDG_DATA_HOME'])/'debian-desktop/wallpapers'
gallery.mkdir(parents=True, exist_ok=True)
apps = Path(os.environ['XDG_DATA_HOME'])/'applications'
apps.mkdir(parents=True, exist_ok=True)
probe = home/'probe'
probe.write_text('#!/usr/bin/python3 -B\nimport os, pathlib\n'
                 'home = pathlib.Path.home()\n'
                 'for fd, name in [(1,"log-out"), (2,"log-err")]:\n'
                 '    (home/name).write_text(os.readlink(f"/proc/self/fd/{fd}"))\n'
                 '(home/"fixture-started").touch()\n')
probe.chmod(0o700)
(apps/'hub-fixture.desktop').write_text(
    '[Desktop Entry]\nName=LumenFixture\nType=Application\n'
    f'Exec={probe}\n')
for name, night in [('Aurora', True), ('Evening', False)]:
    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, 640, 360)
    landscape(cairo.Context(surface), 0, -140, 640, night)
    surface.write_to_png(str(gallery/(name + '.png')))

boxes = {'right': (3255, 513, 1170, 1134), 'left': (635, 225, 650, 630),
         'walls': (3255, 950, 1170, 1134)}


def shown(cls='LumenHub'):
    # GTK keeps the popup alive when dismissed. An XID alone doesn't mean visible.
    for window in windows(cls):
        info = subprocess.run(['xwininfo', '-id', window[0]], capture_output=True, text=True)
        if 'IsViewable' in info.stdout:
            return window


def page(name, side='right'):
    def ready():
        window = shown()
        expected = boxes['walls' if name == 'walls' else side]
        return window and window[1] == 'LumenHub ' + name and window[3:] == expected
    until(ready, 6)
    wait(.38)


def capture(name):
    # On software GLX a full 5760x2160 frame can trail the map event.
    def image():
        return Gdk.pixbuf_get_from_window(root, *boxes.get(name, boxes['right']))
    def painted():
        frame = image()
        return sum(b > 190 for b in frame.get_pixels()[2::frame.get_n_channels()]) > 500
    until(painted, 6)
    wait(.5)
    image().savev(str(out/(name + '.png')), 'png', [], [])


def tap(x, y, button=1, side='right'):
    left, top, width, _ = boxes[side]
    click(left + round(x*width/520), top + round(y*width/520), button)


def back():
    combo('Escape')
    page('home')


def closed():
    until(lambda: not shown(), 5)


def value(filename):
    path = home/filename
    return path.read_text().strip() if path.is_file() else ''


def dunst(*args):
    return subprocess.check_output(['dunstctl', *args], text=True).strip()


def smooth_scroll():
    # A trackpad gesture supplies fractions, not one full notch per event.
    changes = []
    control = SimpleNamespace(target=lambda _: 'audio', wheel=(None, 0, 0),
                              controls=SimpleNamespace(adjust_audio=changes.append))
    def scroll(dx, dy):
        Hub.scroll(control, None, SimpleNamespace(direction=Gdk.ScrollDirection.SMOOTH,
                                                  get_scroll_deltas=lambda: (True, dx, dy)))
    scroll(1, .1)
    for _ in range(7):
        scroll(0, -.125)
    assert not changes
    scroll(0, -.125)
    assert changes == [5]


smooth_scroll()
move(1954, 25)
button(3, 1)
wait(.16)
assert not shown()
button(3, 0)
page('home')
click(2900, 316)
closed()
move(3170, 360)
key('Super_L', 1)
key('space', 1)
page('home')
for _ in range(12):
    wait(.08)
    assert shown(), 'held Super+Space toggled repeatedly'
key('space', 0)
key('Super_L', 0)
until(lambda: 'bluetoothctl show' in value('hub-devices.log'))
assert not value('light-right') and not value('light-left') and not value('hub-awake')
capture('home')
wid = int(shown()[0], 16)
ext = ct.CDLL('libXext.so.6')
code, error = ct.c_int(), ct.c_int()
assert ext.XShapeQueryExtension(d, ct.byref(code), ct.byref(error))
ext.XShapeSelectInput(d, ct.c_ulong(wid), ct.c_ulong(1))
combo('Super_L', 'r')
page('search')
back()
event = (ct.c_long*24)()
changes = 0
while lib.XCheckTypedWindowEvent(d, ct.c_ulong(wid), code, ct.byref(event)):
    changes += 1
assert changes <= 4, f'{changes} X Shape events during a single round trip'
print('PASS: search round trip shape changes', changes, flush=True)
tap(217, 303, 4)
until(lambda: value('hub-audio') == '70')
wait(.25)
(home/'hub-audio').write_text('15\n')
tap(217, 303, 5)
until(lambda: value('hub-audio') == '10')
tap(217, 303, 6)
tap(217, 303, 7)
wait(.25)
assert value('hub-audio') == '10'
tap(251, 303)
until(lambda: value('hub-audio') == '50')
tap(301, 351, 4)
until(lambda: value('light-right') == '85')
until(lambda: 'up\nget\nget' in value('light-right.log'), 4)  # readback + bar hook
assert not value('light-left') and not shown('LumenLevel')
assert dunst('count', 'displayed') == dunst('count', 'history') == '0'
tap(301, 71)  # Rectangle corner outside the painted Wi-Fi circle.
wait(.2)
assert value('hub-wifi') == 'enabled'
for x, file, off, on in [(326, 'hub-wifi', 'disabled', 'enabled'),
                          (426, 'hub-bluetooth', 'no', 'yes')]:
    tap(x, 96)
    until(lambda: value(file) == off)
    tap(x, 96)
    until(lambda: value(file) == on)
for paused in ('true', 'false'):
    tap(326, 191)
    until(lambda: dunst('is-paused') == paused)
for state in ('on', 'off'):
    tap(426, 191)
    until(lambda: value('hub-awake') == state)
print('PASS: explicit level and device controls, private Dunst, no duplicate OSD', flush=True)

for x, name, command in [(326, 'wifi', 'connection show'), (426, 'bluetooth', 'devices Paired')]:
    tap(x, 96, 3)
    page(name)
    until(lambda: command in value('hub-devices.log'))
    before = value('hub-devices.log').count(command)
    tap(440, 77)
    until(lambda: value('hub-'+name) in ('disabled', 'no'))
    wait(.24)
    tap(160, 140)
    wait(.2)
    assert not value('hub-unexpected.log')
    tap(440, 77)
    until(lambda: value('hub-devices.log').count(command) > before)
    back()
for x, y, name in [(145, 162, 'clock'), (205, 427, 'notes'), (95, 427, 'search')]:
    tap(x, y)
    page(name)
    if name == 'notes':
        subprocess.run(['dunstify', '-t', '350', 'Lumen test notification'], check=True)
        until(lambda: dunst('count', 'history') == '1')
        wait(3)
        combo('Delete')
        until(lambda: dunst('count', 'history') == '0')
    else:
        capture(name)
    back()

tap(315, 427)
page('walls')
combo('Right')
until(lambda: shown('LumenWallPreview'), 6)
capture('walls')
back()
until(lambda: not shown('LumenWallPreview'))
assert not value('hub-applied.log')
print('PASS: all home destinations, wallpaper preview cancels without applying', flush=True)

tap(425, 427)
page('home', 'left')
tap(301, 351, 5, 'left')
until(lambda: value('light-left') == '75')
assert value('light-right') == '85'
combo('Super_L', 'space')
closed()
move(190, 450)
combo('Super_L', 'space')
page('home', 'left')
combo('Escape')
closed()
print('PASS: switch screens and reopen on pointer, independent 1.25x/2.25x controls', flush=True)

move(3170, 360)
combo('Super_L', 'r')
page('search')
for char in 'lumenfixture':
    combo(char)
wait(.25)
combo('Return')
until(lambda: (home/'fixture-started').exists())
assert value('log-out') == value('log-err') == '/dev/null'
closed()
print('PASS: typing a desktop entry launches the selected fixture', flush=True)
for key, name in [('r', 'search'), ('n', 'notes'), ('w', 'wifi'), ('b', 'bluetooth')]:
    combo('Super_L', key)
    page(name)
    back()
    combo('Escape')
    closed()
combo('Super_L', 'y')
page('walls')
combo('Left')
until(lambda: (shown('LumenWallPreview') or ['', ''])[1] == 'LumenWallPreview 2', 6)
assert not value('hub-applied.log')
combo('Return')
# In this HOME both gallery files sort before the packaged default.
expected = str(gallery/'Evening.png')
state = Path(os.environ['XDG_STATE_HOME'])/'debian-desktop'
until(lambda: value(state/'wallpaper') == expected, 5)
assert value(state/'wallpaper-mode') == 'static'
assert value('hub-applied.log') == expected
assert not value('hub-unexpected.log'), value('hub-unexpected.log')
print('PASS: direct shortcuts, nested Escape, Enter applies exactly the selected wallpaper')
page('home')
# A lock initiated outside the panel must dismiss it and take over the grabs.
locker = subprocess.Popen([Path(os.environ['DEBIAN_DESKTOP_PREFIX'])/'bin/lock-screen'])
until(lambda: windows('i3lock'), 8)
closed()
wait(.5)
assert locker.poll() is None
print('PASS: external locker preempts the open dashboard')
