"""Exercise the keyboard, calendar, launcher, notification centre and OSD."""
import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cairo

from input import Gdk, active, click, combo, mod, prop, root, shot, until, wait, windows

ui = Path(os.environ['FIXTURE_REPO'])/'polybar'
assert str(ui).startswith('/tmp/lumen-desktop.')
sys.path.insert(0, str(ui/'widgets'))
from selection import Box, Selection


def count(name):
    return int(subprocess.check_output(['dunstctl', 'count', name], text=True))


def capsule():
    for window in windows('LumenIsland'):
        if prop(window[0], '_LUMEN_ISLAND_STATE').endswith(('"volume"', '"brightness"')):
            return window


def highlight():
    # Sample above the glyphs, away from the native underline. Look for the
    # centre of the composited blue fill, not the position of its X window.
    row = Gdk.pixbuf_get_from_window(root, 0, 6, 224, 1)
    data = row.get_pixels()
    blue = data[2::row.get_n_channels()]
    weights = [max(0, b-43) for b in blue]
    return round(sum(x*w for x,w in enumerate(weights))/max(1,sum(weights)))


def same_label_focus():
    # Changing focus between terminals must not wake every desktop-name observer.
    log = Path.home()/'names.log'
    with log.open('w') as stream, subprocess.Popen(
            ['stdbuf', '-oL', 'xprop', '-root', '-spy', '_NET_DESKTOP_NAMES'], stdout=stream) as spy:
        try:
            until(lambda: log.stat().st_size)
            for key in ('j', 'k'):
                before = active()
                mod(key)
                until(lambda: active() != before)
            mod('Shift_L', '2')
            until(lambda: log.read_text().splitlines()[-1].count('   Term  ') == 2)
            assert spy.poll() is None
            assert len(log.read_text().splitlines()) == 2, log.read_text()
        finally:
            spy.terminate()
    print('PASS: unchanged terminal labels stay quiet, moving to a new tag publishes once')


def delayed_underline():
    # A first read may still see the old tag. Drive timers deterministically
    # so a slow software renderer cannot turn this into a timing assertion.
    box = Box(0, 0, 3840, 60)
    left, right = (77, 290), (525, 738)
    panel = SimpleNamespace(bar=1, bounds=box, drain=None, first=lambda _: 1,
                            numbers=lambda _: (0, 60, 0, 60), frame=lambda _: box,
                            underline=Mock(side_effect=[left, left, right, right]))
    with patch('selection.GLib.timeout_add', return_value=1) as timer, \
            patch('time.monotonic', return_value=10.) as now:
        bar = Selection(panel)
        bar.current, bar.desktop = (1, box), 0
        bar.origin = bar.target = bar.span = left
        bar.box, bar.start = Box(0, 0, 1920, 54), 0
        bar.add_tick_callback = Mock(return_value=1)
        regions = []
        bar.queue_draw_area = lambda *rect: regions.append(rect)
        bar.queue_draw = lambda: regions.append((0, 0, 1920, 54))
        for delay, elapsed, expected in [(10, 0, left), (17, 30, left),
                                         (17, 47, right), (38, 85, right)]:
            ms, callback, *args = timer.call_args.args
            assert ms == delay, (delay, ms)
            timer.reset_mock()
            now.return_value = 10+elapsed/1000
            callback(*args)
            assert bar.target == expected
        assert not timer.called
        bar.add_tick_callback.assert_called_once()
        image = cairo.ImageSurface(cairo.FORMAT_ARGB32, 1920, 54)
        reference = image.create_similar_image(cairo.FORMAT_ARGB32, 1920, 54)
        for surface in (image, reference):
            bar.paint(None, cairo.Context(surface))
        for i in range(1, 22):
            now.return_value = 10.085+i/60
            if i == 6:
                bar.follow(1, box, left)
            moving = bar.advance(None, None)
            cr = cairo.Context(image)
            for rect in regions:
                cr.rectangle(*rect)
                assert rect[2] < right[1]-left[0], rect
            cr.clip()
            regions.clear()
            bar.paint(None, cr)
            # Repaint the whole original travel corridor on the same backing
            # surface, including the portion abandoned on reversal.
            ref = cairo.Context(reference)
            ref.rectangle(left[0], 0, right[1]-left[0]+2, 54)
            ref.clip()
            bar.paint(None, ref)
            assert image.get_data() == reference.get_data(), i
            if not moving:
                break
        assert not moving and bar.span == left
        # If Polybar stays behind for the entire burst, check once more.
        # An unchanged empty tag must not leave a timer running forever.
        for desktop, final in enumerate((left, right)):
            panel.first = Mock(return_value=desktop)
            panel.underline = Mock(side_effect=[left, left, final])
            bar.schedule()
            for elapsed in (0, .10, .20):
                now.return_value = 12+desktop+elapsed
                assert timer.called
                _, callback, *args = timer.call_args.args
                timer.reset_mock()
                callback(*args)
            assert not timer.called and bar.target == final
        bar.tick = None  # The mock tick ID is not a registered GTK callback.
        bar.close()
    print('PASS: late underline, short retry, partial paints and rapid reversal')


