"""Read-only X11 observations for doctor. Never apply the proposed RandR layout."""
from collections import Counter
import os
from pathlib import Path
import re
import subprocess
import sys
from time import monotonic

import build

sys.path.insert(0, str(build.ROOT/'x11'))
import monitors


def window_manager(query, root):
    match = re.search(r'_NET_SUPPORTING_WM_CHECK\(WINDOW\).*# (0x[0-9a-f]+)', root)
    if match:
        props = query('xprop', '-id', match[1], '_NET_WM_NAME', '_NET_SUPPORTING_WM_CHECK')
        if ' = "dwm"' in props and props.rstrip().endswith('# '+match[1]):
            return 'OK', 'dwm 已注册'
    return 'WARN', '未确认 dwm 为当前窗口管理器'


def displays(outputs, rates):
    active = [o for o in outputs.values() if o.active]
    if not active:
        return 'WARN', '未找到启用的输出，请检查 xrandr --current'
    desc = []
    for o in sorted(active, key=lambda o: o.x):
        hz = f'{rates[o.name]} Hz' if o.name in rates else '刷新率未知'
        desc.append(f'{o.name} {o.width}×{o.height} {hz}' + (' 主屏' if o.primary else ''))
    text = ' / '.join(desc)
    try:
        good = any(monitors.layout(outputs, side) == [] for side in ('left', 'right'))
    except ValueError:
        # A standalone monitor may not have a laptop connector.
        o = active[0]
        good = (len(outputs) == 1 and o.connected
                and (not o.name.startswith('HDMI-') or not o.uhd or o.active == o.safe))
    if not good or any(o.name not in rates for o in active):
        return 'WARN', text + '，请核对布局和刷新率'
    return 'OK', text


def scaling(query, lib, active):
    from scale_policy import output_scale

    native = {}
    for line in query(lib/'desktop-randr', '--outputs').splitlines():
        _, width, height, name = line.split('\t')
        native[name] = (int(width), int(height))
    if native != {o.name: (o.width, o.height) for o in active}:
        return 'WARN', 'desktop-randr 与 XRandR 的屏幕尺寸不一致'
    return 'OK', ' / '.join(f'{o.name} {output_scale(o.width, o.height)}×' for o in active)


def calibration(query, lib, active):
    if not any(o.name == 'HDMI-0' for o in active):
        return 'SKIP', 'HDMI-0 未启用'
    try:
        value = query(lib/'hdmi-levels', 'get').strip()
    except subprocess.CalledProcessError as exc:
        if exc.returncode == 3:
            return 'SKIP', '此显示器无需专用校色'
        value = ''
    if re.fullmatch(r'☀ (?:[4-9]\d|100)%', value):
        return 'OK', '已识别校正曲线，档位 '+value.split()[1]
    return 'WARN', '无法确认校正曲线，请核对屏幕模式和信号类型'


def _pid(props, atom):
    match = re.search(r'^'+atom+r'\(CARDINAL\) = ([1-9][0-9]{0,9})$', props, re.M)
    return int(match[1]) if match else None


def _running_widget(task, bar, monitor, desktop):
    # The property lives on Polybar's window, so it can outlive a crashed
    # widget. Only inspect the reported PID, never unrelated Python sessions.
    try:
        if task.stat().st_uid != os.getuid():
            return False
        stat = (task/'stat').read_bytes().rsplit(b')', 1)[1].split()
        if stat[0] in (b'Z', b'X', b'T', b't') or int(stat[1]) != bar.pid:
            return False
        if (task/'exe').readlink() != Path('/usr/bin/python3').resolve():
            return False
        argv = (task/'cmdline').read_bytes().rstrip(b'\0').split(b'\0')
        if argv != [b'/usr/bin/python3', b'-B', os.fsencode(desktop/'polybar/widgets/details.py')]:
            return False
        env = (task/'environ').read_bytes().split(b'\0')
        return os.fsencode('DISPLAY='+bar.display) in env and os.fsencode('MONITOR='+monitor) in env
    except (OSError, IndexError, ValueError):
        return False  # The process may disappear during the check.


