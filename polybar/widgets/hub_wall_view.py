"""The gallery's inclined filmstrip and on-demand X11 wallpaper transition."""
import math
import time

import cairo

import accent
from glass import Gdk, SOFT, TEXT, Surface, rounded, text
from layout import Box

WIDTH, HEIGHT = 912, 200
FRAME = Box(16, 10, 880, 180)
STRIP = Box(92, 71, 728, 110)
CARDS = dict(strip=STRIP, back=Box(32, 18, 50, 50), name=Box(168, 18, 576, 50),
             apply=Box(768, 20, 110, 46), previous=Box(35, 103, 46, 46),
             next=Box(831, 103, 46, 46))
PITCH = 143
SKEW = math.tan(math.radians(10))
SLIDE_TIME = .65
FADE_TIME = .18


def slots(walls, offset):
    """Back to front, in local coordinates. Hit testing uses the same transforms."""
    n = len(walls.items)
    if n < 5:
        entries = [(i, i-(n-1)/2, i-walls.index+offset) for i in range(n)]
    else:
        center = round(-offset)
        entries = [((walls.index+i) % n, i+offset, i+offset)
                   for i in range(center-3, center+4) if abs(i+offset) < 3]
    for i, distance, delta in sorted(entries, key=lambda item: -abs(item[2])):
        emphasis = max(0, 1-abs(delta))
        x = STRIP.w/2 + distance*PITCH
        y = STRIP.h/2 - 3*emphasis
        yield i, x, y, 1+.12*emphasis, emphasis


def hit(walls, x, y):
    for i, cx, cy, scale, _ in reversed(list(slots(walls, walls.offset()))):
        # Invert the rounded parallelogram used by the painter.
        dy = (y-STRIP.y-cy)/scale
        dx = (x-STRIP.x-cx)/scale + SKEW*dy
        if max(0, abs(dx)-50)**2 + max(0, abs(dy)-28)**2 <= 12**2:
            return f'pic{i}'
    return 'panel'


def slanted(cr):
    cr.save()
    cr.transform(cairo.Matrix(1, 0, -SKEW, 1, 0, 0))
    rounded(cr, -62, -40, 124, 80, 12)
    cr.restore()


class Filmstrip:
    def __init__(self):
        self.images = {}

    def paint(self, cr, walls):
        # Cache the conversion from GdkPixbuf to native Cairo pixels, scoped to
        # visible photos. Moving the mask must not skew the photograph itself.
        used = {}
        cr.save()
        cr.rectangle(0, 0, STRIP.w, STRIP.h)
        cr.clip()
        for i, x, y, scale, emphasis in slots(walls, walls.offset()):
            photo = walls.thumbnail(i)
            cr.save()
            cr.translate(x, y)
            cr.scale(scale, scale)
            slanted(cr)
            if emphasis > 0:
                cr.set_source_rgba(*accent.ice[:3], .32*emphasis)
                cr.set_line_width(7)
                cr.stroke_preserve()
            cr.save()
            cr.clip()
            cr.set_source_rgba(.04, .1, .2, .65)
            cr.paint()
            if photo:
                image = self.images.get(photo)
                if image is None:
                    image = Gdk.cairo_surface_create_from_pixbuf(photo, 1, None)
                used[photo] = image
                width, height = photo.get_width(), photo.get_height()
                factor = max(140/width, 80/height)
                cr.scale(factor, factor)
                cr.set_source_surface(image, -width/2, -height/2)
                cr.paint_with_alpha(.79+.21*emphasis)
            else:
                text(cr, '…', 0, 0, 19, SOFT, align='center')
            cr.restore()
            slanted(cr)
            cr.set_source_rgba(*TEXT[:3], .39+.61*emphasis)
            cr.set_line_width(1+1.3*emphasis)
            cr.stroke()
            if emphasis > 0:
                cr.translate(40, 23)
                cr.scale(emphasis, emphasis)
                cr.arc(0, 0, 8, 0, math.tau)
                cr.set_source_rgba(*accent.ice)
                cr.fill()
                cr.set_source_rgb(.05, .12, .22)
                cr.set_line_cap(cairo.LINE_CAP_ROUND)
                cr.set_line_width(1.8)
                cr.move_to(-3.4, 0)
                cr.line_to(-1, 2.5)
                cr.line_to(3.7, -2.4)
                cr.stroke()
            cr.restore()
        cr.restore()
        self.images = used


