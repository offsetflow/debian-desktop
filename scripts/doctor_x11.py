"""Read-only X11 observations for doctor. Never apply the proposed RandR layout."""
from collections import Counter
import re
import subprocess
import sys
from time import monotonic

import build

sys.path.insert(0, str(build.ROOT/'x11'))
import monitors
from scale_policy import output_scale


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


def panels(query, active, bars):
    pids = {p.pid for p in bars}
    verified = set()
    for o in active:
        try:
            props = query('xprop', '-name', 'polybar-main_'+o.name, '_NET_WM_PID', '_DWM_LUMEN_DETAILS')
        except subprocess.CalledProcessError:
            continue
        match = re.search(r'_NET_WM_PID\(CARDINAL\) = (\d+)', props)
        if match and int(match[1]) in pids:
            if not o.primary or '_DWM_LUMEN_DETAILS(CARDINAL) = ' in props:
                verified.add(int(match[1]))
    if len(verified) != len(active) or verified != pids:
        return 'WARN', f'确认 {len(verified)}/{len(active)} 块屏幕，请检查顶栏和主屏组件'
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
