"""Pick one readable highlight from the static X11 wallpaper, once per change."""
import colorsys
import re
import subprocess

PROPERTY = '_DWM_LUMEN_ACCENT'
DEFAULT = '#85CCFF'
# Widgets keep aliases (including function defaults). Update these shared
# RGBA values in place on the GTK thread, never in a render callback.
ice = [.52, .80, 1., 1.]
blue = [.04, .52, 1., 1.]
current = DEFAULT
ramp = None


def _hex(rgb):
    return '#' + ''.join(f'{round(255*c):02X}' for c in rgb)


def extract(pixels):
    """Choose a strong hue family without muddying complementary colours."""
    # Neighbouring bins vote together, including reds across the hue seam.
    # Ignore unlit areas and nearly neutral pixels instead of amplifying noise.
    weights = [0.] * 36
    for pixel in pixels:
        rgb = ((pixel >> 16) & 255, (pixel >> 8) & 255, pixel & 255)
        chroma = max(rgb) - min(rgb)
        if chroma < 22:
            continue
        hue, _, _ = colorsys.rgb_to_hsv(*rgb)
        score = min(chroma, 140) / 140
        bin_ = round(hue * 36)
        for offset, weight in ((-2, .4), (-1, .8), (0, 1), (1, .8), (2, .4)):
            weights[(bin_ + offset) % 36] += score * weight
    peak = max(weights)
    if not peak or peak < len(pixels) * .012:
        return DEFAULT
    hue = weights.index(peak)/36
    # Bright enough for both dark frosted panels and the ink of active toggles.
    return _hex(colorsys.hls_to_rgb(hue, .775, .96))


def apply(value):
    global current, ramp
    if not re.fullmatch(r'#[0-9a-fA-F]{6}', value):
        value = DEFAULT
    value = value.upper()
    if value == current:
        return False
    current = value
    if value == DEFAULT:
        ice[:] = .52, .80, 1., 1.
        blue[:] = .04, .52, 1., 1.
        ramp = None
    else:
        ice[:3] = (n/255 for n in bytes.fromhex(value[1:]))
        hue = colorsys.rgb_to_hsv(*ice[:3])[0]
        blue[:3] = colorsys.hls_to_rgb(hue, .52, .90)
        ramp = tuple(_hex(colorsys.hls_to_rgb(hue, l, .96))
                     for l in (.64, .69, .74, .79, .84))
    return True


def restore():
    """KVM returns launch a standalone pointer cue outside the bar process."""
    try:
        prop = subprocess.check_output(['xprop', '-root', '-notype', PROPERTY],
                                       stderr=subprocess.DEVNULL, timeout=.3)
    except (OSError, subprocess.SubprocessError):
        return
    match = re.search(rb'"(#[0-9A-Fa-f]{6})"', prop)
    if match:
        apply(match[1].decode('ascii'))
