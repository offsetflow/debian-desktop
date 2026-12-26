#!/usr/bin/python3 -B
"""Opt-in ~/.xserverrc for the tested R7000. No system Xorg changes."""
import os
from pathlib import Path
import re
import subprocess
import sys

import kvm

ENTRY = Path(__file__).resolve()
DIRECT = 'direct-hdmi'
MARKER = b'direct\n'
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


def installed_x11(home):
    return home/'.local/share/debian-desktop/releases/current/prefix/share/debian-desktop/x11'


def supported(home):
    # A rollback to a release without this entry must also disable CustomEDID.
    return ((installed_x11(home)/ENTRY.name).is_file()
            and Path('/sys/class/dmi/id/product_version').read_text().strip() == 'Lenovo Legion R7000 2020'
            and Path('/sys/bus/pci/devices/0000:01:00.0/driver').resolve().name == 'nvidia')


def files(home):
    directory = home/'.local/share/debian-desktop/kvm'
    if not re.fullmatch(r'/[a-zA-Z0-9_./-]+', str(directory)) or directory.is_symlink():
        raise ValueError('KVM 配置路径无效')
    return directory/'display.bin', directory/'xorg.conf'


def regular(path):
    return not path.is_symlink() and path.is_file()


def valid_profile(edid, config):
    return (regular(edid) and regular(config)
            and kvm.matches(edid.read_bytes(), kvm.CTA60, kvm.CAPS420)
            and config.read_bytes() == XORG.format(edid=edid).encode())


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
            if not regular(path) or path.read_bytes() != raw:
                raise ValueError(f'保留已有的 {path}')
        else:
            with path.open('xb') as stream:
                stream.write(raw)
    if not entry.is_symlink():
        entry.symlink_to(ENTRY)


def select_connection(home, direct):
    entry = home/'.xserverrc'
    if not entry.is_symlink() or entry.resolve() != ENTRY:
        raise ValueError(f'未找到受管的 {entry}，保持原设置')
    if not supported(home) or (direct and not regular(installed_x11(home)/'kvm_follow.py')):
        raise ValueError('请先在 R7000 上启用支持对应接线的 NVIDIA 桌面版本')
    edid, config = files(home)
    directory = config.parent.stat()
    if directory.st_uid != os.getuid() or directory.st_mode & 0o077:
        raise ValueError('请使用仅本人可访问的 KVM 目录')
    if not valid_profile(edid, config):
        raise ValueError('无法确认原有 KVM 配置，保持原设置')

    # Preserve the profile and move only our own marker between the two names.
    active, saved = config.with_name(DIRECT), config.with_name(DIRECT+'.inactive')
    for path in (active, saved):
        if not os.path.lexists(path):
            continue
        info = path.lstat()
        if (not regular(path) or info.st_uid != os.getuid() or info.st_nlink != 1
                or info.st_size != len(MARKER) or path.read_bytes() != MARKER):
            raise ValueError(f'保留已有的 {path}')
    if active.exists() and saved.exists():
        raise ValueError('接线标记冲突，保持原设置')
    source, target = (saved, active) if direct else (active, saved)
    if direct and not active.exists() and not saved.exists():
        # Do not activate a partially written marker if the write fails.
        with saved.open('xb') as stream:
            stream.write(MARKER)
    if source.exists():
        source.rename(target)


def options(home):
    try:
        edid, config = files(home)
        if regular(config.with_name(DIRECT)):
            return []
        if supported(home) and valid_profile(edid, config):
            return ['-config', str(config)]
    except (OSError, ValueError):
        pass
    print('KVM 配置不可用，使用系统 Xorg 配置', file=sys.stderr)
    return []


def main(args):
    home = Path.home()
    if Path(sys.argv[0]).name == '.xserverrc':
        os.execv('/usr/bin/X', ['/usr/bin/X', '-nolisten', 'tcp', *args, *options(home)])
    os.umask(0o077)
    if args in (['--direct'], ['--via-kvm']):
        select_connection(home, args == ['--direct'])
        if args == ['--direct']:
            print('下次 startx 使用 HDMI 直连，原 KVM 配置已保留。')
        else:
            print('下次 startx 使用 KVM 配置，请先恢复原接线。')
        return
    if args[:1] != ['--install'] or len(args) > 2:
        sys.exit('usage: kvm_xserver.py --install [display.bin] | --direct | --via-kvm')
    if len(args) == 2:
        data = Path(args[1]).read_bytes()
    else:
        text = subprocess.check_output(['xrandr', '--current', '--verbose'], text=True,
                                       env=dict(os.environ, LC_ALL='C'), timeout=4)
        data = kvm.edid(kvm.hdmi(text))
    install(home, data)
    if regular(files(home)[1].with_name(DIRECT)):
        print('KVM 配置已保留，当前仍选择 HDMI 直连。')
    else:
        print('下次 startx 使用 KVM 4K 60 Hz。备用启动方式为 startx -- -nolisten tcp')


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