def slide(cr, w, h, outgoing, incoming, direction, t):
    """A moving divider uncovers two planes sliding at different speeds."""
    cr.save()
    cr.set_operator(cairo.OPERATOR_SOURCE)
    if outgoing is None or t >= 1:
        cr.set_source_surface(incoming, 0, 0)
        cr.paint()
    else:
        p = t*t*(3-2*t)
        cut = round(w*(1-p if direction > 0 else p))
        # Each destination pixel is painted once. Integer clips avoid a
        # translucent seam where the two transformed textures meet.
        for image, left, offset, zoom in (
                (outgoing, direction > 0, -.28*p, 1+.035*p),
                (incoming, direction < 0, .88*(1-p), 1+.055*(1-p))):
            cr.save()
            cr.rectangle(0 if left else cut, 0, cut if left else w-cut, h)
            cr.clip()
            cr.translate(w*(direction*offset + (1-zoom)/2), h*(1-zoom)/2)
            cr.scale(zoom, zoom)
            cr.set_source_surface(image, 0, 0)
            cr.get_source().set_extend(cairo.EXTEND_PAD)
            cr.get_source().set_filter(cairo.FILTER_BILINEAR)
            cr.paint()
            cr.restore()
    cr.restore()


class WallPreview(Surface):
    def __init__(self):
        super().__init__('WallPreview', passive=True)
        self.tick = self.image = self.outgoing = self.incoming = self.settled = None
        self.direction, self.start, self.fade_at = 1, 0, 0

    def reset(self):
        self.hide()
        if self.tick:
            self.remove_tick_callback(self.tick)
        self.fade_at = 0
        self.tick = self.image = self.outgoing = self.incoming = self.settled = None

    def surface(self):
        # On X11, use a native pixmap where possible so XRender can reuse the
        # uploaded image for every frame. Software X servers remain supported.
        return self.get_window().create_similar_surface(cairo.CONTENT_COLOR, self.box.w, self.box.h)

    def show_image(self, image, area, direction, index, top=0):
        self.set_title(f'LumenWallPreview {index+1}')
        self.show_box(Box(area.x, area.y+top, area.w, area.h-top))
        if self.outgoing is not None:
            # Rebase on the visible composition, not the previous destination.
            # Never read back the framebuffer or accumulate a queue of slides.
            previous = self.surface()
            self.paint(None, cairo.Context(previous))
            self.outgoing = previous
        else:
            self.outgoing = self.incoming
        self.image, self.direction = image, direction
        self.incoming = self.surface()
        cr = cairo.Context(self.incoming)
        width, height = image.get_width(), image.get_height()
        scale = max(area.w/width, area.h/height)
        # Match feh's full-monitor crop, then skip the pixels under Polybar.
        cr.translate((area.w-width*scale)/2, (area.h-height*scale)/2-top)
        cr.scale(scale, scale)
        Gdk.cairo_set_source_pixbuf(cr, image, 0, 0)
        cr.get_source().set_extend(cairo.EXTEND_PAD)
        cr.paint()
        if self.outgoing is not None:
            self.start = time.monotonic()
            if not self.tick:
                self.tick = self.add_tick_callback(self.frame)
        self.queue_draw()

    def confirm(self, done):
        # Keep the glass in place until the slide finishes. Fade only after a
        # successful setter, never when cancelling or yielding to the locker.
        if not self.get_screen().is_composited():
            if self.tick:
                self.settled = done
            else:
                done()
            return
        self.settled = done
        self.fade_at = max(time.monotonic(), self.start+SLIDE_TIME if self.outgoing else 0)
        if not self.tick:
            self.tick = self.add_tick_callback(self.frame)

    def frame(self, *_):
        self.queue_draw()
        now = time.monotonic()
        if self.outgoing is not None and now-self.start < SLIDE_TIME:
            return True
        if self.settled and now < self.fade_at+FADE_TIME:
            return True
        self.tick = self.outgoing = None
        if self.settled:
            done, self.settled = self.settled, None
            done()
        return False

    def paint(self, _, cr):
        # The preview is opaque. Skip Surface's transparent clear at 4K.
        now = time.monotonic()
        if self.settled and self.fade_at and now >= self.fade_at:
            alpha = max(0, 1-(now-self.fade_at)/FADE_TIME)
            cr.set_operator(cairo.OPERATOR_CLEAR)
            cr.paint()
            cr.set_operator(cairo.OPERATOR_OVER)
            cr.set_source_surface(self.incoming, 0, 0)
            cr.paint_with_alpha(alpha*alpha*(3-2*alpha))
        elif self.incoming is not None:
            slide(cr, self.box.w, self.box.h, self.outgoing, self.incoming,
                  self.direction, (now-self.start)/SLIDE_TIME)
        return True
