"""Drive the worker and GTK queues deterministically, without accessing devices."""
from collections import deque
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'polybar/widgets'))
with patch.dict(sys.modules, {'gi.repository': Mock()}):
    import hub_controls as hub


class ControlsTest(unittest.TestCase):
    def setUp(self):
        self.jobs, self.messages = deque(), []
        self.changed = Mock()
        self.session = SimpleNamespace(awake_requested=False)
        self.controls = hub.Controls(self.changed, self.messages.append, self.session)
        self.calls = []
        self.levels = {'HDMI-0': 100, 'eDP': 60}
        self.audio, self.muted = 63, False
        self.refresh = Mock()
        for name, value in [('run', self.run_fake), ('refresh_bar', self.refresh),
                            ('background', self.enqueue),
                            ('GLib', Mock(Error=RuntimeError, idle_add=self.enqueue,
                                          timeout_add=lambda ms, *a: self.enqueue(*a)))]:
            stub = patch.object(hub, name, value)
            stub.start()
            self.addCleanup(stub.stop)
        self.addCleanup(self.controls.close)

    def enqueue(self, fn, *args):
        self.jobs.append(lambda: fn(*args))

    def drain(self):
        for _ in range(80):
            if not self.jobs:
                return
            self.jobs.popleft()()
        self.fail('commands did not settle')

    def run_fake(self, program, *args, monitor=None):
        name = Path(program).name
        self.calls.append((name, *args, monitor))
        if name == 'brightness.sh':
            if args != ('get',):
                self.assertIn(args, [('up',), ('down',)])
                self.levels[monitor] += 5 if args == ('up',) else -5
                if monitor == 'eDP':
                    return ''
            return f'☀ {self.levels[monitor]}%'
        if name == 'audio.sh':
            self.assertEqual(args, ('get',))
            return '  muted' if self.muted else f'  {self.audio}%'
        if name == 'pamixer':
            if args == ('--get-volume',):
                return str(self.audio)
            if args[0] == '--set-volume':
                self.audio = int(args[1])
            elif args[0] == '--increase':
                self.audio = min(100, self.audio + int(args[1]))
            elif args[0] == '--decrease':
                self.audio = max(0, self.audio - int(args[1]))
            else:
                self.assertIn(args, [('--mute',), ('--unmute',)])
                self.muted = args[0] == '--mute'
            return ''
        return {('nmcli', 'radio', 'wifi'): 'enabled',
                ('bluetoothctl', 'show'): 'Controller test\n\tPowered: no',
                ('dunstctl', 'is-paused'): 'false'}[(name, *args)]

    def opened(self):
        self.controls.show('HDMI-0')
        self.drain()
        self.calls.clear()

    def test_read_only_on_open(self):
        c = self.controls
        self.assertFalse(self.jobs)
        c.show('HDMI-0')
        c.set_level('audio', 0)
        c.toggle('wifi')
        self.assertFalse(self.calls)
        self.drain()
        self.assertEqual(len(self.calls), 5)
        self.assertIn(('bluetoothctl', 'show', None), self.calls)
        self.assertEqual(c.values, dict(brightness=100, audio=63, muted=False, wifi=True,
                                        bluetooth=False, quiet=False, awake=False))
        c.hide()
        c.toggle('quiet')
        c.set_level('brightness', 50)
        self.assertFalse(self.jobs)

    def test_audio_burst_preserves_mute(self):
        self.opened()
        c = self.controls
        for n in (15, 35, 72, 78):
            c.set_level('audio', n)
        c.toggle('audio')
        self.drain()
        self.assertEqual(self.calls, [('pamixer', '--set-volume', '80', None),
                                      ('pamixer', '--mute', None), ('audio.sh', 'get', None),
                                      ('pamixer', '--get-volume', None)])
        self.assertTrue(c.values['muted'])
        self.assertEqual(c.values['audio'], 80)
        self.assertFalse(self.messages)

    def test_scroll_uses_current_sink_even_before_pulse_arrives(self):
        self.opened()
        c = self.controls
        self.assertEqual(c.values['audio'], 63)
        self.audio = 15
        c.adjust_audio(-5)
        self.drain()
        self.assertEqual(self.calls, [('pamixer', '--decrease', '5', None), ('audio.sh', 'get', None)])
        self.assertEqual(self.audio, 10)
        self.assertEqual(c.values['audio'], 10)
        self.audio = 96
        for delta in (5, 5, -5, 5):
            c.adjust_audio(delta)
        self.drain()
        self.assertEqual(self.calls[2:], [('pamixer', '--increase', '10', None),
                                         ('audio.sh', 'get', None)])
        self.assertEqual(c.values['audio'], 100)
        self.assertFalse(self.messages)

    def test_wheel_and_drag_order_while_busy(self):
        self.opened()
        c = self.controls
        c.adjust_audio(-5)
        self.jobs.popleft()()  # relative write already dispatched
        c.adjust_audio(-10)
        c.set_level('audio', 80)  # replace pending wheel input
        c.adjust_audio(-5)  # relative to the new drag position
        c.toggle('audio')
        self.drain()
        self.assertEqual(self.calls[:4], [('pamixer', '--decrease', '5', None),
                                         ('audio.sh', 'get', None),
                                         ('pamixer', '--set-volume', '75', None),
                                         ('pamixer', '--mute', None)])
        self.assertTrue(c.values['muted'])
        self.assertEqual(c.values['audio'], 75)
        c.adjust_audio(-5)
        self.jobs.popleft()()
        c.adjust_audio(-5)
        c.adjust_audio(-5)
        self.drain()
        self.assertEqual(c.values['audio'], 60)
        self.assertTrue(c.values['muted'])
        self.assertFalse(self.messages)

    def test_pulse_refreshes_level_and_mute_without_hidden_work(self):
        self.opened()
        c = self.controls
        c.pulse('  22%')
        self.assertEqual(c.values['audio'], 22)
        self.assertFalse(self.calls)
        self.audio, self.muted = 17, True
        c.pulse('  muted')
        self.drain()
        self.assertTrue(c.values['muted'])
        self.assertEqual(c.values['audio'], 17)
        c.pulse('  37%')
        self.assertFalse(c.values['muted'])
        self.assertEqual(c.values['audio'], 37)
        c.hide()
        c.pulse('  muted')
        c.adjust_audio(5)
        self.assertFalse(self.jobs)

    def test_pulse_during_write_rechecks_new_device_without_replaying_delta(self):
        self.opened()
        c = self.controls
        c.adjust_audio(5)
        self.jobs.popleft()()
        self.jobs.popleft()()  # command and first readback settled on old sink
        self.audio = 18
        c.pulse('  18%')
        self.drain()
        self.assertEqual(c.values['audio'], 18)
        self.assertEqual(self.calls, [('pamixer', '--increase', '5', None),
                                      ('audio.sh', 'get', None), ('audio.sh', 'get', None)])

    def test_failed_wheel_write_discards_pending_deltas(self):
        self.opened()
        c = self.controls
        with patch.object(hub, 'run', side_effect=[None, '  21%']) as run:
            c.adjust_audio(-5)
            self.jobs.popleft()()
            c.adjust_audio(-5)
            self.drain()
        self.assertEqual(run.call_count, 2)
        self.assertEqual(c.values['audio'], 21)
        self.assertEqual(self.messages, ['音量调节失败'])
        c.toggle('audio')
        self.drain()
        self.assertEqual(self.calls[0], ('pamixer', '--mute', None))

    def test_reopen_disconnected_output_cannot_write_cached_value(self):
        self.opened()
        c = self.controls
        c.hide()
        with patch.object(hub, 'run', return_value=None) as command:
            c.show('HDMI-0')
            c.set_level('brightness', 50)
            self.drain()
            c.toggle('wifi')
            c.set_level('brightness', 70)
            self.drain()
            self.assertEqual(command.call_count, 5)
            self.assertIsNone(c.values['brightness'])
            self.assertIsNone(c.values['wifi'])
            self.assertFalse(self.messages)

    def test_reverse_while_native_step_in_flight(self):
        self.opened()
        c = self.controls
        c.set_level('brightness', 10)
        self.assertEqual(c.values['brightness'], 40)
        self.jobs.popleft()()  # debounce
        self.jobs.popleft()()  # first verified step
        c.set_level('brightness', 120)
        self.drain()
        self.assertEqual(self.calls, [('brightness.sh', 'down', 'HDMI-0'),
                                      ('brightness.sh', 'up', 'HDMI-0')])
        self.refresh.assert_called_once_with('HDMI-0')
        self.assertEqual(c.values['brightness'], 100)

    def test_switch_during_drag_keeps_outputs_separate(self):
        self.opened()
        c = self.controls
        c.set_level('brightness', 90)
        c.show('eDP')
        self.assertIsNone(c.values['brightness'])
        self.drain()
        self.assertEqual(c.values['brightness'], 60)
        c.set_level('brightness', 65)
        c.hide()
        self.drain()
        self.assertEqual(self.levels, {'HDMI-0': 90, 'eDP': 65})
        self.assertEqual(self.calls[-2:], [('brightness.sh', 'up', 'eDP'),
                                           ('brightness.sh', 'get', 'eDP')])
        self.assertEqual(self.refresh.call_count, 2)

    def test_protected_or_stuck_output_stops_after_one_step(self):
        self.opened()
        for response in (None, ''):
            with patch.object(hub, 'run', side_effect=[response, '☀ 100%']) as command:
                self.controls.set_level('brightness', 40)
                self.drain()
                self.assertEqual(command.call_count, 2)
                self.assertEqual(self.controls.values['brightness'], 100)
        self.assertEqual(len(self.messages), 2)

    def test_explicit_radio_and_dunst_changes_are_verified(self):
        self.opened()
        events = []
        self.controls.radio_changed = lambda kind: events.append((kind, self.controls.values[kind]))
        for key, cmd, answer in (('wifi', ('nmcli', 'radio', 'wifi', 'off'), 'disabled'),
                                 ('bluetooth', ('bluetoothctl', '--timeout', '2', 'power', 'on'),
                                  'Powered: yes'),
                                 ('quiet', ('dunstctl', 'set-paused', 'true'), 'true')):
            with patch.object(hub, 'run', side_effect=['', answer]) as command:
                self.controls.toggle(key)
                self.assertNotIn((key, key != 'wifi'), events)
                self.drain()
                self.assertEqual(command.call_args_list[0].args, cmd)
                self.assertIs(self.controls.values[key], key != 'wifi')
        self.assertFalse(self.messages)
        self.assertEqual(events, [('wifi', False), ('bluetooth', True)])

    def test_radio_callbacks_observe_settled_state_including_initial_reads(self):
        c = self.controls
        seen = []

        def observe(kind):
            self.assertNotIn(c.key(kind), c.busy)
            seen.append((kind, c.values[kind]))

        c.radio_changed = observe
        self.opened()
        self.assertCountEqual(seen, [('wifi', True), ('bluetooth', False)])
        seen.clear()
        with patch.object(hub, 'run', side_effect=['', 'disabled', '', 'enabled']):
            c.toggle('wifi')
            self.jobs.popleft()()
            c.toggle('wifi')
            self.drain()
        self.assertEqual(seen, [('wifi', True)])

    def test_failed_toggle_restores_observed_state(self):
        self.opened()
        with patch.object(hub, 'run', side_effect=[None, 'enabled']):
            self.controls.toggle('wifi')
            self.drain()
        self.assertTrue(self.controls.values['wifi'])
        self.assertEqual(len(self.messages), 1)

    def test_inhibitor_lasts_until_toggle_or_exit(self):
        self.opened()
        with patch.object(hub, 'Gio') as gio, patch.object(hub, 'suspend_screensaver') as suspend:
            proc = gio.Subprocess.new.return_value
            pipe = proc.get_stdin_pipe.return_value
            self.controls.toggle('awake')
            self.controls.hide()
            self.assertTrue(self.controls.values['awake'])
            command = gio.Subprocess.new.call_args.args[0]
            self.assertEqual(command[:3], ['setsid', 'systemd-inhibit', '--what=idle'])
            suspend.assert_called_once_with()
            suspend.return_value.assert_not_called()
            pipe.close.assert_not_called()
            self.controls.close()
            suspend.return_value.assert_called_once_with()
            pipe.close.assert_called_once()
            self.assertFalse(self.controls.values['awake'])

    def test_panel_replacement_restores_only_the_current_session_request(self):
        self.opened()
        with patch.object(hub, 'Gio') as gio, patch.object(hub, 'suspend_screensaver') as suspend:
            old, new = Mock(), Mock()
            gio.Subprocess.new.side_effect = [old, new]
            self.controls.toggle('awake')
            self.controls.close()
            self.assertTrue(self.session.awake_requested)
            replacement = hub.Controls(self.changed, self.messages.append, self.session)
            self.addCleanup(replacement.close)
            self.assertTrue(replacement.values['awake'])
            self.assertEqual(suspend.call_count, 2)
            self.assertIs(replacement.inhibitor, new)
            self.controls.exited(old, None)
            self.assertTrue(self.session.awake_requested)
            replacement.toggle_awake()
            self.assertFalse(self.session.awake_requested)
            self.assertFalse(replacement.values['awake'])

    def test_failed_restore_clears_request(self):
        self.session.awake_requested = True
        with patch.object(hub, 'Gio'), patch.object(hub, 'suspend_screensaver', side_effect=OSError):
            replacement = hub.Controls(self.changed, self.messages.append, self.session)
            self.addCleanup(replacement.close)
            self.assertFalse(replacement.values['awake'])
            self.assertFalse(self.session.awake_requested)
            self.assertFalse(self.messages)
            replacement.show('HDMI-0')
            self.assertEqual(self.messages, ['无法保持唤醒'])

    def test_reenable_ignores_exit_of_previous_inhibitor(self):
        self.opened()
        c = self.controls
        old, new, resume_old, resume_new = Mock(), Mock(), Mock(), Mock()
        with patch.object(hub, 'Gio') as gio, patch.object(
                hub, 'suspend_screensaver', side_effect=[resume_old, resume_new]):
            gio.Subprocess.new.side_effect = [old, new]
            c.toggle('awake')
            c.toggle('awake')
            resume_old.assert_called_once_with()
            self.assertFalse(c.values['awake'])
            c.toggle('awake')
            c.exited(old, None)
            self.assertTrue(c.values['awake'])
            resume_new.assert_not_called()
            c.exited(new, None)
            resume_new.assert_called_once_with()
            self.assertFalse(c.values['awake'])
            self.assertFalse(self.session.awake_requested)
            self.assertEqual(self.messages, ['无法保持唤醒'])

    def test_awake_rolls_back_if_either_inhibitor_fails(self):
        self.opened()
        with patch.object(hub, 'Gio') as gio, patch.object(hub, 'suspend_screensaver') as suspend:
            suspend.side_effect = OSError()
            self.controls.toggle('awake')
            gio.Subprocess.new.assert_not_called()
            self.assertFalse(self.controls.values['awake'])
            suspend.side_effect = None
            gio.Subprocess.new.side_effect = hub.GLib.Error()
            self.controls.toggle('awake')
            suspend.return_value.assert_called_once_with()
            self.assertFalse(self.controls.values['awake'])
            self.assertEqual(self.messages, ['无法保持唤醒'] * 2)

    def test_close_cancels_queued_write(self):
        self.opened()
        self.controls.set_level('brightness', 65)
        self.controls.close()
        self.drain()
        self.assertFalse(self.calls)


