"""Run the normal login entry from a private HOME using an unmodified release."""
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

from input import mod, prop, root, until, windows

home = Path.home()
assert str(home).startswith('/tmp/lumen-desktop.') and root.get_width() == 5760
assert os.environ['LAB_DETAILS'] == 'release' and not (home/'.xinitrc').exists()
sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'scripts'))
import build
import doctor
import release
import reload_check

# Emulate the two Xvfb monitor names. All executable files in the stored
# version stay byte-for-byte identical to the build, including xinitrc.
commands = home/'.local/bin'
original = commands/'dwm'
original.write_text('#!/bin/sh\nexit 99\n')
original.chmod(0o755)
randr = commands/'xrandr'
randr.write_text("""#!/bin/sh
case "$*" in
    '--query --verbose'|'--current --verbose')
        echo 'eDP-1 connected 1920x1080+0+0 (0x21) normal'
        echo 'right connected primary 3840x2160+1920+0 (0x22) normal' ;;
    *) exit 1 ;;
esac
""")
randr.chmod(0o755)
entry = home/'.xinitrc'
entry.symlink_to(build.ROOT/'x11/xinitrc')
with build.locked():
    prefix = build.verified_prefix()
    version = release.publish(prefix, json.loads(build.MANIFEST.read_text()), release.CHECKOUT)
pinned = release.verified(version)
(home/'.config/dunst').symlink_to(pinned/build.DESKTOP/'dunst')
with (home/'init.log').open('w') as log:
    wm = subprocess.Popen([entry, 'right'], stdout=log, stderr=subprocess.STDOUT)
try:
    def started():
        assert wm.poll() is None, (home/'init.log').read_text()
        return (Path(f'/proc/{wm.pid}/exe').resolve() == pinned/'bin/dwm'
                and any('CARDINAL) = ' in prop(w[0], '_DWM_LUMEN_DETAILS')
                        for w in windows() if w[1].startswith('polybar-main_')))

    until(started, 12)
    portal = Path(os.environ['XDG_RUNTIME_DIR'])/'debian-desktop-portal.env'
    expected = f'GTK3_MODULES={pinned}/lib/debian-desktop/libportal-scale.so\n'
    assert portal.read_text() == expected
    # Switch back while the old session is running. Newly launched clients
    # in that same session must continue to use the original physical prefix.
    release.rollback(None)
    assert release.selected() == release.CHECKOUT
    # An SSH shell need not inherit DISPLAY. It should still identify this
    # HOME's live version without changing the next login or touching other X servers.
    ssh = dict(os.environ)
    ssh.pop('DISPLAY', None)
    ssh.pop('XAUTHORITY', None)

    def pinned_status():
        status = json.loads(subprocess.check_output(
            [sys.executable, '-B', build.ROOT/'scripts/doctor.py', '--status', '--json'], env=ssh))
        assert status['version']['version'] == release.CHECKOUT
        assert status['session']['version'] == version
        return (all(set(status[key]['versions']) == {version} and status[key]['status'] == 'OK'
                    for key in ('lumen', 'bars', 'watcher'))
                and len(status['bars']['versions'][version]) == 2)

    until(pinned_status, 5)
    print('PASS: status distinguishes active binaries and bar config from the next login')
    report = doctor.Report()
    # Xvfb has one physical "screen" with two virtual monitors. Give the
    # diagnostic the same simulated connectors as the login script.
    with patch.object(doctor, 'environment', return_value=dict(doctor.environment(),
                                                               PATH=f'{commands}:/usr/bin:/bin')):
        report.desktop(list(doctor.processes()), None)
    assert version in report['session']['detail'], report
    assert report['dwm']['status'] == report['panels']['status'] == 'OK', report
    assert report['startup']['status'] == 'SKIP' and release.selected() == release.CHECKOUT
    mod('Shift_L', 'Return')
    until(lambda: windows('st'), 5)
    pid = int(prop(windows('st')[0][0], '_NET_WM_PID').split()[-1])
    assert Path(f'/proc/{pid}/exe').resolve() == pinned/'bin/st'
    assert started()
    assert portal.read_text() == expected
    # After a rollback the still-running release uses the same user's gallery.
    gallery = Path(os.environ['XDG_DATA_HOME'])/'debian-desktop/wallpapers'
    gallery.mkdir()
    image = gallery/'test image.png'
    image.write_bytes((pinned/build.DESKTOP/'wallpapers/wallhaven-o5zmwm_1920x1080.png').read_bytes())
    picker = commands/'nsxiv'
    picker.write_text('#!/bin/sh\ngrep -F "test image.png"\n')
    picker.chmod(0o755)
    selection = Path(os.environ['XDG_STATE_HOME'])/'debian-desktop/wallpaper'
    mod('Shift_L', 'w')
    until(lambda: selection.is_file() and selection.read_text().strip() == str(image), 5)
    print('PASS: Alt+Shift+W selects from the user gallery after rollback')
    release.rollback(version)
    assert release.verified(version) == pinned
    print('PASS: login via ~/.xinitrc, rollback, running session pin and reactivation')
    reload_check.check(version, wm.pid, pid)
finally:
    if wm.poll() is None:
        wm.terminate()
        wm.wait(timeout=5)