def slide():
    until(lambda: 85 <= highlight() <= 105)
    first = highlight()
    intermediate = False
    for tag in ('2','1'):
        mod(tag)
        deadline = time.monotonic()+.36
        frames = []
        while time.monotonic() < deadline:
            frames.append(highlight())
            wait(.008)
        print('workspace', tag, 'blue centres', list(dict.fromkeys(frames)), flush=True)
        intermediate |= any(first+4 < x < first+26 for x in frames)
        until(lambda: abs(highlight() - (first+31 if tag=='2' else first)) < 5)
    assert intermediate, 'selection jumped directly between labels'
    # Interrupt, then click the real native target through the decoration.
    mod('2')
    wait(.05)
    mod('1')
    wait(.34)
    assert abs(highlight()-first)<5
    click(169,18)
    until(lambda: prop(None,'_NET_CURRENT_DESKTOP').endswith('= 1'))
    click(55,18)
    until(lambda: prop(None,'_NET_CURRENT_DESKTOP').endswith('= 0'))
    wait(.4)
    assert abs(highlight()-first)<5
    print('PASS: sliding workspace fill, rapid reversal and native clicks')


delayed_underline()
for n in range(1, 4):
    mod('Shift_L', 'Return')
    until(lambda: len(windows('st')) == n, 3)
    wait(.4)
hints = prop(windows('st')[0][0], 'WM_NORMAL_HINTS')
assert 'base size: 16 by 16' in hints
assert min(w[4] for w in windows('st')) == 45
shot('tile')
same_label_focus()
wait(.45)
slide()
mod('p')
until(lambda: windows('dmenu'))
wait(.32)
shot('dmenu')
assert prop(None,'_NET_DESKTOP_NAMES').count('   Term  ') == 2
subprocess.run([ui/'level.sh', 'audio', 'up'], check=True)
assert not capsule() and not count('displayed'), 'blocked overlay must not fall back to Dunst'
combo('Escape')
until(lambda: not windows('dmenu'))
previous = active()
mod('a')
until(lambda: len(windows('DwmOverviewCard')) == 3)
wait(.4)
combo('Right')
combo('Tab')
wait(.3)
shot('overview')
combo('Escape')
until(lambda: not windows('DwmOverviewCard'))
assert active() == previous
mod('a')
until(lambda: len(windows('DwmOverviewCard')) == 3)
combo('Right')
combo('Return')
until(lambda: not windows('DwmOverviewCard'))
assert active() in {w[0] for w in windows('st')}
print('PASS: st padding, dmenu, overview keyboard selection and cancellation')
wait(.4)
click(635,18)
until(lambda: windows('DesktopCalendar'), 3)
wait(.6)
assert windows('DesktopCalendar')[0][3] > 100
assert windows('DesktopCalendar')[0][4] == 47
shot('calendar')
combo('Escape')
until(lambda: not windows('DesktopCalendar'))
previous = active()
subprocess.run([ui/'level.sh', 'audio', 'up'], check=True)
until(capsule)
shown = capsule()
assert shown[3:] == (460, 0, 360, 184), shown
assert not windows('LumenLevel')
wait(.38)
img = shot('volume')
# Check the rendered 64% progress on each side of the expected end.
def blue_at(offset):
    i = (shown[4] + 18)*img.get_rowstride() + (shown[3] + offset)*img.get_n_channels()
    red, _, blue = img.get_pixels()[i:i+3]
    return blue > 205 and blue - red > 90

