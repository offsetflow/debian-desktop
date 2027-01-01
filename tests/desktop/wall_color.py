"""Exercise the palette on the private Xvfb and its real primary bar."""
from pathlib import Path
import subprocess

import cairo

from input import Gdk, active, mod, prop, root, until, wait, windows
import accent


def verify(ui, capsule):
    image = Path.home()/'color.png'
    # Tag 2 has only a borderless client. Keep the same tile focused on
    # tag 1 while feh changes the underlying wallpaper twice.
    mod('1')
    until(lambda: len([w for w in windows('st') if w[3] >= 0]) == 2)
    focused = active()
    _, _, _, x, y, _, height = next(w for w in windows('st') if w[0] == focused)
    edge = (x+1, y+height//2)

    def frame(target):
        pixels = Gdk.pixbuf_get_from_window(root, *edge, 1, 1).get_pixels()[:3]
        return all(abs(v-t) <= 4 for v, t in zip(pixels, target))

    def color(rgb):
        surface = cairo.ImageSurface(cairo.FORMAT_RGB24, 24, 14)
        ctx = cairo.Context(surface)
        ctx.set_source_rgb(*(v/255 for v in rgb))
        ctx.paint()
        surface.write_to_png(str(image))
        subprocess.run(['feh', '--no-fehbg', '--bg-fill', image], check=True)
        expected = accent.extract([int.from_bytes(rgb, 'big')])
        until(lambda: prop(None, accent.PROPERTY).endswith(f'(STRING) = "{expected}"'))
        accent.restore()
        assert accent.current == expected
        return bytes.fromhex(expected[1:])

    def marker(target):
        strip = Gdk.pixbuf_get_from_window(root, 0, 35, 290, 1)
        row = strip.get_pixels()
        return sum(max(abs(a-b) for a, b in zip(row[i:i+3], target)) < 6
                   for i in range(0, len(row)-2, strip.get_n_channels())) >= 12

    blue = bytes.fromhex('0a84ff')
    until(lambda: frame(blue), 4)
    orange = color(bytes.fromhex('ff5500'))
    until(lambda: marker(orange) and frame(orange), 4)
    subprocess.run([ui/'level.sh', 'audio', 'up'], check=True)
    until(capsule)
    wait(.33)
    x, y = capsule()[3:5]
    r, _, b = Gdk.pixbuf_get_from_window(root, x+142, y+18, 1, 1).get_pixels()[:3]
    assert r-b > 95, (r, b)
    violet = color(bytes.fromhex('aa00ff'))
    assert violet != orange
    until(lambda: marker(violet) and frame(violet), 4)
    subprocess.run(['xprop', '-root', '-remove', '_XROOTPMAP_ID'], check=True)
    until(lambda: '(STRING)' not in prop(None, accent.PROPERTY))
    until(lambda: marker(blue) and frame(blue), 4)
    assert active() == focused
    print('PASS: wallpaper-only colour sampling, live window border, KVM restore, workspace tint, OSD and fallback')
