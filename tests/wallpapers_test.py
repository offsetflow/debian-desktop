"""The desktop and CI must work without ever downloading the optional gallery."""
from contextlib import redirect_stdout
from hashlib import sha256
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
import wallpapers

DEFAULT = 'wallhaven-o5zmwm_1920x1080.png'


class Repository(unittest.TestCase):
    def test_only_default_image_tracked(self):
        files = subprocess.check_output(['git', 'ls-files', '-z', '--', 'wallpapers'], cwd=ROOT)
        media = {'.png', '.jpeg', '.jpg', '.webp', '.gif', '.mov', '.mp4', '.mkv', '.webm'}
        names = [Path(os.fsdecode(f)) for f in files.split(b'\0') if f]
        self.assertEqual([p for p in names if p.suffix.lower() in media], [Path('wallpapers')/DEFAULT])
        catalog = wallpapers.catalog(wallpapers.CATALOG)
        self.assertEqual(len(catalog), 132)
        self.assertNotIn(DEFAULT, catalog)
        self.assertIn('66.png', catalog)

    def test_catalog_rejects_invalid_paths_and_duplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = Path(tmp)/'gallery.sha256'
            valid = 'a'*64 + '  image.png\n'
            for invalid in ('', 'bad', valid*2, valid.replace('image', '../outside'),
                            valid.replace('image', '/absolute'), valid.replace('.png', '.sh')):
                manifest.write_text(invalid)
                with self.assertRaises(ValueError):
                    wallpapers.catalog(manifest)


class Collection(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.source = self.home/'original'
        self.source.mkdir()
        self.code = self.home/'lean'
        self.code.mkdir()
        self.data = self.home/'custom data/debian-desktop/wallpapers'
        self.state = self.home/'state/debian-desktop/wallpaper'
        self.state.parent.mkdir(parents=True)
        self.catalog = self.home/'checksums'
        env = patch.dict(os.environ, HOME=str(self.home), XDG_STATE_HOME=str(self.home/'state'),
                         XDG_DATA_HOME=str(self.home/'custom data'), GIT_ALLOW_PROTOCOL='file',
                         GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull)
        env.start()
        self.addCleanup(env.stop)
        originals = self.source/'wallpapers'
        originals.mkdir()
        (originals/'66.png').write_bytes(b'first')
        (originals/'second.jpg').write_bytes(b'second')
        self.catalog.write_text(''.join(sha256(p.read_bytes()).hexdigest()+'  '+p.name+'\n'
                                        for p in sorted(originals.iterdir())))
        for path in (self.source, self.code):
            self.git(path, 'init', '-q')
        self.git(self.source, 'config', 'uploadpack.allowFilter', 'true')
        self.git(self.source, 'add', 'wallpapers')
        self.git(self.source, '-c', 'user.name=Fixture', '-c', 'user.email=test@example.invalid',
                 'commit', '-qm', 'originals')
        self.snapshot = self.git(self.source, 'rev-parse', 'HEAD').strip()
        runtime = patch.multiple(wallpapers, ROOT=self.code, SNAPSHOT=self.snapshot,
                                 UPSTREAM=self.source.as_uri(), CATALOG=self.catalog)
        runtime.start()
        self.addCleanup(runtime.stop)

    def git(self, path, *args):
        return subprocess.check_output(['git', '-C', path, *args], text=True)

    def run_tool(self, *args):
        with patch.object(sys, 'argv', ['wallpapers.py', *args]), redirect_stdout(io.StringIO()):
            wallpapers.main()

    def test_missing_archive_is_fetched_outside_the_code_repo(self):
        self.state.write_text(str(self.code/'wallpapers/66.png')+'\n')
        with self.assertRaisesRegex(ValueError, '缺少'):
            self.run_tool('--check')
        self.assertFalse(self.data.exists())
        with self.assertRaisesRegex(ValueError, '缺少原始壁纸'):
            self.run_tool('--offline')
        before = self.git(self.code, 'count-objects', '-v')
        self.run_tool()
        self.assertEqual(self.git(self.code, 'count-objects', '-v'), before)
        self.assertEqual(self.state.read_text(), str(self.data/'66.png')+'\n')
        self.assertEqual((self.data/'66.png').read_bytes(), b'first')
        self.assertEqual(sorted(p.name for p in self.data.iterdir()), ['66.png', 'second.jpg'])
        stamp = self.state.stat().st_mtime_ns
        with patch.object(wallpapers, 'git', side_effect=AssertionError('unnecessary fetch')):
            self.run_tool('--check')
            self.run_tool()
        self.assertEqual(self.state.stat().st_mtime_ns, stamp)

    def test_retry_remote_fetch_once_without_publishing_a_failed_batch(self):
        original_git = wallpapers.git
        attempts = []

        def unavailable(repo, command, *args, **kwargs):
            if command == 'fetch':
                attempts.append(command)
                raise subprocess.CalledProcessError(128, command)
            return original_git(repo, command, *args, **kwargs)

        with patch.object(wallpapers, 'git', side_effect=unavailable), patch('time.sleep') as delay:
            with self.assertRaises(subprocess.CalledProcessError):
                self.run_tool()
        self.assertEqual(attempts, ['fetch', 'fetch'])
        delay.assert_called_once_with(2)
        self.assertFalse(list(self.data.iterdir()))

    def test_local_history_repair_keeps_video_and_personal_selection(self):
        self.data.mkdir(parents=True)
        video = self.data/'night.mp4'
        video.write_bytes(b'video')
        personal = self.home/'personal/66.png'
        self.state.write_text(str(personal)+'\n')
        mode = self.state.with_name('wallpaper-mode')
        mode.write_text('live\n')
        with patch.object(wallpapers, 'ROOT', self.source):
            self.run_tool('--offline')
            existing = (self.data/'66.png').stat().st_ino
            (self.data/'second.jpg').unlink()
            self.run_tool('--offline')
        self.assertEqual((self.data/'66.png').stat().st_ino, existing)
        self.assertEqual((self.data/'second.jpg').read_bytes(), b'second')
        self.assertEqual(video.read_bytes(), b'video')
        self.assertEqual(self.state.read_text(), str(personal)+'\n')
        self.assertEqual(mode.read_text(), 'live\n')

    def test_conflict_or_bad_checksum_never_overwrites(self):
        self.data.mkdir(parents=True)
        conflict = self.data/'second.jpg'
        conflict.write_bytes(b'personal')
        with self.assertRaisesRegex(ValueError, '已保留'):
            self.run_tool()
        self.assertEqual(conflict.read_bytes(), b'personal')
        self.assertFalse((self.data/'66.png').exists())
        conflict.unlink()
        conflict.symlink_to(self.source/'wallpapers/second.jpg')
        with self.assertRaisesRegex(ValueError, '已保留'):
            self.run_tool()
        self.assertTrue(conflict.is_symlink())
        conflict.unlink()
        self.catalog.write_text(self.catalog.read_text().replace(sha256(b'second').hexdigest(), '0'*64))
        with patch.object(wallpapers, 'ROOT', self.source), self.assertRaisesRegex(ValueError, '校验失败'):
            self.run_tool('--offline')
        self.assertEqual(list(self.data.iterdir()), [])


if __name__ == '__main__':
    unittest.main()
