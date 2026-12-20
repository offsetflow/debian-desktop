"""Preserve light fills on the VX2479-4K-HD without changing its video mode."""
import ctypes as C
import os
import re
import subprocess
import sys


def ramp(size, percent):
    """The tested curve at 100%. Keep the neutral midpoint fixed when dimming."""
    values = []
    for i in range(size):
        raw = i * 65535 // (size - 1)
        if percent is None:  # Restore the original linear NVIDIA ramp.
            values.append(raw)
            continue
        x = raw / 257
        t = min(1, max(0, (x - 150) / 64))
        # Ease into the correction, then increase contrast in the lightest fills.
        y = x - 24 * t * t * (3 - 2 * t) + 0.25 * max(0, x - 231)
        if y > 128:
            y = 128 + (y - 128) * (percent / 100)
        values.append(round(y * 257))
    return values


def is_default(values):
    # NVIDIA can also initialise a 1024-entry ramp by expanding ten-bit codes.
    # Accept both observed defaults without treating a custom profile as ours.
    size = len(values)
    return (values == ramp(size, None) or
            (size == 1024 and all(v == (i << 6) + (i >> 5) + ((i >> 9) << 5)
                                  for i, v in enumerate(values))))


def calibrated_level(values):
    percent = round((values[-1] / 257 - 128) * 100 / (237 - 128))
    if 40 <= percent <= 100 and values == ramp(len(values), percent):
        return percent
    return None


def target(text):
    """Match the EDID manufacturer/product, active timing and unshared CRTC."""
    block = next((part for part in re.split(r'\n(?=\S)', text)
                  if re.match(r'HDMI-0 connected (primary )?3840x2160[+-]', part)), '')
    if not re.search(r'EDID:\s+00ffffffffffff005a633f93', block, re.I):
        return None
    if not re.search(r'  3840x2160 .*\*current.*\n.*\n.*clock\s+59\.94Hz', block):
        return None
    crtc = re.search(r'\bCRTC:\s+(\d+)', block)
    timestamp = re.search(r'\bTimestamp:\s+(\d+)', block)
    if not crtc or not timestamp or re.findall(r'\bCRTC:\s+(\d+)', text).count(crtc[1]) != 1:
        return None
    return int(crtc[1]), int(timestamp[1])


def limited_420():
    # Query the actual signal, which can differ from the preferred RGB setting.
    values = subprocess.check_output(
        ['/usr/bin/nvidia-settings', '-t', '-q', '[dpy:HDMI-0]/CurrentColorSpace',
         '-q', '[dpy:HDMI-0]/CurrentColorRange'], text=True, timeout=2)
    return values.split() == ['3', '1']


class Resources(C.Structure):
    _fields_ = [('timestamp', C.c_ulong), ('config_timestamp', C.c_ulong),
                ('count', C.c_int), ('crtcs', C.POINTER(C.c_ulong))]


class Gamma(C.Structure):
    _fields_ = [('size', C.c_int), ('red', C.POINTER(C.c_ushort)),
                ('green', C.POINTER(C.c_ushort)), ('blue', C.POINTER(C.c_ushort))]


def update(action, index, timestamp):
    # These two runtime libraries come with x11-xserver-utils. Use only gamma
    # requests here, never a RandR mode set or a new probe of the HDMI link.
    x = C.CDLL('libX11.so.6')
    rr = C.CDLL('libXrandr.so.2')
    x.XOpenDisplay.restype = C.c_void_p
    x.XDefaultRootWindow.restype = C.c_ulong
    rr.XRRGetScreenResourcesCurrent.restype = C.POINTER(Resources)
    rr.XRRGetCrtcGamma.restype = C.POINTER(Gamma)
    rr.XRRSetCrtcGamma.restype = rr.XRRFreeGamma.restype = None
    rr.XRRFreeScreenResources.restype = None
    display = C.c_void_p(x.XOpenDisplay(None))
    if not display:
        raise RuntimeError('cannot open X display')
    resources = gamma = None
    try:
        root = C.c_ulong(x.XDefaultRootWindow(display))
        resources = rr.XRRGetScreenResourcesCurrent(display, root)
        if (not resources or index >= resources.contents.count
                or resources.contents.timestamp != timestamp):
            raise RuntimeError('display layout changed')
        crtc = C.c_ulong(resources.contents.crtcs[index])
        gamma = rr.XRRGetCrtcGamma(display, crtc)
        if not gamma or gamma.contents.size < 2:
            raise RuntimeError('no gamma table for HDMI-0')
        g = gamma.contents
        channels = (g.red, g.green, g.blue)
        current = g.red[:g.size]
        # Identify our own curves by their full contents. Do not replace an
        # ICC profile, night filter or other custom calibration at startup.
        if any(c[:g.size] != current for c in channels[1:]):
            return False
        percent = calibrated_level(current)
        if action == 'get':
            if percent is not None:
                print(f'☀ {percent}%')
            return percent is not None
        if action == 'reset':
            if percent is None:
                return False
            percent = None
        else:
            if percent is None:
                if not is_default(current):
                    return False
                percent = 100
            elif action == 'apply':
                return True
            percent = max(40, min(100, percent + {'up': 5, 'down': -5, 'apply': 0}[action]))
        values = ramp(g.size, percent)
        if current != values:
            for channel in channels:
                for i, value in enumerate(values):
                    channel[i] = value
            rr.XRRSetCrtcGamma(display, crtc, gamma)
            x.XSync(display, 0)
        return True
    finally:
        if gamma:
            rr.XRRFreeGamma(gamma)
        if resources:
            rr.XRRFreeScreenResources(resources)
        x.XCloseDisplay(display)


def run(action):
    text = subprocess.check_output(['xrandr', '--current', '--verbose'], text=True,
                                   env=dict(os.environ, LC_ALL='C'), timeout=3)
    screen = target(text)
    if not screen:
        return False
    if action not in ('get', 'reset') and not limited_420():
        # An RGB reconnect can retain the previous CRTC's gamma table.
        if action != 'apply':
            return False
        action = 'reset'
    return update(action, *screen)


if __name__ == '__main__':
    if len(sys.argv) != 2 or sys.argv[1] not in ('apply', 'reset', 'get', 'up', 'down'):
        sys.exit('usage: hdmi_levels.py apply|reset|get|up|down')
    try:
        if not run(sys.argv[1]):
            sys.exit(3)  # Allow normal brightness controls on other displays.
    except (OSError, subprocess.SubprocessError, RuntimeError) as exc:
        sys.exit(f'hdmi_levels: {exc}')
