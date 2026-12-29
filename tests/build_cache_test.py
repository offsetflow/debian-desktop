"""Check the native rebuild map, including shared inputs and damaged files."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import build
import build_cache as cache


class Incremental(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.env = patch.dict(os.environ, {k: '' for k in cache.OVERRIDES.values()})
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_rebuild_scope(self):
        def changed(path):
            clean = cache.keys({}, 'host')
            after = cache.keys({path: 'edit'}, 'host')
            return {name for name in clean if clean[name] != after[name]}

        self.assertEqual(changed('polybar/widgets/details.py'), set())
        self.assertEqual(changed('picom/picom.conf'), set())
        self.assertEqual(changed('polybar/widgets/motion.c'), {'polybar'})
        self.assertEqual(changed('suckless/dwm/overview.h'), {'dwm'})
        self.assertEqual(changed('scripts/install-suckless.sh'), set(cache.SUCKLESS))
        self.assertEqual(changed(cache.PANEL), {'dwm', 'polybar'})
        self.assertEqual(changed(cache.SCALE), {'app-scale-modules', 'i3lock-color', 'randr', 'fcitx5-scale'})
        self.assertEqual(changed(cache.MOTION),
                         {'dwm', 'dmenu', 'st', 'picom', 'portal-scale', 'app-scale-modules'})
        self.assertEqual(changed('scripts/build.py'), set(cache.UNITS))
        for name in cache.UNITS:
            self.assertNotEqual(cache.keys({}, 'old')[name], cache.keys({}, 'new')[name])

    def test_local_override_content_is_an_input(self):
        path = self.root/'font'
        os.environ['SYMBOLS_FONT_FILE'] = str(path)
        path.write_bytes(b'before')
        old = cache.keys({}, 'host')
        path.write_bytes(b'after')
        new = cache.keys({}, 'host')
        self.assertEqual([k for k in new if new[k] != old[k]], ['symbols-font'])

    def test_partial_repair_copies_no_unknown_files_and_preserves_relative_links(self):
        source = self.root/'prefix'
        target = self.root/'stage'
        manifest = self.root/'manifest.json'
        (source/'bin').mkdir(parents=True)
        (source/'bin/dwm').write_text('original')
        (source/'bin/lumen').write_text('original')
        (source/'bin/picom').symlink_to('lumen')
        units = {'dwm': dict(files=['bin/dwm'], key='a'),
                 'picom': dict(files=['bin/lumen', 'bin/picom'], key='b')}
        manifest.write_text(json.dumps(dict(units=units, artifacts=build.file_records(source))))
        (source/'bin/dwm').write_text('damaged')
        (source/'bin/unmanaged').write_text('ignore')
        with patch.multiple(build, PREFIX=source, MANIFEST=manifest):
            prior = build.previous_outputs()
            self.assertIsNone(cache.restore(prior, 'dwm', 'a', source, target))
            self.assertIsNone(cache.restore(prior, 'picom', 'changed', source, target))
            self.assertTrue(cache.restore(prior, 'picom', 'b', source, target))
            self.assertEqual((target/'bin/picom').readlink(), Path('lumen'))
            self.assertEqual((target/'bin/picom').read_text(), 'original')
            self.assertFalse((target/'bin/unmanaged').exists())
            self.assertFalse((target/'bin/dwm').exists())
            self.assertFalse((source/'bin/lumen').samefile(target/'bin/lumen'))
            (source/'bin/escape').symlink_to(self.root/'manifest.json')
            self.assertEqual(build.previous_outputs(), {})


if __name__ == '__main__':
    unittest.main()
