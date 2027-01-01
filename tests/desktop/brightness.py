"""Private Xvfb and stub brightness providers only."""
import os
from pathlib import Path
from input import Gdk, click, out, prop, root, shape_rectangles, until, wait, windows

home = Path.home()
assert str(home).startswith('/tmp/lumen-desktop.') and root.get_width() == 5760
assert os.environ['MONITOR'] == 'right'

def events(side):
    log = home/f'light-{side}.log'
    return log.read_text().splitlines() if log.exists() else []

def panel(side):
    x, y, w, h = (920, 0, 1000, 40) if side == 'left' else (4760, 0, 1000, 60)
    return Gdk.pixbuf_get_from_window(root, x, y, w, h)

until(lambda: events('left') and events('right'))
wait(2.6)
for name in ('left','right'):
    assert events(name) == ['get'], (name, events(name))
    panel(name).savev(str(out/f'{name}-before.png'), 'png', [], [])
print('PASS: one initial brightness read per monitor, no repeated reads while idle')
assert not windows('LumenLevel')

for side, edge in (('left', 1920), ('right', 5760)):
    # The fixture's cyan EN label immediately precedes the brightness control.
    img = panel(side)
    data = img.get_pixels()
    cols = [i % img.get_rowstride() // img.get_n_channels()
            for i in range(0, len(data), img.get_n_channels())
            if data[i+2] > 195 and data[i+2] - data[i] > 72]
    x = edge - img.get_width() + max(cols) + img.get_height()
    y = img.get_height() // 2
    other = 'left' if side == 'right' else 'right'
    before = events(other)
    click(x, y, 4)
    until(lambda: events(side) == ['get','up','get'])
    assert (home/f'light-{side}').read_text().strip() == '85'
    # The secondary retains its own OSD. Only the primary uses the island.
    cls = 'LumenLevel' if side == 'left' else 'LumenIsland'
    box = (810, 942, 300, 52) if side == 'left' else (3570, 0, 540, 276)
    until(lambda: any(w[3:] == box for w in windows(cls)))
    popup, = windows(cls)
    if side == 'right':
        until(lambda: prop(popup[0], '_LUMEN_ISLAND_STATE').endswith('"brightness"'))
        assert shape_rectangles(popup[0]) == [(0, 0, 540, 54)]
    else:
        assert prop(windows('LumenIsland')[0][0], '_LUMEN_ISLAND_STATE').endswith('"clock"')
    wait(.25)
    panel(side).savev(str(out/f'{side}-up.png'), 'png', [], [])
    Gdk.pixbuf_get_from_window(root, *box).savev(str(out/f'{side}-capsule.png'), 'png', [], [])
    click(x, y, 5)
    until(lambda: events(side)[-2:] == ['down','get'])
    assert (home/f'light-{side}').read_text().strip() == '80'
    assert windows(cls) == [popup]
    click(x, y, 1)
    until(lambda: events(side) == ['get','up','get','down','get','get'])
    assert events(other) == before
    print(f'PASS: {side} wheel and manual refresh do not touch {other}')
