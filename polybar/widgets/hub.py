"""Keyboard and mouse controller for the primary panel's transient dashboard."""
import math
import os
import sys
import time

from gi.repository import Gio, GLib
from bridge import VIEWPORT, keycode
from glass import Gdk, Gtk, Surface, pointer
from layout import Box, outputs
from pointer_rings import output_scale
from hub_controls import Controls
from hub_lists import Lists
from hub_walls import Walls
import hub_wall_view as gallery
import hub_view as view

KEYS = {Gdk.KEY_space: 'home', Gdk.KEY_r: 'search', Gdk.KEY_n: 'notes',
        Gdk.KEY_w: 'wifi', Gdk.KEY_b: 'bluetooth', Gdk.KEY_y: 'walls'}
M = Gdk.ModifierType
SUPER = M.MOD4_MASK | M.SUPER_MASK
METERS = view.METERS
LISTS = ('notes', 'search', *view.RADIOS)
METER_TIME = .15


def ease(elapsed, duration):
    return 1 - (1 - min(1, max(0, elapsed / duration)))**3


class Hub(Surface):
    def __init__(self, panel):
        super().__init__('Hub')
        self.panel = panel
        self.shortcuts = {0: 'home'}
        for key, name in KEYS.items():
            code = keycode(key)
            if code and panel.lib.panel_shortcut(code):
                self.shortcuts[code] = name
            else:
                print('Unavailable hub shortcut: Super+' + Gdk.keyval_name(key), file=sys.stderr)
        self.areas = dict(outputs())
        self.controls = Controls(self.controls_changed, self.notify)
        self.lists = Lists(self.list_changed, self.notify, self.dismiss)
        self.controls.radio_changed = self.radio_changed
        self.walls = Walls(self.wall_changed, self.notify)
        self.walls.applied = self.wall_applied
        self.preview = gallery.WallPreview()
        self.strip = gallery.Filmstrip()
        self.scrolling = False
        self.page = self.toast = self.hover = self.drag = ''
        self.query = self.preedit = ''
        self.cards, self.origins, self.meters = {}, {}, {}
        self.last_values = {}
        self.layers, self.dirty = {}, set()
        self.held = self.closing = self.note_id = None
        self.wheel = (None, 0, 0)
        self.shaped = self.tick = self.timer = self.minute = self.seat = None
        self.pending_click = None
        self.cursor = self.first = 0
        self.clock_minute = None
        self.start = self.action_ready = 0
        self.im = Gtk.IMMulticontext()
        self.im.connect('commit', lambda _, value: self.type_text(value))
        self.im.connect('preedit-changed', self.composing)
        self.add_events(Gdk.EventMask.KEY_PRESS_MASK | Gdk.EventMask.KEY_RELEASE_MASK |
                        Gdk.EventMask.SCROLL_MASK |
                        Gdk.EventMask.SMOOTH_SCROLL_MASK)
        self.connect('key-release-event', self.key_release)
        for event, handler in [('key-press', self.key), ('button-press', self.press),
                               ('motion-notify', self.motion), ('button-release', self.release),
                               ('scroll', self.scroll)]:
            self.connect(event+'-event', handler)
        self.connect('grab-broken-event', lambda *_: self.dismiss())

    def shortcut(self, code):
        if code == 0 and not self.get_visible():
            # Polybar dispatches click-right on press. Its implicit pointer grab
            # lasts until button-up. Don't map a popup that can't take input.
            if not self.pending_click:
                self.pending_click = GLib.timeout_add(24, self.after_click, time.monotonic()+2)
        elif code in self.shortcuts and code != self.held:
            self.toggle(self.shortcuts[code])
            if self.get_visible():
                self.held = code

    def after_click(self, deadline):
        device = self.get_display().get_default_seat().get_pointer()
        _, _, _, mask = Gdk.get_default_root_window().get_device_position(device)
        if mask & M.BUTTON3_MASK and time.monotonic() < deadline:
            return True
        self.pending_click = None
        if not mask & M.BUTTON3_MASK and not self.get_visible():
            self.toggle('home')
        return False

    def toggle(self, page):
        if self.get_visible():
            if page in ('home', self.page):
                self.dismiss()
            else:
                self.visit(page)
            return
        if not self.areas:
            return
        self.place(self.pointer_monitor(), page)
        # Acquire input only for this popup. Never continue behind a locker or a menu.
        seat = self.get_display().get_default_seat()
        devices = Gdk.SeatCapabilities.KEYBOARD | Gdk.SeatCapabilities.POINTER
        if seat.grab(self.get_window(), devices, False) != Gdk.GrabStatus.SUCCESS:
            self.hide()
            return
        self.seat = seat
        self.visit(page)

    def pointer_monitor(self):
        pos = pointer()
        return next((k for k, area in self.areas.items() if area.contains(*pos)),
                    next(iter(self.areas)))

    def place(self, monitor, page=None):
        self.monitor = monitor
        r = self.areas[monitor]
        large = output_scale(r.w, r.h) == 2
        walls = (page or self.page) == 'walls'
        size = gallery if walls else view
        self.scale = min(2.25 if large else 1.25, r.w/size.WIDTH, r.h/size.HEIGHT)
        self.layers.clear()
        w, h = round(size.WIDTH*self.scale), round(size.HEIGHT*self.scale)
        display = self.get_display().get_monitor_at_point(*r.center)
        label = '优派' if display and display.get_manufacturer() == 'VSC' else monitor
        if label == 'DP-2' or label.startswith('eDP'):
            label = '内屏'
        self.screen_label = label + (' · 4K' if large else ' · FHD' if r.h == 1080 else '')
        self.shaped = None
        y = (r.h-h)//2
        if walls:
            # dwm publishes physical work-area origins, including Alt+B.
            # A screen can have a different bar height from the primary.
            origins = self.panel.numbers(VIEWPORT)
            self.wall_top = next((top-r.y for x, top in zip(origins[::2], origins[1::2])
                                  if x == r.x and r.y <= top < r.y+r.h), 0)
            if self.panel.drain:
                GLib.idle_add(self.panel.drain)
            bottom = round((gallery.FRAME.y + gallery.FRAME.h)*self.scale)
            y = r.h - round(r.h*.035) - bottom
        self.show_box(Box(r.x+(r.w-w)//2, r.y+max(0, min(r.h-h, y)), w, h))

    def close_gallery(self):
        self.scrolling = False
        self.strip.images.clear()
        self.preview.reset()
        self.walls.hide()

    def dismiss(self):
        if self.pending_click:
            GLib.source_remove(self.pending_click)
            self.pending_click = None
        if not self.get_visible():
            return
        if self.seat:
            seat, self.seat = self.seat, None
            seat.ungrab()
        self.hide()
        self.im.focus_out()
        self.im.reset()
        self.close_gallery()
        self.controls.hide()
        self.lists.hide()
        if self.tick:
            self.remove_tick_callback(self.tick)
        if self.minute:
            GLib.source_remove(self.minute)
        self.tick = self.minute = None
        self.clear_toast()
        self.cards, self.origins, self.meters = {}, {}, {}
        self.last_values.clear()
        self.start = 0
        self.layers.clear()
        self.dirty.clear()
        self.held = self.closing = None
        self.page = self.query = self.preedit = self.drag = self.hover = ''

    def close(self):
        self.dismiss()
        self.controls.close()
        self.preview.destroy()
        self.destroy()

    def back(self):
        if self.page == 'home':
            self.dismiss()
        else:
            self.visit('home')

    def visit(self, page, index=None):
        if not self.get_visible():
            return
        if self.page == 'search':
            self.im.focus_out()
            self.im.reset()
        if self.page == 'walls':
            self.close_gallery()
        self.clear_toast()
        # Lumen animates the whole window on map/unmap. Paint the first frame at
        # full opacity, retaining GTK's transitions for pages and the fallback.
        animate_page = bool(self.page) or not self.get_screen().is_composited()
        relocating = bool(self.page) and (page == 'walls') != (self.page == 'walls')
        self.origins = {} if relocating else self.sample()
        self.opening = not self.page or relocating
        self.cards = view.layout(page)
        self.dirty.update(self.cards.keys() - {'clock'})
        self.wheel = (None, 0, 0)
        self.page = page
        if relocating:
            self.place(self.pointer_monitor() if page == 'walls' else self.monitor)
        self.set_title('LumenHub ' + page)
        self.hover = self.drag = self.query = self.preedit = ''
        self.first = self.cursor = 0
        self.note_id = None
        if page in ('home', *view.RADIOS):
            self.controls.show(self.monitor)
        if page in view.RADIOS:
            self.lists.show(page, self.radio_state(page))
        elif page == 'home' or page in LISTS:
            self.lists.show('notes' if page == 'home' else page)
        else:
            self.lists.hide()
        if page == 'walls':
            self.walls.show(True, index)
        if page == 'search':
            self.im.set_client_window(self.get_window())
            rect = Gdk.Rectangle()
            rect.x, rect.y = round(130*self.scale), round(98*self.scale)
            self.im.set_cursor_location(rect)
            self.im.focus_in()
        if self.minute:
            GLib.source_remove(self.minute)
            self.minute = None
        if 'clock' in self.cards:
            self.update_clock()
        now = time.monotonic()
        self.action_ready = now + .18
        self.start = now if animate_page else 0
        if animate_page:
            self.animate()
        else:
            self.queue_draw()

    def redraw(self, *keys):
        """Invalidate stationary cards in device pixels, including their filtered edges."""
        visible = self.cards.keys() & keys
        self.dirty.update(visible)
        hint = 'hint' in keys
        if self.start or not self.shaped or (hint and bool(self.hint()) != self.shaped[1]):
            # The old and new cards move during a page change. The hint also
            # changes the X11 shape, which may clip its own first invalidation.
            self.queue_draw()
            return
        boxes = [self.cards[key] for key in visible]
        if hint:
            boxes.append(view.HINT)
        for x, y, w, h in boxes:
            self.queue_draw_area(math.floor(x*self.scale)-2, math.floor(y*self.scale)-2,
                                 math.ceil(w*self.scale)+5, math.ceil(h*self.scale)+5)

    def update_clock(self):
        now = time.time()
        self.minute = GLib.timeout_add(int((60-now%60)*1000)+50, self.update_clock)
        if 'clock' not in self.layers or self.clock_minute != int(now//60):
            self.clock_minute = int(now//60)
            self.redraw('clock')
        return False

    def radio_state(self, kind):
        if self.controls.key(kind) not in self.controls.busy:
            return self.controls.values[kind]

    def radio_changed(self, kind):
        self.lists.set_radio(kind, self.radio_state(kind))

    def list_changed(self):
        self.dirty.update(('title', 'nav'))
        # New history entries arrive at the front. Preserve the selected
        # notification by ID so Delete cannot silently jump to a newer item.
        if self.page == 'notes' and self.note_id is not None:
            for i, row in enumerate(self.lists.items):
                if row.target == self.note_id:
                    self.select(i)
                    return
        self.select(self.cursor)

    def select(self, index):
        self.cursor = max(0, min(index, len(self.lists.items)-1))
        self.first = max(0, min(len(self.lists.items)-view.ROWS, self.cursor,
                                max(self.first, self.cursor-view.ROWS+1)))
        self.note_id = (self.lists.items[self.cursor].target
                        if self.page == 'notes' and self.lists.items else None)
        self.dirty.add('results')
        self.queue_draw()

    def wall_changed(self):
        if self.page == 'walls':
            if self.walls.failed:
                self.preview.reset()
            elif self.walls.preview and self.preview.image != self.walls.preview:
                self.preview.show_image(self.walls.preview, self.areas[self.monitor],
                                        self.walls.direction, self.walls.index, self.wall_top)
                self.preview.get_window().restack(self.get_window(), False)
            if self.walls.items and self.walls.items[self.walls.index] != self.walls.current:
                self.preview.settled = None
            if self.walls.offset():
                self.scrolling = True
                self.animate()
            self.redraw('strip', 'apply', 'name')

    def wall_applied(self):
        def finished():
            self.back()
            self.notify('壁纸已应用')
        self.preview.confirm(finished)

    def controls_changed(self):
        values = self.controls.values
        changed = {key for key, value in values.items() if self.last_values.get(key) != value}
        if not changed:
            return
        cards = changed.intersection(METERS)
        if 'muted' in changed:
            cards.add('audio')
        if changed.intersection(view.ACTIONS):
            cards.add('actions')
            if self.page in changed:
                cards.add('title')
            if self.hover in changed:
                cards.add('hint')
        now = time.monotonic()
        for name in changed.intersection(METERS):
            target = values[name]
            if target is None:
                self.meters.pop(name, None)
            else:
                self.meters[name] = self.level(name), target, now
                self.animate()
        self.last_values = values.copy()
        self.redraw(*cards)

    def level(self, name):
        if name not in self.meters:
            return self.last_values.get(name) or 0
        start, target, when = self.meters[name]
        return start + (target-start)*ease(time.monotonic()-when, METER_TIME)

    def animate(self):
        if not self.tick and self.get_visible():
            self.tick = self.add_tick_callback(self.frame)

    def frame(self, *_):
        now = time.monotonic()
        if self.scrolling:
            self.redraw('strip')
            self.scrolling = bool(self.walls.offset(now))
        # Request the final frame before retiring each transition. A settled
        # meter can then reuse its layer even while another card is moving.
        self.redraw(*self.meters)
        for name, (_, _, when) in list(self.meters.items()):
            if now-when >= METER_TIME:
                del self.meters[name]
        if self.start and now-self.start < .26:
            return True
        self.start = 0
        self.origins.clear()
        for key in self.layers.keys() - self.cards.keys():
            del self.layers[key]
        if self.meters or self.scrolling:
            return True
        self.tick = None
        return False

    def sample(self):
        t = ease(time.monotonic()-self.start, .26)
        cards = {}
        if t < 1:
            for key, (old, alpha) in self.origins.items():
                if key not in self.cards:
                    cards[key] = old, alpha*(1-t)
        for key in sorted(self.cards, key=lambda name: name == 'clock'):
            box = self.cards[key]
            if t == 1:
                cards[key] = box, 1
                continue
            old, alpha = self.origins.get(key, (Box(box.x, box.y+10, box.w, box.h), 0))
            cards[key] = (Box(*(a+(b-a)*t for a, b in zip(old, box))), alpha+(1-alpha)*t)
        return cards

    def render(self, cr, w, h):
        if self.page:
            opacity = ease(time.monotonic()-self.start, .26) if self.opening else 1
            view.paint(cr, self, self.sample(), opacity)

    def hint(self):
        if self.page == 'walls':
            return ''
        if self.toast:
            return self.toast
        if self.page == 'home':
            if self.hover in view.ACTIONS:
                name = view.TITLES[self.hover]
                state = self.controls.values[self.hover]
                suffix = '已开启' if state else '已关闭' if state is False else '不可用'
                return name + ' · ' + suffix + ('　右键管理' if self.hover in view.RADIOS else '')
            if self.hover == 'walls':
                return '点击预览壁纸　·　Super + Y'
            return {'audio': '滚轮或拖动调音量　·　右键静音',
                    'brightness': '滚轮或拖动调节当前屏亮度',
                    'screen': '切换控制中心所在屏幕'}.get(self.hover, '')
        return {'notes': '↑  ↓  选择　　Delete  删除选中通知　　Esc  返回',
                'search': '↑  ↓  选择　　Enter  打开　　Esc  返回'}.get(self.page, '')

    def notify(self, message):
        if self.get_visible():
            self.clear_toast()
            self.toast = message
            self.timer = GLib.timeout_add(2400, self.expire)
            if self.page == 'walls':
                self.dirty.add('name')
            self.queue_draw()

    def clear_toast(self):
        if self.timer:
            GLib.source_remove(self.timer)
        self.timer, self.toast = None, ''

    def expire(self):
        self.timer, self.toast = None, ''
        if self.page == 'walls':
            self.dirty.add('name')
        self.queue_draw()
        return False

    def type_text(self, value):
        if self.page == 'search':
            self.query = (self.query + value)[:100]
            self.first = self.cursor = 0
            self.lists.filter(self.query)

    def composing(self, im):
        self.preedit = im.get_preedit_string()[0]
        self.dirty.add('title')
        self.queue_draw()

    def key_release(self, _, event):
        if event.hardware_keycode == self.held or event.keyval in (Gdk.KEY_Super_L, Gdk.KEY_Super_R):
            self.held = None
        if event.hardware_keycode == self.closing:
            self.closing = None
            self.dismiss()
            return True
        if self.page == 'search':
            self.im.filter_keypress(event)
        return True

    def key(self, _, event):
        key = Gdk.keyval_to_lower(event.keyval)
        code = event.hardware_keycode
        if key in (Gdk.KEY_Super_L, Gdk.KEY_Super_R):
            self.held = None
        if code in (self.held, self.closing):
            return True
        if event.state & SUPER:
            if key in KEYS:
                # Keep the grab until key-up on close. Otherwise X auto-repeat
                # re-enters the global hotkey and repeatedly remaps the panel.
                if KEYS[key] in ('home', self.page):
                    self.closing = code
                else:
                    self.held = code
                    self.visit(KEYS[key])
            return True
        if key == Gdk.KEY_l and event.state & M.MOD1_MASK and event.state & M.SHIFT_MASK:
            self.dismiss()
            prefix = os.getenv('DEBIAN_DESKTOP_PREFIX') or os.path.expanduser('~/.local')
            try:
                Gio.Subprocess.new([prefix + '/bin/lock-screen'], Gio.SubprocessFlags.NONE)
            except GLib.Error:
                self.toggle('home')
                self.notify('锁屏启动失败，桌面仍未锁定')
            return True
        if self.page == 'search' and self.im.filter_keypress(event):
            return True
        if key == Gdk.KEY_Escape:
            self.back()
        elif key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            if self.page == 'walls':
                if not self.preview.settled:
                    self.walls.apply()
            elif self.page in LISTS:
                self.lists.activate(self.cursor)
        elif self.page == 'walls' and key in (Gdk.KEY_Left, Gdk.KEY_Right):
            self.walls.move(1 if key == Gdk.KEY_Right else -1)
        elif self.page in LISTS and key in (Gdk.KEY_Up, Gdk.KEY_Down):
            self.select(self.cursor + (1 if key == Gdk.KEY_Down else -1))
        elif self.page == 'notes' and key == Gdk.KEY_Delete:
            self.lists.remove(self.cursor)
        elif self.page == 'search':
            if key == Gdk.KEY_BackSpace or (event.state & M.CONTROL_MASK and key == Gdk.KEY_u):
                self.query = self.query[:-1] if key == Gdk.KEY_BackSpace else ''
                self.type_text('')
            elif not event.state & (M.CONTROL_MASK | M.MOD1_MASK):
                char = chr(Gdk.keyval_to_unicode(event.keyval))
                if char.isprintable():
                    self.type_text(char)
        elif self.page == 'home' and key in KEYS and key != Gdk.KEY_space:
            self.visit(KEYS[key])
        return True

    def target(self, event):
        x, y = event.x/self.scale, event.y/self.scale
        target = view.hit(self.cards, x, y, self.page)
        return gallery.hit(self.walls, x, y) if target == 'strip' else target

    def slide(self, event):
        box = self.cards[self.drag]
        left, width = view.TRACK
        start = 40 if self.drag == 'brightness' else 0
        fraction = (event.x/self.scale-box.x-left)/width
        self.controls.set_level(self.drag, start+(100-start)*fraction)

    def motion(self, _, event):
        if self.drag:
            self.slide(event)
        target = self.target(event)
        if target != self.hover:
            previous = self.hint()
            targets = {self.hover, target}
            self.hover = target
            cards = []
            if targets.intersection(view.ACTIONS):
                cards.append('actions')
            if targets.intersection(view.NAV):
                cards.append('nav')
            cards.extend(targets.intersection(('previous', 'next')))
            if any(key.startswith('row') for key in targets):
                cards.append('results')
            if previous != self.hint():
                cards.append('hint')
            self.redraw(*cards)
        return True

    def release(self, *_):
        self.drag = ''
        return True

    def press(self, _, event):
        if event.type != Gdk.EventType.BUTTON_PRESS:
            return True
        target = self.target(event)
        if not target:
            self.dismiss()
        elif event.button == 3:
            if target in view.RADIOS:
                self.visit(target)
            elif target == 'audio':
                self.controls.toggle('audio')
        elif event.button == 1:
            if target in METERS:
                offset = event.x/self.scale - self.cards[target].x - view.TRACK[0]
                if -12 <= offset <= view.TRACK[1]+12:
                    self.drag = target
                    self.slide(event)
            elif target in view.ACTIONS:
                if time.monotonic() >= self.action_ready:
                    self.controls.toggle(target)
            elif target.endswith('-power'):
                self.controls.toggle(self.page)
                self.radio_changed(self.page)
            elif target == 'screen' and len(self.areas) > 1:
                names = list(self.areas)
                self.place(names[(names.index(self.monitor)+1) % len(names)])
                self.controls.show(self.monitor)
            elif target == 'back' or target == self.page == 'clock':
                self.back()
            elif target in ('search', 'clock', 'notes', 'walls') and target != self.page:
                self.visit(target)
            elif target.startswith('row'):
                index = self.first + int(target[-1])
                if index < len(self.lists.items):
                    self.select(index)
                    self.lists.activate(index)
            elif target.startswith('pic'):
                self.walls.select(int(target[3:]))
            elif target in ('previous', 'next'):
                self.walls.move(1 if target == 'next' else -1)
            elif target == 'apply' and not self.preview.settled:
                self.walls.apply()
        return True

    def scroll(self, _, event):
        target = self.target(event)
        if event.direction == Gdk.ScrollDirection.SMOOTH:
            _, dx, dy = event.get_scroll_deltas()
            if abs(dx) >= abs(dy):
                if self.page != 'walls':
                    return True
                dy = dx
            if self.page == 'walls':
                target = 'walls'
            previous, remainder, when = self.wheel
            now = time.monotonic()
            if previous == target and now-when < .35:
                dy += remainder
            step = int(dy)
            self.wheel = (target, dy-step, now)
            if not step:
                return True
            step = max(-3, min(3, step))
        elif event.direction in (Gdk.ScrollDirection.UP, Gdk.ScrollDirection.DOWN):
            step = -1 if event.direction == Gdk.ScrollDirection.UP else 1
        elif self.page == 'walls' and event.direction in (Gdk.ScrollDirection.LEFT, Gdk.ScrollDirection.RIGHT):
            step = -1 if event.direction == Gdk.ScrollDirection.LEFT else 1
        else:
            return True
        if target == 'audio':
            self.controls.adjust_audio(-5*step)
        elif target == 'brightness':
            value = self.controls.values[target]
            if value is not None:
                self.controls.set_level(target, value-5*step)
        elif self.page in LISTS:
            self.select(self.cursor+step)
        elif self.page == 'walls':
            self.walls.move(step)
        return True
