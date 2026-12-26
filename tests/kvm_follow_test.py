"""Simulate KVM transitions without touching the real USB bus, X server or power state."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'x11'))
import kvm
import kvm_follow as k
from kvm_test import checksums, original, screen


class USB(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)/'devices'
        self.status = self.root/'usb4/power/runtime_status'
        self.status.parent.mkdir(parents=True)
        self.status.write_text('active\n')

    def device(self, name, ids):
        node = self.root/name
        node.mkdir()
        vendor, product = ids.split(':')
        (node/'idVendor').write_text(vendor+'\n')
        (node/'idProduct').write_text(product+'\n')
        return node

    def test_only_a_complete_shared_pair_under_the_hub_counts(self):
        self.device('4-8', '048d:c100')
        self.device('4-5', '1234:abcd')
        self.assertEqual(k.usb_state(self.root), 'away')
        self.device('4-2', '067b:2586')
        self.assertEqual(k.usb_state(self.root), 'partial')
        self.device('4-2.1', '3151:4017')
        self.assertEqual(k.usb_state(self.root), 'partial')
        # The same string prefix does not make port 20 a child of port 2.
        mouse = self.device('4-20.2', '1532:0083')
        self.assertEqual(k.usb_state(self.root), 'partial')
        mouse.rename(self.root/'4-2.2')
        self.assertEqual(k.usb_state(self.root), 'debian')

    def test_duplicate_shared_devices_cannot_establish_ownership(self):
        self.device('4-8', '048d:c100')
        self.device('4-2', '067b:2586')
        self.device('4-2.1', '3151:4017')
        self.device('4-2.2', '1532:0083')
        for port, ids in (('4-2.3', '3151:4017'), ('4-2.4', '1532:0083'), ('4-9', '067b:2586')):
            node = self.device(port, ids)
            with self.subTest(duplicate=ids):
                self.assertEqual(k.usb_state(self.root), 'partial')
            node.rename(self.root.parent/port)

    def test_only_whole_usb_device_attach_and_detach_events(self):
        event = b'ACTION=add\0SUBSYSTEM=usb\0DEVTYPE=usb_device\0'
        self.assertTrue(k.usb_event(event))
        self.assertTrue(k.usb_event(event.replace(b'add', b'remove')))
        for other in (event.replace(b'add', b'change'), event.replace(b'usb_device', b'usb_interface'),
                      event.replace(b'SUBSYSTEM=usb', b'SUBSYSTEM=input'), b''):
            self.assertFalse(k.usb_event(other))

    def test_a_controller_fault_is_not_a_switch_away(self):
        self.assertEqual(k.usb_state(self.root), 'fault')
        self.device('4-8', '048d:c100')
        self.status.write_text('error\n')
        self.assertEqual(k.usb_state(self.root), 'fault')


class Display(unittest.TestCase):
    def setUp(self):
        data = bytearray(original())
        data[156] ^= 1  # Same panel, different capabilities from both KVM profiles.
        self.direct = checksums(data)

    @patch.object(k, 'usb_state')
    @patch.object(k, 'query')
    def test_off_requires_dpms_active_direct_pair_and_a_fresh_usb_check(self, query, usb):
        on = 'DPMS is Enabled\nMonitor is On'
        text = screen(self.direct)
        for status, outputs, state, expected in (
                (on, text, 'away', True), (on, text, 'debian', False),
                (on, text, 'partial', False), (on, text, 'fault', False),
                (on, screen(original()), 'away', False),
                (on.replace('Enabled', 'Disabled'), text, 'away', False),
                (on.replace('On', 'Off'), text, 'away', False)):
            with self.subTest(power=status, usb=state, direct=outputs == text):
                query.side_effect = [status, outputs]
                usb.return_value = state
                self.assertEqual(k.can_blank(), expected)

    @patch.object(k, 'query')
    def test_wake_requires_known_sleep_state_and_direct_connection(self, query):
        text = screen(self.direct)
        for status, display, expected in (
                ('DPMS is Enabled\nMonitor is Off', text, True),
                ('DPMS is Enabled\nMonitor is Standby', text, True),
                ('DPMS is Enabled\nMonitor is Suspend', text, True),
                ('DPMS is Disabled\nMonitor is Off', text, False),
                ('DPMS is Enabled\nMonitor is On', text, False),
                ('DPMS is Enabled\nMonitor is Unknown', text, False),
                ('', text, False), ('DPMS is Enabled\nMonitor is Off', screen(original()), False)):
            with self.subTest(power=status, direct=display == text):
                query.side_effect = [status, display]
                self.assertEqual(k.asleep(), expected)

    def test_extension_count_must_agree_with_the_two_edid_blocks(self):
        data = bytearray(self.direct)
        for extensions in (0, 2):
            with self.subTest(extensions=extensions):
                data[126] = extensions
                self.assertFalse(k.direct_display(screen(checksums(data))))

    def test_only_active_direct_pair_with_two_valid_edid_blocks(self):
        direct = self.direct
        text = screen(direct)
        self.assertTrue(k.direct_display(text))
        corrupt = bytearray(direct)
        corrupt[12] += 1
        corrupt[190] -= 1  # Total checksum unchanged, both individual blocks invalid.
        other = bytearray(direct)
        other[10] ^= 1
        for invalid in (screen(original()), screen(kvm.profile(original())),
                        screen(direct[:128]), screen(corrupt), screen(checksums(other)),
                        text.replace('DP-2 connected 1920x1080+0+0 (0x22)', 'DP-2 connected'),
                        text.replace(' primary 3840x2160+1920+0 (0x4b2)', ''),
                        text.replace('3840x2160+1920+0', '1920x1080+1920+0'),
                        text.replace('HDMI-0', 'HDMI-1'), text.replace('DP-2', 'DP-3')):
            with self.subTest(display=invalid[:90]):
                self.assertFalse(k.direct_display(invalid))


class Follower(unittest.TestCase):
    def setUp(self):
        self.blank = self.stub('can_blank', True)
        self.power = self.stub('set_power', None)
        self.asleep = self.stub('asleep', False)

    def stub(self, name, result):
        mock = patch.object(k, name, return_value=result)
        self.addCleanup(mock.stop)
        return mock.start()

    def test_starting_away_never_blanks(self):
        follow = k.Follower('away')
        follow.update('away', 1)
        follow.tick(30)
        follow.update('debian', 31)
        follow.close()
        self.power.assert_not_called()

    def test_return_wakes_a_naturally_sleeping_display(self):
        self.asleep.return_value = True
        follow = k.Follower('away')
        follow.update('debian', 1)
        follow.update('debian', 2)
        follow.close()
        self.power.assert_called_once_with('on')

    def test_switch_back_and_shutdown(self):
        follow = k.Follower('debian')
        follow.update('debian', 1)
        self.power.assert_not_called()
        follow.update('away', 2)
        self.power.assert_called_once_with('off')
        follow.update('away', 3)
        follow.update('debian', 4)
        follow.close()
        self.assertEqual(self.power.call_args_list, [call('off'), call('on')])

    def test_shutdown_while_away_restores_display(self):
        follow = k.Follower('debian')
        follow.update('away', 1)
        follow.close()
        follow.close()
        self.assertEqual(self.power.call_args_list, [call('off'), call('on')])

    def test_timeout_is_not_extended_by_duplicate_events(self):
        follow = k.Follower('debian')
        follow.update('away', 10)
        follow.update('away', 20)
        follow.tick(24.99)
        self.power.assert_called_once_with('off')
        follow.tick(25)
        self.assertEqual(self.power.call_args_list, [call('off'), call('on')])
        follow.tick(26)
        follow.update('away', 27)
        follow.close()
        self.assertEqual(self.power.call_args_list, [call('off'), call('on')])

    def test_ambiguous_state_restores_then_requires_a_fresh_complete_pair(self):
        for state in ('partial', 'fault'):
            with self.subTest(state=state):
                self.power.reset_mock()
                follow = k.Follower('debian')
                follow.update('away', 1)
                follow.update(state, 2)
                self.assertEqual(self.power.call_args_list, [call('off'), call('on')])
                follow.update('away', 3)
                follow.update('debian', 4)
                follow.update(state, 5)
                follow.update('away', 6)
                self.assertEqual(self.power.call_args_list, [call('off'), call('on')])
                follow.update('debian', 7)
                follow.update('away', 8)
                follow.close()
                self.assertEqual(self.power.call_args_list, [call('off'), call('on')] * 2)

    def test_off_error_still_allows_cleanup(self):
        self.power.side_effect = [OSError('simulated power failure'), None]
        follow = k.Follower('debian')
        with self.assertRaises(OSError):
            follow.update('away', 1)
        follow.close()
        self.assertEqual(self.power.call_args_list, [call('off'), call('on')])

    def test_failed_guard_never_takes_over_power(self):
        self.blank.return_value = False
        follow = k.Follower('debian')
        follow.update('away', 1)
        follow.update('debian', 2)
        follow.close()
        self.blank.assert_called_once_with()
        self.power.assert_not_called()


class Focus(unittest.TestCase):
    def setUp(self):
        self.poll = Mock()
        self.focus = k.ExternalFocus(42, self.poll, 'debian')
        self.usb = self.stub(k, 'usb_state', 'debian')
        self.locker = self.stub(k, 'locker_pid', None)
        self.display = self.stub(k, 'direct_display', True)
        self.query = self.stub(k, 'query', 'Active=yes\nLockedHint=no')
        self.indicator = self.stub(k, 'show_pointer', None)
        env = patch.dict(os.environ, XDG_SESSION_ID='3', DEBIAN_DESKTOP_PREFIX='/fixture')
        env.start()
        self.addCleanup(env.stop)
        self.cmd = ('/fixture/lib/debian-desktop/desktop-randr', '--focus-monitor', 'HDMI-0')
        self.target = call(*self.cmd, '--report')

    def test_login_and_initial_focus_have_no_indicator(self):
        self.focus.request(0)
        self.focus.tick(1)
        self.query.assert_called_with(*self.cmd)
        self.indicator.assert_not_called()

    def test_skipped_handoff_has_no_indicator(self):
        self.query.side_effect = ['Active=yes\nLockedHint=no', 'outputs', '']
        self.focus.update('away', 0)
        self.focus.update('debian', 1)
        self.focus.tick(2)
        self.query.assert_called_with(*self.cmd, '--report')
        self.indicator.assert_not_called()

    def stub(self, obj, name, result):
        ctx = patch.object(obj, name, return_value=result, create=True)
        self.addCleanup(ctx.stop)
        return ctx.start()

    def test_only_once_on_complete_return(self):
        for state in ('debian', 'partial', 'debian', 'fault', 'debian', 'away', 'partial'):
            self.focus.update(state, 1)
            self.focus.tick(2)
        self.query.assert_not_called()
        self.query.side_effect = ['Active=yes\nLockedHint=no', 'outputs', '1920 0 3840 2160 2\n']
        self.focus.update('debian', 3)
        self.focus.tick(4)
        self.focus.update('debian', 5)
        self.focus.tick(6)
        self.assertEqual(self.query.call_args_list.count(self.target), 1)
        self.indicator.assert_called_once_with(42, '1920 0 3840 2160 2')

    def test_defer_to_locker_exit_then_login_hint(self):
        self.locker.return_value = 81
        pidfd = self.stub(os, 'pidfd_open', 123)
        close = self.stub(os, 'close', None)
        self.focus.update('away', 0)
        self.focus.update('debian', 1)
        self.focus.tick(2)
        self.focus.tick(80)
        self.query.assert_not_called()
        pidfd.assert_called_once_with(81)
        self.poll.register.assert_called_once_with(123, k.selectors.EVENT_READ)
        self.locker.return_value = None
        self.focus.request(81, indicate=self.focus.indicate)
        close.assert_called_once_with(123)
        self.query.return_value = 'Active=yes\nLockedHint=yes'
        self.focus.tick(81.2)
        self.assertNotIn(self.target, self.query.call_args_list)
        self.indicator.assert_not_called()
        self.query.side_effect = ['Active=yes\nLockedHint=no', 'outputs', '0 0 3840 2160 2\n']
        self.focus.tick(81.7)
        self.assertEqual(self.query.call_args_list.count(self.target), 1)
        self.indicator.assert_called_once_with(42, '0 0 3840 2160 2')

    def test_away_again_before_unlock_cancels(self):
        self.locker.return_value = 81
        self.stub(os, 'pidfd_open', 123)
        close = self.stub(os, 'close', None)
        self.focus.request(1, indicate=True)
        self.focus.tick(2)
        self.focus.update('away', 3)
        self.focus.tick(6)
        self.poll.unregister.assert_called_once_with(123)
        close.assert_called_once_with(123)
        self.query.assert_not_called()
        self.indicator.assert_not_called()

    def test_recheck_usb_session_and_output_before_focus(self):
        for state, info, direct in (('away', 'Active=yes\nLockedHint=no', True),
                                    ('debian', 'Active=no\nLockedHint=no', True),
                                    ('debian', 'Active=yes\nLockedHint=yes', True),
                                    ('debian', 'Active=yes\nLockedHint=no', False)):
            self.usb.return_value = state
            self.query.return_value = info
            self.display.return_value = direct
            self.focus.request(0, indicate=True)
            self.focus.tick(.2)
            self.focus.tick(4)
            self.assertIsNone(self.focus.deadline)
            self.assertNotIn(self.target, self.query.call_args_list)
            self.indicator.assert_not_called()


if __name__ == '__main__':
    unittest.main(verbosity=2)
