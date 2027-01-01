"""Read on open, write only on interaction. No polling or secondary OSD."""
import ctypes as ct
import os
from pathlib import Path
import re
import subprocess
import threading
import time

from gi.repository import Gio, GLib

from instances import panels


BAR = Path(__file__).resolve().parents[1]
RADIOS = {
    'wifi': ('nmcli', 'radio', 'wifi'),
    'bluetooth': ('bluetoothctl', '--timeout', '2'),
}
LABELS = dict(brightness='亮度', audio='音量', wifi='Wi-Fi', bluetooth='蓝牙', quiet='勿扰')


def run(*args, monitor=None, timeout=3):
    env = dict(os.environ, LC_ALL='C.UTF-8')
    if monitor:
        env['MONITOR'] = monitor
    try:
        return subprocess.run(args, env=env, timeout=timeout, check=True, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              encoding='utf-8', errors='replace').stdout.strip()
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def percent(label):
    match = re.search(r'(\d{1,3})%$', label or '')
    return int(match[1]) if match else None


def read(kind, monitor, verified=None):
    if kind == 'brightness':
        # Native HDMI returns a verified label. Generic outputs need a readback.
        label = verified or run(BAR/'brightness.sh', 'get', monitor=monitor)
        return dict(brightness=percent(label))
    if kind == 'audio':
        label = run(BAR/'audio.sh', 'get') or ''
        if label.endswith('muted'):
            volume = run('pamixer', '--get-volume') or ''
            return dict(audio=percent(volume + '%'), muted=True)
        return dict(audio=percent(label), muted=False)
    if kind == 'wifi':
        return dict(wifi={'enabled': True, 'disabled': False}.get(run(*RADIOS[kind])))
    if kind == 'bluetooth':
        # --timeout keeps bluetoothctl waiting after a successful query.
        # run() already bounds a stalled read.
        result = run('bluetoothctl', 'show') or ''
        power = re.search(r'^\s*Powered:\s*(yes|no)\s*$', result, re.M)
        return dict(bluetooth=power[1] == 'yes' if power else None)
    return dict(quiet={'true': True, 'false': False}.get(run('dunstctl', 'is-paused')))


def apply(kind, monitor, previous, target, delta=0):
    if kind == 'brightness':
        # Never bypass brightness.sh's RGB/KVM safeguards, even on failure.
        action = 'up' if target[kind] > previous[kind] else 'down'
        return run(BAR/'brightness.sh', action, monitor=monitor)
    if kind == 'audio':
        # pamixer applies the delta to the current default sink, capped at 100%
        # without --allow-boost. A label can be stale after switching devices.
        if delta:
            action = '--increase' if delta > 0 else '--decrease'
            if run('pamixer', action, str(abs(delta))) is None:
                return None
        elif kind in target and run('pamixer', '--set-volume', str(target[kind])) is None:
            return None
        if 'muted' in target:
            return run('pamixer', '--mute' if target['muted'] else '--unmute')
        return ''
    if kind == 'quiet':
        return run('dunstctl', 'set-paused', 'true' if target[kind] else 'false')
    state = 'on' if target[kind] else 'off'
    if kind == 'wifi':
        return run(*RADIOS[kind], state)
    return run(*RADIOS[kind], 'power', state)


def refresh_bar(monitor):
    # Volume changes already reach both bars through the Pulse subscription.
    # Ask only the originating brightness module to re-read, without an OSD.
    for pid in panels():
        try:
            env = (Path('/proc')/pid/'environ').read_bytes().split(b'\0')
        except OSError:
            continue
        if os.fsencode('MONITOR=' + monitor) in env:
            run('polybar-msg', '-p', pid, 'action', '#brightness.hook.0')


def background(fn):
    threading.Thread(target=fn, daemon=True, name='hub-control').start()


