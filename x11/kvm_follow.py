"""Follow the R7000's USB KVM while its HDMI goes directly to the ViewSonic."""
from contextlib import ExitStack
import errno
import fcntl
import os
from pathlib import Path
import selectors
import signal
import socket
import subprocess
import sys
import threading
import time

import kvm
import kvm_xserver

USB = Path('/sys/bus/usb/devices')
HUB, KEYBOARD, MOUSE = '067b:2586', '3151:4017', '1532:0083'
BUILTIN = '048d:c100'
NETLINK_KOBJECT_UEVENT = 15
BLANK_SECONDS = 15


def usb_state(root=USB):
    """Never infer a switch from one receiver disappearing or the xHCI bus dying."""
    devices = {}
    for vendor in root.glob('[0-9]*-*/idVendor'):
        try:
            product = (vendor.parent/'idProduct').read_text().strip()
            key = vendor.read_text().strip() + ':' + product
            if key in devices and key in (HUB, KEYBOARD, MOUSE):
                return 'partial'
            devices[key] = vendor.parent.name
        except OSError:  # Entries can vanish between the two reads.
            continue
    status = root/'usb4/power/runtime_status'
    if BUILTIN not in devices or (status.exists() and status.read_text().strip() == 'error'):
        return 'fault'
    if not devices.keys() & {HUB, KEYBOARD, MOUSE}:
        return 'away'
    if HUB in devices and all(devices.get(d, '').startswith(devices[HUB] + '.')
                              for d in (KEYBOARD, MOUSE)):
        return 'debian'
    return 'partial'


def direct_display(text):
    hdmi = kvm.hdmi(text)
    internal = next((s for s in text.splitlines() if s.startswith('DP-2 connected ')), '')
    edid = kvm.edid(hdmi)
    return ('3840x2160+' in hdmi.partition('\n')[0] and '1920x1080+' in internal
            and len(edid) == 256 and edid.startswith(kvm.HEADER) and edid[126] == 1
            and sum(edid[:128]) % 256 == sum(edid[128:]) % 256 == 0
            and not kvm.matches(edid, kvm.ORIGINAL, kvm.CAPS)
            and not kvm.matches(edid, kvm.CTA60, kvm.CAPS420))


def query(*cmd):
    return subprocess.check_output(cmd, text=True, timeout=3, env=dict(os.environ, LC_ALL='C'))


def can_blank():
    power = query('/usr/bin/xset', 'q')
    return ('DPMS is Enabled' in power and 'Monitor is On' in power
            and direct_display(query('/usr/bin/xrandr', '--current', '--verbose'))
            and usb_state() == 'away')


def asleep():
    power = query('/usr/bin/xset', 'q')
    return ('DPMS is Enabled' in power
            and any('Monitor is ' + mode in power for mode in ('Off', 'Standby', 'Suspend'))
            and direct_display(query('/usr/bin/xrandr', '--current', '--verbose')))


def set_power(level):
    # Keep the RandR layout intact. Never change the user's idle/lock timeouts.
    query('/usr/bin/xset', 'dpms', 'force', level)
    print(f'DPMS {level}', flush=True)


class Follower:
    def __init__(self, initial):
        self.state = initial
        self.deadline = None

    def update(self, state, now):
        old, self.state = self.state, state
        if state == old:
            return
        print(f'USB {old} -> {state}', flush=True)
        if state != 'away' and self.deadline is not None:
            self.close()
        elif state == 'debian' and asleep():
            # Windows may have been selected longer than the normal idle timer.
            set_power('on')
        elif old == 'debian' and state == 'away' and can_blank():
            self.deadline = now + BLANK_SECONDS
            set_power('off')

    def tick(self, now):
        if self.deadline is not None and now >= self.deadline:
            self.close()

    def close(self):
        if self.deadline is not None:
            set_power('on')
            self.deadline = None


def usb_event(message):
    fields = message.split(b'\0')
    return (b'SUBSYSTEM=usb' in fields and b'DEVTYPE=usb_device' in fields
            and (b'ACTION=add' in fields or b'ACTION=remove' in fields))


def locker_pid(owner):
    # Only the locker attached to this login matters, not xss-lock itself.
    proc = subprocess.run(['/usr/bin/pgrep', '-o', '-u', str(os.getuid()), '-s',
                           str(os.getsid(owner)), '-x', 'i3lock(-color)?'],
                          capture_output=True, text=True, timeout=2)
    if proc.returncode == 1:
        return None
    proc.check_returncode()
    return int(proc.stdout)


