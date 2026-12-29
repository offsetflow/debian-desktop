"""Mixed-DPI Xvfb measurements. Never connect to a user's desktop or devices."""
from collections import defaultdict
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

from input import (Gdk, active, button, c, combo, d, lib, mod, move, root,
                   shape_rectangles, until, wait, watch_damage, windows, xt)

home = Path.home()
prefix = Path(os.environ['DEBIAN_DESKTOP_PREFIX'])
assert (home.parent == Path('/tmp') and home.name.startswith('lumen-desktop.')
        and os.environ['LAB_DETAILS'] == 'benchmark' and prefix == home/'verified/prefix'
        and os.environ['DBUS_SYSTEM_BUS_ADDRESS'] == f'unix:path={home}/no-system-bus'
        and os.environ['LIBGL_ALWAYS_SOFTWARE'] == '1')
assert (root.get_width(), root.get_height()) == (5760, 2160)
sys.path.insert(0, str(prefix/'share/debian-desktop/polybar/widgets'))
import hub_walls

samples = defaultdict(list)
root_id = lib.XDefaultRootWindow(d)


def measure(key, n):
    samples[key].append(round(n, 3))


def since(start):
    return (time.monotonic()-start)*1000


def trigger(*keys):
    """Send one chord without the waits deliberately used by functional tests."""
    codes = [lib.XKeysymToKeycode(d, lib.XStringToKeysym(k.encode())) for k in keys]
    assert all(codes)
    start = time.monotonic()
    for code in codes:
        assert xt.XTestFakeKeyEvent(d, code, True, 0)
    for code in reversed(codes):
        assert xt.XTestFakeKeyEvent(d, code, False, 0)
    lib.XFlush(d)
    return start


def observe(condition, limit=8):
    end = time.monotonic()+limit
    while time.monotonic() < end:
        if condition():
            return
        time.sleep(.001)
    raise AssertionError(f'timed out waiting for {condition}')


def processes():
    # The two native programs use a unique fixture prefix. Get the shared
    # system binary PIDs and the primary widget from our two private bars.
    tasks = {}
    for p in Path('/proc').glob('[0-9]*'):
        try:
            exe = (p/'exe').readlink()
        except OSError:
            continue
        if exe in (prefix/'bin/dwm', prefix/'bin/lumen-dwm-compositor'):
            tasks[exe.name] = p
    for side in ('left', 'right'):
        props = subprocess.check_output(['xprop', '-name', 'polybar-main_'+side,
                                         '_NET_WM_PID', '_DWM_LUMEN_DETAILS'], text=True)
        for key, name in [('_NET_WM_PID', side), ('_DWM_LUMEN_DETAILS', 'widgets')]:
            match = re.search(key+r'\(CARDINAL\) = (\d+)', props)
            if match:
                task = Path('/proc')/match[1]
                assert os.fsencode('HOME='+str(home)) in (task/'environ').read_bytes().split(b'\0')
                tasks[name] = task
    assert set(tasks) == {'dwm', 'lumen-dwm-compositor', 'left', 'right', 'widgets'}
    return tasks


def memory(task, field):
    return int(re.search('^'+field+r':\s+(\d+) kB', (task/'status').read_text(), re.M)[1])/1024


def idle(tasks):
    def read():
        cpu = switches = 0
        for task in tasks.values():
            stat = (task/'stat').read_text().rsplit(')', 1)[1].split()
            cpu += int(stat[11])+int(stat[12])
            # Voluntary context switches are a proxy for activity, not a
            # hardware wakeup counter. Count the five main threads only.
            switches += int(re.search(r'^voluntary_ctxt_switches:\s+(\d+)',
                                      (task/'status').read_text(), re.M)[1])
        return time.monotonic(), cpu, switches

    a, ticks, switches = read()
    for _ in range(3):
        time.sleep(2)
        b, nticks, nswitches = read()
        measure('idle_cpu', (nticks-ticks)*100/(os.sysconf('SC_CLK_TCK')*(b-a)))
        measure('idle_switches', (nswitches-switches)/(b-a))
        measure('idle_rss', sum(memory(p, 'VmRSS') for p in tasks.values()))
        a, ticks, switches = b, nticks, nswitches


def hub(widget):
    # Bright clock strokes become visible even before the animation settles.
    def bright():
        strip = Gdk.pixbuf_get_from_window(root, 3480, 670, 210, 56)
        return max(strip.get_pixels()[2::strip.get_n_channels()]) > 60

    for _ in range(4):
        observe(lambda: not bright())
        start = trigger('Super_L', 'space')
        observe(bright)
        measure('hub_visible', since(start))
        wait(.55)
        combo('Escape')
        observe(lambda: not bright())
        measure('hub_rss', memory(widget, 'VmRSS'))
        wait(.35)

    wallpaper = hub_walls.DEFAULT
    token = hub_walls.Gio.Cancellable.new()
    images = Path(os.environ['XDG_DATA_HOME'])/'debian-desktop/wallpapers'
    images.mkdir(parents=True, exist_ok=True)
    for i in range(5):
        # Identical bytes, separate file paths. Exclude directory and copy costs.
        shutil.copyfile(wallpaper, images/f'frame{i}.png')
        start = time.monotonic()
        image = hub_walls.load_image(wallpaper, hub_walls.PREVIEW, token)
        assert image is not None
        measure('wall_decode', since(start))
    combo('Super_L', 'y')
    until(lambda: windows('LumenWallPreview'), 8)
    wait(.6)
    for _ in range(4):
        combo('Left')
        wait(.16)
    until(lambda: any(w[1] == 'LumenWallPreview 2' for w in windows('LumenWallPreview')), 8)
    wait(1)
    measure('wall_peak', memory(widget, 'VmHWM'))
    combo('Super_L', 'y')
    wait(.6)
    assert not (home/'hub-applied.log').exists()


