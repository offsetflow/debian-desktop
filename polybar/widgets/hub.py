"""Coordinate the dashboard window, pages, device controls and redraws."""
from datetime import datetime
import math
import os
import time

from gi.repository import Gio, GLib
from bridge import VIEWPORT
from glass import Gdk, Surface, pointer
from layout import Box, outputs
from pointer_rings import output_scale
from hub_controls import Controls
from hub_input import Keyboard, Wheel
from hub_lists import Lists
from hub_motion import HubMotion, METERS
from hub_walls import Walls
import hub_wall_view as gallery
import hub_view as view

LISTS = ('notes', 'search', *view.RADIOS)


class Hub(Surface):
    def __init__(self, panel):
        super().__init__('Hub')
        self.panel = panel
        self.areas = dict(outputs())
        self.controls = Controls(self.controls_changed, self.notify, panel)
        self.lists = Lists(self.list_changed, self.notify, self.dismiss)
        self.controls.radio_changed = self.radio_changed
        self.walls = Walls(self.wall_changed, self.notify)
        self.walls.applied = self.wall_applied
        self.preview = gallery.WallPreview()
        self.strip = gallery.Filmstrip()
        self.scrolling = False
        self.page = self.toast = self.hover = self.drag = ''
        self.timeline = HubMotion()
        self.layers, self.dirty = {}, set()
        self.note_id = None
        self.wheel = Wheel()
        self.shaped = self.tick = self.timer = self.clock_timer = self.seat = None
        self.pending_click = None
        self.cursor = self.first = 0
        self.clock_time = datetime.now()
        self.action_ready = 0
        self.keyboard = Keyboard(self, panel.lib.panel_shortcut)
        self.add_events(Gdk.EventMask.KEY_PRESS_MASK | Gdk.EventMask.KEY_RELEASE_MASK |
                        Gdk.EventMask.SCROLL_MASK |
                        Gdk.EventMask.SMOOTH_SCROLL_MASK)
        for event, handler in [('button-press', self.press),
                               ('motion-notify', self.motion), ('button-release', self.release),
                               ('scroll', self.scroll)]:
            self.connect(event+'-event', handler)
        self.connect('grab-broken-event', lambda *_: self.dismiss())

    @property
    def cards(self):
        return self.timeline.cards

    def shortcut(self, code):
        if code == 0 and not self.get_visible():
            # Polybar dispatches click-right on press. Its implicit pointer grab
            # lasts until button-up. Don't map a popup that can't take input.
            if not self.pending_click:
                self.pending_click = GLib.timeout_add(24, self.after_click, time.monotonic()+2)
        elif code == 0:
            self.dismiss()
        else:
            self.keyboard.shortcut(self, code)

    def after_click(self, deadline):
        device = self.get_display().get_default_seat().get_pointer()
        _, _, _, mask = Gdk.get_default_root_window().get_device_position(device)
        if mask & Gdk.ModifierType.BUTTON3_MASK and time.monotonic() < deadline:
            return True
        self.pending_click = None
        if not mask & Gdk.ModifierType.BUTTON3_MASK and not self.get_visible():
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
        self.keyboard.reset()
        self.close_gallery()
        self.controls.hide()
        self.lists.hide()
        if self.tick:
            self.remove_tick_callback(self.tick)
        self.tick = None
        self.stop_clock()
        self.clear_toast()
        self.timeline = HubMotion()
        self.layers.clear()
        self.dirty.clear()
        self.page = self.drag = self.hover = ''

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
        self.keyboard.blur()
        if self.page == 'walls':
            self.close_gallery()
        self.clear_toast()
        # Lumen animates the whole window on map/unmap. Paint the first frame at
        # full opacity, retaining GTK's transitions for pages and the fallback.
        animate_page = bool(self.page) or not self.get_screen().is_composited()
        relocating = bool(self.page) and (page == 'walls') != (self.page == 'walls')
        self.timeline.show(view.layout(page), time.monotonic(), animate=animate_page,
                           relocate=relocating)
        self.dirty.update(self.cards.keys() - {'clock'})
        self.wheel = Wheel()
        self.page = page
        if relocating:
            self.place(self.pointer_monitor() if page == 'walls' else self.monitor)
        self.set_title('LumenHub ' + page)
        self.hover = self.drag = ''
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
            self.keyboard.focus(self.get_window(), self.scale)
        self.stop_clock()
        if 'clock' in self.cards:
            self.update_clock()
        self.action_ready = time.monotonic() + .18
        if animate_page:
            self.animate()
        else:
            self.queue_draw()

    def redraw(self, *keys, full=False):
        """Invalidate stationary cards in device pixels, including their filtered edges."""
        visible = self.cards.keys() & keys
        self.dirty.update(visible)
        hint = 'hint' in keys
        if (full or self.timeline.moving_page or not self.shaped
                or (hint and bool(self.hint()) != self.shaped[1])):
            # The old and new cards move during a page change. The hint also
            # changes the X11 shape, which may clip its own first invalidation.
            self.queue_draw()
            return
        boxes = [self.cards[key] for key in visible]
        if hint:
            boxes.append(view.HINT)
        for box in boxes:
            self.redraw_box(box)

    def redraw_box(self, box):
        x, y, w, h = box
        self.queue_draw_area(math.floor(x*self.scale)-2, math.floor(y*self.scale)-2,
                             math.ceil(w*self.scale)+5, math.ceil(h*self.scale)+5)

    def stop_clock(self):
        if self.clock_timer:
            GLib.source_remove(self.clock_timer)
            self.clock_timer = None

    def update_clock(self):
        # Sample wall time once for both the face and the hands. Align each
        # one-shot timeout to the next second so late callbacks never accumulate.
        previous = self.clock_time
        self.clock_time = now = datetime.now()
        self.clock_timer = GLib.timeout_add(1000 - now.microsecond//1000, self.update_clock)
        if 'clock' not in self.layers or now.timetuple()[:5] != previous.timetuple()[:5]:
            self.redraw('clock')
        elif not self.timeline.moving_page:
            self.redraw_box(self.cards['clock'])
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
        changed = self.timeline.update(self.controls.values, time.monotonic())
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
        if self.timeline.active:
            self.animate()
        self.redraw(*cards)

    def level(self, name):
        return self.timeline.level(name, time.monotonic())

    def animate(self):
        if not self.tick and self.get_visible():
            self.tick = self.add_tick_callback(self.frame)

    def frame(self, *_):
        now = time.monotonic()
        moving = self.timeline.moving_page
        dirty = self.timeline.advance(now)
        if self.scrolling:
            dirty += ('strip',)
            self.scrolling = bool(self.walls.offset(now))
        # A page's last frame also erases outgoing cards. A stationary page
        # only needs the rectangles of the meters and filmstrip still moving.
        self.redraw(*dirty, full=moving)
        if moving and not self.timeline.moving_page:
            for key in self.layers.keys() - self.cards.keys():
                del self.layers[key]
        if self.timeline.active or self.scrolling:
            return True
        self.tick = None
        return False

    def render(self, cr, w, h):
        if self.page:
            view.paint(cr, self, *self.timeline.sample(time.monotonic()))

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

    def search(self, query):
        self.first = self.cursor = 0
        self.lists.filter(query)

    def lock_screen(self):
        self.dismiss()
        prefix = os.getenv('DEBIAN_DESKTOP_PREFIX') or os.path.expanduser('~/.local')
        try:
            Gio.Subprocess.new([prefix + '/bin/lock-screen'], Gio.SubprocessFlags.NONE)
        except GLib.Error:
            self.toggle('home')
            self.notify('锁屏启动失败，桌面仍未锁定')

    def navigate(self, key):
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
        step = self.wheel.step(event, target, self.page == 'walls')
        if not step:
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
