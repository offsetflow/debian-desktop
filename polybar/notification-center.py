#!/usr/bin/python3
"""macOS-inspired notification history popup backed by Dunst."""

import os
import signal
import sys
import time
import warnings
from pathlib import Path

try:
    import cairo
    import gi
    gi.require_foreign("cairo")
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("Pango", "1.0")
    gi.require_version("PangoCairo", "1.0")
    from gi.repository import Gdk, GLib, Gtk, Pango, PangoCairo
except (ImportError, ValueError):
    if __name__ != "__main__":
        raise
    sys.exit("notification-center: install python3-gi, python3-gi-cairo and gir1.2-gtk-3.0")

from widgets.notification_history import History, Notification, relative_time


WINDOW_WIDTH = 470
WINDOW_HEIGHT = 700
SCALE = 1.5 if os.environ.get("DESKTOP_SCALE") == "1.5" else 1
PIXEL_WIDTH, PIXEL_HEIGHT = round(WINDOW_WIDTH * SCALE), round(WINDOW_HEIGHT * SCALE)
CARD_LEFT = 18
CARD_TOP = 112
CARD_WIDTH = WINDOW_WIDTH - 36
CARD_HEIGHT = 126
CARD_GAP = 13
VISIBLE_CARDS = 4

WHITE = (0.97, 0.97, 0.99, 1.0)
TEXT = (0.88, 0.89, 0.93, 1.0)
MUTED = (0.68, 0.74, 0.82, 1.0)
FAINT = (0.43, 0.45, 0.52, 1.0)
BLUE = (0.04, 0.52, 1.0, 1.0)
CYAN = (0.32, 0.73, 1.0, 1.0)
MINT = (0.37, 0.86, 0.67, 1.0)
PINK = (1.0, 0.43, 0.66, 1.0)


def rounded_rectangle(cr, x, y, width, height, radius):
    radius = min(radius, width / 2, height / 2)
    cr.new_path()
    cr.arc(x + width - radius, y + radius, radius, -1.5708, 0)
    cr.arc(x + width - radius, y + height - radius, radius, 0, 1.5708)
    cr.arc(x + radius, y + height - radius, radius, 1.5708, 3.1416)
    cr.arc(x + radius, y + radius, radius, 3.1416, 4.7124)
    cr.close_path()


def set_source(cr, color):
    cr.set_source_rgba(*color)


def draw_text(
    cr,
    text,
    x,
    y,
    size,
    color,
    weight=Pango.Weight.NORMAL,
    align="left",
    max_width=None,
    family="Noto Sans CJK SC",
    lines=1,
):
    layout = PangoCairo.create_layout(cr)
    description = Pango.FontDescription()
    description.set_family(family)
    description.set_absolute_size(size * Pango.SCALE)
    description.set_weight(weight)
    layout.set_font_description(description)
    layout.set_single_paragraph_mode(True)
    layout.set_text(str(text), -1)
    if max_width is not None:
        layout.set_width(int(max_width * Pango.SCALE))
        layout.set_height(-lines)
        layout.set_wrap(Pango.WrapMode.WORD_CHAR)
        layout.set_ellipsize(Pango.EllipsizeMode.END)
    _, logical = layout.get_pixel_extents()

    if align == "center":
        x -= logical.width / 2 + logical.x
    elif align == "right":
        x -= logical.width + logical.x
    else:
        x -= logical.x

    cr.move_to(x, y - logical.y)
    set_source(cr, color)
    PangoCairo.show_layout(cr, layout)


def demo_notifications():
    now = int(time.monotonic() * 1_000_000)
    return [
        Notification(3, "系统", "系统更新", "有 5 个软件包可以更新", "system", "NORMAL", now),
        Notification(
            2,
            "Flameshot",
            "截图",
            "图片已保存到 Pictures",
            "image",
            "NORMAL",
            now - 5 * 60 * 1_000_000,
        ),
        Notification(
            1,
            "电源管理",
            "电池",
            "已充至 80%，已停止充电",
            "device",
            "LOW",
            now - 12 * 60 * 1_000_000,
        ),
    ]


def icon_style(notification):
    identity = " ".join(
        (
            notification.appname,
            notification.summary,
            notification.category,
        )
    ).lower()
    if any(word in identity for word in ("battery", "power", "电池", "电源")):
        return MINT, "\uf240"
    if any(word in identity for word in ("image", "picture", "screenshot", "截图", "flameshot")):
        return CYAN, "\uf03e"
    if any(word in identity for word in ("update", "package", "apt", "更新", "软件包")):
        return BLUE, "\uf1b2"
    if any(word in identity for word in ("mail", "email", "邮件")):
        return PINK, "\uf0e0"
    return BLUE, "\uf0f3"


