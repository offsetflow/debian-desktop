#!/usr/bin/python3 -B
"""Link user-level launchers. Leave the installed applications untouched."""
import os
from pathlib import Path
import re
import runpy
from tempfile import TemporaryDirectory

home = Path.home()
commands = home / ".local/bin"
native = home / ".local/lib/debian-desktop/native"
applications = home / ".local/share/applications"
handler = Path(__file__).resolve().parents[1] / "x11/app-scale.py"
stamp = "X-DebianDesktop-Scale=true"


def link(dest, target):
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_symlink() and dest.readlink() == target:
        return
    with TemporaryDirectory(dir=dest.parent) as tmp:
        new = Path(tmp) / dest.name
        new.symlink_to(target)
        new.replace(dest)


def local_app(name):
    cmd = commands / name
    original = native / name
    if not cmd.is_symlink():
        return
    if cmd.readlink() != handler:
        binary = cmd.resolve(strict=True)
        if binary.name != name:
            return
        if name == "MemoryAnalyzer":
            if not binary.with_suffix(".ini").is_file():
                return
        elif not (binary.parent.parent / "product-info.json").is_file():
            return
        if original.exists() and not original.is_symlink():
            raise RuntimeError(f"conflict: {original}")
        link(original, binary)
    if original.is_file() and os.access(original, os.X_OK):
        link(cmd, handler)


def system_app(name):
    cmd = commands / name
    if not os.access("/usr/bin/" + name, os.X_OK):
        return False
    if os.path.lexists(cmd) and not (cmd.is_symlink() and cmd.readlink() == handler):
        print(f"keeping custom launcher: {cmd}")
        return False
    link(cmd, handler)
    return True


def desktop(src, enabled):
    target = applications / src.name
    if not src.is_file():
        return
    raw = src.read_text(errors="replace")
    if "Terminal=true" in raw or "DBusActivatable=true" in raw:
        return
    def replace(match):
        exe = Path(match[1])
        if exe.name not in enabled:
            return match[0]
        if exe.is_absolute() and exe.resolve() != (Path("/usr/bin") / exe.name).resolve():
            return match[0]
        return f'Exec="{commands / exe.name}"'
    data = re.sub(r'(?m)^Exec=([^\s"\x27]+)', replace, raw)
    if data == raw:
        return
    if target.is_symlink() or (target.exists() and stamp not in target.read_text().splitlines()):
        print(f"keeping custom desktop file: {target}")
        return
    # Preserve actions, file/URL placeholders and translations from the vendor.
    data = data.replace("[Desktop Entry]\n", "[Desktop Entry]\n" + stamp + "\n", 1)
    # LocalSend supplies its package release here, but the desktop field is
    # reserved for the freedesktop entry format. Omit it in our generated copy.
    if src.name == "localsend_app.desktop":
        data = re.sub(r"(?m)^Version=[^\n]*\n", "", data)
    if target.exists() and target.read_text() == data:
        return
    applications.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=applications) as tmp:
        new = Path(tmp) / target.name
        new.write_text(data)
        new.chmod(0o644)
        new.replace(target)


def extra_entries(enabled):
    # Only the existing FlClash vendor command is redirected. Preserve all
    # flags and permissions. Never create a new login or URL registration.
    if "FlClash" in enabled:
        for target in (home/".config/autostart/FlClash.desktop",
                       applications/"flclash-url-handler.desktop"):
            if target.is_symlink() or not target.is_file():
                continue
            data = target.read_text()
            updated = re.sub(r'(?m)^Exec=(?:"/opt/FlClash/FlClash"|/opt/FlClash/FlClash)(?=\s|$)',
                             f'Exec="{commands}/FlClash"', data)
            if updated != data:
                with TemporaryDirectory(dir=target.parent) as tmp:
                    new = Path(tmp) / target.name
                    new.write_text(updated)
                    new.chmod(target.stat().st_mode & 0o777)
                    new.replace(target)
    # Opening a folder through FileManager1 may bypass the desktop entry.
    unit = Path("/usr/lib/systemd/user/thunar.service")
    if "Thunar" in enabled and unit.is_file() and "ExecStart=/usr/bin/Thunar --daemon" in unit.read_text():
        dest = home/".config/systemd/user/thunar.service.d/50-desktop-scale.conf"
        if not os.path.lexists(dest):
            link(dest, handler.with_name("thunar-scale.conf"))


if __name__ == "__main__":
    if not os.access(handler, os.X_OK):
        raise SystemExit(f"missing executable {handler}")
    for app in ("clion", "idea", "MemoryAnalyzer"):
        local_app(app)
    registry = runpy.run_path(str(handler))["SYSTEM_APPS"]
    enabled = {name for name in sorted(registry) if system_app(name)}
    system = Path("/usr/share/applications")
    for src in sorted(system.glob("*.desktop")):
        desktop(src, enabled)
    if not (system / "spotify.desktop").exists():
        desktop(Path("/usr/share/spotify/spotify.desktop"), enabled)
    extra_entries(enabled)
