"""Check launchers and selected scaling on two isolated X11 heads."""
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
from unittest.mock import patch

from input import active, c, click, d, lib, mod, move, prop, root, until, wait, windows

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
            'IDEA_VM_OPTIONS', 'CLION_VM_OPTIONS', 'GTK3_MODULES', 'DEBIAN_DESKTOP_SCALE_PID'):
    os.environ.pop(key, None)
os.environ['XDG_SESSION_TYPE'] = 'x11'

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
    if os.access('/usr/bin/google-chrome', os.X_OK):
        assert (bin_dir / 'chrome-h1').readlink() == handler
    assert custom_entry.read_text() == '[Desktop Entry]\nExec=my-image-viewer %F\n'
    assert (bin_dir / 'flameshot').read_bytes() == custom_cmd
    if (bin_dir / 'FlClash').is_symlink():
        assert autostart.read_text().endswith(f'Exec="{bin_dir}/FlClash" --hidden\n')
        assert url_handler.read_text().endswith(f'Exec="{bin_dir}/FlClash" %u\n')
    if (bin_dir / 'spotify').is_symlink() and (entries / 'spotify.desktop').exists():
        assert f'Exec={bin_dir}/spotify %U' in (entries / 'spotify.desktop').read_text()
    unit = Path('/usr/lib/systemd/user/thunar.service')
    if (bin_dir / 'Thunar').is_symlink() and unit.exists() and 'ExecStart=/usr/bin/Thunar --daemon' in unit.read_text():
        conf = home / '.config/systemd/user/thunar.service.d/50-desktop-scale.conf'
        assert conf.resolve() == repo / 'x11/thunar-scale.conf' and conf.is_file()

# An existing private command must win over the optional Chrome alias.
with patch.dict(os.environ, HOME=str(home / 'custom-bin')):
    installer = runpy.run_path(str(repo / 'scripts/install-app-scale.py'))
    custom_h1 = installer['commands'] / 'chrome-h1'
    custom_h1.parent.mkdir(parents=True)
    custom_h1.write_text("personal")
    assert not installer['system_app']('chrome-h1', 'google-chrome')
    assert custom_h1.read_text() == "personal"

print('PASS: repeat install, desktop actions, original commands and custom entries')
module = str(launch['MONITOR_MODULE'])
assert launch['monitor_module_available'](), module
# Independent expected behavior, not a mirror of the registry implementation.
monitored = {'chatgpt', 'google-chrome', 'google-chrome-stable', 'marktext', 'spotify'}
browsers = monitored | {'chromium', 'code', 'codium', 'discord', 'obsidian', 'slack', 'brave-browser'}
moving_gtk = {'thunar', 'Thunar', 'thunar-settings', 'zathura', 'FlClash', 'localsend_app', 'nvidia-settings'}
gtk_apps = moving_gtk | {'pavucontrol', 'firefox', 'firefox-esr', 'gimp', 'inkscape'}
qt_apps = {'fcitx5-configtool', 'fcitx5-config-qt', 'fcitx5-migrator', 'kbd-layout-viewer5',
           'vlc', 'telegram-desktop', 'qpdfview'}
# Installed direct ELF entries should reach the same adapters without a name rule.
for app, kind in (('zathura', 'gtk3-window'), ('localsend_app', 'gtk3-window'),
                  ('kbd-layout-viewer5', 'qt'), ('fcitx5-migrator', 'qt')):
    if not (Path('/usr/bin') / app).exists():
        moving_gtk.discard(app)
        gtk_apps.discard(app)
        qt_apps.discard(app)
        continue
    plan = launch['explain'](app, launch['snapshot']())
    assert plan['source'] == 'detected' and plan['adapter'] == kind and plan['managed'], plan

