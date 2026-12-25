#!/usr/bin/python3 -B
"""Opt-in ~/.xserverrc for the tested R7000. No system Xorg changes."""
import os
from pathlib import Path
import re
import subprocess
import sys

import kvm

ENTRY = Path(__file__).resolve()
XORG = '''Section "Device"
    Identifier "KVM"
    Driver "nvidia"
    BusID "PCI:1:0:0"
    Option "CustomEDID" "DFP-2:{edid}"
    Option "MetaModes" "DP-2: nvidia-auto-select +0+0, HDMI-0: NULL"
EndSection
Section "Screen"
    Identifier "R7000"
    Device "KVM"
    DefaultDepth 24
EndSection
'''


def supported(home):
    # A rollback to a release without this entry must also disable CustomEDID.
    current = home/'.local/share/debian-desktop/releases/current'
    return ((current/'prefix/share/debian-desktop/x11'/ENTRY.name).is_file()
            and Path('/sys/class/dmi/id/product_version').read_text().strip() == 'Lenovo Legion R7000 2020'
            and Path('/sys/bus/pci/devices/0000:01:00.0/driver').resolve().name == 'nvidia')


def files(home):
    directory = home/'.local/share/debian-desktop/kvm'
    if not re.fullmatch(r'/[a-zA-Z0-9_./-]+', str(directory)) or directory.is_symlink():
        raise ValueError('KVM 配置路径无效')
    return directory/'display.bin', directory/'xorg.conf'


def install(home, data):
    entry = home/'.xserverrc'
    if os.path.lexists(entry) and not (entry.is_symlink() and entry.resolve() == ENTRY):
        raise ValueError(f'保留已有的 {entry}')
    if not supported(home):
        raise ValueError('请先在 R7000 上启用支持 KVM 的 NVIDIA 桌面版本')
    edid, config = files(home)
    contents = [(edid, kvm.profile(data)), (config, XORG.format(edid=edid).encode())]
    edid.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if edid.parent.stat().st_mode & 0o077:
        raise ValueError('请使用仅本人可访问的 KVM 目录')
    for path, raw in contents:
        if os.path.lexists(path):
            if path.is_symlink() or not path.is_file() or path.read_bytes() != raw:
                raise ValueError(f'保留已有的 {path}')
        else:
            with path.open('xb') as stream:
                stream.write(raw)
    if not entry.is_symlink():
        entry.symlink_to(ENTRY)


def options(home):
    try:
        if supported(home):
            edid, config = files(home)
            if (not edid.is_symlink() and not config.is_symlink()
                    and kvm.matches(edid.read_bytes(), kvm.CTA60, kvm.CAPS420)
                    and config.read_bytes() == XORG.format(edid=edid).encode()):
                return ['-config', str(config)]
    except (OSError, ValueError):
        pass
    print('KVM 配置不可用，使用系统 Xorg 配置', file=sys.stderr)
    return []


def main(args):
    home = Path.home()
    if Path(sys.argv[0]).name == '.xserverrc':
        os.execv('/usr/bin/X', ['/usr/bin/X', '-nolisten', 'tcp', *args, *options(home)])
    if args[:1] != ['--install'] or len(args) > 2:
        sys.exit('usage: kvm_xserver.py --install [display.bin]')
    os.umask(0o077)
    if len(args) == 2:
        data = Path(args[1]).read_bytes()
    else:
        text = subprocess.check_output(['xrandr', '--current', '--verbose'], text=True,
                                       env=dict(os.environ, LC_ALL='C'), timeout=4)
        data = kvm.edid(kvm.hdmi(text))
    install(home, data)
    print('下次 startx 使用 KVM 4K 60 Hz。备用启动方式为 startx -- -nolisten tcp')


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