class NotificationCenter(Gtk.Window):
    def __init__(self, pid_file=None, demo=False, archive=False):
        super().__init__(title="Notification Center")
        self.pid_file = Path(pid_file) if pid_file else None
        self.demo = demo
        self.last_drawn = None
        self.notifications = demo_notifications() if demo else []
        self.load_error = ""
        self.offset = 0
        self.hovered_card = None
        self.clear_hovered = False
        self.card_regions = []
        self.clear_region = (WINDOW_WIDTH - 122, 17, 104, 67)

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            self.set_wmclass("desktop-notification-center", "DesktopNotificationCenter")
        self.set_name("desktop-notification-center")
        self.set_default_size(PIXEL_WIDTH, PIXEL_HEIGHT)
        self.set_resizable(False)
        self.set_decorated(False)
        self.set_keep_above(True)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        self.set_app_paintable(True)

        screen = self.get_screen()
        visual = screen.get_rgba_visual()
        if visual is not None and screen.is_composited():
            self.set_visual(visual)

        self.area = Gtk.DrawingArea()
        self.area.set_size_request(PIXEL_WIDTH, PIXEL_HEIGHT)
        self.area.set_can_focus(True)
        self.area.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
            | Gdk.EventMask.LEAVE_NOTIFY_MASK
            | Gdk.EventMask.SCROLL_MASK
            | Gdk.EventMask.SMOOTH_SCROLL_MASK
        )
        self.add(self.area)

        self.area.connect("draw", self.on_draw)
        self.area.connect("button-press-event", self.on_button_press)
        self.area.connect("motion-notify-event", self.on_motion)
        self.area.connect("leave-notify-event", self.on_leave)
        self.area.connect("scroll-event", self.on_scroll)
        self.connect("key-press-event", self.on_key_press)
        self.connect("destroy", Gtk.main_quit)

        if not self.demo:
            self.history = History(self.update_history, self.destroy, archive)
            self.connect("destroy", lambda _: self.history.close())

    def display_state(self):
        visible = self.notifications[self.offset:self.offset + VISIBLE_CARDS]
        return (self.load_error, len(self.notifications), self.offset,
                [(item, relative_time(item.timestamp)) for item in visible])

    def update_history(self, notifications, error):
        self.notifications = notifications
        self.load_error = error
        self.offset = min(self.offset, max(0, len(self.notifications) - VISIBLE_CARDS))
        if self.display_state() != self.last_drawn:
            self.area.queue_draw()

    def on_draw(self, _widget, cr):
        # A hover paint must not acknowledge a newly elapsed minute on other
        # cards. History polling will still refresh every stale timestamp.
        if cr.clip_extents() == (0, 0, PIXEL_WIDTH, PIXEL_HEIGHT):
            self.last_drawn = self.display_state()
        cr.scale(SCALE, SCALE)
        try:
            clips = cr.copy_clip_rectangle_list()
        except cairo.Error:
            # An arbitrary expose may have a non-rectangular clip.
            clips = [(0, 0, WINDOW_WIDTH, WINDOW_HEIGHT)]
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)

        rounded_rectangle(cr, 0.5, 0.5, WINDOW_WIDTH - 1, WINDOW_HEIGHT - 1, 20)
        cr.set_source_rgba(0.064, 0.114, 0.178, 0.86)
        cr.fill_preserve()
        cr.set_line_width(1)
        cr.set_source_rgba(0.58, 0.79, 1, 0.43)
        cr.stroke()

        rounded_rectangle(cr, 11, 11, WINDOW_WIDTH - 22, 82, 15)
        cr.set_source_rgba(1, 1, 1, 0.025)
        cr.fill()

        draw_text(cr, "通知中心", 23, 19, 24, WHITE, Pango.Weight.BOLD)
        count_text = f"{len(self.notifications)} 条通知"
        draw_text(cr, count_text, 24, 59, 13, MUTED, Pango.Weight.NORMAL)
        draw_text(
            cr,
            "全部清除",
            WINDOW_WIDTH - 24,
            36,
            14,
            WHITE if self.clear_hovered else MUTED,
            Pango.Weight.NORMAL,
            "right",
        )

        cr.new_path()
        cr.move_to(18, 98.5)
        cr.line_to(WINDOW_WIDTH - 18, 98.5)
        cr.set_line_width(1)
        cr.set_source_rgba(1, 1, 1, 0.07)
        cr.stroke()

        self.card_regions = []
        visible = self.notifications[self.offset : self.offset + VISIBLE_CARDS]
        for visible_index, notification in enumerate(visible):
            absolute_index = self.offset + visible_index
            y = CARD_TOP + visible_index * (CARD_HEIGHT + CARD_GAP)
            self.card_regions.append((CARD_LEFT, y, CARD_WIDTH, CARD_HEIGHT, absolute_index))
            if any(top < y + CARD_HEIGHT + 1 and top + height > y - 1
                   for _, top, _, height in clips):
                self.draw_notification_card(cr, notification, absolute_index, y)

        if not self.notifications:
            self.draw_empty_state(cr)

        cr.new_path()
        cr.move_to(18, WINDOW_HEIGHT - 43.5)
        cr.line_to(WINDOW_WIDTH - 18, WINDOW_HEIGHT - 43.5)
        cr.set_line_width(1)
        cr.set_source_rgba(1, 1, 1, 0.06)
        cr.stroke()

        if self.notifications:
            draw_text(cr, "滚轮查看更多 · 右键移除", 22, WINDOW_HEIGHT - 31, 12, FAINT)
            page_end = min(len(self.notifications), self.offset + len(visible))
            draw_text(
                cr,
                f"{self.offset + 1}–{page_end} / {len(self.notifications)}",
                WINDOW_WIDTH - 22,
                WINDOW_HEIGHT - 31,
                12,
                MUTED,
                align="right",
            )
        else:
            draw_text(
                cr,
                "更早的通知会显示在这里",
                WINDOW_WIDTH / 2,
                WINDOW_HEIGHT - 31,
                12,
                FAINT,
                align="center",
            )
        return False

    def draw_notification_card(self, cr, notification, index, y):
        hovered = self.hovered_card == index
        rounded_rectangle(cr, CARD_LEFT, y, CARD_WIDTH, CARD_HEIGHT, 18)
        cr.set_source_rgba(0.26, 0.60, 1.0, 0.24 if hovered else 0.105)
        cr.fill_preserve()
        cr.set_line_width(1)
        cr.set_source_rgba(1, 1, 1, 0.18 if hovered else 0.12)
        cr.stroke()

        accent, glyph = icon_style(notification)
        icon_x = CARD_LEFT + 18
        icon_y = y + 34
        rounded_rectangle(cr, icon_x, icon_y, 56, 56, 14)
        cr.set_source_rgba(*accent[:3], 0.86)
        cr.fill()
        rounded_rectangle(cr, icon_x + 1, icon_y + 1, 54, 26, 13)
        cr.set_source_rgba(1, 1, 1, 0.10)
        cr.fill()
        draw_text(
            cr,
            glyph,
            icon_x + 28,
            icon_y + 17,
            20,
            WHITE,
            Pango.Weight.NORMAL,
            "center",
            family="FontAwesome",
        )

        text_x = CARD_LEFT + 91
        text_width = CARD_WIDTH - 115
        app_label = notification.appname
        if app_label.casefold() == notification.summary.casefold():
            app_label = "系统通知"
        draw_text(cr, app_label, text_x, y + 12, 12, MUTED, max_width=text_width - 80)
        draw_text(
            cr,
            relative_time(notification.timestamp),
            CARD_LEFT + CARD_WIDTH - 17,
            y + 12,
            12,
            FAINT,
            align="right",
        )
        draw_text(
            cr,
            notification.summary,
            text_x,
            y + 35,
            17,
            WHITE,
            Pango.Weight.SEMIBOLD,
            max_width=text_width,
        )
        body = notification.body or "无更多内容"
        draw_text(cr, body, text_x, y + 65, 14, TEXT, max_width=text_width, lines=2)

    def draw_empty_state(self, cr):
        center_y = 307
        cr.new_path()
        cr.arc(WINDOW_WIDTH / 2, center_y, 39, 0, 6.2832)
        cr.set_source_rgba(1, 1, 1, 0.055)
        cr.fill()
        draw_text(
            cr,
            "\uf0f3",
            WINDOW_WIDTH / 2,
            center_y - 18,
            22,
            MUTED,
            align="center",
            family="FontAwesome",
        )
        message = self.load_error or "暂无通知"
        draw_text(cr, message, WINDOW_WIDTH / 2, center_y + 58, 17, TEXT, Pango.Weight.SEMIBOLD, "center")
        draw_text(
            cr,
            "新的通知会自动保存在这里",
            WINDOW_WIDTH / 2,
            center_y + 90,
            13,
            FAINT,
            align="center",
        )

    @staticmethod
    def point_in_region(x, y, region):
        region_x, region_y, width, height = region[:4]
        return region_x <= x <= region_x + width and region_y <= y <= region_y + height

    def set_hover(self, card, clear):
        changed = []
        if card != self.hovered_card:
            changed.extend(region for region in self.card_regions
                           if region[4] in (self.hovered_card, card))
            self.hovered_card = card
        if clear != self.clear_hovered:
            changed.append(self.clear_region)
            self.clear_hovered = clear
        for region in changed:
            # Include the border, antialiasing and fractional device pixels.
            x, y, width, height = (int(v * SCALE) for v in region[:4])
            self.area.queue_draw_area(x - 2, y - 2, width + 5, height + 5)

    def on_motion(self, _widget, event):
        clear_hovered = self.point_in_region((event.x / SCALE), (event.y / SCALE), self.clear_region)
        hovered_card = None
        for region in self.card_regions:
            if self.point_in_region((event.x / SCALE), (event.y / SCALE), region):
                hovered_card = region[4]
                break
        self.set_hover(hovered_card, clear_hovered)
        return True

    def on_leave(self, _widget, _event):
        self.set_hover(None, False)
        return True

    def on_button_press(self, _widget, event):
        if event.button == 1 and self.point_in_region((event.x / SCALE), (event.y / SCALE), self.clear_region):
            if self.demo:
                self.notifications = []
                self.area.queue_draw()
            else:
                self.history.clear()
            return True

        selected_index = None
        for region in self.card_regions:
            if self.point_in_region((event.x / SCALE), (event.y / SCALE), region):
                selected_index = region[4]
                break
        if selected_index is None or selected_index >= len(self.notifications):
            return False

        notification = self.notifications[selected_index]
        if event.button == 1:
            if self.demo:
                self.destroy()
            else:
                self.history.redisplay(notification.notification_id)
            return True
        if event.button == 3:
            if self.demo:
                del self.notifications[selected_index]
                self.offset = min(self.offset, max(0, len(self.notifications) - VISIBLE_CARDS))
                self.area.queue_draw()
            else:
                self.history.remove(notification.notification_id)
            return True
        return False

    def scroll_by(self, delta):
        maximum = max(0, len(self.notifications) - VISIBLE_CARDS)
        new_offset = max(0, min(self.offset + delta, maximum))
        if new_offset != self.offset:
            self.offset = new_offset
            self.area.queue_draw()

    def on_scroll(self, _widget, event):
        if event.direction == Gdk.ScrollDirection.UP:
            self.scroll_by(-1)
        elif event.direction == Gdk.ScrollDirection.DOWN:
            self.scroll_by(1)
        else:
            _delta_x, delta_y = event.get_scroll_deltas()[1:]
            if delta_y:
                self.scroll_by(1 if delta_y > 0 else -1)
        return True

    def on_key_press(self, _widget, event):
        key = Gdk.keyval_name(event.keyval)
        if key in ("Escape", "q"):
            self.destroy()
            return True
        if key in ("Down", "Page_Down"):
            self.scroll_by(1)
            return True
        if key in ("Up", "Page_Up"):
            self.scroll_by(-1)
            return True
        if key in ("r", "R") and not self.demo:
            self.history.refresh()
            return True
        return False

    def position_at_monitor_edge(self):
        from widgets.layout import popup_top

        display = Gdk.Display.get_default()
        seat = display.get_default_seat()
        pointer = seat.get_pointer()
        _screen, pointer_x, pointer_y = pointer.get_position()
        monitor = display.get_monitor_at_point(pointer_x, pointer_y)
        geometry = monitor.get_geometry()

        x = geometry.x + geometry.width - PIXEL_WIDTH - round(14 * SCALE)
        y = popup_top(geometry.y, SCALE)
        if y + PIXEL_HEIGHT > geometry.y + geometry.height - 8:
            y = geometry.y + max(8, geometry.height - PIXEL_HEIGHT - 8)
        self.move(int(x), int(y))


def main():
    arguments = [argument for argument in sys.argv[1:] if argument not in ("--demo", "--archive")]
    pid_file = arguments[0] if arguments else None
    demo = "--demo" in sys.argv[1:]
    window = NotificationCenter(pid_file=pid_file, demo=demo, archive="--archive" in sys.argv)
    current_pid = str(os.getpid())

    if window.pid_file:
        window.pid_file.write_text(current_pid + "\n", encoding="ascii")

    def close_popup(_signum=None, _frame=None):
        GLib.idle_add(window.destroy)

    def cleanup_pid_file(*_args):
        if not window.pid_file:
            return
        try:
            if window.pid_file.read_text(encoding="ascii").strip() == current_pid:
                window.pid_file.unlink()
        except FileNotFoundError:
            pass

    signal.signal(signal.SIGTERM, close_popup)
    signal.signal(signal.SIGINT, close_popup)
    window.connect("destroy", cleanup_pid_file)
    # dwm accepts root coordinates at map time, but treats later moves as
    # monitor-relative. Position first to avoid adding the right head's X twice.
    window.position_at_monitor_edge()
    window.show_all()
    window.area.grab_focus()
    Gtk.main()


if __name__ == "__main__":
    main()
