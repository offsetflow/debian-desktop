#!/usr/bin/python3 -B
"""Diagnose the installed desktop and one local session, without changing either."""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass
from functools import partial
import json
import os
from pathlib import Path
import pwd
import re
import subprocess
import sys

import build
import doctor_x11 as x11
import release
import wallpapers

LOCAL = Path.home()/'.local'
BAR_CONFIG = build.DESKTOP/'polybar/config.ini'
ERRORS = (OSError, ValueError, KeyError, RuntimeError, TypeError, subprocess.SubprocessError)


def query(*args, env, timeout=2):
    return subprocess.run(args, check=True, text=True, errors='replace', env=env,
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, timeout=timeout).stdout


def environment():
    # A terminal may still have the previous login's PATH and prefix. Do not
    # pass the caller's display, proxy, bus or module overrides to check.sh.
    return dict(HOME=str(Path.home()), USER=pwd.getpwuid(os.getuid()).pw_name,
                PATH='/usr/bin:/bin', LC_ALL='C.UTF-8', PYTHONDONTWRITEBYTECODE='1',
                GSETTINGS_BACKEND='memory')


def installation():
    try:
        release.check_entry()
    except (OSError, ValueError, RuntimeError):
        return 'FAIL', '~/.xinitrc 未指向本仓库，请在实际部署的项目目录复查'
    env = environment()
    env['PATH'] = str(LOCAL/'bin')+':'+env['PATH']
    query(build.ROOT/'scripts/check.sh', '--desktop', env=env, timeout=10)
    return 'OK', '安装入口、依赖和动态库通过检查'


def wallpaper():
    state = Path(os.getenv('XDG_STATE_HOME') or LOCAL/'state')/'debian-desktop'

    def choice(name):
        path = state/name
        lines = path.read_text().split('\n', 2) if path.is_file() else ['']
        if name == 'live-wallpaper' and len(lines) > 1 and lines[1]:
            return lines[1]
        return lines[0]

    default = build.ROOT/'wallpapers/wallhaven-o5zmwm_1920x1080.png'
    if not default.is_file() or not default.stat().st_size or not os.access(default, os.R_OK):
        return 'FAIL', '默认壁纸缺失或不可读'
    if choice('wallpaper-mode') == 'live':
        name = choice('live-wallpaper') or 'los-angeles-night'
        if not re.fullmatch(r'[a-zA-Z0-9_-]+', name):
            return 'WARN', '动态壁纸选择无效'
        selected = wallpapers.gallery_dir()/(name+'.mp4')
    else:
        selected = Path(choice('wallpaper') or default)
    if not selected.is_file() or not selected.stat().st_size or not os.access(selected, os.R_OK):
        return 'WARN', '所选资源不可用，可用 Alt + Shift + W 重新选择'
    return 'OK', '默认和所选资源可读'


def gallery():
    folder = wallpapers.gallery_dir()
    items = wallpapers.catalog(wallpapers.CATALOG)
    present = [name for name in items if os.path.lexists(folder/name)]
    if not present:
        return 'SKIP', '未安装可选图库'
    valid = sum(wallpapers.matches(folder/name, items[name]) for name in present)
    detail = f'{valid}/{len(items)} 张通过 SHA-256 校验'
    if valid != len(items):
        return 'WARN', detail+'，运行 make check-wallpapers 定位缺图或冲突'
    return 'OK', detail


def proxy(table=Path('/proc/net/tcp')):
    # xinitrc exports an IPv4 loopback endpoint. Do not send traffic to it.
    port = f'{7890:04X}'
    for line in table.read_text().splitlines()[1:]:
        fields = line.split()
        if len(fields) >= 4 and fields[3] == '0A' and fields[1] in ('0100007F:'+port, '00000000:'+port):
            return 'OK', '127.0.0.1:7890 有 IPv4 监听'
    return 'WARN', '未发现 127.0.0.1:7890 的 IPv4 监听，请检查 FlClash'


