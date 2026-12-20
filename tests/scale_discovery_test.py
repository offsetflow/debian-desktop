"""Real ELF linkage, inert .desktop files and a private XDG tree."""
from pathlib import Path
import os
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'x11'))
import scale_registry as registry


class Discovery(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.home = Path(scratch.name)
        self.bin = self.home / 'usr/bin'
        self.entries = self.home / 'usr/share/applications'
        for d in (self.bin, self.entries):
            d.mkdir(parents=True)
        home = patch.dict(os.environ, HOME=str(self.home))
        home.start()
        self.addCleanup(home.stop)
        self.install = runpy.run_path(str(ROOT/'scripts/install-app-scale.py'))

    def app(self, name, library, flags=''):
        exe = self.bin/name
        # The executable leaves a marker if someone tries probing it via --version.
        probe = '#include <stdio.h>\nint main(){fclose(fopen("' + str(self.home/'ran') + '","w"));}'
        subprocess.run(['cc', '-x', 'c', '-', '-o', str(exe), '-Wl,--no-as-needed',
                        '-l:' + library], text=True, input=probe, check=True)
        (self.entries/(name+'.desktop')).write_text(
            f'[Desktop Entry]\nType=Application\nName=Demo\nExec={name} %U\n{flags}\n')
        return exe

    def test_chrome_install_registers_only_the_system_command(self):
        self.app('google-chrome', 'libgtk-3.so.0')
        for _ in range(2):
            self.install['refresh'](self.entries, self.bin)
            self.assertEqual({p.name for p in self.install['commands'].iterdir()}, {'google-chrome'})
            self.assertEqual((self.install['commands']/'google-chrome').resolve(), ROOT/'x11/app-scale.py')

    def test_refresh_manages_only_supported_launchers(self):
        self.app('example-draw', 'libgtk-3.so.0')
        self.app('user-command', 'libQt6Gui.so.6')
        self.app('blocked', 'libgtk-3.so.0', 'DBusActivatable=true')
        self.app('hidden', 'libgtk-3.so.0', 'NoDisplay=true')
        self.app('cli-tool', 'libgtk-3.so.0', 'Terminal=true')
        self.app('unknown', 'libm.so.6')
        self.app('flameshot', 'libQt5Gui.so.5')
        self.app('personal-menu', 'libgtk-3.so.0')
        commands = self.install['commands']
        apps = self.install['applications']
        commands.mkdir(parents=True)
        apps.mkdir(parents=True)
        (commands/'user-command').write_text('custom')
        (apps/'personal-menu.desktop').write_text('personal')
        refresh = self.install['refresh']
        for _ in range(2):
            refresh(self.entries, self.bin)
            self.assertEqual((commands/'user-command').read_text(), 'custom')
            self.assertEqual((apps/'personal-menu.desktop').read_text(), 'personal')
            self.assertEqual((commands/'example-draw').resolve(), ROOT/'x11/app-scale.py')
            self.assertIn(f'Exec={commands}/example-draw %U', (apps/'example-draw.desktop').read_text())
            for name in ('blocked', 'cli-tool', 'hidden', 'unknown'):
                self.assertFalse((commands/name).exists())
                self.assertFalse((apps/(name+'.desktop')).exists())
        self.assertEqual(registry.adapter_for('flameshot'), 'screenshot')
        self.assertEqual(registry.adapter_for('example-draw'), 'gtk3-window')
        self.assertFalse((self.home/'ran').exists())
        self.assertFalse((apps/'user-command.desktop').exists())

    def test_absolute_entry_must_match_the_binary(self):
        local = self.app('example-viewer', 'libgtk-3.so.0')
        vendor = self.home/'opt'/'example-viewer'
        vendor.parent.mkdir()
        local.rename(vendor)
        local.symlink_to(vendor)
        entry = self.entries/'example-viewer.desktop'
        entry.write_text(f'[Desktop Entry]\nType=Application\nName=Example\nExec="{vendor}" %U\n')
        self.install['refresh'](self.entries, self.bin)
        self.assertEqual(registry.adapter_for(local.name), 'gtk3-window')
        copy = self.install['applications']/entry.name
        self.assertIn(f"Exec={self.install['commands']}/example-viewer %U", copy.read_text())
        self.assertIn(f'TryExec={local}', copy.read_text())
        for other in ('env mode=demo example-viewer', '/another/example-viewer', './example-viewer'):
            entry.write_text(f'[Desktop Entry]\nType=Application\nExec={other} %U\n')
            self.assertEqual(registry.discover(self.entries, self.bin), {})

    def test_electron_and_ambiguous_libraries(self):
        app = self.app('fresh-electron', 'libgtk-3.so.0')
        bundle = self.home/'opt'/'electron'
        (bundle/'resources').mkdir(parents=True)
        (bundle/'resources/app.asar').touch()
        (bundle/'icudtl.dat').touch()
        app.rename(bundle/app.name)
        app.symlink_to(bundle/app.name)
        self.app('ambiguous', 'libgtk-3.so.0')
        subprocess.run(['cc', '-x', 'c', '-', '-o', str(self.bin/'ambiguous'),
                        '-Wl,--no-as-needed', '-l:libgtk-3.so.0', '-l:libQt6Gui.so.6'],
                       input='int main(void){return 0;}', text=True, check=True)
        self.assertEqual(registry.discover(self.entries, self.bin), {'fresh-electron': 'chromium'})

    def test_stale_index_falls_back_to_original(self):
        self.app('canvas', 'libgtk-3.so.0')
        self.install['refresh'](self.entries, self.bin)
        self.assertEqual(registry.adapter_for('canvas'), 'gtk3-window')
        (self.entries/'canvas.desktop').write_text('[Desktop Entry]\nHidden=true\n')
        self.install['refresh'](self.entries, self.bin)
        launch = runpy.run_path(str(ROOT/'x11/app-scale.py'))
        argv, env = launch['command']('canvas', ['demo'], 2)
        self.assertEqual(argv, ['/usr/bin/canvas', 'demo'])
        self.assertNotIn('GDK_SCALE', env)

    def test_new_gtk_and_qt(self):
        self.app('stage-canvas', 'libgtk-3.so.0')
        self.app('stage-painter', 'libQt6Gui.so.6')
        self.app('stage-editor', 'libgtk-4.so.1')
        self.assertEqual(registry.discover(self.entries, self.bin), {
            'stage-canvas': 'gtk3-window', 'stage-painter': 'qt', 'stage-editor': 'gtk'})
        self.assertFalse((self.home/'ran').exists())


if __name__ == '__main__':
    unittest.main()
