"""Control centre integration on private Xvfb, device fixtures and Dunst."""
import ctypes as ct
from datetime import datetime
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import patch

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
from hub_input import Wheel
from instances import panels
import hub_view as view
import hub_wall_view as film
from gi.repository import GdkPixbuf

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
         'walls': (2814, 1656, 2052, 450), 'walls-left': (390, 804, 1140, 250)}


def shown(cls='LumenHub'):
    # GTK keeps the popup alive when dismissed. An XID alone doesn't mean visible.
    for window in windows(cls):
        info = subprocess.run(['xwininfo', '-id', window[0]], capture_output=True, text=True)
        if 'IsViewable' in info.stdout:
            return window


def page(name, side='right'):
    def ready():
        window = shown()
        key = ('walls' if side == 'right' else 'walls-left') if name == 'walls' else side
        expected = boxes[key]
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
    scale = width / (film.WIDTH if side.startswith('walls') else view.WIDTH)
    click(left + round(x*scale), top + round(y*scale), button)


def back():
    combo('Escape')
    page('home')


def wallpaper(index, side='right'):
    area = (1920, 60, 3840, 2100) if side == 'right' else (0, 40, 1920, 1040)
    def ready():
        window = shown('LumenWallPreview')
        return window and window[1] == f'LumenWallPreview {index}' and window[3:] == area
    until(ready, 6)
    # The visible bar and preview must be adjacent on the same output.
    bar = next(w for w in windows('Polybar') if w[1] == 'polybar-main_'+side)
    assert bar[3:6] == (area[0], 0, area[2]) and bar[4]+bar[6] == area[1], bar


def closed():
    until(lambda: not shown(), 5)


def value(filename):
    path = home/filename
    return path.read_text().strip() if path.is_file() else ''


def dunst(*args):
    return subprocess.check_output(['dunstctl', *args], text=True).strip()


def check_awake():
    # Exercise the actual X server timeout on our private Xvfb. Only logind
    # is stubbed here. The panel must leave the configured timeout intact.
    class Info(ct.Structure):
        _fields_ = [('window', ct.c_ulong), ('state', ct.c_int), ('kind', ct.c_int),
                    ('until', ct.c_ulong), ('idle', ct.c_ulong), ('mask', ct.c_ulong)]

    xss = ct.CDLL('libXss.so.1')
    info = Info()

    def query():
        assert xss.XScreenSaverQueryInfo(d, root.get_xid(), ct.byref(info))
        return info

    original = [ct.c_int() for _ in range(4)]
    lib.XGetScreenSaver(d, *(ct.byref(n) for n in original))
    try:
        lib.XSetScreenSaver(d, 1, 7, 1, 1)
        tap(426, 191)
        until(lambda: value('hub-awake') == 'on')
        combo('Escape')
        closed()
        until(lambda: query().idle >= 1300, 4)
        assert info.state == 0, 'screensaver activated while keeping awake'
        # A monitor change or live update replaces the bar and its GTK process.
        # The replacement must resume both inhibitors before the next popup.
        bars = list(panels())
        assert len(bars) == 2
        for pid in bars:
            subprocess.run(['polybar-msg', '-p', pid, 'cmd', 'restart'], check=True, timeout=3)
        until(lambda: value('hub-devices.log').count('systemd-inhibit ') == 2, 6)
        until(lambda: value('hub-awake') == 'on' and query().idle >= 1300, 4)
        assert info.state == 0, 'bar restart lost the idle inhibitor'
        # An explicit lock request must still work under the same inhibition.
        lib.XActivateScreenSaver(d)
        assert query().state == 1
        lib.XResetScreenSaver(d)
        combo('Super_L', 'space')
        page('home')
        tap(426, 191)
        until(lambda: value('hub-awake') == 'off')
        until(lambda: query().state == 1, 4)
    finally:
        lib.XSetScreenSaver(d, *original)
        lib.XResetScreenSaver(d)
        wait()
    print('PASS: keeping awake survives bar restart, allows manual lock and restores idle blanking',
          flush=True)