gtk_flags = ['--gtk-version=3', '--ui-toolkit=gtk']
probe = """
import gi, os, sys
if sys.argv[1] == 'target':
    os.environ['DEBIAN_DESKTOP_SCALE_PID'] = str(os.getpid())
gi.require_version('Gtk', '3.0')
from gi.repository import Gtk, Gdk
Gtk.init([])
d = Gdk.Display.get_default()
screens = {}
for i in range(d.get_n_monitors()):
    m = d.get_monitor(i)
    r = m.get_geometry()
    s = m.get_scale_factor()
    screens[m.get_model()] = (r.x*s, r.y*s, r.width*s, r.height*s, s)
assert screens == {'left': (0, 0, 1920, 1080, 1),
                   'right': (1920, 0, 3840, 2160, 2 if sys.argv[1]=='target' else 1)}, screens
"""
_, browser = command('chatgpt', [], 2)
for role in ('target', 'child'):
    subprocess.run([sys.executable, '-c', probe, role], env=browser, check=True)
with patch.dict(os.environ, GTK3_MODULES='personal'):
    _, browser = command('google-chrome', [], 1)
    assert browser['GTK3_MODULES'] == 'personal:' + module
    with patch.dict(os.environ, browser, clear=True):
        assert command('thunar', [], 1)[1]['GTK3_MODULES'] == 'personal:' + str(launch['WINDOW_MODULE'])
        assert command('pavucontrol', [], 1)[1]['GTK3_MODULES'] == 'personal'
        assert command('chatgpt', [], 1)[1]['GTK3_MODULES'] == 'personal:' + module
with patch.dict(command.__globals__, MONITOR_MODULE=home/'missing.so'):
    assert command('chatgpt', [], 2)[0][1:] == ['--force-device-scale-factor=2']
    assert command('google-chrome', [], 1)[0][1:] == []
assert 'GTK3_MODULES' not in command('google-chrome', ['--gtk-version=4'], 2)[1]
with patch.dict(os.environ, GIO_EXTRA_MODULES='/personal'):
    _, volume = command('pavucontrol', [], 2)
    assert volume['GIO_EXTRA_MODULES'] == '/personal:' + str(launch['VOLUME_MODULE'].parent)
    with patch.dict(os.environ, volume, clear=True):
        assert command('chatgpt', [], 1)[1]['GIO_EXTRA_MODULES'] == '/personal'
print('PASS: per-monitor GTK geometry, child process isolation and missing module fallback')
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
    for name in browsers:
        args = ['spotify:track:test'] if name == 'spotify' else ['--incognito', 'https://example.invalid/?key=a%20b']
        argv, env = command(name, args, scale)
        flags = ['--force-device-scale-factor=2'] if scale == 2 else []
        if name in monitored:
            flags = gtk_flags
            assert env['GTK3_MODULES'] == module
            assert env['DEBIAN_DESKTOP_SCALE_PID'] == str(os.getpid())
        else:
            assert 'GTK3_MODULES' not in env
        assert argv == ['/usr/bin/' + name, *flags, *args]
        override = ['--force-device-scale-factor=1.25']
        assert command(name, override, scale)[0][1:] == override
        assert 'GTK3_MODULES' not in command(name, override, scale)[1]
    url = 'https://example.invalid/?q=a%20b&n=1'
    h1, _ = command('chrome-h1', [url], scale)
    config = Path(os.environ.get('XDG_CONFIG_HOME') or home / '.config')
    assert h1[0] == '/usr/bin/google-chrome' and h1[-1] == url
    assert h1.count('--disable-http2') == 1
    assert '--disable-quic' not in h1
    assert '--proxy-server=socks5://127.0.0.1:7890' in h1
    assert f'--user-data-dir={config / "google-chrome-h1"}' in h1
    assert h1[1:3] == gtk_flags and '--force-device-scale-factor=2' not in h1
    for name in gtk_apps:
        argv, env = command(name, ['file with spaces'], scale)
        assert argv == ['/usr/bin/' + name, 'file with spaces']
        assert env.get('GDK_SCALE', '') == expected
        assert ('GTK3_MODULES' in env) == (name in moving_gtk)
        with patch.dict(os.environ, env, clear=True):
            assert 'GDK_SCALE' not in command(name, [], 1)[1]
    for name in qt_apps:
        argv, env = command(name, ['file with spaces'], scale)
        assert argv == ['/usr/bin/' + name, 'file with spaces']
        assert set(env['QT_SCREEN_SCALE_FACTORS'].split(';')) == {'left=1', 'right=2'}
        assert 'QT_SCALE_FACTOR' not in env
        with patch.dict(os.environ, env, clear=True):
            assert 'QT_SCREEN_SCALE_FACTORS' not in command('thunar', [], 1)[1]
    # The tray process and the selector need the same physical X11 coordinates,
    # even if invoked by a Qt program that inherited our mixed-DPI settings.
    for parent in (os.environ.copy(), command('vlc', [], scale)[1]):
        with patch.dict(os.environ, parent, clear=True):
            for args in ([], ['gui', '--clipboard']):
                argv, env = command('flameshot', args, scale)
                assert argv == ['/usr/bin/flameshot', *args]
                assert env['QT_AUTO_SCREEN_SCALE_FACTOR'] == '0'
                assert 'QT_SCREEN_SCALE_FACTORS' not in env and 'QT_SCALE_FACTOR' not in env
    if shutil.which('xrdb'):
        launch['image_viewer_font'](scale)
        values = subprocess.check_output(['xrdb', '-query'], text=True).splitlines()
        assert any(v.split() == ['Nsxiv.bar.font:', f'monospace-{8*scale}'] for v in values)

