#!/usr/bin/python3 -B
"""Run required checks without the current user's desktop, bus or configuration."""
import json
import os
from pathlib import Path
import pwd
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT/'.build/reports'
USER = pwd.getpwuid(os.getuid()).pw_name
DEFAULT = 'release motion transfer brightness apps hidpi panels hub hub_motion portal quit chrome'.split()
DESKTOP = set(DEFAULT + 'details dual grid stress glow opening meter cava lock lock-dual lock-hidpi sleep fallback'.split())


def cases(suite):
    if suite == 'unit':
        for path in sorted((ROOT/'tests').glob('*_test.*')):
            if path.suffix == '.py':
                yield path.name, ['/usr/bin/python3', '-B', path]
            elif path.suffix == '.sh':
                yield path.name, [path]
        # hdmi_levels_test.py compiles and drives the C test with fake gamma I/O.
        yield 'spectrum', ['dbus-run-session', '--', '/usr/bin/python3', '-B',
                           ROOT/'tests/desktop/spectrum.py']
    else:
        names = os.environ.get('DESKTOP_TESTS', '').split() or DEFAULT
        unknown = set(names) - DESKTOP
        if unknown:
            sys.exit('未知桌面场景 ' + ', '.join(sorted(unknown)))
        for name in names:
            yield name, [ROOT/'tests/desktop/run.sh', name]


def run(command, log):
    with tempfile.TemporaryDirectory(prefix='desktop-test-') as home, log.open('wb') as stream:
        env = {**os.environ, 'HOME': home, 'USER': USER, 'LOGNAME': USER,
               'PYTHONDONTWRITEBYTECODE': '1',
               'LC_ALL': 'C.UTF-8', 'GSETTINGS_BACKEND': 'memory'}
        for key in ('DISPLAY', 'XAUTHORITY', 'WAYLAND_DISPLAY', 'DBUS_SESSION_BUS_ADDRESS',
                    'XDG_CONFIG_HOME', 'XDG_CACHE_HOME', 'XDG_STATE_HOME', 'XDG_DATA_HOME',
                    'XDG_RUNTIME_DIR', 'LAB_DISPLAY', 'LAB_OUTPUT', 'MAKEFLAGS', 'MAKELEVEL',
                    'DEBIAN_DESKTOP_ROOT', 'DEBIAN_DESKTOP_PREFIX',
                    'PYTHONPATH', 'PYTHONHOME', 'MFLAGS', 'PYTHONOPTIMIZE'):
            env.pop(key, None)
        return subprocess.run(['timeout', '--kill-after=5s', '180s', *command], env=env, cwd=ROOT,
                              stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT).returncode


def main(suite):
    REPORTS.mkdir(parents=True, exist_ok=True)
    rows = []
    for name, command in cases(suite):
        start = time.monotonic()
        log = REPORTS/f'{suite}-{name}.log'
        result = run(command, log)
        status = 'PASS' if result == 0 else 'SKIP' if name == 'chrome' and result == 77 else 'FAIL'
        rows.append(dict(name=name, status=status, exit_code=result,
                         seconds=round(time.monotonic()-start, 2), log=log.name))
        print(f"{status:4} {name} ({rows[-1]['seconds']:.2f}s)", flush=True)
        if status != 'PASS':
            lines = log.read_text(errors='replace').splitlines()
            if len(lines) > 48:
                lines = lines[:32] + ['…'] + lines[-16:]
            print('\n'.join(lines), flush=True)
            if status == 'FAIL':
                print(f'日志 {log}', flush=True)
                if suite == 'desktop':
                    break
    report = REPORTS/f'{suite}.json'
    report.write_text(json.dumps(rows, ensure_ascii=False, indent=2)+'\n')
    print(suite, *(f"{s}={sum(r['status'] == s for r in rows)}" for s in ('PASS','SKIP','FAIL')),
          report)
    return int(not rows or any(r['status'] == 'FAIL' for r in rows))


if __name__ == '__main__':
    if sys.argv[1:] not in (['unit'], ['desktop']):
        sys.exit('usage: run.py unit|desktop')
    sys.exit(main(sys.argv[1]))
