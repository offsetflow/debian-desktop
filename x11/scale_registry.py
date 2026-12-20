"""Application names belong here, not in toolkit-specific launch decisions."""

import json
import os
from pathlib import Path
import re
import subprocess

SYSTEM_BIN = Path('/usr/bin')
APPLICATIONS = Path('/usr/share/applications')

# Only verified software uses the GTK3 private Chromium adapter. Other Chromium
# launchers get the public startup flag. Each command has exactly one policy.
SYSTEM = {
    'google-chrome': 'chromium-monitor',
    'google-chrome-stable': 'chromium-monitor',
    'chatgpt': 'chromium-monitor',
    'marktext': 'chromium-monitor',
    'spotify': 'chromium-monitor',
    'chromium': 'chromium',
    'code': 'chromium',
    'codium': 'chromium',
    'discord': 'chromium',
    'obsidian': 'chromium',
    'slack': 'chromium',
    'brave-browser': 'chromium',
    'thunar': 'gtk3-window',
    'Thunar': 'gtk3-window',
    'thunar-settings': 'gtk3-window',
    'FlClash': 'gtk3-window',
    'nvidia-settings': 'gtk3-window',
    'pavucontrol': 'pavucontrol',
    'firefox': 'gtk',
    'firefox-esr': 'gtk',
    'gimp': 'gtk',
    'inkscape': 'gtk',
    'fcitx5-configtool': 'qt',
    'fcitx5-config-qt': 'qt',
    'flameshot': 'screenshot',
    'vlc': 'qt',
    'telegram-desktop': 'qt',
    'qpdfview': 'qt',
    'mpv': 'native',
    'zutty': 'zutty',
    'feh': 'feh',
    'nsxiv': 'nsxiv',
}

IDE = {'idea': 'IDEA_VM_OPTIONS', 'clion': 'CLION_VM_OPTIONS'}
LOCAL = {**dict.fromkeys(IDE, 'jetbrains'), 'MemoryAnalyzer': 'swt'}


def index_path():
    return Path.home() / '.local/lib/debian-desktop/auto-scale.json'


def adapter_for(name):
    if name in LOCAL:
        return LOCAL[name]
    if name in SYSTEM:
        return SYSTEM[name]
    try:
        index = json.loads(index_path().read_text())
    except (ValueError, OSError):
        return None
    kind = index.get(name) if isinstance(index, dict) else None
    return kind if kind in ('gtk3-window', 'gtk', 'qt', 'chromium') else None


def detect(executable):
    """Inspect direct dependencies without executing a candidate or loading its code."""
    try:
        exe = executable.resolve(strict=True)
        if not exe.is_file() or not os.access(exe, os.X_OK) or exe.stat().st_mode & 0o6000:
            return None
        with exe.open('rb') as stream:
            if stream.read(4) != b'\x7fELF':
                return None
        info = subprocess.run(['/usr/bin/readelf', '-dW', str(exe)], check=True,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              timeout=2, env={'LC_ALL': 'C'})
    except (OSError, RuntimeError, subprocess.SubprocessError):
        return None
    libs = set(re.findall(r'\(NEEDED\).*?\[([^]]+)\]', info.stdout.decode(errors='replace')))
    kinds = set()
    if any(re.fullmatch(r'libQt[56](Gui|Widgets|Quick)\.so\.[56]', lib) for lib in libs):
        kinds.add('qt')
    if 'libgtk-4.so.1' in libs:
        kinds.add('gtk')
    if 'libgtk-3.so.0' in libs:
        kinds.add('gtk3-window')
    # Electron embeds GTK too. Its packaged runtime is a stronger signal.
    if (exe.parent/'icudtl.dat').is_file() and (exe.parent/'resources/app.asar').is_file():
        return 'chromium' if not kinds - {'gtk3-window'} else None
    return kinds.pop() if len(kinds) == 1 else None


# One parser for discovery and desktop file rewriting. Restrict the first
# token to a plain command or a quoted absolute path, with no shell syntax.
EXEC = re.compile(r'(?m)^Exec=(?:"([^"\\\n]+)"|([^\s"\x27\\]+))(?=\s|$)')


def system_name(match, bindir):
    token = match[1] or match[2]
    cmd = Path(token)
    if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.+-]*', cmd.name):
        return None
    if token == cmd.name:
        return cmd.name
    if cmd.is_absolute():
        try:
            if cmd.samefile(bindir / cmd.name):
                return cmd.name
        except OSError:
            pass
    return None


def entry_command(path, bindir):
    """Only direct system GUI commands. Never parse a shell or a desktop action."""
    try:
        text = path.read_text()
    except (OSError, UnicodeError):
        return None
    fields = {}
    active = False
    for line in text.splitlines():
        if line.startswith('['):
            if active:
                break
            active = line.strip() == '[Desktop Entry]'
        elif active and '=' in line:
            key, value = line.split('=', 1)
            fields[key.strip()] = value.strip()
    if fields.get('Type') != 'Application' or any(
            fields.get(k, '').lower() == 'true'
            for k in ('DBusActivatable', 'Terminal', 'Hidden', 'NoDisplay')):
        return None
    match = EXEC.match('Exec=' + fields.get('Exec', ''))
    return system_name(match, bindir) if match else None


def discover(entries=APPLICATIONS, bindir=SYSTEM_BIN):
    """New visible desktop entries, excluding all explicitly registered exceptions."""
    names = {entry_command(path, bindir) for path in entries.glob('*.desktop')}
    return {name: kind for name in sorted(names - {None, 'chrome-h1'} - SYSTEM.keys() - LOCAL.keys())
            if (kind := detect(bindir/name))}