assert blue_at(166) and not blue_at(214), 'missing or incorrect audio fill'
subprocess.run([ui/'level.sh', 'audio', 'down'], check=True)
assert capsule() == shown and active() == previous
assert count('displayed') == 0
until(lambda: not capsule())
assert count('history') == 0  # OSD updates never fill the notification inbox.
subprocess.run(['dunstify', '-a', 'DesktopTest', '-t', '350', '已收到通知'], check=True)
until(lambda: count('history') == 1)
subprocess.run([ui/'notification-center.sh', 'toggle'], check=True)
until(lambda: windows('DesktopNotificationCenter'), 3)
wait(.75)
assert windows('DesktopNotificationCenter')[0][3] > 600
assert windows('DesktopNotificationCenter')[0][4] == 47
shot('center')
combo('Escape')
until(lambda: not windows('DesktopNotificationCenter'))
subprocess.run([ui/'level.sh', 'brightness', 'up'], check=True)
until(capsule)
assert not count('displayed')
until(lambda: not capsule())
assert count('history') == 1
subprocess.run(['dunstify','-a','DesktopTest','-u','critical','测试警示'],check=True)
until(lambda: count('displayed') == 1)
subprocess.run(['dunstctl', 'close'], check=True)
until(lambda: count('history') == 2)
print('PASS: calendar, notification history and level OSD')

# Exercise the real X11 wallpaper path after the default blue checks. A root
# screenshot would pick the terminals instead of the fully obscured image.
from wall_color import verify
verify(ui, capsule)

# Real feh wallpaper plus opaque terminals: the grid must retain the backing
# wallpaper, never the source clients, in its vacant cells. The frame shares
# the sampled colour with the active bar.
import accent
default = ui.parent/'wallpapers/wallhaven-o5zmwm_1920x1080.png'
subprocess.run(['feh', '--no-fehbg', '--bg-fill', default], check=True)
until(lambda: '(STRING)' in prop(None, accent.PROPERTY), 4)
accent.restore()
target = bytes.fromhex(accent.current[1:])
mod('a')
until(lambda: windows('DwmOverviewFrame') and len(windows('DwmOverviewCard')) == 3, 4)


def themed_frame():
    _, _, _, x, y, w, h = windows('DwmOverviewFrame')[0]
    pix = Gdk.pixbuf_get_from_window(root, x, y, 80, 80)
    buf = pix.get_pixels()
    return sum(max(abs(a-b) for a,b in zip(buf[i:i+3],target)) < 10
               for i in range(0,len(buf)-2,pix.get_n_channels())) > 35


until(themed_frame, 5)
wait(.6)
img = shot('overview-wallpaper')
# Upper-right cell is vacant and has image detail in both axes.
line = img.get_pixels()
assert len({line[y*img.get_rowstride()+x*img.get_n_channels():
                 y*img.get_rowstride()+x*img.get_n_channels()+3]
            for y in range(164, 320, 6) for x in range(902, 1190, 7)}) > 60
combo('Escape')
until(lambda: not windows('DwmOverviewBackdrop'))
print('PASS: monitor wallpaper and matching frame accent in overview')
