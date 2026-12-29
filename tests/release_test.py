"""Exercise version switches, including failures, under a disposable HOME."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
import build
import release


class Releases(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)/'home with spaces'
        self.home.mkdir()
        self.store = self.home/'.local/share/debian-desktop/releases'
        self.link = self.store/'current'
        self.prefix = Path(tmp.name)/'build/prefix'
        self.entry = self.home/'.xinitrc'
        self.entry.symlink_to(ROOT/'x11/xinitrc')
        self.legacy = self.home/'.local/bin/dwm'
        self.legacy.parent.mkdir(parents=True)
        self.legacy.write_bytes(b'original')
        self.legacy.chmod(0o755)
        for context in (patch.dict(os.environ, HOME=str(self.home)),
                        patch.object(release, 'STORE', self.store)):
            context.start()
            self.addCleanup(context.stop)
        self.addCleanup(self.assert_original)

    def assert_original(self):
        self.assertEqual(self.legacy.read_bytes(), b'original')
        self.assertEqual(self.entry.readlink(), ROOT/'x11/xinitrc')

    def fixture(self, value):
        for name in (build.LOGIN, 'bin/dwm', 'bin/lock-screen', 'bin/i3lock-color',
                     build.LIB/'libportal-scale.so'):
            p = self.prefix/name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(f'#!/bin/sh\nprintf "%s %s\\n" {value} "$1"\n')
            p.chmod(0o755)
        return dict(commit=value*40, source_sha256=value*64, versions={'dwm': value},
                    changes=[], artifacts=build.file_records(self.prefix))

    def publish(self, value):
        return release.publish(self.prefix, self.fixture(value), release.selected())

    def test_upgrade_login_rollback_and_reselect_without_build(self):
        first = self.publish('a')
        self.assertEqual(self.publish('a'), first)
        second = self.publish('b')
        self.assertEqual(release.metadata(second)['previous'], first)
        self.assertEqual(self.link.readlink(), Path(second))
        shutil.rmtree(self.prefix)
        # The ordinary startx entry must keep the screen position argument.
        self.assertEqual(subprocess.check_output([self.entry, 'left'], text=True), 'b left\n')
        release.rollback(None)
        self.assertEqual(release.selected(), first)
        self.assertEqual(subprocess.check_output([self.entry, 'right'], text=True), 'a right\n')
        release.rollback(None)
        self.assertEqual(release.selected(), release.CHECKOUT)
        self.assertFalse(os.path.lexists(self.link))
        subprocess.run(['make', '--no-print-directory', 'rollback', 'VERSION='+second],
                       cwd=ROOT, check=True)
        self.assertEqual(release.selected(), second)
        self.assertTrue(release.verified(first).is_dir())

    def test_failed_copy_interrupted_switch_and_changed_selection(self):
        first = self.publish('a')
        with patch.object(shutil, 'copytree', side_effect=OSError('out of space')):
            with self.assertRaisesRegex(OSError, 'out of space'):
                self.publish('b')
        self.assertEqual(release.selected(), first)
        with patch.object(Path, 'replace', side_effect=OSError('interrupted')):
            with self.assertRaisesRegex(OSError, 'interrupted'):
                self.publish('b')
        self.assertEqual(release.selected(), first)
        second = self.publish('b')
        with self.assertRaisesRegex(ValueError, '验证期间'):
            release.publish(self.prefix, self.fixture('c'), first)
        self.assertEqual(release.selected(), second)
        self.assertFalse(any(p.name.startswith('.') for p in self.store.iterdir()))

    def test_broken_original_cannot_replace_working_selection(self):
        first = self.publish('a')
        self.legacy.chmod(0o644)
        with self.assertRaisesRegex(ValueError, '原安装缺少可执行文件'):
            release.rollback(None)
        self.assertEqual(release.selected(), first)

    def test_damaged_target_is_rejected_and_damaged_current_can_roll_back(self):
        first = self.publish('a')
        second = self.publish('b')
        file = self.store/first/'prefix'/build.LOGIN
        original = file.read_bytes()
        file.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, '版本文件校验失败'):
            release.rollback(None)
        self.assertEqual(release.selected(), second)
        file.write_bytes(original)
        (self.store/second/'prefix/bin/dwm').unlink()
        with self.assertRaisesRegex(ValueError, '版本文件校验失败'):
            release.verified(second)
        release.rollback(None)
        self.assertEqual(release.selected(), first)
        (self.store/first/'prefix'/build.LIB/'libportal-scale.so').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, '版本文件校验失败'):
            release.verified(first)

    def test_tampered_manifest_and_paths(self):
        first = self.publish('a')
        second = self.publish('b')
        manifest = self.store/second/'manifest.json'
        info = json.loads(manifest.read_text())
        info['previous'] = 'checkout'
        manifest.write_text(json.dumps(info))
        with self.assertRaisesRegex(ValueError, '版本清单校验失败'):
            release.rollback(None)
        for invalid in ('../outside', '/tmp', 'current', first+'/..'):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                release.rollback(invalid)
        self.assertEqual(release.selected(), second)
        release.rollback(first)
        self.assertEqual(release.selected(), first)

    def test_unmanaged_selector_or_login_is_preserved(self):
        self.store.mkdir(parents=True)
        self.link.write_text('personal')
        with self.assertRaises(ValueError):
            release.rollback('checkout')
        self.assertEqual(self.link.read_text(), 'personal')
        self.link.unlink()
        self.link.symlink_to('../elsewhere')
        with self.assertRaises(ValueError):
            release.selected()
        self.link.unlink()
        self.entry.unlink()
        self.entry.write_text('custom')
        try:
            with self.assertRaisesRegex(ValueError, '登录入口'):
                release.verify(upgrade=True)
            self.assertEqual(self.entry.read_text(), 'custom')
        finally:
            self.entry.unlink()
            self.entry.symlink_to(ROOT/'x11/xinitrc')

    def test_failed_suite_or_replaced_build_cannot_activate(self):
        first = self.publish('a')
        data = self.fixture('b')
        manifest = self.prefix.parent/'manifest.json'
        manifest.write_text(json.dumps(data))

        def changed(suite, **env):
            if suite == 'desktop':
                self.assertIn('DESKTOP_TEST_BUILD', env)
                manifest.write_text('{}')

        with patch.multiple(build, OUT=manifest.parent, MANIFEST=manifest, PREFIX=self.prefix,
                            git=lambda *args: data['commit'].encode(),
                            source=lambda: data['source_sha256'], build=lambda: None):
            with patch.object(release, 'test', side_effect=[None, subprocess.CalledProcessError(1, 'desktop')]):
                with self.assertRaises(subprocess.CalledProcessError):
                    release.verify(upgrade=True)
            with patch.object(release, 'test', side_effect=changed):
                with self.assertRaisesRegex(ValueError, '已被替换'):
                    release.verify(upgrade=True)
        self.assertEqual(release.selected(), first)

    def test_session_path_wins_in_new_zsh(self):
        selected = release.verified(self.publish('a'))
        result = subprocess.check_output(
            ['zsh', '-fc', 'source "$1"; command -v dwm', 'zsh', ROOT/'shell/zshrc'],
            env=dict(os.environ, DEBIAN_DESKTOP_PREFIX=str(selected)), text=True)
        self.assertEqual(Path(result.strip()), selected/'bin/dwm')

    def test_upgrade_reuses_only_a_matching_full_verification(self):
        data = self.fixture('c')
        file = self.prefix.parent/'manifest.json'
        file.write_text(json.dumps(data))
        start = data['commit'], data['source_sha256']
        with patch.multiple(build, OUT=file.parent, MANIFEST=file, PREFIX=self.prefix,
                            git=lambda *args: data['commit'].encode(),
                            source=lambda: data['source_sha256'], build=lambda: None,
                            verified_prefix=lambda: self.prefix, check_environment=lambda _: None), \
                patch.object(release, 'test') as tests:
            release.verify()
            self.assertEqual([c.args[0] for c in tests.call_args_list], ['unit', 'desktop'])
            self.assertEqual(release.selected(), release.CHECKOUT)
            self.assertEqual(release.reusable(start), file.read_bytes())
            tests.reset_mock()
            release.verify(upgrade=True)
            tests.assert_not_called()
            selected = release.selected()
            self.assertNotEqual(selected, release.CHECKOUT)
            self.assertIsNone(release.reusable(('other', start[1])))
            self.assertIsNone(release.reusable((start[0], 'other')))
            for field in ('verified_prefix', 'check_environment'):
                with patch.object(build, field, side_effect=ValueError('changed')):
                    self.assertIsNone(release.reusable(start))
            file.write_text(json.dumps(dict(data, changes=['different'])))
            self.assertIsNone(release.reusable(start))
            file.write_text(json.dumps(data))
            proof = release.receipt(file.read_bytes())
            release.record(dict(proof, suites=['unit']))
            self.assertIsNone(release.reusable(start))
            release.verify(upgrade=True)  # Missing full evidence runs everything.
            self.assertEqual([c.args[0] for c in tests.call_args_list], ['unit', 'desktop'])
            self.assertEqual(release.selected(), selected)
            tests.side_effect = subprocess.CalledProcessError(1, 'unit')
            with self.assertRaises(subprocess.CalledProcessError):
                release.verify()
            self.assertIsNone(release.reusable(start))
            self.assertEqual(release.selected(), selected)


if __name__ == '__main__':
    unittest.main()
