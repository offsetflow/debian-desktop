"""A build check must fail closed, even with a working installation in HOME."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import build


class BuildTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        subprocess.run(['git', 'init', '-q', root], check=True)
        self.source = root/'x11/scale_policy.py'
        self.source.parent.mkdir()
        self.source.write_text('threshold = 3840\n')
        subprocess.run(['git', 'add', 'x11'], cwd=root, check=True)
        self.prefix = root/'.build/prefix'
        manifest = root/'.build/manifest.json'
        paths = [Path('bin')/name for name in build.TOOLS]
        paths += [build.LIB/name for name in (*build.MODULES, 'hdmi-levels', 'desktop-randr')]
        for rel in [*paths, build.FONT]:
            f = self.prefix/rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(b'fixture')
            f.chmod(0o755)
        override = patch.multiple(build, ROOT=root, PREFIX=self.prefix, MANIFEST=manifest)
        override.start()
        self.addCleanup(override.stop)
        manifest.write_text(json.dumps({'source_sha256':build.source(),
                                        'artifacts':build.inventory(self.prefix)}))
        self.assertEqual(build.verified_prefix(), self.prefix)

    def test_no_installed_fallback(self):
        fake_home = self.source.parents[1]/'home'
        other = fake_home/'.local/bin/dwm'
        other.parent.mkdir(parents=True)
        (self.prefix/'bin/dwm').rename(other)
        with patch.dict('os.environ', HOME=str(fake_home)), self.assertRaisesRegex(ValueError, 'bin/dwm'):
            build.verified_prefix()

    def test_replaced_module_and_external_link(self):
        module = self.prefix/build.LIB/'libdetails.so'
        module.write_bytes(b'another build')
        with self.assertRaisesRegex(ValueError, 'libdetails.so'):
            build.verified_prefix()
        module.unlink()
        module.symlink_to(self.source)
        with self.assertRaisesRegex(ValueError, 'libdetails.so'):
            build.verified_prefix()

    def test_modified_and_untracked_inputs(self):
        before = self.source.read_bytes()
        self.source.write_text('threshold = 10\n')
        with self.assertRaisesRegex(ValueError, '源码'):
            build.verified_prefix()
        self.source.write_bytes(before)
        self.source.with_name('new.c').write_text('int i;\n')
        with self.assertRaisesRegex(ValueError, '源码'):
            build.verified_prefix()

    def test_tracking_an_existing_runtime_file_changes_the_package(self):
        script = self.source.with_name('new.py')
        script.write_text('print(1)\n')
        before = build.source()
        build.git('add', 'x11/new.py')
        self.assertNotEqual(build.source(), before)


if __name__ == '__main__':
    unittest.main()