def rings(owner, left, top, width, height, scale):
    """Use the same passive surface as manual crossings, even without Polybar."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'polybar/widgets'))
    import accent
    from glass import Gtk, pointer
    from layout import Box
    from pointer_rings import Rings, supported

    area = Box(left, top, width, height)
    if not supported() or locker_pid(owner) is not None:
        return
    x, y = pointer()
    if area.contains(x, y):
        accent.restore()
        popup = Rings(area, scale, x, y)
        popup.connect('destroy', lambda *_: Gtk.main_quit())
        Gtk.main()


def show_pointer(owner, bounds):
    # Reap the child without blocking USB events or loading GTK in the watcher.
    cmd = [sys.executable, '-B', __file__, '--rings', str(owner), *bounds.split()]
    env = dict(os.environ, GDK_BACKEND='x11', GDK_SCALE='1')
    threading.Thread(target=subprocess.run, args=(cmd,), kwargs={'env': env}, daemon=True).start()


class ExternalFocus:
    """One handoff per KVM return. Wait for an existing locker without polling."""
    def __init__(self, owner, poll, initial):
        self.owner, self.poll = owner, poll
        self.locker = self.deadline = None
        self.away = initial == 'away'
        self.indicate = False

    def cancel(self):
        self.deadline = None
        self.indicate = False
        if self.locker is not None:
            self.poll.unregister(self.locker)
            os.close(self.locker)
            self.locker = None

    def request(self, now, indicate=False):
        self.cancel()
        self.indicate = indicate
        self.deadline = now + .15
        self.until = now + 3

    def update(self, state, now):
        if state != 'debian':
            self.cancel()
        if state == 'debian' and self.away:
            self.request(now, indicate=True)
        # A receiver may enumerate before its partner. A controller fault, on
        # the other hand, must never arm an automatic focus change.
        if state != 'partial':
            self.away = state == 'away'

    def tick(self, now):
        if self.deadline is None or now < self.deadline:
            return
        self.deadline = None
        if usb_state() != 'debian':
            return
        pid = locker_pid(self.owner)
        if pid is not None:
            try:
                self.locker = os.pidfd_open(pid)
                self.poll.register(self.locker, selectors.EVENT_READ)
            except ProcessLookupError:  # Unlocked between pgrep and pidfd_open.
                self.deadline = now + .2
            return
        session = os.environ.get('XDG_SESSION_ID')
        if not session:
            return
        state = query('/usr/bin/loginctl', 'show-session', session,
                      '-p', 'Active', '-p', 'LockedHint').splitlines()
        if 'Active=yes' not in state:
            return
        # The lock hint and the HDMI link can take a moment to settle.
        if ('LockedHint=no' not in state
                or not direct_display(query('/usr/bin/xrandr', '--current', '--verbose'))):
            if now < self.until:
                self.deadline = now + .4
            return
        prefix = Path(os.environ.get('DEBIAN_DESKTOP_PREFIX') or Path.home()/'.local')
        cmd = (str(prefix/'lib/debian-desktop/desktop-randr'), '--focus-monitor', 'HDMI-0')
        if self.indicate:
            bounds = query(*cmd, '--report').strip()
            if not bounds:
                return
            show_pointer(self.owner, bounds)
        else:
            query(*cmd)
        print('KVM focus HDMI-0', flush=True)


def watch(pid, focus_now=False):
    runtime = Path(os.environ['XDG_RUNTIME_DIR'])
    display = os.environ['DISPLAY'].replace('/', '_')
    with ExitStack() as stack:
        lock = stack.enter_context((runtime/f'dwm-kvm-{display}.lock').open('a'))
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        owner = os.pidfd_open(pid)
        stack.callback(os.close, owner)
        events = stack.enter_context(socket.socket(socket.AF_NETLINK, socket.SOCK_DGRAM,
                                                   NETLINK_KOBJECT_UEVENT))
        events.bind((0, 1))
        poll = stack.enter_context(selectors.DefaultSelector())
        poll.register(owner, selectors.EVENT_READ)
        poll.register(events, selectors.EVENT_READ)
        follower = Follower(usb_state())
        stack.callback(follower.close)
        focus = ExternalFocus(pid, poll, follower.state)
        stack.callback(focus.cancel)
        if focus_now and follower.state == 'debian':
            focus.request(time.monotonic())
        print(f'KVM ready on {display}, USB {follower.state}', flush=True)
        pending = None
        while True:
            # One scan per burst. No idle polling or access to keyboard/input data.
            deadlines = [d for d in (pending, follower.deadline, focus.deadline) if d is not None]
            delay = max(0, min(deadlines) - time.monotonic()) if deadlines else None
            for key, _ in poll.select(delay):
                if key.fd == owner:
                    return
                if key.fd == focus.locker:
                    focus.request(time.monotonic(), indicate=focus.indicate)
                    continue
                try:
                    data, (sender, _) = events.recvfrom(8192)
                    if sender == 0 and usb_event(data):
                        pending = time.monotonic() + .8
                except OSError as exc:
                    if exc.errno != errno.ENOBUFS:
                        raise
                    pending = time.monotonic() + .8
            now = time.monotonic()
            try:
                if pending is not None and now >= pending:
                    pending = None
                    state = usb_state()
                    follower.update(state, now)
                    focus.update(state, now)
                follower.tick(now)
                focus.tick(now)
            except (OSError, subprocess.SubprocessError) as exc:
                print(f'KVM display check: {exc}', file=sys.stderr, flush=True)
                follower.close()


def stop(*_):
    raise SystemExit(0)


if __name__ == '__main__':
    if sys.argv[1:2] == ['--rings']:
        rings(*map(int, sys.argv[2:]))
        sys.exit(0)
    marker = kvm_xserver.files(Path.home())[1].with_name(kvm_xserver.DIRECT)
    if (kvm_xserver.regular(marker) and marker.read_bytes() == kvm_xserver.MARKER
            and kvm_xserver.supported(Path.home())):
        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGHUP, stop)
        watch(int(sys.argv[1]), '--focus-now' in sys.argv[2:])
