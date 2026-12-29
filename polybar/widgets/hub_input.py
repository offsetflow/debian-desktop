"""Translate X11 shortcuts, GTK composition and wheel events into hub actions."""
import sys
import time

from bridge import keycode
from glass import Gdk, Gtk

KEYS = {Gdk.KEY_space: 'home', Gdk.KEY_r: 'search', Gdk.KEY_n: 'notes',
        Gdk.KEY_w: 'wifi', Gdk.KEY_b: 'bluetooth', Gdk.KEY_y: 'walls'}
M = Gdk.ModifierType
SUPER = M.MOD4_MASK | M.SUPER_MASK


class Keyboard:
    def __init__(self, window, register):
        self.shortcuts = {}
        for key, name in KEYS.items():
            code = keycode(key)
            if code and register(code):
                self.shortcuts[code] = name
            else:
                print('Unavailable hub shortcut: Super+' + Gdk.keyval_name(key), file=sys.stderr)
        self.held = self.closing = None
        self.query = self.preedit = ''
        self.editing = False
        self.im = Gtk.IMMulticontext()
        self.im.connect('commit', self._commit, window)
        self.im.connect('preedit-changed', self._composing, window)
        window.connect('key-press-event', self._press)
        window.connect('key-release-event', self._release)

    def shortcut(self, window, code):
        if code in self.shortcuts and code != self.held:
            window.toggle(self.shortcuts[code])
            if window.get_visible():
                self.held = code

    def focus(self, window, scale):
        self.editing = True
        self.im.set_client_window(window)
        rect = Gdk.Rectangle()
        rect.x, rect.y = round(130*scale), round(98*scale)
        self.im.set_cursor_location(rect)
        self.im.focus_in()

    def blur(self):
        if self.editing:
            # Some input methods commit during reset. Ignore late changes once
            # search is gone, including when a different page already owns input.
            self.editing = False
            self.im.focus_out()
            self.im.reset()
            self.query = self.preedit = ''

    def reset(self):
        self.blur()
        self.held = self.closing = None

    @property
    def text(self):
        return self.query + self.preedit

    def _commit(self, _, value, window):
        if self.editing:
            self.query = (self.query + value)[:100]
            window.search(self.query)

    def _composing(self, im, window):
        if self.editing:
            self.preedit = im.get_preedit_string()[0]
            window.redraw('title')

    def _release(self, window, event):
        if event.hardware_keycode == self.held or event.keyval in (Gdk.KEY_Super_L, Gdk.KEY_Super_R):
            self.held = None
        if event.hardware_keycode == self.closing:
            self.closing = None
            window.dismiss()
        elif self.editing:
            self.im.filter_keypress(event)
        return True

    def _press(self, window, event):
        key = Gdk.keyval_to_lower(event.keyval)
        code = event.hardware_keycode
        if key in (Gdk.KEY_Super_L, Gdk.KEY_Super_R):
            self.held = None
        if code in (self.held, self.closing):
            return True
        if event.state & SUPER:
            if key in KEYS:
                # Keep the grab until key-up. Otherwise X auto-repeat re-enters
                # the global hotkey and repeatedly remaps the panel.
                if KEYS[key] in ('home', window.page):
                    self.closing = code
                else:
                    self.held = code
                    window.visit(KEYS[key])
        elif key == Gdk.KEY_l and event.state & M.MOD1_MASK and event.state & M.SHIFT_MASK:
            window.lock_screen()
        elif self.editing and self._edit(window, event, key):
            return True
        elif window.page == 'home' and key in KEYS and key != Gdk.KEY_space:
            window.visit(KEYS[key])
        else:
            window.navigate(key)
        return True

    def _edit(self, window, event, key):
        # The input method gets first refusal, including Enter and Escape.
        if self.im.filter_keypress(event):
            return True
        if key == Gdk.KEY_BackSpace or (event.state & M.CONTROL_MASK and key == Gdk.KEY_u):
            self.query = self.query[:-1] if key == Gdk.KEY_BackSpace else ''
            window.search(self.query)
            return True
        if not event.state & (M.CONTROL_MASK | M.MOD1_MASK):
            char = chr(Gdk.keyval_to_unicode(event.keyval))
            if char.isprintable():
                self._commit(self.im, char, window)
                return True
        return False


class Wheel:
    """Accumulate fractional notches only within the same control and gesture."""

    def __init__(self):
        self.target, self.remainder, self.when = None, 0, 0

    def step(self, event, target, gallery):
        direction = event.direction
        scroll = Gdk.ScrollDirection
        if direction in (scroll.UP, scroll.DOWN):
            return -1 if direction == scroll.UP else 1
        if gallery and direction in (scroll.LEFT, scroll.RIGHT):
            return -1 if direction == scroll.LEFT else 1
        if direction != scroll.SMOOTH:
            return 0
        _, dx, dy = event.get_scroll_deltas()
        if abs(dx) >= abs(dy):
            if not gallery:
                return 0
            dy = dx
        if gallery:
            target = 'walls'
        now = time.monotonic()
        if self.target == target and now-self.when < .35:
            dy += self.remainder
        step = int(dy)
        self.target, self.remainder, self.when = target, dy-step, now
        return max(-3, min(3, step))
