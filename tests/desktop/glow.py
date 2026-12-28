"""Measure compositor output in a private, black-background lab display."""
import os
import subprocess
from pathlib import Path
from input import (Gdk, active, check_focus_border, click, mod, prop, root,
                   shot, until, wait, windows)


def rgb(x, y):
    return tuple(Gdk.pixbuf_get_from_window(root,x,y,1,1).get_pixels()[:3])


def check_live_accent(right):
    # Keep the same focused client and untouched black background throughout.
    # Only a root property event can cause the halo to change colour here.
    atom = '_DWM_LUMEN_ACCENT'
    x, y = right[3], right[4]+140

    def expect(value, expected):
        args = ['-remove', atom] if value is None else ['-f', atom, '8s', '-set', atom, value]
        subprocess.run(['xprop', '-root', *args], check=True)
        target = bytes.fromhex(expected)

        def painted():
            rim, halo = rgb(x+1, y), rgb(x-1, y)
            peak = max(halo)
            return (max(abs(a-b) for a, b in zip(rim, target)) <= 4
                    and 30 <= peak <= 41
                    and all(abs(v-peak*t/255) <= 2 for v, t in zip(halo, target)))

        until(painted, 4)
        assert active() == right[0]
        assert max(abs(v-68) for v in rgb(x-6, y)) <= 4

    expect('#FF4020', 'ff4020')
    expect('#18ff59', '18ff59')
    expect('#18ff59x', '0a84ff')  # a valid prefix with trailing garbage
    expect('#FF4020', 'ff4020')
    expect('#85CCFF', '0a84ff')  # default palette retains the original rim
    expect('#18ff59', '18ff59')
    expect(None, '0a84ff')
    print('PASS: live frame and halo recolouring, inactive grey, invalid/default/deleted accent')


def check():
    apps=[]
    binary = Path(os.environ['DEBIAN_DESKTOP_PREFIX'])/'bin/st'

    def new(geom='52x15+320+225'):
        p = subprocess.Popen([str(binary), '-c', 'st', '-t', 'Halo', '-g', geom,
                              '-e', '/bin/sh', '-c',
                              r"printf '\033[38;2;120;231;176mdev\033[0m  ~  $ '; exec sleep 30"],
                             stderr=subprocess.DEVNULL)
        apps.append(p)
        until(lambda: len(windows('st'))==len(apps))
        wait(.55)

    try:
        new()
        new()
        left,right = sorted(windows('st'),key=lambda w:w[3])
        assert left[3]==5 and right[3]-left[3]-left[5]-6==5
        previous=[]
        for w, other in ((left,right),(right,left)):
            click(w[3]+110,w[4]+110)
            until(lambda: active()==w[0])
            wait(.32)
            check_focus_border(3, tolerance=4)
            sign = 1 if w==left else -1
            x = w[3] + (w[5]+6 if sign==1 else -1)
            y = w[4]+140
            gap = [rgb(x+k*sign,y) for k in range(5)]
            inactive=rgb(x+5*sign,y)
            print("tile",gap,"neighbor",inactive)
            blues = [c[2] for c in gap]
            assert 30 <= blues[0] <= 41 and blues[-1] <= 7
            assert blues==sorted(blues,reverse=True)
            assert max(abs(n-68) for n in inactive) <= 4
            assert gap[0][2]>gap[0][1]>gap[0][0]
            off = 1277 if sign==1 else 2
            assert max(rgb(off,y)) < 5
            previous.append(blues)
        shot('tiling')
        check_live_accent(right)
        mod('2')
        wait(.34)
        mod('f')
        wait(.15)
        new()
        floating=next(w for w in windows('st') if w[3]>=0)
        wid,_,_,x,y,width,height=floating
        assert prop(wid,'_DWM_LUMEN_V1').split(' = ')[1].startswith('4,')
        assert x>12 and y>12 and x+width+20<=root.get_width()
        click(x+100,y+100)
        wait(.32)
        assert active()==wid
        check_focus_border(3)
        shot('floating')
        # Check the distance from the window, not the displaced shadow center.
        sides = [(x-1, y+100, -1,0), (x+width+6, y+100, 1,0),
                 (x+120, y-1,0,-1), (x+120,y+height+6,0,1)]
        for x0,y0,dx,dy in sides:
            # One full Bayer period along each straight edge. Adjacent pixels
            # may differ by one code value, but the mean must still decay
            # monotonically and every pixel past the cutoff must be black.
            samples = []
            for i in range(11):
                band = [rgb(x0+i*dx+j*abs(dy), y0+i*dy+j*abs(dx))[2] for j in range(16)]
                assert max(band) - min(band) <= 1, band
                samples.append(sum(band)/len(band))
            print('float',samples)
            assert any(not value.is_integer() for value in samples), 'no sub-level shading'
            assert 44 <= samples[0] <= 57 and samples[0] > max(previous[0])
            assert samples==sorted(samples,reverse=True)
            assert max(samples[8:])==0
        print("PASS: focused 3px blue frame, 5px gap, 8px halo cutoff, four floating edges")
    finally:
        for p in apps:
            if p.poll() is None:
                p.terminate()
            p.wait(timeout=3)

if __name__=='__main__':
    check()
