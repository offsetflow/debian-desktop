"""A click-through accent layer attached to the active translucent bar."""
import math
import time

import gi
gi.require_version('GdkX11', '3.0')
from gi.repository import GdkX11, GLib
from bridge import CURRENT, VIEWPORT, bar_id
import accent
from glass import Surface, rounded
from layout import Box, outputs
from pointer_rings import supported

RETRY_MS = 17
CONFIRM_MS = 85
SLIDE = .220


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
        self.current = self.desktop = self.target = self.tick = self.pending = None
        self.screen = self.get_screen()
        self.changed = self.screen.connect('composited-changed', self.schedule)
        self.schedule()

    def schedule(self, *_):
        # Polybar and this process receive the same EWMH changes independently.
        # Coalesce the burst, then confirm once after Polybar has painted.
        if self.pending:
            GLib.source_remove(self.pending)
        self.pending = GLib.timeout_add(10, self.measure)

    def active_bar(self, desktop):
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

    def measure(self, deadline=None, final=False):
        self.pending = None
        if not supported():
            self.clear()
            return False
        desktop = self.panel.first(CURRENT)
        active = self.active_bar(desktop)
        mark = self.panel.underline(*active) if active else None
        # Poll only while the underline lags the desktop. Time spent waiting
        # on X11 counts towards the same confirmation window on a busy display.
        now = time.monotonic()
        if deadline is None:
            deadline = now + CONFIRM_MS/1000
        remaining = round((deadline-now)*1000)
        stale = active == self.current and desktop != self.desktop and mark == self.target
        waiting = active and (stale or not mark)
        if mark:
            self.follow(*active, mark)
            if not stale or final:
                self.desktop = desktop
        elif final or not active:
            self.clear()
        if remaining > 0:
            delay = min(RETRY_MS, remaining) if waiting else remaining
            self.pending = GLib.timeout_add(delay, self.measure, deadline)
        elif waiting and not final:
            # A slow repaint and two equally sized empty tags look the same.
            # Give the former one last chance without polling the latter.
            self.pending = GLib.timeout_add(CONFIRM_MS, self.measure, deadline, True)
        # Synchronous XCB replies may have queued a second workspace change.
        if self.panel.drain:
            GLib.idle_add(self.panel.drain)
        return False

    def recolor(self):
        if not self.current:
            return
        sibling = GdkX11.X11Window.foreign_new_for_display(self.get_display(), self.current[0])
        if sibling:
            self.get_window().restack(sibling, accent.current != accent.DEFAULT)
            self.queue_draw()

    def follow(self, wid, box, mark):
        now = time.monotonic()
        if (wid,box) != self.current:
            # A monitor change must never sweep across the other monitor.
            self.clear()
            sibling = GdkX11.X11Window.foreign_new_for_display(self.get_display(), wid)
            if not sibling:
                return
            self.current = wid,box
            self.target = self.origin = self.span = mark
            self.start = now
            self.show_box(Box(box.x, box.y, box.w//2, box.h-round(box.h/10)))
            self.get_window().restack(sibling, accent.current != accent.DEFAULT)
        elif self.target != mark:
            if accent.current != accent.DEFAULT:
                # The native underline immediately tracks the click target.
                # Also invalidate the abandoned destination on rapid reversals.
                for left, right in (self.target, mark):
                    self.queue_draw_area(left, self.box.h-3, right-left, 3)
            self.origin = self.position(now)
            self.start = now
            self.target = mark
            if not self.tick:
                self.tick = self.add_tick_callback(self.advance)

    def position(self, now):
        # Same 220ms cubic ease-out as change_tag in Lumen. Interpolate both
        # edges: an active name takes more space than the previous icon.
        remaining = max(0, 1 - (now-self.start)/SLIDE) ** 3
        return tuple(b+(a-b)*remaining for a,b in zip(self.origin,self.target))

    def advance(self, _widget, _clock):
        # Draw exactly the span used for invalidation, even if GTK batches
        # several ticks or the next target reverses the slide before paint.
        now = time.monotonic()
        old, self.span = self.span, self.position(now)
        left = math.floor(min(old[0], self.span[0]))-1
        right = math.ceil(max(old[1], self.span[1]))+1
        self.queue_draw_area(left, 0, right-left, self.box.h)
        if now-self.start < SLIDE:
            return True
        self.tick = None
        return False

    def render(self, cr, _width, height):
        if self.target:
            left,right = self.span
            rounded(cr, left, 0, right-left, height, height*.18)
            themed = accent.current != accent.DEFAULT
            # The original blue sits below Polybar. A translucent theme tint
            # above it also colours the active glyphs without restarting bars.
            cr.set_source_rgba(*accent.blue[:3], .18 if themed else .82)
            cr.fill()
            if themed:
                # Keep the real Polybar pixels intact for panel_underline().
                x, end = self.target
                thickness = 3 if height >= 54 else 2
                cr.rectangle(x, height-thickness, end-x, thickness)
                cr.set_source_rgba(*accent.ice)
                cr.fill()

    def clear(self):
        if self.tick:
            self.remove_tick_callback(self.tick)
        self.current = self.desktop = self.target = self.tick = None
        self.hide()

    def close(self):
        self.screen.disconnect(self.changed)
        if self.pending:
            GLib.source_remove(self.pending)
        self.clear()
        self.destroy()