for option in ('--user-data-dir=/tmp/example', '--user-data-dir', '-user-data-dir=custom'):
    try:
        command('chrome-h1', [option], 1)
    except SystemExit as exc:
        assert 'user-data-dir' in str(exc)
    else:
        raise AssertionError('profile override should be rejected')
override = ['--no-proxy-server', '--force-device-scale-factor=1.25']
h1, _ = command('chrome-h1', override, 2)
assert h1[-2:] == override and not any(a.startswith('--proxy-server=') for a in h1)
assert '--force-device-scale-factor=2' not in h1
print('PASS: independent Chrome profile, proxy selection and 2x / 1x scaling')

custom = home / 'custom.vmoptions'
custom.write_text('-Xmx2048m\n')
env = dict(os.environ, IDEA_VM_OPTIONS=str(custom))
cmd = bin_dir / 'idea'
option = subprocess.check_output([cmd], env=env, text=True).strip()
assert Path(option).read_text().splitlines() == ['-Xmx2048m', '-Dsun.java2d.uiScale=2']
assert custom.read_text() == '-Xmx2048m\n'
agent = launch['AGENT']
agent.touch()
release = home / 'apps/idea/jbr/release'
release.parent.mkdir()
release.write_text('IMPLEMENTOR_VERSION="JBR-25.0.3+9-329.124-jcef"\n')
for scale in (1, 2):
    with patch.dict(os.environ, env, clear=True):
        options = Path(command('idea', [], scale)[1]['IDEA_VM_OPTIONS'])
        assert options.read_text().splitlines() == ['-Xmx2048m', '-javaagent:' + str(agent) + '=2160,3840']
        with patch.dict(os.environ, IDEA_JDK='/personal/runtime'):
            assert command('idea', [], 1)[1]['IDEA_VM_OPTIONS'] == str(custom)
custom.write_text('-Dide.ui.scale=1.25\n')
assert subprocess.check_output([cmd], env=env, text=True).strip() == str(custom)
with patch.dict(os.environ, GDK_SCALE='1', QT_SCREEN_SCALE_FACTORS='1;1.5'):
    assert command('thunar', [], 2)[1]['GDK_SCALE'] == '1'
    assert 'GTK3_MODULES' not in command('thunar', [], 2)[1]
    assert 'QT_SCALE_FACTOR' not in command('flameshot', [], 2)[1]
    assert command('flameshot', [], 2)[1]['QT_SCREEN_SCALE_FACTORS'] == '1;1.5'
