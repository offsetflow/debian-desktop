"""A click-through blue layer immediately behind the active translucent bar."""
import time

import gi
gi.require_version('GdkX11', '3.0')
from gi.repository import GdkX11, GLib
from bridge import CURRENT, VIEWPORT, bar_id
from glass import Surface, rounded
from layout import Box, outputs
from pointer_rings import supported


class Selection(Surface):
    def __init__(self, panel):
        super().__init__('Selection', passive=True)
        self.panel = panel
        self.bars = {panel.bar}
        # Pick up bars that mapped before the primary event loop attached.
        for name, area in outputs():
            if area.x != panel.bounds.x or area.y != panel.bounds.y:
                wid = bar_id(name)
                if wid:
                    self.bars.add(wid)
        self.current = self.target = self.tick = self.pending = None
        self.screen = self.get_screen()
        self.changed = self.screen.connect('composited-changed', self.schedule)
        self.schedule()

    def schedule(self, *_):
        # Polybar and this process receive the same EWMH changes independently.
        # Coalesce the burst, then confirm once after Polybar has painted.
        if self.pending:
            GLib.source_remove(self.pending)
        self.pending = GLib.timeout_add(10, self.measure, False)

    def active_bar(self):
        desktop = self.panel.first(CURRENT)
        points = self.panel.numbers(VIEWPORT)
        if desktop is None or desktop*2+1 >= len(points):
            return None
        x,y = points[desktop*2:desktop*2+2]
        for wid in list(self.bars):
            box = self.panel.frame(wid)
            if not box:
                self.bars.discard(wid)
            elif box.x == x and box.y >= 0 and box.y+box.h == y:
                return wid,box
        return None

    def measure(self, confirm):
        self.pending = None
        if not supported():
            self.clear()
            return False
        active = self.active_bar()
        mark = self.panel.underline(*active) if active else None
        if mark:
            self.follow(*active, mark)
        elif confirm or not active:
            self.clear()
        if not confirm:
            self.pending = GLib.timeout_add(85, self.measure, True)
        # Synchronous XCB replies may have queued a second workspace change.
        if self.panel.drain:
            GLib.idle_add(self.panel.drain)
        return False

    def follow(self, wid, box, mark):
        now = time.monotonic()
        if (wid,box) != self.current:
            # A monitor change must never sweep across the other monitor.
            self.clear()
            sibling = GdkX11.X11Window.foreign_new_for_display(self.get_display(), wid)
            if not sibling:
                return
            self.current = wid,box
            self.target = self.origin = mark
            self.start = now
            self.show_box(Box(box.x, box.y, box.w//2, box.h-round(box.h/10)))
            self.get_window().restack(sibling, False)
        elif self.target != mark:
            self.origin = self.position(now)
            self.start = now
            self.target = mark
            self.queue_draw()
            if not self.tick:
                self.tick = self.add_tick_callback(self.advance)

    def position(self, now):
        # Same 220ms cubic ease-out as change_tag in Lumen. Interpolate both
        # edges: an active name takes more space than the previous icon.
        remaining = max(0, 1 - (now-self.start)/.220) ** 3
        return tuple(b+(a-b)*remaining for a,b in zip(self.origin,self.target))

    def advance(self, _widget, _clock):
        left = min(self.origin[0], self.target[0])
        right = max(self.origin[1], self.target[1])
        self.queue_draw_area(int(left), 0, int(right-left)+2, self.box.h)
        if time.monotonic()-self.start < .220:
            return True
        self.tick = None
        return False

    def render(self, cr, _width, height):
        if self.target:
            left,right = self.position(time.monotonic())
            rounded(cr, left, 0, right-left, height, height*.18)
            cr.set_source_rgba(10/255, 132/255, 1, .82)
            cr.fill()

    def clear(self):
        if self.tick:
            self.remove_tick_callback(self.tick)
        self.current = self.target = self.tick = None
        self.hide()

    def close(self):
        self.screen.disconnect(self.changed)
        if self.pending:
            GLib.source_remove(self.pending)
        self.clear()
        self.destroy()
