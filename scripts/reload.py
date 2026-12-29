#!/usr/bin/python3 -B
"""Plan a switch to the selected release. Never replace dwm or a user's applications."""
from contextlib import ExitStack
from functools import partial
import os
from pathlib import Path
import re
import select
import signal
import subprocess
import sys
import time
from types import SimpleNamespace

import build
import doctor
import release

LUMEN = Path('bin/lumen-dwm-compositor')
WATCH = build.LIB/'desktop-randr'
BAR = doctor.BAR_CONFIG
GROUPS = {
    'lumen': (str(LUMEN), 'share/debian-desktop/picom/picom.conf'),
    'panel': (str(WATCH), str(build.LIB/'libdetails.so'), 'share/debian-desktop/polybar/',
              'share/debian-desktop/wallpapers/', 'share/debian-desktop/x11/display-events.py',
              'share/debian-desktop/x11/monitors.py', 'share/debian-desktop/x11/scale_policy.py',
              'share/debian-desktop/x11/kvm.py'),
}
LABELS = {'lumen': 'Lumen', 'panel': '顶栏和显示器监听'}


def changed(old, new, group):
    def subset(data):
        return {k: v for k, v in data['artifacts'].items() if k.startswith(GROUPS[group])}
    return subset(old) != subset(new)


def compatible(wm, target):
    # Old releases do not carry a protocol fingerprint. The exact same dwm
    # executable is still a safe match in that case.
    a, b = (m['versions'].get('protocol') for m in (wm, target))
    if a and b:
        return a == b
    return wm['artifacts']['bin/dwm'] == target['artifacts']['bin/dwm']


def environment(pid):
    entries = Path('/proc', str(pid), 'environ').read_bytes().split(b'\0')
    return dict(os.fsdecode(e).split('=', 1) for e in entries if b'=' in e)


def unlocked(env):
    sid = env.get('XDG_SESSION_ID')
    if sid:
        result = doctor.query('/usr/bin/loginctl', 'show-session', sid, '-p', 'LockedHint',
                              '-p', 'Active', env=env).splitlines()
        if 'LockedHint=no' not in result or 'Active=yes' not in result:
            raise RuntimeError('登录会话未激活或已锁屏')
    matches = subprocess.run(['/usr/bin/pgrep', '-u', str(os.getuid()), '-x',
                              'i3lock(-color)?|lock-screen|lock.sh'],
                             text=True, capture_output=True, timeout=2, env=env)
    if matches.returncode != 1:
        matches.check_returncode()
        for pid in matches.stdout.split():
            try:
                display = environment(pid).get('DISPLAY', '')
            except FileNotFoundError:
                continue
            if not display or display.removesuffix('.0') == env['DISPLAY'].removesuffix('.0'):
                raise RuntimeError('检测到锁屏进程，请正常解锁后再重载')


def args(pid):
    data = Path('/proc', str(pid), 'cmdline').read_bytes()
    return [os.fsdecode(v) for v in data.rstrip(b'\0').split(b'\0')]