for name, args in [('mpv', ['--wid=0', 'clip']), ('mpv', ['--no-config', '-wid', '12']),
                   ('mpv', ['--osd-scale=1.25']), ('feh', ['--no-fehbg', '--bg-fill', 'photo']),
                   ('zutty', ['-font', 'custom', '-fontsize', '17'])]:
    assert command(name, args, 2)[0][1:] == args
assert command('mpv', ['clip'], 2)[0][1:] == ['clip']
assert 'DejaVuSans/24' in command('feh', ['photo'], 2)[0]
assert '32' in command('zutty', [], 2)[0]
print('PASS: Spotify, browsers, IDE, GTK, Qt, SWT and media at 2x / 1x, preserving overrides')


# Use two GTK windows in one process, with the same top-level type as Thunar.
# No real file manager, home directory or DBus activation is needed.
gtk_windows = """
import gi, os
os.environ['DEBIAN_DESKTOP_SCALE_PID'] = str(os.getpid())
gi.require_version('Gtk', '3.0')
from gi.repository import GLib
GLib.set_prgname('thunar')
from gi.repository import Gtk
class Browser(Gtk.Window):
    __gtype_name__ = 'ThunarWindow'

pair = [Browser(), Browser()]
def update():
    for i, window in enumerate(pair):
        window.set_title('ScaleProbe-%d-%d' % (i, window.get_scale_factor()))
    return True
for window in pair:
    window.add(Gtk.Label(label='DPI'))
    window.show_all()
GLib.timeout_add(80, update)
Gtk.main()
"""
def probe_scales():
    return sorted(int(w[1][-1]) for w in windows() if w[1].startswith('ScaleProbe-'))


move(2900, 400)
with subprocess.Popen([sys.executable, '-c', gtk_windows], env=command('thunar', [], 2)[1]) as proc:
    try:
        until(lambda: probe_scales() == [2, 2], 5)
        mod('Shift_L', 'comma')
        until(lambda: probe_scales() == [1, 2], 4)
        move(500, 400, .3)
        mod('Shift_L', 'period')
        until(lambda: probe_scales() == [2, 2], 4)
    finally:
        proc.terminate()
until(lambda: not probe_scales())
move(400, 400, .15)  # Reestablish the left root pointer before crossing onto the right.
move(2900, 400, .2)
print('PASS: GTK windows in the same process scale independently on dwm monitor transfers')


# Exercise the WM without launching a second proxy or touching the user's profiles.
def atom(name):
    return lib.XInternAtom(d, name.encode(), 0)


def set_class(wid, instance, wmclass):
    pair = f'{instance}\0{wmclass}\0'.encode()
    lib.XChangeProperty(d, wid, atom('WM_CLASS'), atom('STRING'), 8, 0, pair, len(pair))
    wait()


def fl_window(kind='NORMAL', parent=0, wmclass='Com.follow.clash', instance='com.follow.clash'):
    lib.XCreateSimpleWindow.restype = c.c_ulong
    wid = lib.XCreateSimpleWindow(d, lib.XDefaultRootWindow(d), 2240, 140, 920, 820, 0, 0, 0)
    lib.XStoreName(d, wid, b'FlClash fixture')

    set_class(wid, instance, wmclass)
    value = c.c_ulong(atom('_NET_WM_WINDOW_TYPE_' + kind))
    lib.XChangeProperty(d, wid, atom('_NET_WM_WINDOW_TYPE'), atom('ATOM'), 32, 0,
                        c.byref(value), 1)
    if parent:
        lib.XSetTransientForHint(d, wid, parent)
    lib.XMapWindow(d, wid)
    wait()
    until(lambda: active() == hex(wid), 5)
    return wid


def check_window(wid, kind, geometry, border=None):
    def matches():
        motion = prop(hex(wid), '_DWM_LUMEN_V1')
        win = next((w for w in windows() if w[0] == hex(wid)), None)
        return f' = {kind}, ' in motion and win and win[3:] == geometry
    until(matches, 5)
    if border is not None:
        info = subprocess.check_output(['xwininfo', '-id', hex(wid)], text=True)
        assert f'Border width: {border}\n' in info, info


