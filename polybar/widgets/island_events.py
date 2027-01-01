"""Passive island events on the existing GLib loop. Never claim notification ownership."""
import os
import re
import socket

from gi.repository import Gio, GLib

from notification_history import History, clean_text

PROPERTIES = 'org.freedesktop.DBus.Properties'
DEVICE = 'org.bluez.Device1'
NETLINK_KOBJECT_UEVENT = 15
BATTERY = '/sys/class/power_supply/BAT0/uevent'
CHARGE = {'Charging': '正在充电', 'Discharging': '使用电池', 'Full': '电池已充满',
          'Not charging': '已接入电源'}


def battery_state(data):
    """Read the same battery as Polybar. Ignore peripheral batteries and partial updates."""
    fields = dict(line.split(b'=', 1) for line in data.replace(b'\0', b'\n').splitlines()
                  if line.startswith(b'POWER_SUPPLY_') and b'=' in line)
    if fields.get(b'POWER_SUPPLY_NAME') != b'BAT0':
        return None
    status = fields.get(b'POWER_SUPPLY_STATUS', b'').decode('ascii', 'replace')
    level = fields.get(b'POWER_SUPPLY_CAPACITY', b'')
    if status in CHARGE and level.isdigit() and len(level) <= 3 and int(level) <= 100:
        return status, int(level)
    return None


class IslandEvents:
    def __init__(self, bus, emit):
        self.emit = emit
        self.cancel = Gio.Cancellable()
        self.subscriptions = []
        self.devices = {}
        self.displayed = self.owner = self.battery = None
        self.events = self.watch = None
        self.subscribe(bus, History.DEST, History.PATH, History.IFACE, self.notifications)
        self.get(bus, History.DEST, History.PATH, History.IFACE, 'displayedLength', self.initial)
        if not os.environ.get('LAB_DISPLAY'):
            Gio.bus_get(Gio.BusType.SYSTEM, self.cancel, self.system_ready)
            self.watch_battery()

    def subscribe(self, bus, name, path, interface, callback):
        token = bus.signal_subscribe(name, PROPERTIES, 'PropertiesChanged', path, interface,
                                     Gio.DBusSignalFlags.NONE, callback)
        self.subscriptions.append((bus, token))

    def get(self, bus, name, path, interface, key, done):
        def received(connection, result):
            try:
                value, = connection.call_finish(result).unpack()
            except GLib.Error:
                value = None
            if not self.cancel.is_cancelled():
                done(value)

        bus.call(name, path, PROPERTIES, 'Get', GLib.Variant('(ss)', (interface, key)),
                 GLib.VariantType.new('(v)'), Gio.DBusCallFlags.NO_AUTO_START, 1000,
                 self.cancel, received)

    def initial(self, count):
        # A signal may already have arrived while the baseline request was pending.
        if self.displayed is None and isinstance(count, int):
            self.displayed = count

    def notifications(self, bus, sender, path, iface, signal, params):
        # Dunst alone displays message text and actions. Do not read history,
        # inspect other applications' method calls or reveal queued messages.
        if self.cancel.is_cancelled() or params.get_type_string() != '(sa{sv}as)':
            return
        count = params.unpack()[1].get('displayedLength')
        if not isinstance(count, int):
            return
        previous = self.displayed if self.owner in (None, sender) else 0
        self.displayed, self.owner = count, sender
        if count > (previous or 0):
            self.emit('notification', '新通知', f'当前显示 {count} 条')

    def system_ready(self, source, result):
        try:
            bus = Gio.bus_get_finish(result)
        except GLib.Error:
            return
        if not self.cancel.is_cancelled():
            self.subscribe(bus, 'org.bluez', None, DEVICE, self.bluetooth)

    def bluetooth(self, bus, sender, path, iface, signal, params):
        if self.cancel.is_cancelled() or params.get_type_string() != '(sa{sv}as)':
            return
        changed = params.unpack()[1]
        connected = changed.get('Connected')
        if not isinstance(connected, bool) or self.devices.get(path) == (connected, sender):
            return
        # Never let an older device-name reply overwrite a newer disconnect.
        change = self.devices[path] = (connected, sender)

        def show(alias):
            if self.devices.get(path) is not change:
                return
            label = clean_text(alias)[:64]
            if not label or re.fullmatch(r'(?:[0-9a-fA-F]{2}[:-]){5}[0-9a-fA-F]{2}', label):
                label = '蓝牙设备'
            self.emit('bluetooth', label, '蓝牙已连接' if connected else '蓝牙已断开')

        if 'Alias' in changed:
            show(changed['Alias'])
        else:
            self.get(bus, sender, path, DEVICE, 'Alias', show)

    def watch_battery(self):
        try:
            self.events = socket.socket(socket.AF_NETLINK, socket.SOCK_DGRAM | socket.SOCK_NONBLOCK,
                                        NETLINK_KOBJECT_UEVENT)
            self.events.bind((0, 1))
        except OSError:
            if self.events:
                self.events.close()
            self.events = None
            return
        self.watch = GLib.io_add_watch(self.events.fileno(), GLib.PRIORITY_DEFAULT_IDLE,
                                       GLib.IO_IN | GLib.IO_ERR | GLib.IO_HUP, self.power)
        Gio.File.new_for_path(BATTERY).load_contents_async(self.cancel, self.read_battery)

    def read_battery(self, file, result):
        try:
            _, data, _ = file.load_contents_finish(result)
        except GLib.Error:
            return
        if self.battery is None and not self.cancel.is_cancelled():
            self.battery = battery_state(data)

    def power(self, fd, condition):
        if self.cancel.is_cancelled() or condition & (GLib.IO_ERR | GLib.IO_HUP):
            self.watch = None
            return False
        try:
            data, (sender, _) = self.events.recvfrom(8192)
        except BlockingIOError:
            return True
        except OSError:
            self.watch = None
            return False
        if sender != 0 or b'\0SUBSYSTEM=power_supply\0' not in data:
            return True
        current = battery_state(data)
        if current:
            previous, self.battery = self.battery, current
            status, level = current
            if previous and previous[0] != status:
                self.emit('battery', CHARGE[status], f'电量 {level}%')
            elif previous and status == 'Discharging' and any(
                    level <= threshold < previous[1] for threshold in (20, 10, 5)):
                self.emit('battery', '电量偏低', f'剩余 {level}%')
        return True

    def close(self):
        self.cancel.cancel()
        for bus, token in self.subscriptions:
            bus.signal_unsubscribe(token)
        self.subscriptions.clear()
        if self.watch is not None:
            GLib.source_remove(self.watch)
            self.watch = None
        if self.events is not None:
            self.events.close()
            self.events = None
