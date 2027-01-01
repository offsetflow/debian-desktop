"""Real Chrome window transfers, with a blank offline profile on the Xvfb server."""
import os
from pathlib import Path
import re
import subprocess
import sys
from functools import partial

from input import active, combo, mod, move, prop, root, until, wait, windows

home = Path.home()
assert str(home).startswith('/tmp/lumen-desktop.') and root.get_width() == 5760
assert os.environ['MONITOR'] == 'right'
sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'scripts'))
import doctor

# Xvfb exposes one connector for both simulated physical monitors.
screens = [doctor.x11.monitors.Output('left', False, 1920, 1080),
           doctor.x11.monitors.Output('right', True, 3840, 2160, 1920)]
read = partial(doctor.query, env=os.environ)
launcher = home/'.local/bin/google-chrome'
launcher.symlink_to(Path(__file__).resolve().parents[2]/'x11/app-scale.py')
outer = (1920, 60, 3840, 2100)
inner = (0, 40, 1920, 1040)


def window():
    return next((w for w in windows() if w[2].lower() == 'google-chrome' and w[5] > 500), None)


def ready(geometries, kind):
    w = window()
    return (w and w[3:] in geometries and
            f' = {kind}, ' in prop(w[0], '_DWM_LUMEN_V1'))


def expect(geometry, kind):
    def settled():
        return ready((geometry,), kind)
    until(settled, 10)
    # Reject a late client resize after the WM's initial configure.
    wait(.35)
    assert settled(), (window(), geometry)
    info = subprocess.check_output(['xwininfo','-id',window()[0]], text=True)
    assert re.search(r'Border width:\s*0\b', info), info
    result = doctor.x11.chrome(read, prop(None, '_NET_CLIENT_LIST'), screens)
    assert result[0] == ('SKIP' if kind == 4 else 'OK'), result


def focus():
    w = window()
    move(w[3]+300, w[4]+220, .15)
    if active() != w[0]:
        mod('period')
    until(lambda: active() == w[0])


def transfer(geometry, kind):
    focus()
    mod('Shift_L', 'period')
    expect(geometry, kind)


move(3200, 500, .2)
proc = subprocess.Popen([
    launcher, f'--user-data-dir={home}/browser-profile', '--no-first-run',
    '--no-default-browser-check', '--disable-background-networking', '--disable-sync',
    '--disable-component-update', '--host-resolver-rules=MAP * ~NOTFOUND', '--disable-gpu',
    'about:blank'
], stdout=subprocess.DEVNULL)
try:
    # Before dwm manages the client Chrome can briefly advertise its requested
    # position on the left. Never send a transfer based on that provisional X.
    until(lambda: ready((inner, outer), 1), 15)
    if window()[3:] == inner:
        expect(inner, 1)
        transfer(outer, 1)
    expect(outer, 1)
    focus()
    wid = window()[0]

    def hidden():
        return '_NET_WM_STATE_HIDDEN' in prop(wid, '_NET_WM_STATE')

    mod('2')
    until(hidden, 5)
    mod('a')
    until(lambda: windows('DwmOverviewCard') and not hidden(), 5)
    combo('Escape')
    until(hidden, 5)
    mod('1')
    until(lambda: not hidden() and active() == wid, 5)
    expect(outer, 1)
    print('PASS: parked Chrome resumes for overview and on return')
    transfer(inner, 1)
    transfer(outer, 1)
    focus()
    mod('f')
    expect(outer, 4)
    transfer(inner, 1)
    transfer(outer, 4)
    focus()
    mod('t')
    expect(outer, 1)
    mod('Shift_L', 'f')
    transfer(inner, 4)
    transfer(outer, 4)
    focus()
    mod('Shift_L', 'f')
    expect(outer, 1)
    combo('F11')
    expect((1920, 0, 3840, 2160), 7)
    transfer((0, 0, 1920, 1080), 7)
    transfer((1920, 0, 3840, 2160), 7)
    focus()
    combo('F11')
    expect(outer, 1)
    print('PASS: Chrome tiled, floating layout, individual float and F11 round trips')
finally:
    if proc.poll() is None:
        proc.terminate()
        proc.wait(timeout=10)
