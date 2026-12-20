"""Exercise the keyboard, calendar, launcher, notification centre and OSD."""
import os
import subprocess
from pathlib import Path

from input import active, click, combo, mod, prop, shot, until, wait, windows

ui = Path(os.environ['FIXTURE_REPO'])/'polybar'
assert str(ui).startswith('/tmp/lumen-desktop.')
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
mod('p')
until(lambda: windows('dmenu'))
wait(.32)
shot('dmenu')
assert prop(None,'_NET_DESKTOP_NAMES').count('   Term  ') == 2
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
subprocess.run([ui/'level.sh', 'audio', 'up'], check=True)
wait(.38)
shot('volume')
def count(name):
    return int(subprocess.check_output(['dunstctl', 'count', name], text=True))
assert count('displayed') == 1
until(lambda: count('displayed') == 0)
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
until(lambda: count('displayed') == 1)
until(lambda: count('displayed') == 0)
assert count('history') == 1
subprocess.run(['dunstify','-a','DesktopTest','-u','critical','测试警示'],check=True)
until(lambda: count('displayed') == 1)
subprocess.run(['dunstctl', 'close'], check=True)
until(lambda: count('history') == 2)
print('PASS: calendar, notification history and level OSD')
