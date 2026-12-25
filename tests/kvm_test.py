"""Synthetic display data. Never start X or read a real panel serial number."""
from contextlib import redirect_stderr
from io import StringIO
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'x11'))
import kvm
import kvm_xserver as server
import monitors


def checksums(b):
    b = bytearray(b)
    for i in (0, 128):
        b[i+127] = -sum(b[i:i+127]) % 256
    return bytes(b)


def original():
    b = bytearray(256)
    b[:12] = kvm.HEADER
    b[54:66] = kvm.ORIGINAL
    b[126] = 1
    b[128:128+len(kvm.CAPS)] = kvm.CAPS
    b[184:202] = bytes(range(18))
    return checksums(b)


MODE = '''  3840x2160 (0x4b2) 594.000MHz +HSync +VSync *current +preferred
        h: width  3840 start 4016 end 4104 total 4400 skew    0 clock 135.00KHz
        v: height 2160 start 2168 end 2178 total 2250           clock  60.00Hz
'''
FALLBACK = MODE.replace('0x4b2', '0x77').replace('594.000', '593.410').replace('60.00Hz', '59.94Hz')


def screen(data, modes=MODE+FALLBACK):
    rows = ''.join('\t\t'+data[i:i+16].hex()+'\n' for i in range(0, len(data), 16))
    return ('DP-2 connected 1920x1080+0+0 (0x22) normal\n'
            'HDMI-0 connected primary 3840x2160+1920+0 (0x4b2) normal\n'
            '\tEDID: \n'+rows+'\tnon-desktop: 0\n'+modes+'DP-1 disconnected\n')


class Profile(unittest.TestCase):
    def test_only_the_measured_capabilities(self):
        data = original()
        p = kvm.profile(data)
        self.assertEqual(kvm.profile(p), p)
        self.assertEqual(p[186:204], data[184:202])
        self.assertEqual(p[54:66].hex(), '08e80030f2705a80b0588a00')
        self.assertEqual(p[179:186].hex(), 'e30f0003e20e61')
        self.assertEqual(p[158], 60)
        for offset in (0, 9, 54, 126, 130, 156, 183, 254):
            changed = bytearray(data)
            changed[offset] ^= 1
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                kvm.profile(checksums(changed))
        for invalid in (b'', p[:128], p+b'0', p[:-1]+bytes([p[-1] ^ 1])):
            with self.assertRaises(ValueError):
                kvm.profile(invalid)

    def test_order_ids_and_reconnect(self):
        for modes in (MODE+FALLBACK, FALLBACK+MODE, MODE):
            text = screen(kvm.profile(original()), modes)
            outputs, rates = monitors.parse_with_rates(text)
            self.assertEqual(rates['HDMI-0'], '60.00')
            self.assertEqual(monitors.layout(outputs, 'right'), [])
            self.assertIn('0x4b2', monitors.layout(outputs, 'left'))
            moved = monitors.parse(text.replace('(0x4b2) 594', '(0x2a) 594'))
            self.assertIn('0x2a', monitors.layout(moved, 'right'))

    def test_no_60_for_other_edid_output_or_similar_timing(self):
        p = kvm.profile(original())
        text = screen(p)
        for invalid in (screen(original()), screen(b''), screen(p[:128]),
                        screen(p[:12]+b'\1'+p[13:]), text.replace('594.000', '533.280'),
                        text.replace('594.000', '593.999'), text.replace('4016', '4017'),
                        text.replace('2178', '2179'), text.replace('60.00Hz', '60.01Hz'),
                        text.replace('+preferred', 'Interlace'), text.replace('+HSync', '-HSync'),
                        text.replace('HDMI-0', 'HDMI-1'), text.replace(MODE, 'DP-1 connected\n'+MODE)):
            with self.subTest(invalid=invalid[-150:]):
                self.assertFalse(kvm.tested_mode(invalid))
        self.assertEqual(monitors.parse(screen(original()))['HDMI-0'].safe, '0x77')
        self.assertIsNone(monitors.layout(monitors.parse(screen(original(), MODE)), 'right'))


class Launcher(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.entry = self.home/'.xserverrc'
        self.edid, self.conf = server.files(self.home)
        self.addCleanup(os.umask, os.umask(0o077))

    @patch.object(server, 'supported', return_value=True)
    def test_install_repeatedly_and_start(self, supported):
        for data in (original(), kvm.profile(original())):
            server.install(self.home, data)
        self.assertEqual(self.entry.resolve(), server.ENTRY)
        self.assertTrue(os.access(self.entry, os.X_OK))
        self.assertEqual(self.edid.read_bytes(), kvm.profile(original()))
        for path in (self.conf, self.edid):
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertIn('DFP-2:'+str(self.edid), self.conf.read_text())
        args = [':0', 'vt1', '-keeptty', '-auth', '/tmp/example']
        with patch.object(Path, 'home', return_value=self.home), patch.object(sys, 'argv', [str(self.entry)]), \
                patch.object(os, 'execv', side_effect=SystemExit) as run, self.assertRaises(SystemExit):
            server.main(args)
        run.assert_called_once_with('/usr/bin/X', ['/usr/bin/X', '-nolisten', 'tcp', *args,
                                                    '-config', str(self.conf)])

    @patch.object(server, 'supported', return_value=True)
    def test_rollback_or_damaged_profile_uses_default(self, supported):
        server.install(self.home, original())
        with redirect_stderr(StringIO()):
            supported.return_value = False
            self.assertEqual(server.options(self.home), [])
            supported.return_value = True
            self.edid.write_bytes(original())
            self.assertEqual(server.options(self.home), [])
            self.edid.write_bytes(kvm.profile(original()))
            self.conf.write_text('foreign configuration')
            self.assertEqual(server.options(self.home), [])
        with self.assertRaises(ValueError):
            server.install(self.home, original())
        self.assertEqual(self.conf.read_text(), 'foreign configuration')

    def test_keep_existing_entry_or_missing_release(self):
        with self.assertRaises(ValueError):
            server.install(self.home, original())
        self.entry.write_text('mine')
        with patch.object(server, 'supported', return_value=True), self.assertRaises(ValueError):
            server.install(self.home, original())
        self.assertEqual(self.entry.read_text(), 'mine')
        self.assertFalse(self.edid.exists())


if __name__ == '__main__':
    unittest.main(verbosity=2)
