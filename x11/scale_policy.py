"""One physical-output policy for X11 launchers, native adapters and desktop UI."""
import os
from pathlib import Path
import subprocess
import sys
from typing import NamedTuple

SHORT_EDGE, LONG_EDGE = 2160, 3840
LIB = Path(os.getenv('DEBIAN_DESKTOP_PREFIX') or Path.home()/'.local') / 'lib/debian-desktop'
RANDR = LIB / 'desktop-randr'


def output_scale(width, height):
    """One whole physical output. Cropped dwm work areas use dwm_hidpi in C."""
    short, long = sorted((width, height))
    return 2 if short >= SHORT_EDGE and long >= LONG_EDGE else 1


class Output(NamedTuple):
    name: str | None
    width: int
    height: int
    factor: int = 1

    @property
    def scale(self):
        # GTK reports logical geometry, including when started by a 2x parent.
        return output_scale(self.width * self.factor, self.height * self.factor)


class Display(NamedTuple):
    outputs: tuple[Output, ...] = ()
    current: Output | None = None

    @property
    def scale(self):
        return self.current.scale if self.current else 1

    def qt_factors(self):
        # Qt must not depend on RandR enumeration order.
        factors = {}
        for output in self.outputs:
            name = output.name
            if not name or name in factors or ';' in name or '=' in name:
                return None
            factors[name] = output.scale
        if len(set(factors.values())) < 2:
            return None
        return ';'.join(f'{name}={scale}' for name, scale in factors.items())


def _x11():
    return bool(os.getenv("DISPLAY")) and os.getenv("XDG_SESSION_TYPE") != "wayland"


def _query(option):
    return subprocess.check_output([RANDR, option], text=True, timeout=2,
                                   stderr=subprocess.DEVNULL).strip("\n")


def current_scale():
    """Most launchers need only the monitor under the pointer."""
    if not _x11():
        return 1
    try:
        value = _query('--scale')
        if value in ('1', '2'):
            return int(value)
    except (OSError, subprocess.SubprocessError, UnicodeError):
        pass
    return _gdk_snapshot().scale


def snapshot():
    """Qt and --explain need every output. RandR dimensions are physical pixels."""
    if not _x11():
        return Display()
    try:
        outputs = []
        selected = None
        for line in _query('--outputs').splitlines():
            here, width, height, name = line.split('\t', 3)
            output = Output(name, int(width), int(height))
            outputs.append(output)
            if here == '1':
                selected = output
        if selected:
            return Display(tuple(outputs), selected)
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    return _gdk_snapshot()


def _gdk_snapshot():
    try:
        import gi
        gi.require_version('Gdk', '3.0')
        from gi.repository import Gdk
        display = Gdk.Display.get_default()
    except (ImportError, ValueError, AttributeError):
        return Display()
    if not display:
        return Display()
    seat = display.get_default_seat()
    pointer = seat.get_pointer() if seat else None
    current = None
    if pointer:
        _, x, y = pointer.get_position()
        current = display.get_monitor_at_point(x, y)
    outputs = []
    selected = None
    for i in range(display.get_n_monitors()):
        monitor = display.get_monitor(i)
        if not monitor:
            continue
        rect = monitor.get_geometry()
        output = Output(monitor.get_model(), rect.width, rect.height, monitor.get_scale_factor())
        outputs.append(output)
        if current == monitor:
            selected = output
    return Display(tuple(outputs), selected)


if __name__ == '__main__':
    if sys.argv[1:] == ['--header']:
        # Build-time only. No Python calls in window events or drawing loops.
        print(f'''#pragma once
static inline int desktop_output_scale(int w, int h) {{
    return ((w >= {LONG_EDGE} && h >= {SHORT_EDGE}) ||
            (h >= {LONG_EDGE} && w >= {SHORT_EDGE})) ? 2 : 1;
}}''')
    elif len(sys.argv) == 2:
        width, height = map(int, sys.argv[1].split('x'))
        print(output_scale(width, height))
    else:
        sys.exit('usage: scale_policy.py WIDTHxHEIGHT | --header')