@dataclass
class Process:
    pid: int
    parent: int
    start: int
    name: str
    exe: Path
    display: str = ''
    authority: str = ''
    config: Path | None = None


def processes(proc=Path('/proc')):
    # Linux comm truncates lumen-dwm-compositor to 15 bytes. Match its full exe below.
    names = {'startx', 'xinit', 'dwm', 'lumen-dwm-compo', 'polybar', 'fcitx5', 'desktop-randr'}
    for p in proc.glob('[0-9]*'):
        try:
            if p.stat().st_uid != os.getuid():
                continue
            name = (p/'comm').read_text(errors='replace').strip()
            if name not in names:
                continue
            exe = (p/'exe').readlink()
            if name == 'dwm' and not exe.is_relative_to(LOCAL):
                continue
            # /proc/PID/stat starts with pid (comm). Field 22 is starttime.
            stat = (p/'stat').read_text().rsplit(')', 1)[1].split()
            if stat[0] in ('Z', 'X', 'T', 't'):
                continue
            config = None
            if name in ('desktop-randr', 'polybar'):
                args = (p/'cmdline').read_bytes().rstrip(b'\0').split(b'\0')
                if name == 'desktop-randr' and args[1:2] != [b'--watch']:
                    continue  # Ignore short-lived --outputs / --focus-monitor helpers.
                if (name == 'polybar' and len(args) == 3 and args[2] == b'main'
                        and args[1].startswith(b'--config=')):
                    config = Path(os.fsdecode(args[1][9:]))
            values = {}
            if name not in ('startx', 'xinit'):
                for item in (p/'environ').read_bytes().split(b'\0'):
                    key, _, value = item.partition(b'=')
                    if key == b'DISPLAY' or (key == b'XAUTHORITY' and name == 'dwm'):
                        values[key] = os.fsdecode(value)
            yield Process(int(p.name), int(stat[1]), int(stat[19]), name, exe,
                          values.get(b'DISPLAY', ''), values.get(b'XAUTHORITY', ''), config)
        except (OSError, IndexError, ValueError):
            continue  # A process can exit between reads.


def session(procs, display):
    candidates = [p for p in procs if p.name == 'dwm' and re.fullmatch(r':\d+(?:\.0)?', p.display)
                  and (not display or p.display.removesuffix('.0') == display.removesuffix('.0'))]
    if len(candidates) != 1:
        return None
    return candidates[0]


def owner(path, relative):
    """Identify the actual binary or bar config, never the caller's inherited prefix."""
    legacy = build.ROOT/'polybar/config.ini' if relative == BAR_CONFIG else LOCAL/relative
    if path == legacy:
        return release.CHECKOUT
    if path and path.is_relative_to(release.STORE):
        parts = path.relative_to(release.STORE).parts
        if (parts and release.VERSION.fullmatch(parts[0])
                and path == release.STORE/parts[0]/'prefix'/relative):
            return parts[0]
    raise ValueError('unmanaged component')


def startup(procs, wm, bars, watchers):
    by_pid = {p.pid: p for p in procs}
    xinit = by_pid.get(wm.parent)
    startx = xinit and by_pid.get(xinit.parent)
    if not startx or startx.name != 'startx' or xinit.name != 'xinit' or not bars:
        return 'SKIP', '缺少 startx 进程链或顶栏时间'
    # xinitrc execs dwm, so dwm's starttime actually dates the shell.
    # The display watcher is started immediately before that exec.
    hz = os.sysconf('SC_CLK_TCK')
    if (len(watchers) != 1 or watchers[0].parent != wm.pid or
            any(abs(p.start-watchers[0].start) > 5*hz for p in bars)):
        return 'SKIP', '顶栏可能已重载，无法估算登录用时'
    elapsed = (max(p.start for p in bars)-startx.start)/hz
    return 'OK', f'startx → 顶栏进程约 {elapsed:.2f} 秒'