def smooth_scroll():
    # A trackpad gesture supplies fractions, not one full notch per event.
    changes = []
    control = SimpleNamespace(page='home', target=lambda _: 'audio', wheel=Wheel(),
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
    control.page = 'walls'
    control.walls = SimpleNamespace(move=changes.append)
    for i in range(8):
        control.target = lambda _: f'pic{i}'
        scroll(.125, 0)
    assert changes == [5, 1], changes


def check_gallery():
    # Drive the actual renderer on a small private X11 surface. A slow Xvfb
    # compositor must not cause a flaky wall-clock frame sampling test.
    preview = film.WallPreview()
    area = view.Box(40, 60, 256, 144)
    def paint():
        image = cairo.ImageSurface(cairo.FORMAT_ARGB32, area.w, area.h)
        preview.paint(None, cairo.Context(image))
        return bytes(image.get_data())

    def show(color, direction, index):
        image = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 64, 36)
        image.fill(color)
        preview.show_image(image, area, direction, index)

    with patch('time.monotonic', return_value=10.) as now:
        show(0xff0000ff, 1, 0)
        red = paint()
        show(0x0000ffff, 1, 1)
        assert preview.tick and paint() == red
        now.return_value += film.SLIDE_TIME/2
        half = paint()
        assert half[:400] == red[:400] and half[624:640] != red[624:640]
        show(0x00ff00ff, -1, 2)
        assert paint() == half, 'reversal jumped to the former target'
        now.return_value += film.SLIDE_TIME/2
        assert paint()[:400] != half[:400]
        preview.reset()
        assert not preview.tick and preview.incoming is preview.outgoing is preview.image is None
        show(0x00ff00ff, 1, 3)
        show(0xff0000ff, 1, 4)
        preview.remove_tick_callback(preview.tick)
        now.return_value += film.SLIDE_TIME + .01
        assert not preview.frame() and not preview.tick and preview.outgoing is None
        assert paint() == red
        if preview.get_screen().is_composited():
            called = []
            preview.confirm(lambda: called.append(True))
            preview.remove_tick_callback(preview.tick)
            now.return_value += film.FADE_TIME/2
            assert preview.frame() and not called
            assert 100 < paint()[3] < 155
            now.return_value += film.FADE_TIME
            assert not preview.frame() and preview.tick is None and called == [True]
    preview.reset()
    preview.destroy()
    walls = SimpleNamespace(items=list(range(15)), index=13, offset=lambda: 0)
    for i, x, y, scale, emphasis in film.slots(walls, 0):
        assert film.hit(walls, film.STRIP.x+x, film.STRIP.y+y) == f'pic{i}'
        # Top left of the unskewed box lies outside the visible mask.
        assert film.hit(walls, film.STRIP.x+x-61*scale, film.STRIP.y+y-38*scale) == 'panel'
    print('PASS: parallax midpoint, reversal, idle release and slanted hit masks')


