"""Run the login entry against a private xrandr. No access to a real X server."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
STUB = r'''#!/bin/sh
set -eu
case "$1" in
    --query|--current)
        n=$(cat reads)
        echo $((n+1)) >reads
        if [ -f "$n" ]; then cat "$n"; else cat last; fi ;;
    *)
        echo "$*" >> actions
        if [ -f fail ]; then mv fail failed; exit 1; fi ;;
esac
'''


def panel(name='DP-2', width=1920, x=0, primary=False):
    return f"{name} connected {'primary ' if primary else ''}{width}x1080+{x}+0 (0x11) normal\n"


def hdmi(x=1920, active=None, safe='0x1c0', primary=True):
    geo = f"3840x2160+{x}+0 ({active}) " if active else ""
    text = f"HDMI-0 connected {'primary ' if primary else ''}{geo}normal\n"
    for xid, hz in [('0x1bf', '60.00'), (safe, '59.94'), ('0x1c1', '50.00')]:
        if xid:
            text += f"  3840x2160 ({xid}) 593.410MHz +HSync +VSync"
            text += " +preferred" if hz == '60.00' else ""
            text += " *current\n" if active == xid else "\n"
            text += "        h: width 3840 clock 134.87KHz\n"
            text += f"        v: height 2160 clock  {hz}Hz\n"
    return text + "  1920x1080 (0x1c6) 148.350MHz\n        v: height 1080 clock 59.94Hz\n"


class Setup(unittest.TestCase):
    def setup_layout(self, *snapshots, side="right", fail=False, valid=True):
        with tempfile.TemporaryDirectory() as tmp:
            here = Path(tmp)
            for i, snap in enumerate(snapshots):
                (here/str(i)).write_text(snap)
            (here/'last').write_text(snapshots[-1])
            (here/'reads').write_text('0')
            (here/'actions').touch()
            if fail:
                (here/'fail').touch()
            (here/'xrandr').write_text(STUB)
            (here/'xrandr').chmod(0o755)
            p = subprocess.run([ROOT/'x11/setup-monitors.sh', side], cwd=tmp,
                               env=dict(PATH=tmp+':/usr/bin:/bin', HOME=tmp, DISPLAY=':invalid'),
                               capture_output=True, text=True, timeout=10)
            self.assertEqual(p.returncode == 0, valid, p.stderr)
            self.assertLessEqual(int((here/'reads').read_text()), 12)
            actions = (here/'actions').read_text().splitlines()
            for a in actions:
                self.assertFalse(a.startswith('--auto'), a)
                if '--output HDMI-0' in a:
                    opts = a.split('--output HDMI-0')[1].split('--output')[0]
                    self.assertNotIn('--auto',opts)
                    self.assertNotIn('0x1bf',opts)
                    self.assertNotIn('60.00',opts)
            return actions

    def test_already_correct_and_reversed(self):
        self.assertEqual(self.setup_layout(hdmi(active='0x1c0')+panel()), [])
        self.assertEqual(self.setup_layout(hdmi(0,'0x1c0')+panel(x=3840), side='left'), [])
        self.assertEqual(self.setup_layout(panel(primary=True)), [])

    def test_login_and_hotplug(self):
        for side,x,y in [('left',0,3840), ('right',1920,0)]:
            with self.subTest(side=side):
                calls = self.setup_layout(hdmi(active='0x1bf')+panel(),
                                          hdmi(x,'0x1c0')+panel(x=y), side=side)
                self.assertEqual(calls, [f'--output HDMI-0 --primary --mode 0x1c0 --{side}-of DP-2 --output DP-2 --auto'])

    def test_modes_late_then_available(self):
        calls = self.setup_layout("HDMI-0 connected\n"+panel(), hdmi(safe='0x999')+panel(),
                                  hdmi(active='0x999',safe='0x999')+panel())
        self.assertEqual(len(calls),1)
        self.assertIn('--mode 0x999',calls[0])

    def test_never_selects_another_timing(self):
        for unavailable in ['HDMI-0 connected\n', hdmi(safe=None)]:
            with self.subTest(unavailable=unavailable):
                self.assertEqual(self.setup_layout(unavailable+panel(primary=True)), [])
        bad = hdmi(active='0x1bf',safe=None)+panel(x=3840)
        calls = self.setup_layout(bad,bad,bad,bad,'HDMI-0 connected\n'+panel(primary=True))
        self.assertEqual(calls, ['--output DP-2 --primary --auto --pos 0x0 --output HDMI-0 --off'])

    def test_failed_apply_and_wrong_readback(self):
        start = hdmi()+panel()
        end = hdmi(active='0x1c0')+panel()
        self.assertEqual(len(self.setup_layout(start,start,end,fail=True)),2)
        self.assertEqual(len(self.setup_layout(start,start,start,end)),2)
        self.setup_layout(start,valid=False)

    def test_disconnected_crtc_and_other_laptops(self):
        ghost = 'HDMI-0 disconnected 3840x2160+1920+0 (0x1c0) normal\n'
        self.assertEqual(self.setup_layout(ghost+panel(primary=True), panel(primary=True)),
                         ['--output DP-2 --primary --auto --pos 0x0 --output HDMI-0 --off'])
        for output in ('DP-2', 'eDP-1'):
            with self.subTest(output=output):
                laptop = panel(output, 2560)
                calls = self.setup_layout(laptop+panel('HDMI-0'),
                                          laptop+panel('HDMI-0',1920,2560,True))
                self.assertEqual(calls, [f'--output HDMI-0 --primary --mode 0x11 --right-of {output} --output {output} --auto'])

    def test_generic_and_unplug(self):
        a = panel('eDP-1',2560)
        for name in ('DP-1','HDMI-1'):
            for side in ('left','right'):
                b = panel(name,1920,2560 if side=='right' else 0,True)
                done = b + panel('eDP-1',2560,1920 if side=='left' else 0)
                calls = self.setup_layout(a+name+' connected\n',done,side=side)
                self.assertEqual(calls, [f'--output {name} --primary --auto --{side}-of eDP-1 --output eDP-1 --auto'])
        self.assertEqual(self.setup_layout(panel(x=3840),panel(primary=True)),
                         ['--output DP-2 --primary --auto --pos 0x0'])
        self.setup_layout(a,side='top',valid=False)


if __name__ == '__main__':
    unittest.main(verbosity=2)