class ProviderTest(unittest.TestCase):
    def test_refresh_only_originating_bar(self):
        env = [b'MONITOR=HDMI-01\0', OSError(), b'MONITOR=HDMI-0\0']
        with patch.object(hub, 'panels', return_value=['6', '7', '8']), \
                patch.object(Path, 'read_bytes', side_effect=env), patch.object(hub, 'run') as run:
            hub.refresh_bar('HDMI-0')
            run.assert_called_once_with('polybar-msg', '-p', '8', 'action', '#brightness.hook.0')

    def test_run_uses_argv_and_limits_wait(self):
        name = 'literal $(echo command)'
        with patch.object(hub.subprocess, 'run') as proc:
            proc.return_value.stdout = 'result\n'
            self.assertEqual(hub.run('tool', name, monitor='eDP', timeout=10), 'result')
            self.assertEqual(proc.call_args.args, (('tool', name),))
            self.assertFalse(proc.call_args.kwargs.get('shell'))
            self.assertEqual(proc.call_args.kwargs['env']['MONITOR'], 'eDP')
            self.assertEqual(proc.call_args.kwargs['timeout'], 10)
            proc.side_effect = hub.subprocess.TimeoutExpired('tool', 3)
            self.assertIsNone(hub.run('tool'))


if __name__ == '__main__':
    unittest.main()
