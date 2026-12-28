"""A short, passive pointer cue shared by screen crossings and KVM returns."""
import math
from pathlib import Path
import sys
import time

import gi
gi.require_version('GdkX11', '3.0')
from glass import BLUE, ICE, Gdk, Surface, pointer
from gi.repository import GdkX11, GLib
from layout import Box

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'x11'))
from scale_policy import output_scale


class Rings(Surface):
    def __init__(self, area, scale, x, y):
        super().__init__('Pointer', passive=True)
        self.area = area
        self.scale = scale
        self.start = time.monotonic()
        self.place(x, y)
        self.add_tick_callback(self.frame)
        self.timeout = GLib.timeout_add(750, self.expire)

    def place(self, x, y):
        edge = self.area
        pad = 60 * self.scale
        x0, y0 = max(edge.x, x-pad), max(edge.y, y-pad)
        x1, y1 = min(edge.x+edge.w, x+pad), min(edge.y+edge.h, y+pad)
        self.center = ((x-x0)/self.scale, (y-y0)/self.scale)
        self.show_box(Box(x0, y0, x1-x0, y1-y0))

    def expire(self):
        self.timeout = None
        self.destroy()
        return False

    def cancel(self):
        if self.timeout:
            GLib.source_remove(self.timeout)
            self.expire()

    def frame(self, _widget, _clock):
        self.queue_draw()
        return True

    def render(self, cr, _width, _height):
        cr.translate(*self.center)
        elapsed = (time.monotonic() - self.start) / .75
        for delay in (0, .2):
            t = (elapsed - delay) / .8
            if not 0 <= t < 1:
                continue
            radius = 8 + 48 * (1 - (1 - t) ** 2)
            alpha = min(1, t * 12) * (1 - t ** 1.4)
            cr.arc(0, 0, radius, 0, math.tau)
            cr.set_source_rgba(*BLUE[:3], .35 * alpha)
            cr.set_line_width(4)
            cr.stroke_preserve()
            cr.set_source_rgba(*ICE[:3], alpha)
            cr.set_line_width(2)
            cr.stroke()


def supported():
    screen = Gdk.Screen.get_default()
    return (screen and screen.is_composited() and screen.get_rgba_visual()
            and screen.get_display().supports_input_shapes())


class Crossings:
    """Coalesce XI2 notifications and confirm the new monitor after seam jitter."""
    def __init__(self, lib, blocked):
        self.lib = lib
        self.blocked = blocked
        self.pulse = self.pending = self.watch = None
        self.areas = []
        self.screen = Gdk.Screen.get_default()
        self.changed = self.screen.connect('monitors-changed', self.configure)
        self.configure()

    def configure(self, *_):
        self.stop()
        display = self.screen.get_display()
        self.areas = []
        for i in range(display.get_n_monitors()):
            r = display.get_monitor(i).get_geometry()
            self.areas.append(Box(r.x, r.y, r.width, r.height))
        if len(self.areas) < 2:
            return
        self.fd = self.lib.motion_open()
        if self.fd >= 0:
            self.reset()
            self.arm()

    def arm(self):
        self.watch = GLib.io_add_watch(self.fd, GLib.PRIORITY_DEFAULT,
                                       GLib.IO_IN | GLib.IO_ERR | GLib.IO_HUP, self.motion)

    def motion(self, _fd, condition):
        # Disable the fd until the next sample. Even a high-rate gaming mouse
        # needs only one position query per display frame and none at rest.
        if condition & (GLib.IO_ERR | GLib.IO_HUP):
            self.watch = None
            self.lib.motion_close()
        else:
            self.watch = GLib.timeout_add(16, self.sample)
        return False

    def locate(self):
        x, y = pointer()
        hits = [area for area in self.areas if area.contains(x, y)]
        return (hits[0] if len(hits) == 1 else None), x, y

    def sample(self):
        if self.lib.motion_drain():
            area, x, y = self.locate()
            if not area or self.blocked():
                self.reset()
            elif area != self.current:
                if not self.pending:
                    self.pending = GLib.timeout_add(65, self.confirm)
            else:
                self.disarm()
                if self.pulse and self.pulse.timeout:
                    self.pulse.place(x, y)
        self.arm()
        return False

    def confirm(self):
        self.pending = None
        area, x, y = self.locate()
        if area != self.current:
            previous = self.current
            self.reset()
            if previous and area and not self.blocked() and supported():
                self.pulse = Rings(area, output_scale(area.w, area.h), x, y)
        return False

    def disarm(self):
        if self.pending:
            GLib.source_remove(self.pending)
            self.pending = None

    def mapped(self, win):
        # The KVM helper can warp the pointer without a raw motion event.
        # Adopt its destination instead of replaying the cue on the next move.
        if not (self.pulse and self.pulse.timeout and
                GdkX11.X11Window.get_xid(self.pulse.get_window()) == win):
            self.reset()

    def reset(self):
        self.disarm()
        if self.pulse:
            self.pulse.cancel()
            self.pulse = None
        self.current = self.locate()[0]

    def stop(self):
        if self.watch:
            GLib.source_remove(self.watch)
            self.watch = None
            self.lib.motion_close()
        self.reset()

    def close(self):
        self.screen.disconnect(self.changed)
        self.stop()
