"""Observe real dwm layout changes and Lumen frames on the private XTEST server."""
import os
from pathlib import Path
import re
import subprocess
import time

from input import (Gdk, active, button, c, click, combo, d, lib, mod, move, prop, root,
                   until, wait, watch_damage, windows)

assert (root.get_width(), root.get_height()) == (1280, 800)
log = Path.home()/'.cache/picom/picom.log'
colors = {}


def client(name, rgb):
    lib.XCreateSimpleWindow.restype = c.c_ulong
    win = lib.XCreateSimpleWindow(d, lib.XDefaultRootWindow(d), 40, 70, 480, 320, 0, 0, rgb)
    lib.XStoreName(d, win, name.encode())
    pair = b'motion-lab\0MotionLab\0'
    lib.XChangeProperty(d, win, lib.XInternAtom(d, b'WM_CLASS', 0),
                        lib.XInternAtom(d, b'STRING', 0), 8, 0, pair, len(pair))
    lib.XMapWindow(d, win)
    wait()
    until(lambda: active() == hex(win), 5)
    colors[hex(win)] = rgb.to_bytes(3, 'big')
    return hex(win)


def visible():
    return {w[0]: w[3:] for w in windows('MotionLab') if w[3] >= 0}


def hint(win):
    return [int(v, 0) for v in prop(win, '_DWM_LUMEN_V1').split(' = ')[1].split(', ')]


def events(start):
    with log.open('rb') as stream:
        stream.seek(start)
        return stream.read().decode(errors='replace')


def path(trace, win, kind):
    box = r'\((-?\d+),(-?\d+) (\d+)x(\d+)\)'
    match = re.search(rf'dwm motion {win} {kind} \d+ms {box} -> {box}', trace)
    assert match, (win, kind, [s for s in trace.splitlines() if 'dwm motion' in s][-12:])
    values = tuple(map(int, match.groups()))
    return values[:4], values[4:]


def matches(pixel, win):
    # The unfocused window is still composited at 95% opacity.
    return all(abs(a-b) < 20 for a, b in zip(pixel, colors[win]))


def stripe(y):
    row = Gdk.pixbuf_get_from_window(root, 0, y, 1280, 1)
    data, channels = row.get_pixels(), row.get_n_channels()
    return [data[i:i+3] for i in range(0, 1280*channels, 8*channels)]


