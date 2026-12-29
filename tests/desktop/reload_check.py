"""Exercise the reload command only inside the disposable release-login fixture."""
import json
import os
from pathlib import Path
import shutil
import subprocess
from unittest.mock import patch

from input import combo, until, windows
import build
import doctor
import release
import reload


def check(version, wm_pid, st_pid):
    home = Path.home()
    assert home.parent == Path('/tmp') and home.name.startswith('lumen-desktop.')
    assert release.STORE.is_relative_to(home) and os.environ['LAB_DETAILS'] == 'release'
    display = os.environ['DISPLAY']

    def active():
        peers = [p for p in doctor.processes() if p.display == display]
        return {k: sorted(p.pid for p in peers if p.name == k)
                for k in ('dwm', 'polybar', 'desktop-randr', 'lumen-dwm-compo')}

    def command(*options, ok=True):
        result = subprocess.run(['make', '--no-print-directory', 'reload', *options],
                                text=True, capture_output=True, timeout=30, cwd=build.ROOT)
        assert (result.returncode == 0) == ok, (result.stdout, result.stderr)
        return result.stdout+result.stderr

    old = active()
    assert len(old['polybar']) == 2 and old['dwm'] == [wm_pid]
    assert '仅预览' in command('COMPONENT=all')
    assert '没有变化' in command('APPLY=1')
    assert active() == old
    # A distinct config should require only Lumen. Build a private release
    # without writing into the real installation or the source build prefix.
    with build.locked():
        prefix = build.verified_prefix()
        manifest = json.loads(build.MANIFEST.read_text())
        copied = home/'test-prefix'
        shutil.copytree(prefix, copied, symlinks=True)
    with (copied/build.DESKTOP/'picom/picom.conf').open('a') as f:
        f.write('\n# reload fixture\n')
    manifest['artifacts'] = build.inventory(copied)
    target = release.publish(copied, manifest, version)
    assert target != version
    assert '计划重载 Lumen' in command('APPLY=1')
    updated = active()
    assert updated.pop('lumen-dwm-compo') != old.pop('lumen-dwm-compo')
    assert updated == old
    release.rollback(version)
    # Simulate a new compositor that exits immediately. Verify recovery of
    # the actual previous version, even though the selector was switched.
    launch = reload.Task.launch
    def fail_new(task, prefix):
        if prefix == release.STORE/version/'prefix':
            return subprocess.Popen(['/bin/false'])
        return launch(task, prefix)
    with patch.object(reload.Task, 'launch', fail_new):
        try:
            reload.reload_session('lumen', True)
        except RuntimeError as exc:
            assert '已恢复原进程' in str(exc), exc
        else:
            raise AssertionError('failed launch was accepted')
    current = active()
    assert Path('/proc', str(current['lumen-dwm-compo'][0]), 'exe').readlink() == (
        release.STORE/target/'prefix'/reload.LUMEN)
    command('COMPONENT=all', 'APPLY=1')
    new = active()
    assert new['dwm'] == [wm_pid]
    assert all(len(new[k]) == len(current[k]) and set(new[k]).isdisjoint(current[k])
               for k in current if k != 'dwm')
    assert Path(f'/proc/{st_pid}/exe').resolve() == release.STORE/version/'prefix/bin/st'
    assert release.selected() == version
    def hub_visible():
        return any('IsViewable' in subprocess.check_output(
            ['xwininfo', '-id', w[0]], text=True) for w in windows('LumenHub'))
    combo('Super_L', 'space')
    until(hub_visible, 5)
    combo('Escape')
    until(lambda: not hub_visible(), 5)
    print('PASS: reload plan, selective activation, process recovery, same dwm, st and bar shortcut')
    combo('Alt_L', 'Shift_L', 'l')
    until(lambda: windows('i3lock'), 8)
    assert '锁' in command('COMPONENT=all', 'APPLY=1', ok=False)
    assert active() == new and windows('i3lock')
    print('PASS: locked session rejects reload before stopping anything')
