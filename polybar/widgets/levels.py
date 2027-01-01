"""One passive, output-local volume or brightness indicator per X display."""
import math
import os
import time

import cairo
from gi.repository import Gio, GLib

from glass import BLUE, ICE, Surface, glass, rounded, text
from layout import Box, outputs
from pointer_rings import output_scale, supported


INTERFACE = Gio.DBusNodeInfo.new_for_xml("""
<node>
  <interface name="org.lumen.Levels">
    <method name="Show">
      <arg name="monitor" type="s" direction="in"/>
      <arg name="kind" type="s" direction="in"/>
      <arg name="value" type="u" direction="in"/>
    </method>
  </interface>
</node>""").interfaces[0]

SLIDE, HOLD, FADE = .18, 1.0, .18


def icon(cr, kind):
    cr.save()
    cr.translate(28, 26)
    cr.set_source_rgba(*ICE)
    cr.set_line_width(1.9)
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    cr.set_line_join(cairo.LINE_JOIN_ROUND)
    if kind == 'brightness':
        cr.arc(0, 0, 5, 0, math.tau)
        for _ in range(8):
            cr.move_to(8, 0)
            cr.line_to(10.5, 0)
            cr.rotate(math.pi/4)
    else:
        cr.move_to(-10, -3)
        for point in ((-6,-3), (-1,-7.5), (-1,7.5), (-6,3), (-10,3)):
            cr.line_to(*point)
        cr.close_path()
        if kind == 'muted':
            cr.move_to(3, -3)
            cr.line_to(9, 3)
            cr.move_to(3, 3)
            cr.line_to(9, -3)
        else:
            for r in (6, 10):
                cr.new_sub_path()
                cr.arc(0, 0, r, -.72, .72)
    cr.stroke()
    cr.restore()


class Levels(Surface):
    def __init__(self, bus, blocked, island=None):
        super().__init__('Level', passive=True)
        self.island = island
        self.bus, self.blocked = bus, blocked
        self.areas = dict(outputs())
        self.tick = self.timer = None
        display = os.environ['DISPLAY'].rsplit(':', 1)[-1].split('.')[0]
        self.registration = bus.register_object('/org/lumen/Levels', INTERFACE, self.receive)
        self.owner = Gio.bus_own_name_on_connection(
            bus, 'org.lumen.Levels.d' + display, Gio.BusNameOwnerFlags.NONE, None, None)

    def receive(self, _bus, _sender, _path, _interface, _method, args, reply):
        monitor, kind, value = args.unpack()
        if not self.blocked():
            if (not supported() or monitor not in self.areas
                    or kind not in ('audio', 'brightness', 'muted') or value > 999):
                reply.return_dbus_error('org.lumen.Levels.Unavailable', 'No matching output')
                return
            if (self.island and monitor == os.environ.get('MONITOR')
                    and self.island.meter(kind, value)):
                self.dismiss()
            else:
                self.update(self.areas[monitor], kind, value)
        reply.return_value(None)

    def sample(self, now):
        age = now - self.start
        amount = 1 - max(0, 1 - age / SLIDE) ** 3
        level = self.origin + (self.target - self.origin) * amount
        alpha = min(self.alpha + age / .10, 1, max(0, (HOLD + FADE - age) / FADE))
        return level, alpha

    def update(self, area, kind, value):
        now = time.monotonic()
        level, alpha = self.sample(now) if self.get_visible() else (0, 0)
        # A rapid reversal resumes at the currently drawn length. Never carry
        # a brightness reading over to an unrelated volume indicator.
        if alpha and (kind == 'brightness') != (self.kind == 'brightness'):
            level = min(100, value)
        self.origin, self.alpha, self.start = level, alpha, now
        self.kind, self.value, self.target = kind, value, min(100, value)
        self.scale = 1.5 if output_scale(area.w, area.h) == 2 else 1
        w, h = round(300*self.scale), round(52*self.scale)
        self.show_box(Box(area.x + (area.w-w)//2, area.y + area.h - round(.08*area.h) - h, w, h))
        if self.timer:
            GLib.source_remove(self.timer)
        self.timer = GLib.timeout_add(round(1000*HOLD), self.fade)
        if not self.tick:
            self.tick = self.add_tick_callback(self.frame)

    def fade(self):
        self.timer = None
        if not self.tick:
            self.tick = self.add_tick_callback(self.frame)
        return False

    def frame(self, _widget, _clock):
        age = time.monotonic() - self.start
        self.queue_draw()
        # No continuous redraw during the hold period, or while hidden.
        if age < SLIDE or (not self.timer and age < HOLD + FADE):
            return True
        self.tick = None
        if age >= HOLD + FADE:
            self.hide()
        return False

    def dismiss(self):
        if self.tick:
            self.remove_tick_callback(self.tick)
        if self.timer:
            GLib.source_remove(self.timer)
        self.tick = self.timer = None
        self.hide()

    def close(self):
        self.dismiss()
        Gio.bus_unown_name(self.owner)
        self.bus.unregister_object(self.registration)
        self.destroy()

    def render(self, cr, w, h):
        level, alpha = self.sample(time.monotonic())
        cr.push_group()
        glass(cr, w, h, h/2)
        icon(cr, self.kind)
        rounded(cr, 54, 23, 172, 6, 3)
        cr.set_source_rgba(.73, .81, .92, .22)
        cr.fill()
        if level > 0:
            rounded(cr, 54, 23, 172*level/100, 6, 3)
            fill = cairo.LinearGradient(54, 0, 226, 0)
            fill.add_color_stop_rgba(0, *BLUE)
            fill.add_color_stop_rgba(1, *ICE)
            cr.set_source(fill)
            cr.fill()
        label = '静音' if self.kind == 'muted' else f'{self.value}%'
        text(cr, label, w-21, h/2, 15, align='right', bold=True, font='JetBrains Mono')
        cr.pop_group_to_source()
        cr.paint_with_alpha(alpha)