def settled(master, stack):
    until(lambda: visible() == {master: left, stack: right}, 5)

    def clean():
        for y in (84, 245, 415, 594, 760):
            pixels = stripe(y)
            for win, (x, _, width, _) in ((master, left), (stack, right)):
                if not all(matches(pixel, win) for pixel in pixels[x//8+3:(x+width)//8-2]):
                    return False
        return True

    until(clean, 5)
    wait(.3)
    assert clean(), ('stale surface after settling', master, stack)


def switch(tag, outgoing, incoming, direction):
    start = log.stat().st_size
    mod(str(tag))
    settled(green, incoming)
    trace = events(start)
    for win, kind in ((outgoing, 'tag-out'), (incoming, 'tag-in')):
        src, dst = path(trace, win, kind)
        assert (dst[0] - src[0])*direction > 0, (kind, src, dst)
        assert abs(dst[0] - src[0]) < right[2] // 3, (kind, src, dst)
    assert f'dwm motion {green} tag-' not in trace
    assert not hint(green)[1] & 1 and hint(outgoing)[1] & 1 and not hint(incoming)[1] & 1


def overview(select=None):
    previous = active()
    start = log.stat().st_size
    mod('a')
    # Green belongs to two tags, with one independent thumbnail in each.
    until(lambda: len(windows('DwmOverviewCard')) == 4, 5)
    cards = [(hex(hint(w[0])[-1]),w) for w in windows('DwmOverviewCard')]
    assert sorted(win for win, _ in cards) == sorted([green, green, red, blue])
    halves = [card[3] for win, card in cards if win == green]
    assert min(halves) < 420 < max(halves), halves

    def selected():
        return [(win, card[0]) for win, card in cards if hint(card[0])[1] & 8]

    def thumbnail(win, card):
        x, y, w, h = card[3:]
        image = Gdk.pixbuf_get_from_window(root, x+w//2, y+h//2, 1, 1)
        return matches(image.get_pixels()[:3], win)

    def repaint(win, color):
        colors[win] = color.to_bytes(3, 'big')
        lib.XSetWindowBackground(d, int(win, 0), color)
        lib.XClearWindow(d, int(win, 0))
        wait()
        until(lambda: all(thumbnail(w, card) for w, card in cards if w == win), 4)

    until(lambda: all(thumbnail(win, card) for win, card in cards), 5)
    until(lambda: [w for w, _ in selected()] == [previous])
    wait(.3)
    if select:
        for _ in range(len(cards)):
            old = selected()
            if [w for w, _ in old] == [select]:
                break
            combo('Tab')
            until(lambda: len(selected()) == 1 and selected() != old)
        assert [w for w, _ in selected()] == [select]
        wait(.2)
    else:
        repaint(blue, 0xe4b628)  # off-tag, repainted while hidden
        repaint(blue, 0x2238e4)
        repaint(green, 0x22bfe4)  # both copies must update together
        repaint(green, 0x22e422)
        print('PASS: live damage on hidden and shared windows')
    combo('Return' if select else 'Escape')
    until(lambda: not windows('DwmOverviewCard') and not windows('DwmOverviewBackdrop'), 5)
    until(lambda: active() == (select or previous))
    settled(green, select or red)
    trace = events(start)
    final = visible()
    for win, card in cards:
        path(trace, card[0], 'overview-in')
        _, dst = path(trace, card[0], 'overview-out')
        if win in final:
            # XGetGeometry excludes both borders from the width and height.
            x, y, width, height = final[win]
            info = subprocess.check_output(['xwininfo', '-id', win], text=True)
            extra = 2 * int(re.search(r'Border width:\s*(\d+)', info)[1])
            expected = x, y, width+extra, height+extra
            assert all(abs(a-b) <= 1 for a, b in zip(dst, expected)), (win, dst, expected)


move(640, 15)  # Keep pointer focus off all moving clients.
red = client('Red', 0xE42222)
wait(.4)
single = visible()[red]
start = log.stat().st_size
green = client('Green', 0x22E422)
until(lambda: len(visible()) == 2)
left, right = visible()[red], visible()[green]
assert left[0] < 100 and right[0] > 640 and left[2] > right[2]
settled(red, green)
full, tile = path(events(start), red, 'split')
assert full == single and tile[:2] == left[:2] and tile[2] < full[2]
start = log.stat().st_size
lib.XDestroyWindow(d, int(green, 0))
wait()
until(lambda: visible() == {red: single})
until(lambda: f'dwm motion {red} split ' in events(start))
assert path(events(start), red, 'split') == (tile, full)
wait(.75)
shadow = f'Created shared tile shadow {full[2]}x{full[3]}'
assert events(0).count(shadow) == 1, 'full-size shadow was not reused on close'
assert f'Reusing tile snapshot {full[2]}x{full[3]}' in events(start), 'lost full-size snapshot storage'
for y in (84, 415, 760):
    assert all(matches(p, red) for p in stripe(y)), 'stale pixels after expanding a single tile'
print('PASS: split and restore cover the work area without residual frames')
green = client('Green', 0x22E422)
settled(red, green)
split_shadow = f'Created shared tile shadow {tile[2]}x{tile[3]}'
assert events(0).count(split_shadow) == 1, 'split column shadow was not reused'

# Observe a moving edge rather than assuming a particular frame number or duration.
# Three swaps allow a slow software renderer to miss a sample during one transition.
intermediate = False
for master, stack in ((green, red), (red, green), (green, red)):
    start = log.stat().st_size
    mod('Return')
    end = time.monotonic() + .4
    while time.monotonic() < end and not intermediate:
        edge = next((8*i for i, p in enumerate(stripe(380)) if matches(p, master)), None)
        intermediate = edge is not None and left[0]+20 < edge < right[0]-20
        wait(.006)
    settled(master, stack)
    assert active() == master
    trace = events(start)
    src, dst = path(trace, master, 'swap')
    back_src, back_dst = path(trace, stack, 'swap')
    assert src[0] > dst[0] and (src, dst) == (back_dst, back_src)
assert intermediate, 'master change jumped directly between endpoints'
print('PASS: master swap moves through an intermediate frame and settles cleanly')

mod('Control_L', 'Shift_L', '2')  # Green belongs to both tags.
mod('2')
until(lambda: set(visible()) == {green})
blue = client('Blue', 0x2238E4)
settled(green, blue)
switch(1, blue, red, 1)
switch(2, red, blue, -1)
switch(1, blue, red, 1)
start = log.stat().st_size
mod('2')
until(lambda: f'dwm motion {blue} tag-in' in events(start))
mod('1')  # Interrupt the transition and check for stale content on both tiles.
settled(green, red)
print('PASS: forward, backward and reversed tag switches preserve a shared client')

overview()
overview(blue)
assert prop(None, '_NET_CURRENT_DESKTOP').split()[-1] == '1'
print('PASS: overview thumbnails, cancellation and activation of an off-tag client')


def overview_drag():
    mod('a')
    until(lambda: len(windows('DwmOverviewCard')) == 4, 5)
    wait(.4)
    def mask():
        return int(prop(green, '_DWM_LUMEN_CLIENT_V1').split(' = ')[1].split(', ')[1])
    def drag(cancel=False):
        # Move only the second copy of the shared client into vacant tag 3.
        p = max((w for w in windows('DwmOverviewCard') if hint(w[0])[-1] == int(green, 0)),
                key=lambda w: w[3])
        move(p[3] + p[5]//2, p[4] + p[6]//2)
        button(1, True)
        move(1040, 225)
        until(lambda: windows('DwmOverviewLift'))
        if cancel:
            combo('Escape')
        button(1, False)
        until(lambda: not windows('DwmOverviewLift'))
        return p[0]
    drag(cancel=True)
    assert mask() == 3 and windows('DwmOverviewBackdrop')
    # Red lives on tag 1 only. Keeping its XID is insufficient if every
    # drop replaces its backing pixmap and clears the whole card.
    idle = next(w for w in windows('DwmOverviewCard') if hint(w[0])[-1] == int(red, 0))
    with watch_damage([idle]) as changed:
        moved = drag()
        until(lambda: mask() == 5)
        until(lambda: any(w[0] == moved and w[3] > 820 and hint(w[0])[-1] == int(green,0)
                          for w in windows('DwmOverviewCard')))
        assert len(windows('DwmOverviewCard')) == 4
        wait(.45)
        assert idle in windows('DwmOverviewCard') and not changed(), 'unrelated card redrawn'
        # A real change must still reach the reused card through its subscription.
        lib.XClearWindow(d, int(red, 0))
        wait()
        until(changed)
    print('PASS: unrelated thumbnail stays untouched on drop and still receives damage')
    click(1040, 225)
    until(lambda: not windows('DwmOverviewBackdrop') and active()==green)
    assert prop(None, '_NET_CURRENT_DESKTOP').endswith('= 2')
    assert not windows('DwmOverviewFrame')
    print('PASS: cancelled drag, preserved shared membership and reflow to an empty workspace')

    # An application without WM_DELETE_WINDOW must never be killed by middle click.
    mod('a')
    until(lambda: windows('DwmOverviewFrame'))
    wait(.33)
    click(1040, 225, 2)
    assert len(windows('MotionLab')) == 3
    delete = lib.XInternAtom(d,b'WM_DELETE_WINDOW',0)
    atoms = (c.c_ulong*1)(delete)
    lib.XSetWMProtocols(d,int(green,0),atoms,1)
    wait()
    click(1040, 225, 2)
    class Message(c.Structure):
        _fields_ = [('type',c.c_int),('serial',c.c_ulong),('send',c.c_int),
                    ('display',c.c_void_p),('window',c.c_ulong),('atom',c.c_ulong),
                    ('format',c.c_int),('data',c.c_long*5),('pad',c.c_long*24)]
    msg = Message()
    until(lambda: lib.XCheckTypedWindowEvent(d,int(green,0),33,c.byref(msg)))
    assert msg.atom == lib.XInternAtom(d,b'WM_PROTOCOLS',0) and msg.data[0] == delete
    lib.XDestroyWindow(d,int(green,0))
    wait()
    until(lambda: len(windows('DwmOverviewCard')) == 2)
    assert windows('DwmOverviewBackdrop')
    combo('space')
    combo('9')
    until(lambda: not windows('DwmOverviewBackdrop'))
    assert prop(None, '_NET_CURRENT_DESKTOP').endswith('= 8')
    mod('a')
    until(lambda: windows('DwmOverviewFrame') and windows('DwmOverviewFrame')[0][3]>600)
    combo('Escape')
    until(lambda: not windows('DwmOverviewBackdrop'))
    print('PASS: middle-click requests normal close and refreshes both copies')


def overview_resources():
    task = Path('/proc')/os.environ['LAB_DWM_PID']
    assert (task/'exe').readlink() == Path.home()/'verified/prefix/bin/dwm'

    def sockets():
        result = set()
        for fd in (task/'fd').iterdir():
            try:
                target = os.readlink(fd)
            except FileNotFoundError:
                continue
            if target.startswith('socket:'):
                result.add(target)
        return result

    def closed():
        return sockets() == baseline and not any(
            w[2].startswith('DwmOverview') for w in windows())

    baseline = sockets()
    assert baseline
    for _ in range(5):
        mod('a')
        until(lambda: len(windows('DwmOverviewCard')) == 2)
        assert len(sockets() - baseline) == 1, 'expected a single DAMAGE connection'
        combo('Escape')
        until(closed)
    print('PASS: five overview cycles release all overlay windows and the DAMAGE connection')


overview_drag()
overview_resources()
