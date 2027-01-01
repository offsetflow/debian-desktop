"""Drive island subscriptions with fake D-Bus changes and kernel packets."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, call, patch

from gi.repository import Gio, GLib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'polybar/widgets'))
from island_events import DEVICE, History, IslandEvents


def changed(interface, **props):
    signatures = {int: 'u', str: 's', bool: 'b'}
    values = {key: GLib.Variant(signatures[type(value)], value) for key, value in props.items()}
    return GLib.Variant('(sa{sv}as)', (interface, values, []))


def battery(status, level, name='BAT0'):
    return (f'SUBSYSTEM=power_supply\nPOWER_SUPPLY_NAME={name}\n'
            f'POWER_SUPPLY_STATUS={status}\nPOWER_SUPPLY_CAPACITY={level}\n').encode()


class EventsTest(unittest.TestCase):
    def setUp(self):
        self.emit, self.bus = Mock(), Mock()
        with patch.dict(os.environ, LAB_DISPLAY='1'):
            self.events = IslandEvents(self.bus, self.emit)
        self.addCleanup(self.events.close)

    def notify(self, owner=':1.1', **values):
        self.events.notifications(self.bus, owner, History.PATH, None, None,
                                  changed(History.IFACE, **values))

    def test_notification_increment_only(self):
        self.events.initial(2)
        self.notify(displayedLength=1, historyLength=1)
        self.notify(displayedLength=1)
        self.notify(paused=True, waitingLength=1)
        self.emit.assert_not_called()
        self.notify(displayedLength=2)
        self.notify(owner=':1.2', displayedLength=1)
        self.assertEqual(self.emit.call_args_list, [
            call('notification', '新通知', '当前显示 2 条'),
            call('notification', '新通知', '当前显示 1 条')])

    def test_notification_baseline_race_and_shutdown(self):
        self.assertEqual(self.bus.call.call_args.args[6], Gio.DBusCallFlags.NO_AUTO_START)
        self.notify(displayedLength=1)
        self.events.initial(0)
        self.notify(displayedLength=1)
        self.events.close()
        self.notify(displayedLength=2)
        self.events.close()
        self.bus.signal_unsubscribe.assert_called_once_with(self.bus.signal_subscribe.return_value)
        self.emit.assert_called_once_with('notification', '新通知', '当前显示 1 条')

    def device(self, **values):
        self.events.bluetooth(self.bus, ':1.2', '/test', None, None, changed(DEVICE, **values))
        return self.bus.call.call_args.args[-1]

    def test_bluetooth_alias_and_stale_reply(self):
        self.device(Alias='headset')
        old = self.device(Connected=True)
        self.device(Connected=True)
        self.assertEqual(self.bus.call.call_count, 2)  # baseline, alias
        self.device(Connected=False, Alias='AA:BB:CC:DD:EE:FF')
        current = self.device(Connected=True)
        self.bus.call_finish.return_value = GLib.Variant('(v)', (GLib.Variant('s', ' 小爱音箱 '),))
        old(self.bus, None)
        current(self.bus, None)
        pending = self.device(Connected=False)
        self.events.close()
        pending(self.bus, None)
        self.assertEqual(self.emit.call_args_list, [
            call('bluetooth', '蓝牙设备', '蓝牙已断开'),
            call('bluetooth', '小爱音箱', '蓝牙已连接')])

    def test_battery_transitions_and_no_idle_poll(self):
        event = self.events.events = Mock()
        file = Mock()
        file.load_contents_finish.return_value = True, battery('Full', 100), None
        self.events.read_battery(file, None)

        def update(status, level, name='BAT0', pid=0):
            data = b'change@/test\0' + battery(status, level, name).replace(b'\n', b'\0')
            event.recvfrom.return_value = data, (pid, 1)
            self.assertTrue(self.events.power(42, GLib.IO_IN))

        update('Charging', 55, 'mouse')
        update('Discharging', 90, pid=123)
        update('Discharging', 120)
        update('Full', 100)
        self.emit.assert_not_called()
        update('Discharging', 99)
        update('Discharging', 85)
        update('Discharging', 19)
        update('Discharging', 18)
        update('Charging', 18)
        update('Full', 100)
        self.assertEqual(self.emit.call_args_list, [
            call('battery', '使用电池', '电量 99%'), call('battery', '电量偏低', '剩余 19%'),
            call('battery', '正在充电', '电量 18%'), call('battery', '电池已充满', '电量 100%')])
        self.events.close()
        event.close.assert_called_once()


if __name__ == '__main__':
    unittest.main()
