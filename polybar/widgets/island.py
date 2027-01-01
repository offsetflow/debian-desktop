"""A single, fixed-size X11 surface over the primary clock."""
from datetime import datetime
import math
from pathlib import Path
import time

import cairo
from gi.repository import Gdk, Gio, GLib

from glass import Surface
from island_events import IslandEvents
import island_view as view
from island_view import WIDTH, HEIGHT, TOP, SIZES
from layout import Box
from pointer_rings import supported

BAR = Path(__file__).resolve().parents[1]
IDLE = ('clock', 'mini')
METERS = ('volume', 'brightness')
STRIP = TOP + SIZES['clock'][1] + 2
PROGRESS = (22, 78, 316, 31)


def command(script, *args):
    Gio.Subprocess.new([str(BAR/script), *args], Gio.SubprocessFlags.STDOUT_SILENCE)


def hit_region(w, h, scale):
    x, y = (round(WIDTH*scale)-w)//2, round(TOP*scale)
    radius = min(h//2, round(24*scale))
    bands = [cairo.RectangleInt(x, y+radius, w, h-2*radius)] if h > 2*radius else []
    for i in range(radius):
        inset = round(radius - math.sqrt(radius**2 - (radius-i-.5)**2))
        for row in (i, h-i-1):
            bands.append(cairo.RectangleInt(x+inset, y+row, w-2*inset, 1))
    return cairo.Region(bands)


class Island(Surface):
    def __init__(self, panel, music, blocked):
        super().__init__('Island')
        self.panel, self.music, self.blocked = panel, music, blocked
        self.scale = panel.scale
        self.fullscreen = self.bar_hidden = False
        self.mode = self.previous = 'clock'
        self.size = self.origin = SIZES[self.mode]
        self.mix = self.mix_from = 1
        self.level = self.level_from = 0
        self.level_start = self.payload = self.outgoing = None
        self.compact = self.input_size = None
        self.highlight, self.seek = -1, None
        self.bars = (3,)*7
        self.tick = self.expire = self.leave_timer = None
        self.minute = None
        self.clock()
        self.screen = self.get_screen()
        self.screen_signal = self.screen.connect('composited-changed', self.visibility)
        self.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.SCROLL_MASK)
        self.connect('button-press-event', self.press)
        self.connect('button-release-event', self.release)
        self.connect('motion-notify-event', self.motion)
        self.connect('enter-notify-event', self.enter)
        self.connect('leave-notify-event', self.leave)
        self.connect('scroll-event', self.scroll)
        self.events = IslandEvents(music.bus, self.notify_event)
        music.observer = self.media_changed

    def idle_mode(self):
        return 'mini' if self.music.playing else 'clock'

    def visibility(self, *_):
        if self.fullscreen or self.bar_hidden or self.blocked() or not supported():
            if self.get_visible():
                self.stop()
                self.hide()
            return
        if self.get_visible():
            return
        self.mode = self.previous = self.idle_mode()
        self.size = self.origin = SIZES[self.mode]
        self.mix = self.mix_from = 1
        self.level_start = self.payload = self.outgoing = None
        bar = self.panel.bounds
        w, h = round(WIDTH*self.scale), round(HEIGHT*self.scale)
        self.realize()
        self.clip_to_bar(True)
        self.shape()
        self.show_box(Box(bar.x+(bar.w-w)//2, bar.y, w, h))
        self.publish()

    def publish(self):
        self.get_window().set_utf8_property('_LUMEN_ISLAND_STATE', self.mode)

    def shape(self):
        pixels = tuple(round(n*self.scale) for n in self.size)
        if pixels != self.input_size:
            self.input_size = pixels
            self.get_window().input_shape_combine_region(hit_region(*pixels, self.scale), 0, 0)

    def clip_to_bar(self, compact):
        # ShapeBounding can invalidate the compositor's pixmap. Change it only
        # before expanding below the bar or after the last collapsing frame.
        if compact == self.compact:
            return
        self.compact = compact
        bounds = None
        if compact:
            bounds = cairo.Region(cairo.RectangleInt(
                0, 0, round(WIDTH*self.scale), math.ceil(STRIP*self.scale)))
        self.get_window().shape_combine_region(bounds, 0, 0)
        if not compact:
            self.queue_draw()  # Clear the newly exposed part of the canvas.

    def clock(self):
        # Share the panel's existing one-second heartbeat. Wake the renderer
        # only when the displayed minute changes, including after suspend.
        now = datetime.now()
        minute = (now.date(), now.hour, now.minute)
        if self.minute != minute:
            self.minute = minute
            self.day = '周' + '一二三四五六日'[now.weekday()]
            self.date = f'{now.month}月{now.day}日  {self.day}'
            self.time = now.strftime('%H:%M')
            if self.get_visible() and self.mode in IDLE:
                self.damage_body()
        if (self.get_visible() and self.mode == 'player' and self.seek is None
                and self.music.playing and self.music.length):
            self.damage(*PROGRESS)

    def media_changed(self, art_changed=True):
        if not self.music.playing:
            self.bars = (3,)*7
        if not self.get_visible():
            return
        if self.mode in IDLE and self.mode != self.idle_mode():
            self.transition(self.idle_mode())
        elif self.mode == 'player' or (self.mode == 'mini' and art_changed):
            self.damage_body()

    def spectrum(self, heights):
        # Reuse the 20-bar CAVA envelope. Damage only the seven strokes.
        if not self.get_visible() or self.mode not in ('mini', 'player') or not self.music.playing:
            return
        bars = tuple(max(3, round(max(heights[i:i+3])*.78)) for i in range(0, 20, 3))
        if bars != self.bars:
            self.bars = bars
            if not self.tick:
                x, y = (117, 5) if self.mode == 'mini' else (290, 32)
                self.damage(x, y, 38, 25)

    def damage(self, x, y, w, h):
        left, top = math.floor(x*self.scale), math.floor(y*self.scale)
        self.queue_draw_area(left, top, math.ceil((x+w)*self.scale)-left,
                             math.ceil((y+h)*self.scale)-top)

    def damage_body(self, old=(0, 0)):
        # Include the previous outline and all three shadow strokes.
        w, h = (max(a, b) for a, b in zip(old, self.size))
        pad = 7 if h > 32 else 1
        self.damage((WIDTH-w)/2-pad, 0, w+2*pad, TOP+h+pad+3)

    def cancel(self, name):
        if getattr(self, name):
            GLib.source_remove(getattr(self, name))
            setattr(self, name, None)

    def stop(self):
        self.cancel('leave_timer')
        self.cancel('expire')
        if self.tick:
            self.remove_tick_callback(self.tick)
            self.tick = None
        self.highlight, self.seek = -1, None

    def close(self):
        self.stop()
        self.screen.disconnect(self.screen_signal)
        self.music.observer = None
        self.events.close()
        self.destroy()

    def transition(self, target, hold=0, payload=None):
        self.cancel('leave_timer')
        self.cancel('expire')
        if hold:
            self.expire = GLib.timeout_add(hold, self.timeout)
        changed = target != self.mode
        if not changed and self.payload == payload:
            return
        now = time.monotonic()
        # A reversal starts at the last visible geometry, even during a
        # sequence of alternating volume and brightness key presses.
        if changed:
            if TOP + SIZES[target][1] > STRIP:
                self.clip_to_bar(False)
            self.outgoing = self.payload, self.level
            self.mix = 1-self.mix if target == self.previous else 0
            self.previous, self.mode = self.mode, target
            self.highlight, self.seek = -1, None
            self.start, self.origin, self.mix_from = now, self.size, self.mix
            self.duration = .32 if 'player' in (self.previous, target) else .245
            self.level = 0
            self.level_start = None
            self.publish()
        self.payload = payload
        if target in METERS:
            # A held key retargets only the fill, never the shell's easing.
            self.level_from = self.level
            self.level_start = now if self.level != min(100, payload[1]) else None
        if not changed:
            self.damage_body()
        if not self.tick and (changed or self.level_start is not None):
            self.tick = self.add_tick_callback(self.frame)

    def frame(self, widget, clock):
        now = time.monotonic()
        if self.previous != self.mode:
            old = self.size
            self.morph(min(1, max(0, now-self.start)/self.duration))
            self.damage_body(old)
        else:
            # Only the fill is moving. The new icon and label were already
            # invalidated when the value arrived.
            self.damage(87, 13, 161, 10)
        if self.level_start is not None:
            t = min(1, max(0, now-self.level_start)/.18)
            self.level = self.level_from + (min(100, self.payload[1])-self.level_from)*(1-(1-t)**3)
            if t == 1:
                self.level_start = None
        if self.previous != self.mode or self.level_start is not None:
            return True
        self.tick = None
        return False

    def morph(self, t):
        # Cubic ease out with a small, bounded overshoot on expansion.
        dest = SIZES[self.mode]
        u = 1-t
        k = 1-u**3 + (.8*t*u*u if dest[0] > self.origin[0] else 0)
        new = tuple(a+(b-a)*k for a,b in zip(self.origin,dest))
        if new != self.size:
            self.size = new
            self.shape()
        self.mix = min(1, self.mix_from + t*1.24)
        if t == 1:
            self.previous = self.mode
            self.outgoing = None
            self.clip_to_bar(TOP + dest[1] <= STRIP)

    def render(self, cr, w, h):
        # The spectrum arrives up to 40 times per second. Avoid laying out
        # text or converting the album art for these tiny damage regions.
        x1, y1, x2, y2 = cr.clip_extents()
        view.shell(cr, *self.size)
        if not self.tick and self.mode in ('mini', 'player'):
            x,y = (119,18) if self.mode == 'mini' else (292,44)
            if x1 >= x-4 and y1 >= y-15 and x2 <= x+39 and y2 <= y+15:
                view.waveform(cr, x, y, self.bars)
                return
        if self.previous != self.mode:
            view.content(cr, self, self.previous, max(0, 1-2.4*self.mix), *self.outgoing)
            opacity = min(1, max(0, (self.mix-.23)/.77))
        else:
            opacity = 1
        view.content(cr, self, self.mode, opacity, self.payload, self.level)

    def timeout(self):
        self.expire = None
        self.dismiss()
        return False

    def dismiss(self):
        if self.get_visible() and self.mode not in IDLE:
            self.transition(self.idle_mode())

    def meter(self, kind, value):
        if not self.get_visible() or self.blocked():
            return False
        mode = 'brightness' if kind == 'brightness' else 'volume'
        self.transition(mode, 1120, (kind, value))
        return True

    def notify_event(self, kind, title, detail):
        if self.get_visible() and not self.blocked() and self.mode not in ('player', *METERS):
            self.transition(kind, 2450, (kind, title, detail))

    def coords(self, e):
        return e.x/self.scale-(WIDTH-SIZES['player'][0])/2, e.y/self.scale-TOP

    def hit(self, x, y):
        if 80 <= y <= 103 and view.TRACK[0]-8 <= x <= view.TRACK[1]+8:
            return 3
        if 110 <= y <= 156:
            for i, center in enumerate(view.BUTTONS):
                if abs(x-center) <= 22:
                    return i
        return -1

    def scrub(self, x):
        a, b = view.TRACK
        self.seek = self.music.length*max(0,min(1,(x-a)/(b-a)))
        self.damage(*PROGRESS)

    def press(self, widget, e):
        if e.type != Gdk.EventType.BUTTON_PRESS or self.blocked():
            return True
        if e.button == 3 or (e.button == 1 and self.mode == 'mini'):
            if self.mode == 'player':
                self.dismiss()
            else:
                self.music.dismiss()
                self.transition('player')
        elif e.button == 1 and self.mode == 'clock':
            command('calendar-popup.sh', 'toggle')
        elif e.button == 1 and self.mode == 'player':
            x, y = self.coords(e)
            i = self.hit(x, y)
            if y < 76:
                self.dismiss()
            elif i >= 0 and self.music.enabled(i):
                if i == 3:
                    self.scrub(x)
                else:
                    self.music.call(('Previous','PlayPause','Next')[i])
        elif e.button == 1:
            if self.mode == 'notification':
                command('notification-center.sh', 'toggle')
            self.dismiss()
        return True

    def release(self, widget, e):
        if self.seek is not None and e.button == 1:
            self.scrub(self.coords(e)[0])
            self.music.set_position(self.seek)
            self.seek = None
        return True

    def motion(self, widget, e):
        if self.mode == 'player':
            x, y = self.coords(e)
            if self.seek is not None:
                self.scrub(x)
            hover = self.hit(x,y)
            if self.highlight != hover:
                self.highlight = hover
                self.damage(22, 78, 316, 82)
        return True

    def enter(self, *_):
        self.cancel('leave_timer')
        return False

    def leave(self, *_):
        if self.mode == 'player' and not self.leave_timer:
            self.highlight = -1
            self.leave_timer = GLib.timeout_add(480, self.left)
        return False

    def left(self):
        self.leave_timer = None
        if self.seek is None:
            self.dismiss()
        return False

    def scroll(self, widget, e):
        if not self.blocked() and e.direction in (Gdk.ScrollDirection.UP, Gdk.ScrollDirection.DOWN):
            command('level.sh', 'audio', 'up' if e.direction == Gdk.ScrollDirection.UP else 'down')
        return True