move(3700, 900, .25)
full = (1920, 60, 3840, 2100)
small = (2811, 425, 2048, 1360)  # work area centered around 5px X11 borders
left = (0, 40, 1920, 1040)
main = fl_window()
check_window(main, 4, small, border=5)
mod('Shift_L', 'f')
check_window(main, 1, full, border=0)
mod('Shift_L', 'f')
check_window(main, 4, small, border=5)
for kind, parent in [('NORMAL', main), ('DIALOG', 0)]:
    child = fl_window(kind, parent)
    check_window(child, 4, (2240, 140, 920, 820))
    lib.XDestroyWindow(d, child)
    wait()
    until(lambda: active() == hex(main))
lib.XResizeWindow(d, main, 1820, 1250)
wait()
mod('2')
mod('1')
check_window(main, 4, (2811, 425, 1820, 1250))
mod('Shift_L', 'comma')
check_window(main, 1, left, border=0)
move(490, 400, .25)
until(lambda: active() == hex(main))
mod('Shift_L', 'period')
check_window(main, 4, small, border=5)
lib.XDestroyWindow(d, main)
wait()
other = fl_window()
check_window(other, 1, left, border=0)
move(3700, 900, .25)
for props in [{'wmclass': 'Com.follow.clash.Other'}, {'instance': 'other'}]:
    similar = fl_window(**props)
    check_window(similar, 1, full)
    lib.XDestroyWindow(d, similar)
    wait()
print('PASS: FlClash 4K float, tile toggle, manual resize, dialogs, both screens and exact class')

# An application may publish WM_CLASS after mapping. Renaming the window
# must not expose its title, and removing WM_CLASS must drop the cached label.
def has_label(text):
    return f'"  {text}  "' in prop(None, '_NET_DESKTOP_NAMES')


dynamic = fl_window(wmclass='jetbrains-clion', instance='fixture')
until(lambda: has_label(' CLion') and has_label(' FlClash'))
lib.XStoreName(d, dynamic, b'private filename')
wait()
assert 'private filename' not in prop(None, '_NET_DESKTOP_NAMES')
set_class(dynamic, 'fixture', 'JETBRAINS-IDEA-CE')
until(lambda: has_label(' IDEA') and not has_label(' CLion'))
lib.XDeleteProperty(d, dynamic, atom('WM_CLASS'))
wait()
until(lambda: has_label(' App') and not has_label(' IDEA'))
set_class(dynamic, 'Code', 'fixture')
until(lambda: has_label(' Code'))
print('PASS: short labels, class changes/deletion, instance fallback, title privacy')

# Two inactive icons of very different native widths precede the active one.
# Verify their rendered pitch, then use each independent input path.
sys.path.insert(0, str(Path(os.environ['FIXTURE_REPO']) / 'polybar/widgets'))
from bridge import Panel, bar_id
from layout import workspace_spans

panel = Panel(bar_id('right'))
mod('2')
fl_window()
mod('3')
fl_window(wmclass='jetbrains-clion', instance='clion')
until(lambda: panel.tags()[:3] == [' Code', ' FlClash', ' CLion'])
wait(.45)
mark = panel.underline()
assert mark and mark[0] == 77 + 2 * 56, mark
spans = workspace_spans(panel.tags(), 2, *mark, panel.scale)
move(1920 + sum(spans[1]) // 2, 22)
until(lambda: windows('LumenWorkspace'), 4)
preview = windows('LumenWorkspace')[0]
click(preview[3] + 145, preview[4] + 88)
until(lambda: panel.first(1) == panel.start + 1, 4)
wait(.4)
click(1920 + sum(spans[0]) // 2, 22)
until(lambda: panel.first(1) == panel.start, 4)
print('PASS: fixed inactive icon widths, FlClash hover selection and Code click')
