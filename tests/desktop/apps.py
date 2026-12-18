"""Check launchers and selected scaling on two isolated X11 heads."""
import os
from pathlib import Path
import runpy
import shutil
import subprocess
from unittest.mock import patch

from input import move, root

home = Path.home()
assert str(home).startswith('/tmp/lumen-desktop.') and root.get_width() == 5760
repo = Path(__file__).resolve().parents[2]
handler = repo / 'x11/app-scale.py'
launch = runpy.run_path(str(handler))
command = launch['command']
bin_dir = home / '.local/bin'
entries = home / '.local/share/applications'
entries.mkdir(parents=True, exist_ok=True)
for key in ('GDK_SCALE', 'QT_SCALE_FACTOR', 'QT_AUTO_SCREEN_SCALE_FACTOR',
            'QT_SCREEN_SCALE_FACTORS', 'DEBIAN_DESKTOP_SCALE_VARS',
            'IDEA_VM_OPTIONS', 'CLION_VM_OPTIONS'):
    os.environ.pop(key, None)

# Preserve original local launchers and test their real exec path with stubs.
for name in ('idea', 'clion', 'MemoryAnalyzer'):
    folder = home / 'apps' / name
    exe = folder / 'bin' / name
    exe.parent.mkdir(parents=True, exist_ok=True)
    if name == 'MemoryAnalyzer':
        exe.with_suffix('.ini').touch()
        variable = 'GDK_SCALE'
    else:
        (folder / 'product-info.json').write_text('{"dataDirectoryName":"DpiStub"}')
        variable = name.upper() + '_VM_OPTIONS'
    exe.write_text('#!/bin/sh\n' + 'echo "$' + variable + '"\n')
    exe.chmod(0o755)
    (bin_dir / name).symlink_to(exe)

autostart = home / '.config/autostart/FlClash.desktop'
autostart.parent.mkdir(parents=True, exist_ok=True)
autostart.write_text('[Desktop Entry]\nExec=/opt/FlClash/FlClash --hidden\n')
url_handler = entries / 'flclash-url-handler.desktop'
url_handler.write_text('[Desktop Entry]\nExec="/opt/FlClash/FlClash" %u\n')
custom_entry = entries / 'feh.desktop'
custom_entry.write_text('[Desktop Entry]\nExec=my-image-viewer %F\n')
custom_cmd = (bin_dir / 'flameshot').read_bytes()
for _ in range(2):
    subprocess.run([repo / 'scripts/install-app-scale.py'], check=True)
    assert custom_entry.read_text() == '[Desktop Entry]\nExec=my-image-viewer %F\n'
    assert (bin_dir / 'flameshot').read_bytes() == custom_cmd
    if (bin_dir / 'FlClash').is_symlink():
        assert autostart.read_text().endswith(f'Exec="{bin_dir}/FlClash" --hidden\n')
        assert url_handler.read_text().endswith(f'Exec="{bin_dir}/FlClash" %u\n')
    if (bin_dir / 'spotify').is_symlink() and (entries / 'spotify.desktop').exists():
        assert f'Exec="{bin_dir}/spotify" %U' in (entries / 'spotify.desktop').read_text()
    unit = Path('/usr/lib/systemd/user/thunar.service')
    if (bin_dir / 'Thunar').is_symlink() and unit.exists() and 'ExecStart=/usr/bin/Thunar --daemon' in unit.read_text():
        conf = home / '.config/systemd/user/thunar.service.d/50-desktop-scale.conf'
        assert conf.resolve() == repo / 'x11/thunar-scale.conf' and conf.is_file()

print('PASS: repeat install, desktop actions, original commands and custom entries')
for x, scale in [(2400, 2), (330, 1), (4580, 2)]:
    move(x, 300)
    assert launch['screen_scale']() == scale
    for name in ('idea', 'clion'):
        option = subprocess.check_output([bin_dir / name], text=True).strip()
        if scale == 1:
            assert not option, option
        else:
            assert Path(option).read_text().strip() == '-Dsun.java2d.uiScale=2'
    expected = '2' if scale == 2 else ''
    assert subprocess.check_output([bin_dir / 'MemoryAnalyzer'], text=True).strip() == expected
    for name in launch['CHROMIUM']:
        args = ['spotify:track:test'] if name == 'spotify' else ['--incognito', 'https://example.invalid/?key=a%20b']
        argv, _ = command(name, args, scale)
        flags = ['--force-device-scale-factor=2'] if scale == 2 else []
        assert argv == ['/usr/bin/' + name, *flags, *args]
        override = ['--force-device-scale-factor=1.25']
        assert command(name, override, scale)[0][1:] == override
    for apps, key in [(launch['GTK'], 'GDK_SCALE'), (launch['QT'], 'QT_SCALE_FACTOR')]:
        for name in apps:
            argv, env = command(name, ['file with spaces'], scale)
            assert argv == ['/usr/bin/' + name, 'file with spaces']
            assert env.get(key, '') == expected
            if scale == 2:
                with patch.dict(os.environ, env, clear=True):
                    assert key not in command(name, [], 1)[1]
    if shutil.which('xrdb'):
        launch['image_viewer_font'](scale)
        values = subprocess.check_output(['xrdb', '-query'], text=True).splitlines()
        assert any(v.split() == ['Nsxiv.bar.font:', f'monospace-{8*scale}'] for v in values)

custom = home / 'custom.vmoptions'
custom.write_text('-Xmx2048m\n')
env = dict(os.environ, IDEA_VM_OPTIONS=str(custom))
cmd = bin_dir / 'idea'
option = subprocess.check_output([cmd], env=env, text=True).strip()
assert Path(option).read_text().splitlines() == ['-Xmx2048m', '-Dsun.java2d.uiScale=2']
assert custom.read_text() == '-Xmx2048m\n'
custom.write_text('-Dide.ui.scale=1.25\n')
assert subprocess.check_output([cmd], env=env, text=True).strip() == str(custom)
with patch.dict(os.environ, GDK_SCALE='1', QT_SCREEN_SCALE_FACTORS='1;1.5'):
    assert command('thunar', [], 2)[1]['GDK_SCALE'] == '1'
    assert 'QT_SCALE_FACTOR' not in command('flameshot', [], 2)[1]
for name, args in [('mpv', ['--wid=0', 'clip']), ('mpv', ['--no-config', '-wid', '12']),
                   ('mpv', ['--osd-scale=1.25']), ('feh', ['--no-fehbg', '--bg-fill', 'photo']),
                   ('zutty', ['-font', 'custom', '-fontsize', '17'])]:
    assert command(name, args, 2)[0][1:] == args
assert command('mpv', ['clip'], 2)[0][1:] == ['--osd-scale=2', 'clip']
assert 'DejaVuSans/24' in command('feh', ['photo'], 2)[0]
assert '32' in command('zutty', [], 2)[0]
print('PASS: Spotify, browsers, IDE, GTK, Qt, SWT and media at 2x / 1x, preserving overrides')
