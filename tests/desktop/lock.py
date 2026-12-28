"""Test the installed lock on a private X server. Never request authentication."""
import os
from pathlib import Path
import select
import subprocess
import time

from input import Gdk, combo, out, root, shot, until, wait, windows

mode = os.environ['LAB_DETAILS']
home = Path.home()
assert str(home).startswith('/tmp/lumen-desktop.')
prefix = Path(os.environ['DEBIAN_DESKTOP_PREFIX'])
program = prefix/'bin/lock-screen'
assert program.resolve() == Path(os.environ['FIXTURE_REPO'])/'lockscreen/lock.sh'
cache = Path(os.environ['XDG_RUNTIME_DIR'])/'dwm-lumen-lock/wallpaper.png'


def check_clock_fade():
    # Sample only the clock strip. The bright stroke intensity survives slight
    # vertical motion, antialiasing and changes to the actual minute displayed.
    assert (root.get_width(), root.get_height()) == (1280, 800)
    samples = []
    middle = None
    deadline = time.monotonic() + 1.2
    while time.monotonic() < deadline:
        frame = Gdk.pixbuf_get_from_window(root, 400, 160, 480, 150)
        red = frame.get_pixels()[::frame.get_n_channels()]
        level = sorted(red)[-128]
        samples.append(level)
        if 130 <= level <= 215 and middle is None:
            middle = frame
        wait(.014)

    # Require more than a single jump from wallpaper to a finished clock.
    # Use ranges rather than expecting the compositor to deliver a fixed FPS.
    print('Clock stroke levels', list(dict.fromkeys(samples)), flush=True)
    assert middle is not None, 'missing intermediate clock frame'
    middle.savev(str(out/'clock-fading.png'), 'png', [], [])
    assert min(samples[-3:]) >= 230 and max(samples[-3:])-min(samples[-3:]) <= 6
    assert any(130 <= a < b-12 and b <= 225
               for i,a in enumerate(samples) for b in samples[i+1:]), 'clock jumped to full brightness'
    print('PASS: clock fades in and settles at full brightness')


if mode != 'fallback':
    subprocess.run([program, '--preview', out/'backdrop.png'], check=True)
    assert cache.is_file() and not (cache.stat().st_mode & 0o077)
subprocess.run(['xprop', '-root', '-f', '_DWM_LUMEN_MUSIC', '32c',
                '-set', '_DWM_LUMEN_MUSIC', '1'], check=True)
until(lambda: windows('LumenPlayer'))
wait(.25)
if mode == 'sleep':
    combo('Alt_L', 'a')
    until(lambda: windows('DwmOverviewBackdrop'))
    readfd, writefd = os.pipe()
    child = subprocess.Popen([program], pass_fds=(writefd,),
                             env=dict(os.environ, XSS_SLEEP_LOCK_FD=str(writefd)))
    os.close(writefd)
    with os.fdopen(readfd, 'rb') as reader:
        assert select.select([reader], [], [], 4)[0] and reader.read(1) == b''
    assert child.poll() is None
    assert Path(f'/proc/{child.pid}/exe').resolve() == (prefix/'bin/i3lock-color').resolve()
    print('PASS: installed locker closed the inherited sleep descriptor')
else:
    combo('Alt_L', 'Shift_L', 'l')
until(lambda: windows('i3lock'), 8)
assert not windows('DwmOverviewBackdrop')
if mode == 'lock':
    check_clock_fade()
else:
    wait(1.2)
img = shot('lock')
w, h = img.get_width(), img.get_height()
assert windows('i3lock')[0][3:] == (0, 0, w, h)
for player in windows('LumenPlayer'):
    assert 'IsUnMapped' in subprocess.check_output(['xwininfo', '-id', player[0]], text=True)
data = img.get_pixels()
stride, channels = img.get_rowstride(), img.get_n_channels()
heads = [(w//2,h,1)]
if mode == 'lock-dual':
    heads = [(640,800,1),(1920,800,1)]
if mode == 'lock-hidpi':
    heads = [(960,1080,1),(3840,2160,1.5)]
    assert (w,h)==(5760,2160)
clock_widths = []
for center, height, scale in heads:
    margin = round(height*.30)
    start, end = (center-margin)*channels, (center+margin)*channels
    for top, bottom in ((.20,.388), (.39,.465), (.655,.74)):
        count = sum(c > 184 for y in range(int(height*top), int(height*bottom))
                    for c in data[y*stride+start:y*stride+end:channels])
        assert count > 35, (center, top, count)
    if mode == 'lock-hidpi':
        cols = [x for x in range(center-margin,center+margin)
                if any(data[y*stride+x*channels] > 202
                       for y in range(int(height*.20),int(height*.388)))]
        clock_widths.append(max(cols)-min(cols)+1)
        # i3lock draws both the ring and its central lock at the per-head scale.
        cy = round(height*.59)
        radii = [x for x in range(30,92)
                 if data[cy*stride+(center+x)*channels+2] > 185]
        expected_radius = (1080 * 48 // 1000 + 1.5) * scale
        assert radii and abs(max(radii)-expected_radius) < 3,(center,radii)
if clock_widths:
    print('Clock widths in pixels',clock_widths)
    assert 1.43 < clock_widths[1]/clock_widths[0] < 1.57
    print('PASS: separately scaled clocks and aligned rings on 1080p and 4K')
if mode == 'fallback':
    assert not cache.exists()
    assert max(data[20*stride+20*channels:20*stride+23*channels]) < 65
print('PASS: screen covered, player hidden, clock, date and unlock prompt on each head')
