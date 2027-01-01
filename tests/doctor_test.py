"""Read-only diagnostics with private files, process records and X11 replies."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
import doctor
from doctor import Process, Report, release, wallpapers, x11

DUAL = """DP-2 connected 1920x1080+0+0 (0x11) normal
  1920x1080 (0x11) *current
        v: height 1080 clock 60.00Hz
HDMI-0 connected primary 3840x2160+1920+0 (0x22) normal
  3840x2160 (0x21) +preferred
        v: height 2160 clock 60.00Hz
  3840x2160 (0x22) *current
        v: height 2160 clock 59.94Hz
"""


class Doctor(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.local = self.home/'.local'
        self.wm = Process(3, 2, 400, 'dwm', self.local/'bin/dwm', ':0')
        for change in (patch.dict(os.environ, HOME=temp.name, XDG_STATE_HOME='', XDG_DATA_HOME=''),
                       patch.object(doctor, 'LOCAL', self.local),
                       patch.object(release, 'STORE', self.local/'share/debian-desktop/releases')):
            change.start()
            self.addCleanup(change.stop)

    def test_headless_and_damaged_version(self):
        with patch.object(doctor, 'processes', return_value=[]), \
                patch.object(doctor, 'installation', return_value=('OK', 'ready')), \
                patch.object(doctor, 'proxy', return_value=('WARN', 'offline')), \
                patch.object(doctor, 'query') as read, patch.object(sys, 'argv', ['doctor', '--json']):
            result = io.StringIO()
            with contextlib.redirect_stdout(result):
                self.assertEqual(doctor.main(), 0)
            report = json.loads(result.getvalue())
            self.assertEqual(report['session']['status'], 'SKIP')
            self.assertEqual(report['proxy']['status'], 'WARN')
            self.assertEqual(report['gallery']['status'], 'SKIP')
            self.assertEqual(list(self.home.iterdir()), [])
            release.STORE.mkdir(parents=True)
            link = release.STORE/'current'
            link.symlink_to('a'*12+'-'+'b'*16)
            with contextlib.redirect_stdout(io.StringIO()) as result:
                self.assertEqual(doctor.main(), 1)
            self.assertEqual(json.loads(result.getvalue())['version']['status'], 'FAIL')
            self.assertTrue(link.is_symlink())
            read.assert_not_called()

    def test_process_filter_and_local_session_only(self):
        p = self.home/'3'
        p.mkdir()
        (p/'comm').write_text('dwm\n')
        (p/'exe').symlink_to(self.wm.exe)
        (p/'stat').write_text('3 (name ) space) S 2 '+ '0 '*17+'400')
        (p/'environ').write_bytes(b'DISPLAY=:0\0SECRET=private\0XAUTHORITY=/tmp/authority\0')
        wm, = doctor.processes(self.home)
        self.assertEqual((wm.start, wm.parent, wm.authority), (400, 2, '/tmp/authority'))
        self.assertNotIn('private', str(wm))
        other = Process(9, 1, 100, 'dwm', wm.exe, ':1')
        self.assertIs(doctor.session([wm], None), wm)
        self.assertIsNone(doctor.session([wm, other], None))
        self.assertIs(doctor.session([wm, other], ':0.0'), wm)
        self.assertIsNone(doctor.session([wm], 'localhost:10.0'))
        (p/'environ').write_bytes(b'DISPLAY=host:1\0')
        self.assertIsNone(doctor.session(list(doctor.processes(self.home)), None))

    def test_timeout_and_unrelated_display(self):
        report = Report()
        other = Process(4, 1, 500, 'lumen-dwm-compo', self.local/'bin/lumen-dwm-compositor', ':1')
        with patch.object(doctor, 'query', side_effect=subprocess.TimeoutExpired('private', 2)):
            report.desktop([self.wm, other], None)
        self.assertEqual(report['lumen']['status'], 'WARN')
        self.assertEqual(report['dwm']['status'], 'WARN')
        self.assertNotIn('private', str(report))

    def test_status_uses_source_not_just_commit_and_never_calls_x11(self):
        name = 'a'*12 + '-' + 'b'*16
        manifest = dict(commit='a'*40, dirty=True, source_sha256='1'*64)
        with patch.object(release, 'selected', return_value=name), \
                patch.object(release, 'verified'), patch.object(release, 'metadata', return_value=manifest), \
                patch.object(doctor.build, 'git', side_effect=[b'a'*40, b'', b'c'*40, b'']), \
                patch.object(doctor.build, 'source', side_effect=['2'*64, '1'*64]), \
                patch.object(release, 'reusable', side_effect=[None, b'validated']), \
                patch.object(doctor, 'processes', return_value=[self.wm]), \
                patch.object(doctor, 'query') as read, patch.dict(os.environ, DISPLAY=':0'):
            for same in (False, True):
                status = Report()
                status.collect(brief=True)
                self.assertEqual(status['version']['matches_repo'], same)
                self.assertEqual(status['verification']['reusable'], same)
                self.assertIn('下次登录将切换', status['session']['detail'])
                self.assertNotIn('install', status)
                self.assertNotIn('gallery', status)
            read.assert_not_called()

    def test_reloaded_components_are_not_reported_as_missing(self):
        name = 'a'*12 + '-' + 'b'*16
        prefix = release.STORE/name/'prefix'
        lumen = Process(4, 1, 500, 'lumen-dwm-compo', prefix/'bin/lumen-dwm-compositor', ':0.0')
        watcher = Process(5, 1, 500, 'desktop-randr', prefix/doctor.build.LIB/'desktop-randr', ':0')
        other = Process(6, 1, 500, 'desktop-randr', watcher.exe, ':1')
        bars = [Process(i, 1, 500, 'polybar', Path('/usr/bin/polybar'), ':0',
                        config=prefix/doctor.BAR_CONFIG) for i in (7, 8)]
        report = Report()
        with patch.object(release, 'verified', return_value=prefix) as verify:
            report.desktop([self.wm, lumen, watcher, other, *bars], None, brief=True)
            verify.assert_called_once_with(name)
        for key, pids in [('lumen', [4]), ('bars', [7, 8]), ('watcher', [5])]:
            self.assertEqual(report[key]['versions'], {name: pids})
            self.assertIn('与 dwm 版本不同', report[key]['detail'])
        with patch.object(release, 'verified', side_effect=ValueError('sensitive')):
            report = Report()
            report.desktop([self.wm, lumen, other, *bars], None, brief=True)
        self.assertEqual(report['lumen']['unverified_pids'], [4])
        self.assertIn('未检测到', report['watcher']['detail'])
        self.assertNotIn('sensitive', str(report))
        self.assertNotIn(str(self.home), str(report))

    def test_only_watch_mode_and_real_bar_config(self):
        for pid, name, args in [(4, 'desktop-randr', ['--outputs']),
                                (5, 'desktop-randr', ['--watch', 'handler']),
                                (6, 'polybar', ['--config='+str(ROOT/'polybar/config.ini'), 'main'])]:
            p = self.home/str(pid)
            p.mkdir()
            (p/'exe').symlink_to(Path('/usr/bin')/name)
            (p/'comm').write_text(name)
            (p/'stat').write_text(f'{pid} ({name}) S 1 '+ '0 '*17+'400')
            (p/'cmdline').write_bytes(b'\0'.join(map(os.fsencode, [name, *args])) + b'\0')
            (p/'environ').write_bytes(b'DISPLAY=:0\0OTHER=private\0')
        procs = {p.pid: p for p in doctor.processes(self.home)}
        self.assertEqual(set(procs), {5, 6})
        self.assertEqual(doctor.owner(procs[6].config, doctor.BAR_CONFIG), release.CHECKOUT)
        self.assertNotIn('private', str(procs))
        with self.assertRaises(ValueError):
            doctor.owner(self.home/'unrelated/polybar/config.ini', doctor.BAR_CONFIG)

    def test_startup_ignores_reloaded_bars(self):
        procs = [Process(1, 0, 100, 'startx', Path('/bin/sh')),
                 Process(2, 1, 110, 'xinit', Path('/usr/bin/xinit'))]
        watcher = Process(4, 3, 540, 'desktop-randr', Path('watcher'))
        bar = Process(5, 1, 562, 'polybar', Path('panel'))
        with patch.object(os, 'sysconf', return_value=100):
            self.assertIn('4.62', doctor.startup(procs, self.wm, [bar], [watcher])[1])
            bar.start += 6000
            self.assertEqual(doctor.startup(procs, self.wm, [bar], [watcher])[0], 'SKIP')
            self.assertEqual(doctor.startup([], self.wm, [bar], [watcher])[0], 'SKIP')

    def test_panels_require_a_live_primary_widget(self):
        outputs = list(x11.monitors.parse(DUAL).values())
        bars = [Process(pid, 1, 100, 'polybar', Path('/usr/bin/polybar'), ':0') for pid in (10, 11)]
        widget = self.home/'12'
        widget.mkdir()
        (widget/'exe').symlink_to(Path('/usr/bin/python3').resolve())
        files = {
            'stat': b'12 (python3) S 11',
            'cmdline': b'/usr/bin/python3\0-B\0'+os.fsencode(ROOT/'polybar/widgets/details.py')+b'\0',
            'environ': b'DISPLAY=:0\0MONITOR=HDMI-0\0',
        }
        for name, value in files.items():
            (widget/name).write_bytes(value)

        def check(pid='12'):
            read = Mock(side_effect=['_NET_WM_PID(CARDINAL) = 10\n_DWM_LUMEN_DETAILS:  not found.',
                                     '_NET_WM_PID(CARDINAL) = 11\n_DWM_LUMEN_DETAILS(CARDINAL) = '+pid])
            return x11.panels(read, outputs, bars, proc=self.home)[0]

        self.assertEqual(check(), 'OK')
        # A reloaded primary bar can belong to another verified version.
        bars[1].config = self.local/'other/polybar/config.ini'
        self.assertEqual(check(), 'WARN')
        (widget/'cmdline').write_bytes(files['cmdline'].replace(os.fsencode(ROOT),
                                                                os.fsencode(self.local/'other')))
        self.assertEqual(check(), 'OK')
        bars[1].config = None
        (widget/'cmdline').write_bytes(files['cmdline'])
        for pid in ('', '0', '-1', '4294967295', '12, 13', '13'):
            with self.subTest(pid=pid):
                self.assertEqual(check(pid), 'WARN')
        for name, invalid in (
                ('stat', b'12 (python3) Z 11'),
                ('stat', b'12 (python3) T 11'),
                ('stat', b'12 (python3) S 10'),
                ('cmdline', b'/usr/bin/python3\0-B\0/other/polybar/widgets/details.py\0'),
                ('environ', b'DISPLAY=:1\0MONITOR=HDMI-0\0'),
                ('environ', b'DISPLAY=:0\0MONITOR=DP-2\0')):
            with self.subTest(name=name, invalid=invalid):
                (widget/name).write_bytes(invalid)
                self.assertEqual(check(), 'WARN')
                (widget/name).write_bytes(files[name])
        with patch.object(os, 'getuid', return_value=widget.stat().st_uid+1):
            self.assertEqual(check(), 'WARN')
        # Polybar falls back to a single bar when RandR has no explicit primary.
        outputs[1].primary = False
        self.assertEqual(check(), 'OK')
        self.assertEqual(check('0'), 'WARN')

    def test_proxy_is_loopback_listener_only(self):
        table = self.home/'tcp'
        for address, state, expected in [('0100007F', '0A', 'OK'), ('00000000', '0A', 'OK'),
                                         ('0100007F', '01', 'WARN'), ('0200007F', '0A', 'WARN')]:
            table.write_text(f'header\n0: {address}:1ED2 00000000:0000 {state}\n')
            self.assertEqual(doctor.proxy(table)[0], expected)

    def test_wallpapers_never_repair_or_disclose_private_selection(self):
        state = self.local/'state/debian-desktop'
        state.mkdir(parents=True)
        (state/'wallpaper').write_text(str(self.home/'private.png'))
        result = doctor.wallpaper()
        self.assertEqual(result[0], 'WARN')
        self.assertNotIn('private', result[1])
        folder = wallpapers.gallery_dir()
        folder.mkdir(parents=True)
        path = folder/'a.png'
        path.write_bytes(b'custom')
        with patch.object(wallpapers, 'catalog', return_value={'a.png': hashlib.sha256(b'a').hexdigest()}):
            self.assertEqual(doctor.gallery()[0], 'WARN')
            self.assertEqual(path.read_bytes(), b'custom')
            path.write_bytes(b'a')
            self.assertEqual(doctor.gallery()[0], 'OK')

    def test_live_wallpaper_uses_personal_video_when_present(self):
        state = self.local/'state/debian-desktop'
        state.mkdir(parents=True)
        (state/'wallpaper-mode').write_text('live\n')
        choice = state/'live-wallpaper'
        folder = wallpapers.gallery_dir()
        folder.mkdir(parents=True)
        (folder/'city-4k.mp4').write_bytes(b'video')
        choice.write_text('new-york-night\ncity-4k\n')
        self.assertEqual(doctor.wallpaper()[0], 'OK')
        choice.write_text('new-york-night\n')
        self.assertEqual(doctor.wallpaper()[0], 'WARN')
        (folder.parent/'outside.mp4').write_bytes(b'video')
        choice.write_text('new-york-night\n../outside\n')
        self.assertEqual(doctor.wallpaper()[0], 'WARN')

    def test_refresh_scaling_and_read_only_gamma(self):
        outputs, rates = x11.monitors.parse_with_rates(DUAL)
        active = list(outputs.values())
        self.assertEqual(outputs, x11.monitors.parse(DUAL.replace('60.00Hz', '59.95Hz')))
        status, desc = x11.displays(outputs, rates)
        self.assertEqual(status, 'OK')
        self.assertIn('59.94 Hz', desc)
        self.assertIn('60.00 Hz', desc)
        wrong = x11.monitors.parse_with_rates(DUAL.replace('(0x22) normal', '(0x21) normal'))
        self.assertEqual(x11.displays(*wrong)[0], 'WARN')
        read = Mock(return_value='1\t3840\t2160\tHDMI-0\n0\t1920\t1080\tDP-2\n')
        self.assertEqual(x11.scaling(read, self.local, active), ('OK', 'DP-2 1× / HDMI-0 2×'))
        read.return_value = '1\t1920\t1080\tDP-2\n'
        self.assertEqual(x11.scaling(read, self.local, active)[0], 'WARN')
        read = Mock(return_value='☀ 100%\n')
        self.assertEqual(x11.calibration(read, self.local, active)[0], 'OK')
        read.assert_called_once_with(self.local/'hdmi-levels', 'get')
        read.side_effect = subprocess.CalledProcessError(3, 'get')
        self.assertEqual(x11.calibration(read, self.local, active)[0], 'SKIP')

    def test_chrome_wrong_size_floating_split_and_hidden(self):
        screens = list(x11.monitors.parse(DUAL).values())
        root = '_NET_CLIENT_LIST(WINDOW): window id # 0x1'
        props = ('WM_CLASS(STRING) = "app", "Google-chrome"\n'
                 '_DWM_LUMEN_V1(CARDINAL) = 1, 0, 1920, 60, 3840, 2100, 0\n')
        info = ('private title\nAbsolute upper-left X: 1920\nAbsolute upper-left Y: 60\n'
                'Width: 1920\nHeight: 1040\nBorder width: 0\n')
        status, detail = x11.chrome(Mock(side_effect=[props, info]), root, screens)
        self.assertEqual(status, 'WARN')
        self.assertIn('1920×1040', detail)
        self.assertIn('3840×2100', detail)
        self.assertNotIn('private', detail)
        for flags in ('4, 0', '1, 1'):
            read = Mock(return_value=props.replace('1, 0', flags))
            self.assertEqual(x11.chrome(read, root, screens)[0], 'SKIP')
        self.assertEqual(x11.chrome(Mock(return_value=props), root+', 0x2', screens)[0], 'SKIP')


if __name__ == '__main__':
    unittest.main()