def panels(query, active, bars, proc=Path('/proc')):
    by_pid = {p.pid: p for p in bars}
    verified = set()
    widgets = 0
    for o in active:
        try:
            props = query('xprop', '-name', 'polybar-main_'+o.name, '_NET_WM_PID', '_DWM_LUMEN_DETAILS')
        except subprocess.CalledProcessError:
            continue
        bar = by_pid.get(_pid(props, '_NET_WM_PID'))
        if not bar:
            continue
        verified.add(bar.pid)
        pid = _pid(props, '_DWM_LUMEN_DETAILS')
        if o.primary or pid:
            # Check the widget against its own verified bar, even after a reload.
            desktop = bar.config.parent.parent if bar.config else build.ROOT
            if not pid or not _running_widget(proc/str(pid), bar, o.name, desktop):
                return 'WARN', f'{o.name} 顶栏组件未运行或归属不匹配，请检查 details.log'
            widgets += 1
    if len(verified) != len(active) or verified != by_pid.keys():
        return 'WARN', f'确认 {len(verified)}/{len(active)} 块屏幕，请检查顶栏进程'
    # launch.sh chooses one bar even when RandR has no explicit primary.
    if widgets != 1:
        return 'WARN', f'检测到 {widgets} 个主屏组件，应为 1 个'
    return 'OK', f'{len(verified)} 块屏幕的顶栏已就绪'


def geometry(query, wid):
    # Keep only the numeric fields. Never include xwininfo's title in a report.
    info = query('xwininfo', '-id', wid, '-stats')
    fields = ['Absolute upper-left X', 'Absolute upper-left Y', 'Width', 'Height', 'Border width']
    values = []
    for field in fields:
        match = re.search(r'^\s*'+field+r':\s*(-?\d+)\s*$', info, re.M)
        if not match:
            raise ValueError('missing window geometry')
        values.append(int(match[1]))
    x, y, w, h, border = values
    return x, y, w+2*border, h+2*border


def chrome(query, root, active):
    # dwm-motion.h: kind, flags, monitor work area (x, y, w, h), source.
    clients = []
    tiles = Counter()
    deadline = monotonic()+2
    listing = next((line for line in root.splitlines() if line.startswith('_NET_CLIENT_LIST(WINDOW)')), '')
    for wid in re.findall(r'0x[0-9a-f]+', listing):
        if monotonic() > deadline:
            return 'SKIP', '窗口枚举超时'
        try:
            props = query('xprop', '-id', wid, 'WM_CLASS', '_DWM_LUMEN_V1')
        except subprocess.CalledProcessError:
            return 'SKIP', '窗口列表发生变化，请稍后复查'
        match = re.search(r'_DWM_LUMEN_V1\(CARDINAL\) = ([\d, ]+)', props)
        if not match:
            continue
        kind, flags, x, y, w, h, _ = map(int, match[1].split(','))
        if flags & 1:  # DWM_HIDDEN
            continue
        area = (x, y, w, h)
        if kind == 1:
            tiles[area] += 1
        if re.search(r'^WM_CLASS\(STRING\).*?, "google-chrome(?:-stable)?"$', props, re.M | re.I):
            clients.append((wid, kind, area))
    if not clients:
        return 'SKIP', '没有可见的 Chrome 窗口'
    sizes = []
    for wid, kind, area in clients:
        if kind not in (2, 7) and not (kind == 1 and tiles[area] == 1):
            continue
        screen = next((o for o in active if o.x == area[0] and o.width == area[2]), None)
        if not screen:
            return 'WARN', 'dwm 工作区与物理输出不匹配，请核对跨屏布局'
        if kind == 7:  # F11 includes the bar area.
            area = (screen.x, screen.y, screen.width, screen.height)
        actual = geometry(query, wid)
        size = f'{actual[2]}×{actual[3]}'
        if actual != area:
            return 'WARN', f'实际 {size}，目标 {area[2]}×{area[3]}，请核对跨屏位置和尺寸'
        sizes.append(size)
    if not sizes:
        return 'SKIP', '浮动、分屏或交互中的窗口不要求铺满'
    return 'OK', '窗口位置和尺寸匹配，'+' / '.join(sizes)