class Report(dict):
    def __init__(self):
        super().__init__()
        self.prefixes = {release.CHECKOUT: LOCAL}

    def prefix(self, name):
        if name not in self.prefixes:
            if release.STORE.is_symlink():
                raise ValueError('unexpected symlink')
            self.prefixes[name] = release.verified(name)
        return self.prefixes[name]

    def add(self, key, label, status, detail, **fields):
        self[key] = dict(label=label, status=status, detail=detail, **fields)

    def versions(self):
        # A release can include uncommitted inputs. Compare actual source hashes,
        # not commit prefixes (which also change for documentation-only commits).
        try:
            head = build.git('rev-parse', 'HEAD').decode().strip()
            source = build.source()
            dirty = bool(build.git('--no-optional-locks', 'status', '--porcelain'))
            detail = f'{head[:12]}，源码 {source[:12]}' + ('，有未提交改动' if dirty else '')
            self.add('repo', '仓库', 'OK', detail, commit=head, dirty=dirty, source_sha256=source)
        except ERRORS:
            self.add('repo', '仓库', 'WARN', '无法读取 Git 或源码摘要')
        if self['repo']['status'] == 'OK':
            try:
                reuse = release.reusable((head, source)) is not None
                detail = '可复用本机完整验证' if reuse else '下次升级将重新验证'
                self.add('verification', '升级检查', 'OK', detail, reusable=reuse)
            except ERRORS:
                self.add('verification', '升级检查', 'WARN', '无法检查上次验证结果')
        try:
            name = release.selected()
            self.prefix(name)
            count = sum(1 for p in release.STORE.glob('*') if release.VERSION.fullmatch(p.name)
                        and not p.is_symlink() and p.is_dir())
            detail, fields = name, {}
            if name != release.CHECKOUT:
                data = release.metadata(name)
                fields = {k: data[k] for k in ('commit', 'source_sha256', 'dirty')}
                detail += '，源码 ' + data['source_sha256'][:12]
                if data['dirty']:
                    detail += '（含构建时的工作区改动）'
                if 'source_sha256' in self['repo']:
                    same = data['source_sha256'] == self['repo']['source_sha256']
                    fields['matches_repo'] = same
                    detail += '，与仓库一致' if same else '，与仓库不同'
            self.add('version', '下次登录', 'OK', f'{detail}，共保存 {count} 个版本',
                     version=name, **fields)
        except ERRORS:
            self.add('version', '下次登录', 'FAIL', '版本校验失败，请检查 make versions')

    def component(self, key, label, peers, relative, wm_version):
        by_version = {}
        unknown = []
        for p in peers:
            try:
                name = owner(p.config if relative == BAR_CONFIG else p.exe, relative)
                self.prefix(name)
                by_version.setdefault(name, []).append(p.pid)
            except ERRORS:
                unknown.append(p.pid)
        notes = []
        if not peers:
            notes.append('未检测到进程')
        if len(peers) > 1 and relative != BAR_CONFIG:
            notes.append('进程重复')
        if unknown:
            notes.append('无法校验进程归属')
        if set(by_version) - {wm_version}:
            notes.append('与 dwm 版本不同')
        details = [f'{name} × {len(pids)}' for name, pids in sorted(by_version.items())]
        self.add(key, label, 'WARN' if notes else 'OK', '，'.join(details + notes),
                 versions=by_version, unverified_pids=unknown)

    def check(self, key, label, fn, *args, failure='WARN', hint='读取失败，请稍后复查'):
        try:
            status, detail = fn(*args)
        except subprocess.TimeoutExpired:
            status, detail = failure, '检查超时'
        except ERRORS:
            status, detail = failure, hint
        self.add(key, label, status, detail)

    def desktop(self, procs, display, brief=False):
        wm = session(procs, display)
        if not wm:
            self.add('session', '图形会话', 'SKIP', '未匹配到唯一的本地 dwm，多会话时请指定 DISPLAY')
            return
        try:
            name = owner(wm.exe, Path('bin/dwm'))
            prefix = self.prefix(name)
        except ERRORS:
            self.add('session', '当前会话', 'FAIL', '无法校验运行版本，请检查 make versions')
            return
        changed = self.get('version', {}).get('version', name) != name
        detail = f'{wm.display}，{name}' + ('，下次登录将切换版本' if changed else '')
        self.add('session', '当前 dwm', 'OK', detail, version=name, display=wm.display, pid=wm.pid)
        peers = [p for p in procs if p.display.removesuffix('.0') == wm.display.removesuffix('.0')]
        bars = [p for p in peers if p.exe == Path('/usr/bin/polybar')]
        watchers = [p for p in peers if p.name == 'desktop-randr']
        lumen = [p for p in peers if p.name == 'lumen-dwm-compo']
        self.component('lumen', 'Lumen', lumen, Path('bin/lumen-dwm-compositor'), name)
        self.component('bars', '顶栏配置', bars, BAR_CONFIG, name)
        self.component('watcher', '显示器监听', watchers, build.LIB/'desktop-randr', name)
        if brief:
            return
        self.check('startup', '启动估算', startup, procs, wm, bars, watchers)

        env = dict(environment(), DISPLAY=wm.display)
        if wm.authority:
            env['XAUTHORITY'] = wm.authority
        read = partial(query, env=env)
        try:
            root = read('xprop', '-root', '_NET_SUPPORTING_WM_CHECK', '_NET_CLIENT_LIST', 'XIM_SERVERS')
        except ERRORS:
            self.add('dwm', '窗口管理器', 'WARN', '无法读取 X11，请在桌面终端复查')
            return
        self.check('dwm', '窗口管理器', x11.window_manager, read, root)
        ime = any(p.name == 'fcitx5' for p in peers) and '@server=fcitx' in root
        self.add('ime', 'Fcitx5', 'OK' if ime else 'WARN',
                 '进程和 XIM 注册正常' if ime else '请核对本次会话的进程与 XIM 注册')
        try:
            outputs, rates = x11.monitors.parse_with_rates(read('xrandr', '--current', '--verbose'))
        except ERRORS:
            self.add('displays', '显示器', 'WARN', '无法读取 xrandr --current')
            return
        self.check('displays', '显示器', x11.displays, outputs, rates)
        active = sorted((o for o in outputs.values() if o.active), key=lambda o: o.x)
        if active:
            self.check('scale', '缩放策略', x11.scaling, read, prefix/build.LIB, active)
            self.check('hdmi', 'HDMI 校色', x11.calibration, read, prefix/build.LIB, active)
            if self['bars']['unverified_pids']:
                self.add('panels', 'Polybar', 'WARN', '顶栏配置归属未确认')
            else:
                self.check('panels', 'Polybar', x11.panels, read, active, bars)
            self.check('chrome', 'Chrome', x11.chrome, read, root, active)

    def collect(self, brief=False):
        self.versions()
        if not brief and self['version']['status'] == 'OK':
            self.check('install', '桌面安装', installation, failure='FAIL',
                       hint='安装不完整，运行 ./scripts/check.sh --desktop 查看缺项')
        self.desktop(list(processes()), os.getenv('DISPLAY'), brief)
        if brief:
            return
        self.check('proxy', '本机代理', proxy, hint='无法读取本机监听表')
        self.check('wallpaper', '壁纸资源', wallpaper)
        self.check('gallery', '扩展图库', gallery)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--status', action='store_true', help='只读仓库、版本和会话进程，不连接 X11')
    args = parser.parse_args()
    report = Report()
    report.collect(args.status)
    counts = Counter(row['status'] for row in report.values())
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for row in report.values():
            print(f"[{row['status']:^4}] {row['label']}  {row['detail']}")
        print('  '.join(f'{s} {counts[s]}' for s in ('OK', 'WARN', 'FAIL', 'SKIP')))
    return int(bool(counts['FAIL']))


if __name__ == '__main__':
    sys.exit(main())