def suspend_screensaver():
    """Pause Xorg's screensaver and DPMS timers for one X11 connection."""
    x11 = ct.CDLL('libX11.so.6')
    xss = ct.CDLL('libXss.so.1')
    x11.XOpenDisplay.restype = ct.c_void_p
    xss.XScreenSaverSuspend.restype = None
    display = ct.c_void_p(x11.XOpenDisplay(None))
    if not display:
        raise OSError('Cannot connect to X11')
    major, minor = ct.c_int(), ct.c_int()
    if (not xss.XScreenSaverQueryVersion(display, ct.byref(major), ct.byref(minor))
            or (major.value, minor.value) < (1, 1)):
        x11.XCloseDisplay(display)
        raise OSError('MIT-SCREEN-SAVER 1.1 required')
    xss.XScreenSaverSuspend(display, True)
    x11.XSync(display, False)
    # Disconnecting releases only our suspension, even if the panel crashes.
    # Leave the user's timeouts and other applications' inhibitors intact.
    return lambda: x11.XCloseDisplay(display)


class Controls:
    def __init__(self, changed, notify, session):
        self.changed, self.notify = changed, notify
        self.session = session
        self.radio_changed = lambda kind: None
        self.audio_delta = 0
        self.audio_dirty = False
        self.monitor = self.inhibitor = None
        self.resume_screensaver = None
        self.awake_failed = False
        self.closed = False
        self.values = dict.fromkeys(LABELS)
        self.values.update(muted=False, awake=False)
        self.actual, self.pending, self.busy = {}, {}, set()
        # Reacquire both inhibitors on bar replacement, before opening the hub.
        if session.awake_requested:
            self.enable_awake()

    def key(self, kind):
        return kind, self.monitor if kind == 'brightness' else None

    def show(self, monitor):
        if self.closed or not monitor or monitor == self.monitor:
            return
        self.monitor = monitor
        if self.awake_failed:
            self.awake_failed = False
            self.notify('无法保持唤醒')
        for kind in LABELS:
            key = self.key(kind)
            if key not in self.busy:
                # Don't accept input against a previous panel's cached state.
                self.values[kind] = None
                self.request(key, {})
            elif kind == 'brightness':
                self.values[kind] = self.actual.get(key, {}).get(kind)
        self.changed()

    def hide(self):
        self.monitor = None
        self.audio_dirty = False

    def pulse(self, label):
        """Share the bar's Pulse subscription. Don't overwrite an ongoing drag."""
        if not self.monitor:
            return
        key = self.key('audio')
        if key in self.busy:
            self.audio_dirty = True
        elif label.endswith('muted'):
            # The muted label omits the level. Read it outside the GTK loop.
            self.request(key, {})
        else:
            state = dict(audio=percent(label), muted=False)
            if self.actual.get(key) != state:
                self.actual[key] = state
                self.values.update(state)
                self.changed()

    def adjust_audio(self, delta):
        if not self.monitor or self.values['audio'] is None or not delta:
            return
        key = self.key('audio')
        drag = self.pending.get(key, {}).get('audio')
        if drag is not None:
            self.request(key, {'audio': max(0, min(100, drag + delta))})
        else:
            self.audio_delta = max(-100, min(100, self.audio_delta + delta))
            self.request(key, {})

    def set_level(self, kind, value):
        if not self.monitor or kind not in ('brightness', 'audio') or self.values[kind] is None:
            return
        minimum = 40 if kind == 'brightness' else 0
        value = max(minimum, min(100, int((value + 2.5) // 5) * 5))
        key = self.key(kind)
        if kind == 'audio':
            self.audio_delta = 0
        if value != self.values[kind] or (kind == 'audio' and key in self.busy):
            self.request(key, {kind: value})

    def toggle(self, kind):
        if not self.monitor:
            return
        if kind == 'awake':
            self.toggle_awake()
        elif kind in ('audio', 'wifi', 'bluetooth', 'quiet') and self.values[kind] is not None:
            field = 'muted' if kind == 'audio' else kind
            self.request(self.key(kind), {field: not self.values[field]})

    def request(self, key, target):
        # One in-flight command per device. Keep the last position of a drag,
        # independently of mute and of the other monitor's brightness.
        if target:
            self.pending.setdefault(key, {}).update(target)
            self.values.update(target)
            self.changed()
        if key not in self.busy:
            self.busy.add(key)
            if target or (key[0] == 'audio' and self.audio_delta):
                GLib.timeout_add(32, self.start, key)
            else:
                self.start(key)

    def start(self, key):
        if self.closed:
            return False
        kind, monitor = key
        previous = self.actual.get(key, {})
        target = {k: v for k, v in self.pending.pop(key, {}).items() if previous.get(k) != v}
        delta = 0
        if kind == 'audio':
            delta, self.audio_delta = self.audio_delta, 0
            self.audio_dirty = False

        def worker():
            output = apply(kind, monitor, previous, target, delta) if target or delta else ''
            state = read(kind, monitor, output)
            if kind in RADIOS and target and output is not None and state != target:
                # NetworkManager and BlueZ may publish the new state slightly later.
                time.sleep(.18)
                state = read(kind, monitor)
            failed = output is None or bool(delta and state['audio'] is None)
            GLib.idle_add(self.finish, key, target, state, failed)

        background(worker)
        return False

    def finish(self, key, target, state, failed):
        if self.closed:
            return False
        kind, monitor = key
        previous = self.actual.get(key, {})
        self.actual[key] = state
        pending = self.pending.pop(key, {})
        if state[kind] is None and pending:
            failed = True
        if target and kind == 'brightness':
            # A fresh target can reverse direction after any 5% step. Never
            # chase an unreachable value, failed calibration or disconnected sink.
            value = state[kind]
            if value is None:
                failed = True
            elif abs(value - target[kind]) > 2:
                if abs(value - target[kind]) >= abs(previous[kind] - target[kind]):
                    failed = True
                elif not pending:
                    pending = target
            if failed or not pending or pending == state:
                background(lambda: refresh_bar(monitor))
        elif target:
            failed |= any(state[k] != v for k, v in target.items())
        if failed:
            pending = {}
            if kind == 'audio':
                self.audio_delta = 0
        more_audio = kind == 'audio' and (self.audio_delta or self.audio_dirty)
        if more_audio or any(state[k] != v for k, v in pending.items()):
            self.pending[key] = pending
            self.start(key)
        else:
            self.busy.discard(key)
        if self.monitor and key == self.key(kind):
            self.values.update(state)
            self.values.update(pending)
            if failed:
                self.notify(LABELS[kind] + '调节失败')
            self.changed()
            if kind in RADIOS and key not in self.busy:
                self.radio_changed(kind)
        return False

    def toggle_awake(self):
        if self.inhibitor:
            self.release()
        else:
            self.enable_awake()
        self.changed()

    def enable_awake(self):
        # Inhibit only logind's idle action. Manual suspend, lock shortcuts
        # and lid switches retain their normal behaviour.
        flags = Gio.SubprocessFlags.STDIN_PIPE | Gio.SubprocessFlags.STDERR_SILENCE
        try:
            self.resume_screensaver = suspend_screensaver()
            # Polybar sends SIGTERM to its script's process group on restart.
            # Let the pipe close the helper so its exit can't race close().
            self.inhibitor = Gio.Subprocess.new(
                ['setsid', 'systemd-inhibit', '--what=idle', '--mode=block', '--who=Lumen',
                 '--why=保持唤醒', '/bin/cat'], flags)
            self.inhibitor.wait_async(None, self.exited)
            self.values['awake'] = True
            self.session.awake_requested = True
        except (OSError, AttributeError, GLib.Error):
            self.awake_error()

    def exited(self, proc, result):
        proc.wait_finish(result)
        if proc is self.inhibitor:
            self.awake_error()
            if self.monitor:
                self.changed()

    def awake_error(self):
        self.release()
        if self.monitor:
            self.notify('无法保持唤醒')
        else:
            self.awake_failed = True

    def release(self):
        # An explicit off or a failed start cancels the request. A departing
        # panel only releases its own resources for the replacement to reacquire.
        if not self.closed:
            self.session.awake_requested = False
        if self.resume_screensaver:
            self.resume_screensaver()
            self.resume_screensaver = None
        if self.inhibitor:
            self.inhibitor.get_stdin_pipe().close(None)
            self.inhibitor = None
            self.values['awake'] = False

    def close(self):
        self.closed = True
        self.hide()
        self.release()