class Task:
    """A validated old process and enough information to restart either version."""

    def __init__(self, process, role, prefix):
        self.process, self.role, self.prefix = process, role, prefix
        self.env = environment(process.pid)
        self.argv = args(process.pid)
        self.group = 'lumen' if role == LUMEN else 'panel'
        self.monitor = self.env.get('MONITOR', '')
        desktop = prefix/build.DESKTOP
        if (self.env.get('DEBIAN_DESKTOP_PREFIX') != str(prefix)
                or self.env.get('DEBIAN_DESKTOP_ROOT') != str(desktop)
                or self.env.get('DISPLAY') != process.display):
            raise ValueError('进程所属会话或版本不匹配')
        if role == BAR:
            valid = (process.exe == Path('/usr/bin/polybar') and process.config == prefix/BAR
                     and re.fullmatch(r'[A-Za-z0-9_.-]+', self.monitor)
                     and self.env.get('DESKTOP_BAR') == str(desktop/'polybar'))
            self.log = f'polybar/{self.monitor}.log'
        elif role == WATCH:
            valid = (len(self.argv) == 6 and self.argv[:4] == [
                str(prefix/WATCH), '--watch', str(desktop/'x11/display-events.py'), '--change']
                and self.argv[4] in ('left', 'right'))
            self.log = 'debian-desktop/displays.log'
        else:
            valid = self.argv == [str(prefix/LUMEN), '--config', str(desktop/'picom/picom.conf')]
            self.log = 'picom/picom.log'
        if not valid:
            raise ValueError('进程参数不属于桌面启动脚本，保留现状')

    def pin(self, stack):
        pid = self.process.pid
        self.fd = os.pidfd_open(pid)
        stack.callback(os.close, self.fd)
        if self.process not in doctor.processes() or args(pid) != self.argv:
            raise RuntimeError('进程已经变化，请重新检查')

    def stop(self):
        pid = self.process.pid
        if self.role == WATCH and Path(f'/proc/{pid}/task/{pid}/children').read_text().strip():
            raise RuntimeError('正在处理显示器插拔，请稍后再试')
        if self.process not in doctor.processes() or args(pid) != self.argv:
            raise RuntimeError('进程已变化，停止切换')
        signal.pidfd_send_signal(self.fd, signal.SIGTERM)
        if not select.select([self.fd], [], [], 4)[0]:
            raise RuntimeError('原进程未及时退出，停止切换')

    def launch(self, prefix):
        # Reuse the session's monitor, bus and font settings. In particular do
        # not rerun launch.sh: its HDMI setup is only for login and hotplug.
        env = dict(self.env)
        for k in ('DEBIAN_DESKTOP_PREFIX', 'DEBIAN_DESKTOP_ROOT', 'PATH',
                  'DESKTOP_BAR', 'FONTCONFIG_FILE'):
            if k in env:
                env[k] = env[k].replace(str(self.prefix), str(prefix))
        desktop = prefix/build.DESKTOP
        if self.role == BAR:
            cmd = ['/usr/bin/polybar', f'--config={prefix/BAR}', 'main']
        elif self.role == WATCH:
            cmd = [desktop/'x11/display-events.py', self.argv[4]]
        else:
            cmd = [prefix/LUMEN, '--config', desktop/'picom/picom.conf']
        log = Path(env.get('XDG_CACHE_HOME') or Path.home()/'.cache')/self.log
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open('ab') as stream:
            return subprocess.Popen(cmd, env=env, cwd=Path.home(), start_new_session=True,
                                    stdin=subprocess.DEVNULL, stdout=stream, stderr=stream)


def composited(env):
    # A GL driver can leave an executable running before it has claimed
    # the X11 compositing selection. Query the chosen display in a child.
    return subprocess.run(['/usr/bin/python3', '-B', '-c',
                           'import gi; gi.require_version("Gdk","3.0"); '
                           'from gi.repository import Gdk; '
                           'raise SystemExit(not Gdk.Screen.get_default().is_composited())'],
                          env=env, capture_output=True, timeout=3).returncode == 0


def healthy(tasks, children, target, env):
    current = {p.pid: p for p in doctor.processes()}
    bars, outputs = [], []
    for task in tasks:
        # A partial stop may have left some of the original bars running.
        pid = children[task].pid if task in children else task.process.pid
        p = current.get(pid)
        prefix = target or task.prefix
        if not p or p.display != task.process.display:
            return False
        if task.role == BAR:
            if p.config != prefix/BAR or p.exe != Path('/usr/bin/polybar'):
                return False
            bars.append(p)
            outputs.append(SimpleNamespace(name=task.monitor, primary=False))
        elif p.exe != prefix/task.role:
            return False
    if not bars:
        return True
    status, _ = doctor.x11.panels(partial(doctor.query, env=env), outputs, bars)
    return status == 'OK'


def ready(tasks, children, target, env):
    deadline = time.monotonic()+8
    stable = None
    while time.monotonic() < deadline:
        if any(p.poll() is not None for p in children.values()):
            raise RuntimeError('新进程提前退出，请检查组件日志')
        if not healthy(tasks, children, target, env):
            stable = None
        else:
            # Give a conflicting watcher time to exit and verify the X11
            # selection, not just a process that happens to have the right PID.
            stable = stable or time.monotonic()
            if time.monotonic()-stable >= .7:
                if not any(t.role == LUMEN for t in tasks) or composited(env):
                    return
        time.sleep(.1)
    raise RuntimeError('未确认进程、合成器和顶栏组件就绪')


