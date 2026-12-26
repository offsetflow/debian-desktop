"""Choose and verify the laptop's RandR layout at login and after a hotplug."""
from dataclasses import dataclass
import os
import re
import subprocess
import sys
import time

import kvm


@dataclass
class Output:
    name: str
    primary: bool
    width: int = 0
    height: int = 0
    x: int = 0
    y: int = 0
    active: str = ''
    safe: str = ''
    uhd: bool = False
    connected: bool = True


def parse(text):
    return parse_with_rates(text)[0]


def parse_with_rates(text):
    """Keep mode IDs scoped to an output. An ID is valid only for this X server."""
    outputs = {}
    # display-events serializes every Output field for its hotplug signature.
    # Keep the human-readable clocks separate from that stable state.
    rates = {}
    current = None
    mode = None
    for line in text.splitlines():
        if not line.startswith((' ', '\t')):
            current = mode = None
            fields = line.split()
            if len(fields) < 2 or fields[1] not in ('connected', 'disconnected'):
                continue
            geo = re.search(r' (\d+)x(\d+)([+-]\d+)([+-]\d+) \((0x[0-9a-fA-F]+)\)', line)
            # NVIDIA may leave the old CRTC active briefly after disconnect.
            if fields[1] == 'disconnected' and not geo:
                continue
            current = Output(fields[0], 'primary' in fields, connected=fields[1] == 'connected')
            outputs[current.name] = current
            if geo:
                current.width, current.height, current.x, current.y = map(int, geo.groups()[:4])
                current.active = geo[5]
        elif current is not None:
            match = re.match(r'^\s+([^\s]+) \((0x[0-9a-fA-F]+)\)', line)
            if match:
                mode = match[2]
                progressive_4k = match[1] == '3840x2160' and 'Interlace' not in line
                current.uhd |= match[1] == '3840x2160'
            elif mode and line.lstrip().startswith('v:'):
                rate = re.search(r'\bclock\s+(\d+(?:\.\d+)?)Hz\s*$', line)
                if rate and mode == current.active:
                    rates[current.name] = rate[1]
                if progressive_4k and rate and rate[1] == '59.94':
                    current.safe = mode
                mode = None
    # Prefer the verified direct or KVM timing regardless of mode order. Keep
    # the existing 59.94 Hz fallback for every other EDID and timing.
    hdmi = outputs.get('HDMI-0')
    if hdmi and hdmi.connected:
        hdmi.safe = kvm.tested_mode(text) or hdmi.safe
    return outputs, rates


def snapshot(probe=False):
    raw = subprocess.check_output(['xrandr', '--query' if probe else '--current', '--verbose'],
                                  env=dict(os.environ, LC_ALL='C'), text=True, timeout=4)
    return parse(raw)


def layout(outputs, side, fallback=False):
    """Return an empty command for a verified layout, None while EDID is incomplete."""
    live = {n: o for n, o in outputs.items() if o.connected}
    internal = next((o for n, o in live.items() if n.startswith(('eDP', 'LVDS', 'DSI'))), None)
    if not internal:
        internal = live.get('DP-2') or next((o for n, o in live.items() if n.startswith('DP-')), None)
    if not internal:
        raise ValueError('no connected laptop display')
    external = next((o for o in outputs.values() if o != internal), None)
    if not external or not external.connected or fallback:
        if (internal.primary and internal.active and internal.x == internal.y == 0
                and not (external and external.active)):
            return []
        args = ['--output', internal.name, '--primary', '--auto', '--pos', '0x0']
        if external and external.active:
            args += ['--output', external.name, '--off']
        return args

    # The VX2479's preferred RGB timing can go black behind the KVM. Never
    # use --auto or nearest-rate matching, even while modes are populating.
    r7000 = internal.name == 'DP-2' and internal.width in (0, 1920)
    guarded = external.name == 'HDMI-0' or (external.name.startswith('HDMI-') and external.uhd)
    mode_id = external.safe
    if guarded and not mode_id:
        # A different laptop with a known lower-resolution HDMI timing can
        # keep that exact timing. Never auto-select an unprobed HDMI-0.
        if not r7000 and not external.uhd and external.active and external.width < 3840:
            mode_id = external.active
        else:
            return None
    left, right = (internal, external) if side == 'right' else (external, internal)
    if (external.primary and internal.active and external.active and
            (not guarded or external.active == mode_id) and
            left.x == left.y == right.y == 0 and right.x == left.width):
        return []
    mode = ['--mode', mode_id] if guarded else ['--auto']
    return ['--output', external.name, '--primary', *mode, '--'+side+'-of', internal.name,
            '--output', internal.name, '--auto']


def configure(side):
    """Re-probe only during a bounded recovery. Never trust a successful exit alone."""
    problem = 'verified 4K timing unavailable'
    for attempt in range(4):
        fallback = attempt == 3
        if attempt and not fallback:
            time.sleep(.35)
        try:
            outputs = snapshot(probe=not fallback)
            args = layout(outputs, side)
            if args == []:
                return outputs
            if fallback:
                print(f'setup-monitors: {problem}, using laptop display', file=sys.stderr)
                args = layout(outputs, side, fallback=True)
            if args is None:
                continue
            if args:
                subprocess.run(['xrandr', *args], check=True, timeout=5)
                outputs = snapshot()
            if layout(outputs, side, fallback) == []:
                return outputs
            problem = 'unexpected layout after applying mode'
        except (subprocess.SubprocessError, OSError, ValueError) as exc:
            problem = str(exc)
    raise RuntimeError(problem)


if __name__ == '__main__':
    if sys.argv[1:] not in (['left'], ['right']):
        sys.exit('usage: setup-monitors.sh [left|right]')
    try:
        configure(sys.argv[1])
    except RuntimeError as exc:
        sys.exit(f'setup-monitors: {exc}')
