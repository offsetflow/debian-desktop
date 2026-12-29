"""Async Dunst history shared by the popup and hub. No GTK or window dependencies."""
from collections import deque
from dataclasses import dataclass
import html
import json
import os
import re
import time

from gi.repository import Gio, GLib

TAG_PATTERN = re.compile(r"<[^>]*>")
SPACE_PATTERN = re.compile(r"\s+")


@dataclass
class Notification:
    notification_id: int
    appname: str
    summary: str
    body: str
    category: str
    urgency: str
    timestamp: int


def clean_text(value):
    text = html.unescape(str(value or ""))
    text = TAG_PATTERN.sub("", text)
    return SPACE_PATTERN.sub(" ", text).strip()


def unwrap_variant(value, default=""):
    if isinstance(value, dict) and "data" in value:
        return value.get("data", default)
    return value if value is not None else default


def parse_dunst_history(payload):
    history = json.loads(payload)
    raw_data = history["data"]

    # busctl serializes Dunst's aa{sv} return value as one outer result array
    # containing the actual notification dictionaries.
    if len(raw_data) == 1 and isinstance(raw_data[0], list):
        raw_items = raw_data[0]
    else:
        raw_items = raw_data

    return decode_notifications(raw_items)


def decode_notifications(raw_items):
    notifications = []
    for raw_item in raw_items:
        fields = {}
        if isinstance(raw_item, list):
            for field_group in raw_item:
                if isinstance(field_group, dict):
                    fields.update(field_group)
        elif isinstance(raw_item, dict):
            fields.update(raw_item)

        values = {key: unwrap_variant(value) for key, value in fields.items()}
        try:
            notification_id = int(values.get("id", 0))
            timestamp = int(values.get("timestamp", 0))
        except (TypeError, ValueError):
            continue
        if not 0 <= notification_id <= 0xFFFFFFFF:
            continue

        appname = clean_text(values.get("appname")) or "系统通知"
        summary = clean_text(values.get("summary")) or appname
        body = clean_text(values.get("body"))
        notifications.append(
            Notification(
                notification_id=notification_id,
                appname=appname,
                summary=summary,
                body=body,
                category=clean_text(values.get("category")),
                urgency=clean_text(values.get("urgency")) or "NORMAL",
                timestamp=timestamp,
            )
        )

    notifications.sort(key=lambda item: item.timestamp, reverse=True)
    return notifications


def relative_time(timestamp):
    if timestamp <= 0:
        return ""
    age = max(0, time.monotonic() - timestamp / 1_000_000)
    if age < 60:
        return "刚刚"
    if age < 3600:
        return f"{int(age // 60)} 分钟前"
    if age < 86400:
        return f"{int(age // 3600)} 小时前"
    return f"{int(age // 86400)} 天前"


