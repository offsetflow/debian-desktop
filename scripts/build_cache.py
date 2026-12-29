"""Reuse only native outputs from the last checked prefix, never a live install."""
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess

MOTION = 'picom/vendor/lumen/include/picom/dwm-motion.h'
PANEL = 'suckless/dwm/panel.h'
SCALE = 'x11/scale_policy.py'
SUCKLESS = ('dwm', 'st', 'dmenu')
# Directory prefixes end in '/'. Runtime scripts and config are packaged
# separately on every build, including when all native outputs can be reused.
UNITS = {
    'symbols-font': (),
    **{name: (f'suckless/{name}/', MOTION) for name in SUCKLESS},
    'picom': ('picom/meson.build', 'picom/vendor/'),
    'polybar': ('polybar/widgets/xpanel.c', 'polybar/widgets/motion.c', PANEL),
    'randr': ('x11/desktop-randr.c', 'x11/hdmi-levels.c', SCALE),
    'portal-scale': ('x11/portal-scale.c', MOTION),
    'app-scale-modules': ('x11/chromium-scale.c', 'x11/gtk-window-scale.c',
                          'x11/pavucontrol-scale.c', SCALE, MOTION),
    'i3lock-color': ('lockscreen/i3lock-color-version', 'lockscreen/per-monitor.patch',
                     'lockscreen/indicator.h', 'lockscreen/motion.h', SCALE),
    'fcitx5-scale': ('fcitx5/Makefile', 'fcitx5/candidates-4k.patch', 'fcitx5/polybar-tray.patch', SCALE),
    'xwinwrap': (),
}
OVERRIDES = {'symbols-font': 'SYMBOLS_FONT_FILE', 'xwinwrap': 'XWINWRAP_SOURCE',
             'fcitx5-scale': 'FCITX5_TARBALL'}


def digest(value):
    return sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def installer(unit):
    if unit in SUCKLESS:
        return ['scripts/install-suckless.sh', unit]
    return [f'scripts/install-{unit}.sh']


def environment(root):
    """Keep only a fingerprint. A package/toolchain change invalidates reuse."""
    keys = ('PATH CC CXX LD AR AS STRIP CFLAGS CPPFLAGS CXXFLAGS LDFLAGS LDLIBS '
            'PKG_CONFIG PKG_CONFIG_PATH PKG_CONFIG_LIBDIR PKG_CONFIG_SYSROOT_DIR '
            'CPATH C_INCLUDE_PATH CPLUS_INCLUDE_PATH LIBRARY_PATH LD_LIBRARY_PATH '
            'SOURCE_DATE_EPOCH CONFIG_SITE I3LOCK_COLOR_SOURCE_ROOT I3LOCK_COLOR_REPOSITORY')
    tools = {}
    for cmd in ('cc', 'make', 'pkg-config', 'meson', 'ninja', 'autoreconf', 'Xvfb',
                'xvfb-run', 'google-chrome'):
        binary = shutil.which(cmd)
        if binary:
            tools[cmd] = sha256(Path(binary).read_bytes()).hexdigest()
    packages = subprocess.check_output(
        ['dpkg-query', '-W', '-f=${binary:Package}\t${Version}\t${db:Status-Abbrev}\n'],
        env=dict(os.environ, LC_ALL='C'))
    local = root/'.build/local.mk'
    return digest([platform.machine(), platform.release(), platform.python_version(),
                   str(root), sha256(packages).hexdigest(), tools,
                   {k: os.getenv(k) for k in keys.split()},
                   sha256(local.read_bytes()).hexdigest() if local.exists() else None])


def keys(files, env_id):
    result = {}
    for unit, inputs in UNITS.items():
        paths = (*inputs, installer(unit)[0], 'scripts/build.py', 'scripts/build_cache.py')
        dirs = tuple(p for p in paths if p.endswith('/'))
        inputs = {p: value for p, value in files.items() if p in paths or p.startswith(dirs)}
        override = os.getenv(OVERRIDES[unit]) if unit in OVERRIDES else None
        external = sha256(Path(override).read_bytes()).hexdigest() if override else None
        result[unit] = digest([env_id, inputs, external])
    return result


def restore(previous, unit, key, prefix, target):
    """Only names from the verified on-disk inventory may become copy sources."""
    item = previous.get('units', {}).get(unit)
    if not isinstance(item, dict) or item.get('key') != key:
        return None
    names = item.get('files')
    records = previous['artifacts']
    if not isinstance(names, list) or not all(isinstance(p, str) and p in records for p in names):
        return None
    for name in names:
        out = target/name
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(prefix/name, out, follow_symlinks=False)
    return {name: records[name] for name in names}