def tile(color):
    lib.XCreateSimpleWindow.restype = c.c_ulong
    win = lib.XCreateSimpleWindow(d, root_id, 2220, 100, 480, 320, 0, 0, color)
    pair = b'benchmark\0LumenBench\0'
    lib.XChangeProperty(d, win, lib.XInternAtom(d, b'WM_CLASS', 0),
                        lib.XInternAtom(d, b'STRING', 0), 8, 0, pair, len(pair))
    lib.XStoreName(d, win, b'benchmark')
    lib.XMapWindow(d, win)
    wait()
    until(lambda: active() == hex(win), 5)


def workspaces():
    # Two clients per workspace. Alternate opaque red and blue, then measure
    # visible colour changes well away from borders, bars, shadows and labels.
    move(2640, 26)
    for tag in range(1, 7):
        mod(str(tag))
        for _ in range(2):
            tile(0xe42222 if tag % 2 else 0x2238e4)
    until(lambda: len(windows('LumenBench')) == 12)
    wait(1)
    log = home/'.cache/picom/picom.log'
    for tag in (1, 2, 1, 2, 1):
        offset = log.stat().st_size
        start = trigger('Alt_L', str(tag))
        def changed():
            pixel = Gdk.pixbuf_get_from_window(root, 2730, 550, 1, 1).get_pixels()
            return (pixel[0]-pixel[2]) * (1 if tag == 1 else -1) > 80
        observe(changed)
        measure('tag_visible', since(start))
        wait(.55)
        # Compare render starts only within one transition. A software
        # renderer has no hardware presentation or dropped-frame feedback.
        with log.open('rb') as stream:
            stream.seek(offset)
            trace = stream.read()
        times = [((int(h)*60+int(m))*60+int(s))*1000+int(ms)
                 for h, m, s, ms in re.findall(
                     rb'(\d\d):(\d\d):(\d\d)\.(\d{3}) draw_callback_impl VERBOSE \] Render start,', trace)]
        assert times, 'no render timestamps in isolated Lumen log'
        for a, b in zip(times, times[1:]):
            measure('tag_frame', (b-a) % 86400000)


class Configure(c.Structure):
    _fields_ = [('type', c.c_int), ('serial', c.c_ulong), ('send', c.c_int),
                ('display', c.c_void_p), ('event', c.c_ulong), ('window', c.c_ulong),
                ('x', c.c_int), ('y', c.c_int), ('rest', c.c_long*24)]


def overview():
    # SubstructureNotify on the private root: timestamp the frame's MapNotify,
    # not the end of xwininfo or the 230 ms animation.
    lib.XSelectInput(d, root_id, 1 << 19)
    event = Configure()
    lib.XFetchName.argtypes = [c.c_void_p, c.c_ulong, c.POINTER(c.c_char_p)]
    def mapped():
        while lib.XCheckTypedEvent(d, 19, c.byref(event)):  # MapNotify
            name = c.c_char_p()
            if lib.XFetchName(d, event.window, c.byref(name)):
                try:
                    if name.value == b'workspace focus':
                        return True
                finally:
                    lib.XFree(name)
        return False

    for i in range(4):
        start = trigger('Alt_L', 'a')
        observe(mapped)
        measure('overview_map', since(start))
        wait(.7)
        if i < 3:
            combo('Escape')
            until(lambda: not windows('DwmOverviewFrame'))
            wait(.6)
    frame, = windows('DwmOverviewFrame')
    area = sum(w*h for _, _, w, h in shape_rectangles(frame[0]))
    measure('corner_area', area*100/(frame[5]*frame[6]))
    assert 0 < area < frame[5]*frame[6]*.15
    cards = windows('DwmOverviewCard')
    assert len(cards) == 12
    # Move the leftmost card in row two between workspaces 4 and 2.
    target = min((w for w in cards if w[4] > 1100), key=lambda w: w[3])
    wid = int(target[0], 16)
    lib.XSelectInput(d, root_id, 0)
    lib.XSelectInput(d, wid, 1 << 17)  # StructureNotifyMask

    def configured():
        return lib.XCheckTypedWindowEvent(d, wid, 22, c.byref(event))

    for i in range(8):
        x, y, width, height = next(w[3:] for w in windows('DwmOverviewCard') if w[0] == target[0])
        move(x+width//2, y+height//2)
        button(1, True)
        destination = (3800, 690) if i%2 == 0 else (2580, 1570)
        move(*destination)
        until(lambda: windows('DwmOverviewLift'), 4)
        wait(.45)
        while configured():
            pass
        with watch_damage(cards) as count:
            start = time.monotonic()
            assert xt.XTestFakeButtonEvent(d, 1, False, 0)
            lib.XFlush(d)
            observe(lambda: configured() and (event.x >= 3200 if i%2 == 0 else
                                              event.x < 3200 and event.y > 1100))
            measure('drop_configure', since(start))
            wait(.65)
            redrawn = count()
            assert redrawn < len(cards), 'drop invalidated every thumbnail'
            measure('drop_redrawn', redrawn)
    combo('Escape')
    until(lambda: not windows('DwmOverviewFrame'))


move(3170, 360, 1)
tasks = processes()
idle(tasks)
hub(tasks['widgets'])
workspaces()
overview()
Path(os.environ['LAB_BENCHMARK_FILE']).write_text(json.dumps(samples, allow_nan=False))
print('PASS: mixed DPI, private desktop benchmark')
