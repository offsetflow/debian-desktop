"""Test the installed lock on a private X server. Never request authentication."""
import os
from pathlib import Path
import select
import subprocess

from input import combo, out, shot, until, wait, windows

mode = os.environ['LAB_DETAILS']
home = Path.home()
assert str(home).startswith('/tmp/lumen-desktop.')
prefix = Path(os.environ['DEBIAN_DESKTOP_PREFIX'])
program = prefix/'bin/lock-screen'
assert program.resolve() == Path(os.environ['FIXTURE_REPO'])/'lockscreen/lock.sh'
cache = Path(os.environ['XDG_RUNTIME_DIR'])/'dwm-lumen-lock/wallpaper.png'

if mode != 'fallback':
    subprocess.run([program, '--preview', out/'backdrop.png'], check=True)
    assert cache.is_file() and not (cache.stat().st_mode & 0o077)
subprocess.run(['xprop', '-root', '-f', '_DWM_LUMEN_MUSIC', '32c',
                '-set', '_DWM_LUMEN_MUSIC', '1'], check=True)
until(lambda: windows('LumenPlayer'))
wait(.25)
if mode == 'sleep':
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
until(lambda: windows('i3lock'), 5)
wait(.8)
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
        # The ring is rendered by i3lock, the central lock by the background renderer.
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
