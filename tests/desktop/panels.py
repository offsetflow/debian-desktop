"""Exercise the keyboard, calendar, launcher, notification centre and OSD."""
import os
import subprocess
import time
from pathlib import Path

from input import Gdk, active, click, combo, mod, prop, root, shot, until, wait, windows

ui = Path(os.environ['FIXTURE_REPO'])/'polybar'
assert str(ui).startswith('/tmp/lumen-desktop.')


def count(name):
    return int(subprocess.check_output(['dunstctl', 'count', name], text=True))


def capsule():
    for window in windows('LumenLevel'):
        if 'IsViewable' in subprocess.check_output(['xwininfo', '-id', window[0]], text=True):
            return window


def highlight():
    # Sample above the glyphs, away from the native underline. Look for the
    # centre of the composited blue fill, not the position of its X window.
    row = Gdk.pixbuf_get_from_window(root, 0, 6, 224, 1)
    data = row.get_pixels()
    blue = data[2::row.get_n_channels()]
    weights = [max(0, b-43) for b in blue]
    return round(sum(x*w for x,w in enumerate(weights))/max(1,sum(weights)))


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


for n in range(1, 4):
    mod('Shift_L', 'Return')
    until(lambda: len(windows('st')) == n, 3)
    wait(.4)
hints = prop(windows('st')[0][0], 'WM_NORMAL_HINTS')
assert 'base size: 16 by 16' in hints
assert min(w[4] for w in windows('st')) == 45
shot('tile')
mod('Shift_L', '2')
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
assert shown[3:] == (490, 684, 300, 52), shown
wait(.38)
img = shot('volume')
# Check the rendered 64% progress on each side of the expected end.
def blue_at(offset):
    i = (shown[4] + 26)*img.get_rowstride() + (shown[3] + offset)*img.get_n_channels()
    red, _, blue = img.get_pixels()[i:i+3]
    return blue > 205 and blue - red > 90

assert blue_at(142) and not blue_at(182), 'missing or incorrect audio fill'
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
