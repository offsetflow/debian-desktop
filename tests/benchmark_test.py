"""Reporting should not accept stale builds or compare unrelated machines."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import benchmark as bench
from benchmark import build, run


class Benchmark(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.latest = self.root/'benchmark/latest.json'
        self.manifest = self.root/'manifest.json'
        self.manifest.write_text(json.dumps(dict(commit='a'*40, changes=['local change'],
                                                 source_sha256='b'*64)))
        self.env = dict(display='Xvfb', renderer='Software', threads=5, available_cpus=8)
        self.samples = dict.fromkeys(bench.METRICS, [1, 9, 3, 5])
        for ctx in (patch.object(run, 'REPORTS', self.root),
                    patch.multiple(build, MANIFEST=self.manifest, OUT=self.root, verified_prefix=lambda: None),
                    patch.object(bench, 'environment', return_value=self.env),
                        patch.object(bench.sys, 'platform', 'linux'),
                    patch.dict(os.environ, BENCHMARK_BASELINE='')):
            ctx.start()
            self.addCleanup(ctx.stop)

    def measure(self, action=None):
        def fixture(command, log, *, extra):
            self.assertEqual(command[-1], 'benchmark')
            self.assertEqual(extra['DESKTOP_TEST_BUILD'], bench.sha256(self.manifest.read_bytes()).hexdigest())
            Path(extra['LAB_BENCHMARK_FILE']).write_text(json.dumps(self.samples))
            log.touch()
            return action() if action else 0

        with patch.object(run, 'run', side_effect=fixture), redirect_stdout(io.StringIO()):
            bench.main()
        return json.loads(self.latest.read_text())

    def test_summary_and_incompatible_reference(self):
        self.assertEqual(bench.summarize(list(range(1, 101)))['p95'], 95)
        for value in ([], [True], [-1], [None], [float('nan')], [float('inf')]):
            with self.subTest(value=value), self.assertRaises(ValueError):
                bench.summarize(value)
        with self.assertRaises(ValueError):
            bench.report({'unknown': [1]}, None)
        self.measure()
        with self.assertRaisesRegex(ValueError, '环境不同'):
            bench.read_baseline(self.latest, dict(self.env, threads=2))
        with self.assertRaisesRegex(ValueError, '版本'):
            self.latest.write_text(json.dumps(dict(schema=0, environment=self.env)))
            bench.read_baseline(self.latest, self.env)

    def test_previous_explicit_and_zero_baselines(self):
        self.samples['idle_cpu'] = [0, 0]
        first = self.measure()
        self.assertTrue(first['dirty'])
        self.assertIsNone(first['baseline'])
        self.assertEqual(first['metrics']['overview_map']['median'], 4)
        original, = self.latest.parent.glob('*Z-*.json')
        self.samples['overview_map'] = [2]
        later = self.measure()
        self.assertNotIn('change_pct', later['metrics']['idle_cpu'])
        self.assertEqual(later['metrics']['overview_map']['change_pct'], -50)
        self.assertIn('-50.0%', self.latest.with_suffix('.md').read_text())
        self.assertEqual(json.loads(original.read_text()), first)
        os.environ['BENCHMARK_BASELINE'] = str(original)
        self.samples['overview_map'] = [6]
        self.assertEqual(self.measure()['metrics']['overview_map']['change_pct'], 50)
        self.assertEqual(len(list(self.latest.parent.glob('*Z-*.json'))), 3)

    def test_failures_never_replace_last_success(self):
        first = self.measure()
        with self.assertRaisesRegex(RuntimeError, '退出码 1'), redirect_stderr(io.StringIO()):
            self.measure(lambda: 1)
        with self.assertRaisesRegex(ValueError, '构建已变化'):
            self.measure(lambda: self.manifest.write_text('{}') and 0)
        self.assertEqual(json.loads(self.latest.read_text()), first)
        self.assertEqual(len(list(self.latest.parent.glob('*Z-*.json'))), 1)


class Runner(unittest.TestCase):
    def test_complete_suite_ignores_requested_subset(self):
        with patch.dict(os.environ, DESKTOP_TESTS='hub'):
            self.assertEqual([k for k, _ in run.cases('desktop')], ['hub'])
            names = [k for k, _ in run.cases('desktop-all')]
            self.assertEqual(set(names), run.DESKTOP)
            self.assertEqual(len(names), len(set(names)))
            self.assertEqual(names[:len(run.DEFAULT)], run.DEFAULT)

    def test_failure_saves_only_fixture_evidence(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(run, 'REPORTS', Path(tmp)), \
                patch.dict(os.environ, DISPLAY=':0', LAB_OUTPUT='private', LAB_FAILURE_DIR='outside'):
            def fixture(command, *, env, **kwargs):
                self.assertNotIn('DISPLAY', env)
                self.assertNotIn('LAB_OUTPUT', env)
                folder = Path(env['LAB_FAILURE_DIR'])
                self.assertEqual(folder.parent, Path(env['HOME']))
                folder.mkdir()
                (folder/'failure.png').write_bytes(b'fixture')
                (folder/'init.log').write_text('fixture')
                (folder/'link.log').symlink_to(folder/'init.log')
                (folder/'unrelated').write_text('private')
                return run.subprocess.CompletedProcess(command, 1)
            with patch.object(run.subprocess, 'run', side_effect=fixture), redirect_stdout(io.StringIO()):
                code = run.run([run.ROOT/'tests/desktop/run.sh', 'hub'], Path(tmp)/'hub.log')
            self.assertEqual(code, 1)
            dest, = (Path(tmp)/'failures').iterdir()
            self.assertEqual({f.name for f in dest.iterdir()}, {'failure.png', 'init.log'})


if __name__ == '__main__':
    unittest.main()