def check_redraw(scale):
    # Compare actual invalidations with a full paint at a fixed animation time.
    panel = Hub(SimpleNamespace(lib=SimpleNamespace(panel_shortcut=lambda _: True),
                                awake_requested=False))
    panel.page = 'home'
    panel.clock_time = datetime(2026, 12, 31, 23, 59, 58)
    panel.timeline.show(view.HOME, 0, animate=False)
    panel.screen_label, panel.hover, panel.scale = 'Test', 'audio', scale
    panel.shaped = view.FRAME, True, scale
    w, h = round(view.WIDTH*scale), round(view.HEIGHT*scale)
    panel.box = view.Box(0, 0, w, h)
    image = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    direct = cairo.Context(image)
    direct.scale(scale, scale)
    view.glass(direct, view.FRAME, 1)
    assert image.get_data() == view.pane(scale).get_data()
    regions = []
    panel.queue_draw_area = lambda *rect: regions.append(rect)
    panel.queue_draw = lambda: regions.append((0, 0, w, h))

    def compare(*updated):
        assert regions and sum(a*b for _, _, a, b in regions) < w*h//2, regions
        before = panel.layers.copy()
        cr = cairo.Context(image)
        for box in regions:
            cr.rectangle(*box)
        cr.clip()
        panel.paint(None, cr)
        assert {k for k in panel.layers if panel.layers[k] is not before[k]} == set(updated)
        reference = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        panel.dirty.update(panel.cards.keys() - {'clock'})
        panel.paint(None, cairo.Context(reference))
        assert image.get_data() == reference.get_data(), (scale, updated)
        regions.clear()

    with patch('time.monotonic', return_value=10.) as now:
        panel.controls.values.update(audio=65, brightness=85, wifi=True, bluetooth=False)
        panel.controls_changed()
        now.return_value = 11.
        assert not panel.frame()
        panel.paint(None, cairo.Context(image))
        regions.clear()
        with patch('hub.datetime') as clock, patch('hub.GLib') as loop:
            before = bytes(image.get_data())
            clock.now.return_value = datetime(2026, 12, 31, 23, 59, 59, 250000)
            assert not panel.update_clock()
            loop.timeout_add.assert_called_once_with(750, panel.update_clock)
            compare()  # only the hands move, keeping every cached layer
            assert before != bytes(image.get_data())
            clock.now.return_value = datetime(2027, 1, 1)
            assert not panel.update_clock()
            with patch.object(view, 'text', wraps=view.text) as draw:
                compare('clock')
                labels = [call.args[1] for call in draw.call_args_list]
                assert '00:00' in labels and '周五  1 月 1 日' in labels
            panel.stop_clock()
            loop.source_remove.assert_called_once_with(loop.timeout_add.return_value)
            assert panel.clock_timer is None
        panel.controls.values['audio'] = 70
        panel.controls_changed()
        now.return_value = 11.08
        assert panel.frame()
        compare('audio')
        before = panel.level('audio')
        assert 65 < before < 70
        panel.controls.values['audio'] = 40
        panel.controls_changed()
        assert panel.level('audio') == before
        now.return_value = 11.25
        assert not panel.frame()
        assert panel.level('audio') == 40
        compare('audio')
        panel.controls.values['brightness'] = 75
        panel.controls_changed()
        now.return_value = 11.5
        assert not panel.frame()
        compare('brightness')
        panel.controls.values['muted'] = True
        panel.controls_changed()
        compare('audio')
        panel.motion(None, SimpleNamespace(x=326*scale, y=96*scale))
        compare('actions')
        panel.motion(None, SimpleNamespace(x=426*scale, y=96*scale))
        compare('actions')
        panel.motion(None, SimpleNamespace(x=145*scale, y=162*scale))
        assert (0, 0, w, h) in regions, 'changing the X11 shape needs a full paint'
    panel.close()


assert view.hand_angles(datetime(2027, 1, 1, 12)) == (0, 0, 0)
angles = view.hand_angles(datetime(2027, 1, 1, 15, 30, 15))
for angle, degrees in zip(angles, (105.125, 181.5, 90)):
    assert math.isclose(math.degrees(angle), degrees)
for scale in (1.25, 2.25):
    check_redraw(scale)
print('PASS: three hands, second-only updates and midnight rollover at both scales')
print('PASS: both scales match full paints, including the last meter frame and hover hints')
smooth_scroll()
check_gallery()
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
check_awake()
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
wallpaper(3)
tap(*film.CARDS['next'].center, side='walls')
wallpaper(1)
capture('walls')
tap(*film.STRIP.center, side='walls')
wallpaper(2)
combo('Left')
combo('Right')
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
combo('Super_L', 'y')
page('walls', 'left')
wallpaper(3, 'left')
tap(*film.STRIP.center, button=5, side='walls-left')
wallpaper(1, 'left')
combo('Escape')
page('home', 'left')
assert not shown('LumenWallPreview') and not value('hub-applied.log')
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
# Returning to Home changes the popup's position while mapped. On a second
# direct open GTK used to resize it but keep Home's top-left (3255, 513).
for _ in range(2):
    combo('Super_L', 'y')
    page('walls')
    wallpaper(3)
    back()
    combo('Escape')
    closed()
combo('Super_L', 'space')
page('home')
move(590, 460)
combo('Super_L', 'y')
page('walls', 'left')
wallpaper(3, 'left')
combo('Super_L', 'y')
closed()
move(3170, 360)
assert not value('hub-applied.log')
assert Hub.hint(SimpleNamespace(page='walls', toast='')) == ''
print('PASS: repeated Win+Y and cross-screen shortcut, no tip, Polybar remains visible')
combo('Super_L', 'y')
page('walls')
combo('Left')
wallpaper(2)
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
