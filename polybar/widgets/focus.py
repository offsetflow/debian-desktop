"""Follow dwm's actual focus with four small click-through corner lights."""
import math
import time

import cairo
from gi.repository import GLib

import accent
from bridge import ACTIVE, MOTION
from glass import Surface
from layout import Box, outputs
from pointer_rings import output_scale, supported

TRAVEL, HOLD, FADE = .22, .12, .26
SIZE = 46


class Corner(Surface):
    def __init__(self, right, bottom):
        super().__init__('Focus', passive=True)
        self.right, self.bottom = right, bottom
        self.alpha = 0

    def place(self, rect, scale, alpha):
        side = SIZE * scale
        x, y, w, h = rect
        box = Box(round(x + self.right*(w-side)), round(y + self.bottom*(h-side)), side, side)
        self.scale = scale
        repaint = self.alpha != alpha
        self.alpha = alpha
        if not self.get_visible() or self.box[2:] != box[2:]:
            self.show_box(box)
        else:
            if self.box != box:
                self.box = box
                self.move(box.x, box.y)
            if repaint:
                self.queue_draw()

    def render(self, cr, w, h):
        if self.right:
            cr.translate(w, 0)
            cr.scale(-1, 1)
        if self.bottom:
            cr.translate(0, h)
            cr.scale(1, -1)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.move_to(5, 36)
        cr.arc(15, 15, 10, math.pi, 1.5*math.pi)
        cr.line_to(36, 5)
        # Soft halo, contrasting edge and a fine bright core. Keep all painting
        # local to the corners even when a single window fills a 4K work area.
        for width, color, opacity in ((14, accent.ice, .09), (9, accent.ice, .18),
                                      (5, accent.blue, .54), (2.5, accent.ice, 1)):
            cr.set_source_rgba(*color[:3], self.alpha * opacity)
            cr.set_line_width(width)
            cr.stroke_preserve()


class Focus:
    def __init__(self, panel, blocked):
        self.panel, self.blocked = panel, blocked
        self.areas = list(dict(outputs()).values())
        self.active = panel.first(ACTIVE)
        self.corners = []
        self.pending = self.tick = self.timer = None
        self.area = self.target = None

    def schedule(self):
        # dwm can delete and restore the active property during a single
        # monitor change. Sample the final selection once after the burst.
        if not self.pending and not self.blocked():
            self.pending = GLib.timeout_add(20, self.measure)

    def measure(self):
        self.pending = None
        if self.blocked() or not supported():
            self.dismiss()
            return False
        try:
            win = self.panel.first(ACTIVE)
            if win == self.active:
                return False
            self.active = win
            state = self.panel.numbers(MOTION, win) if win else []
            # dwm-motion.h: only visible tile, monocle, grid and float clients.
            # A drag, fullscreen bypass, overview or parked client is ineligible.
            if len(state) != 7 or not 1 <= state[0] <= 4 or state[1] & 5:
                self.dismiss()
                return False
            rect = self.panel.frame(win)
            area = next((a for a in self.areas if rect and a.contains(*rect.center)), None)
            if area:
                scale = output_scale(area.w, area.h)
                if (min(rect.w, rect.h) >= 2*SIZE*scale and area.contains(rect.x, rect.y)
                        and area.contains(rect.x+rect.w-1, rect.y+rect.h-1)):
                    self.follow(rect, area, scale)
                    return False
            self.dismiss()
        finally:
            # Property requests can buffer other events without waking the fd.
            GLib.idle_add(self.panel.drain)
        return False

    def sample(self, now):
        age = now - self.start
        left = max(0, 1 - age/TRAVEL) ** 3
        box = Box(*(b+(a-b)*left for a, b in zip(self.origin, self.target)))
        fade = max(0, (TRAVEL+HOLD+FADE-age)/FADE)
        return box, min(1, self.alpha + age/.065, fade)

    def follow(self, rect, area, scale):
        now = time.monotonic()
        if area == self.area:
            origin, alpha = self.sample(now)
        else:
            # A remapped GtkWindow can keep the previous monitor's coordinates
            # during a resize. Map fresh corners at the destination DPI.
            self.hide()
            origin, alpha = rect, 0
        self.start, self.origin, self.alpha = now, origin, alpha
        self.target, self.area, self.scale = rect, area, scale
        if not self.corners:
            self.corners = [Corner(i%2, i//2) for i in range(4)]
        self.paint(now)
        if self.timer:
            GLib.source_remove(self.timer)
        self.timer = GLib.timeout_add(round(1000*(TRAVEL+HOLD)), self.fade)
        if not self.tick:
            self.tick = self.corners[0].add_tick_callback(self.advance)

    def paint(self, now):
        rect, alpha = self.sample(now)
        for corner in self.corners:
            corner.place(rect, self.scale, alpha)

    def fade(self):
        self.timer = None
        if not self.tick:
            self.tick = self.corners[0].add_tick_callback(self.advance)
        return False

    def advance(self, _widget, _clock):
        now = time.monotonic()
        elapsed = now - self.start
        if self.blocked() or not supported() or elapsed >= TRAVEL+HOLD+FADE:
            self.tick = None
            self.hide()
            return False
        self.paint(now)
        if elapsed < TRAVEL or not self.timer:
            return True
        self.tick = None
        return False

    def hide(self):
        if self.tick:
            self.corners[0].remove_tick_callback(self.tick)
        if self.timer:
            GLib.source_remove(self.timer)
        self.tick = self.timer = None
        for corner in self.corners:
            corner.destroy()
        self.corners.clear()

    def dismiss(self):
        if self.pending:
            GLib.source_remove(self.pending)
        self.pending = None
        self.invalidate()

    def invalidate(self):
        # A move, resize or destruction makes the old rectangle unsafe as a
        # starting position, but do not drop a queued focus on another client.
        if self.area:
            self.area = self.target = None
            self.hide()

    def close(self):
        self.dismiss()