def switch(tasks, target, env):
    stopped, children = [], {}
    with ExitStack() as stack:
        for task in tasks:
            task.pin(stack)
        try:
            for task in tasks:
                unlocked(env)
                task.stop()
                stopped.append(task)
            for task in reversed(tasks):
                unlocked(env)
                children[task] = task.launch(target)
            ready(tasks, children, target, env)
        except (Exception, KeyboardInterrupt) as err:
            if not stopped:
                raise
            try:
                unlocked(env)
                # Only stop children we started. Never signal by name.
                for child in children.values():
                    if child.poll() is None:
                        child.terminate()
                        child.wait(timeout=4)
                previous = {task: task.launch(task.prefix) for task in reversed(stopped)}
                ready(tasks, previous, None, env)
            except (Exception, KeyboardInterrupt) as rollback:
                raise RuntimeError(f'重载未完成，未确认恢复原进程（{rollback}）') from err
            raise RuntimeError(f'重载失败，已恢复原进程（{err}）') from err


def plan(wm, peers, target, component):
    versions = doctor.Report()
    wm_name = doctor.owner(wm.exe, Path('bin/dwm'))
    if release.CHECKOUT in (wm_name, target):
        raise ValueError('热重载需要当前会话和目标均为已保存版本，请先正常登录已验证的版本')
    versions.prefix(wm_name)
    target_prefix = versions.prefix(target)
    before, after = release.metadata(wm_name), release.metadata(target)
    print(f'当前 dwm {wm.display}  {wm_name}，目标 {target}')
    if before['artifacts']['bin/dwm'] != after['artifacts']['bin/dwm']:
        print('dwm 本体变化保留到下次登录')
    roles = [(WATCH, [p for p in peers if p.name == 'desktop-randr']),
             (BAR, [p for p in peers if p.name == 'polybar']),
             (LUMEN, [p for p in peers if p.name == 'lumen-dwm-compo'])]
    tasks, needed = [], set()
    for role, candidates in roles:
        group = 'lumen' if role == LUMEN else 'panel'
        if component not in ('auto', 'all', group):
            continue
        if not candidates or (role != BAR and len(candidates) != 1):
            raise RuntimeError(f'{LABELS[group]} 进程缺失或重复')
        for p in candidates:
            name = doctor.owner(p.config if role == BAR else p.exe, role)
            if name == release.CHECKOUT:
                raise ValueError('未受版本管理的进程，保留现状')
            prefix = versions.prefix(name)
            task = Task(p, role, prefix)
            tasks.append(task)
            old = release.metadata(name)
            if component != 'auto' or changed(old, after, group):
                needed.add(group)
    if needed and not compatible(before, after):
        raise ValueError('无法确认与当前 dwm 的协议兼容性，请下次正常登录')
    selected = [t for t in tasks if t.group in needed]
    if selected:
        print('计划重载 ' + '、'.join(LABELS[k] for k in sorted(needed)))
    else:
        print('可重载部分没有变化，保留当前进程')
    return selected, target_prefix


def reload_session(component, apply):
    if component not in ('auto', 'panel', 'lumen', 'all'):
        raise ValueError('COMPONENT 仅支持 auto、panel、lumen、all')
    procs = list(doctor.processes())
    wm = doctor.session(procs, os.getenv('DISPLAY'))
    if not wm:
        raise RuntimeError('请指定唯一的本地 dwm 会话，如 DISPLAY=:0')
    peers = [p for p in procs if p.display.removesuffix('.0') == wm.display.removesuffix('.0')]
    tasks, prefix = plan(wm, peers, release.selected(), component)
    if not apply:
        print('仅预览，未改变桌面')
        return
    if not tasks:
        return
    env = environment(wm.pid)
    unlocked(env)
    read = partial(doctor.query, env=env)
    root = read('xprop', '-root', '_NET_SUPPORTING_WM_CHECK')
    if doctor.x11.window_manager(read, root)[0] != 'OK' or wm not in doctor.processes():
        raise RuntimeError('未确认当前窗口管理器')
    switch(tasks, prefix, env)
    print('重载成功，原有窗口和下次登录版本保持不变')


def main():
    apply = os.getenv('DESKTOP_RELOAD_APPLY', '')
    if apply not in ('', '0', '1'):
        raise ValueError('APPLY 只允许 0 或 1')
    component = os.getenv('DESKTOP_RELOAD_COMPONENT') or 'auto'
    if apply == '1':
        with release.exclusive():
            reload_session(component, True)
    else:
        reload_session(component, False)


if __name__ == '__main__':
    try:
        main()
    except (OSError, KeyError, TypeError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        sys.exit(f'reload: {exc}')