class History:
    """One outstanding Dunst request. Never block GTK on the bus or a CLI helper."""

    DEST = "org.freedesktop.Notifications"
    PATH = "/org/freedesktop/Notifications"
    IFACE = "org.dunstproject.cmd0"
    METHODS = {
        "history": "NotificationListHistory",
        "history-clear": "NotificationClearHistory",
        "history-rm": "NotificationRemoveFromHistory",
        "history-pop": "NotificationPopHistory",
        "close": "NotificationCloseLast",
    }

    def __init__(self, update, dismiss, archive=False):
        self.update = update
        self.dismiss = dismiss
        self.actions = deque()
        self.bus = None
        self.pending = False
        self._cancel = Gio.Cancellable()
        self.remaining = 50 if archive else 0
        self.timer = GLib.timeout_add_seconds(2, self._poll)
        self.cli = os.getenv("DUNSTCTL_BIN")
        if self.cli:
            self._request("count" if archive else "history")
        else:
            self.pending = True
            Gio.bus_get(Gio.BusType.SESSION, self._cancel, self._connected)

    def close(self):
        """Stop polling and discard queued commands and late replies."""
        if self.timer is not None:
            GLib.source_remove(self.timer)
            self.timer = None
            self.actions.clear()
            self._cancel.cancel()

    def _poll(self):
        if self.timer is None:
            return False
        self.refresh()
        return True

    def refresh(self):
        self._request("history")

    def remove(self, notification_id):
        self._request("history-rm", notification_id)

    def redisplay(self, notification_id):
        self._request("history-pop", notification_id)

    def clear(self):
        self._request("history-clear")

    def _connected(self, _source, result):
        self.pending = False
        try:
            self.bus = Gio.bus_get_finish(result)
        except GLib.Error:
            self.cli = "/usr/bin/dunstctl"
        self._request("count" if self.remaining else "history")

    def _request(self, action, notification_id=None):
        if self._cancel.is_cancelled():
            return
        if self.pending:
            if action != "history":
                self.actions.append((action, notification_id))
            return
        self.pending = True
        if self.cli:
            self._command(action, notification_id)
            return
        interface = self.IFACE
        if action == "count":
            interface = "org.freedesktop.DBus.Properties"
            method = "Get"
            args = GLib.Variant("(ss)", (self.IFACE, "displayedLength"))
        else:
            method = self.METHODS[action]
            args = None if notification_id is None else GLib.Variant("(u)", (notification_id,))
        self.bus.call(self.DEST, self.PATH, interface, method, args, None,
                      Gio.DBusCallFlags.NO_AUTO_START, 2000, self._cancel, self._received,
                      (action, notification_id))

    def _received(self, bus, result, command):
        action, notification_id = command
        try:
            reply = bus.call_finish(result).unpack()
            data = reply[0] if reply else None
            if action == "history":
                data = decode_notifications(data)
        except GLib.Error as error:
            # Only replay unsupported methods, never retry a timed-out mutation.
            if any(error.matches(Gio.dbus_error_quark(), code) for code in
                   (Gio.DBusError.UNKNOWN_METHOD, Gio.DBusError.UNKNOWN_INTERFACE,
                    Gio.DBusError.UNKNOWN_PROPERTY)):
                self.cli = "/usr/bin/dunstctl"
                self._command(action, notification_id)
                return
            self._complete(action, error="通知服务未启动")
        except (TypeError, ValueError, KeyError):
            self._complete(action, error="无法读取通知历史")
        else:
            self._complete(action, data)

    def _command(self, action, notification_id):
        # An unsupported-method reply can arrive after the view was closed.
        if self._cancel.is_cancelled():
            return
        args = ["timeout", "2", self.cli, action]
        if action == "count":
            args.append("displayed")
        elif notification_id is not None:
            args.append(str(notification_id))
        try:
            proc = Gio.Subprocess.new(args, Gio.SubprocessFlags.STDOUT_PIPE |
                                      Gio.SubprocessFlags.STDERR_SILENCE)
            proc.communicate_utf8_async(None, self._cancel, self._command_done, action)
        except GLib.Error:
            self._complete(action, error="通知服务未启动")

    def _command_done(self, proc, result, action):
        try:
            _, text, _ = proc.communicate_utf8_finish(result)
            if not proc.get_successful():
                self._complete(action, error="通知服务未启动")
                return
            data = parse_dunst_history(text) if action == "history" else text
        except GLib.Error:
            self._complete(action, error="通知服务未启动")
        except (TypeError, ValueError, KeyError):
            self._complete(action, error="无法读取通知历史")
        else:
            self._complete(action, data)

    def _complete(self, action, data=None, error=""):
        self.pending = False
        if self._cancel.is_cancelled():
            return
        # Dunst 1.12 only archives one card with CloseAll. Close individually.
        if (action == "count" and self.remaining and not error
                and str(data).strip().isdigit() and int(data) > 0):
            self.remaining -= 1
            self._request("close")
        elif action == "close" and self.remaining and not error:
            self._request("count")
        elif action == "history-pop":
            self.dismiss()
        elif self.actions:
            self._request(*self.actions.popleft())
        elif action == "history":
            self.update(data or [], error)
        else:
            self.refresh()
