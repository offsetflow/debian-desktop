#!/usr/bin/python3 -B
"""Link user-level launchers. Leave the installed applications untouched."""
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

home = Path.home()
commands = home / ".local/bin"
native = home / ".local/lib/debian-desktop/native"
applications = home / ".local/share/applications"
handler = Path(__file__).resolve().parents[1] / "x11/app-scale.py"
stamp = "X-DebianDesktop-Scale=true"
sys.path.insert(0, str(handler.parent))
from scale_registry import (APPLICATIONS, EXEC, LOCAL, SYSTEM, SYSTEM_BIN,
                            discover, entry_command, index_path, system_name)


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


def install_jbr_scale(launch):
    # Use only the compiler bundled with a supported IDE. No global JDK needed.
    src = handler.with_name("DwmScale.java")
    jar = launch["AGENT"]
    for name in launch["IDE"]:
        exe = native / name
        if not exe.is_file() or not launch["supported_jbr"](exe):
            continue
        compiler = exe.resolve().parent.parent / "jbr/bin/javac"
        if not os.access(compiler, os.X_OK):
            continue
        with TemporaryDirectory(dir=jar.parent) as tmp:
            subprocess.run([compiler, "-proc:none", "-d", tmp, src], check=True)
            target = Path(tmp) / jar.name
            with ZipFile(target, "w") as output:
                output.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\nPremain-Class: DwmScale\n\n")
                output.write(Path(tmp) / "DwmScale.class", "DwmScale.class")
            target.chmod(0o644)
            target.replace(jar)
        return


def system_app(name, executable=None, bindir=SYSTEM_BIN):
    cmd = commands / name
    if not os.access(bindir / (executable or name), os.X_OK):
        return False
    if os.path.lexists(cmd) and not (cmd.is_symlink() and cmd.readlink() == handler):
        print(f"keeping custom launcher: {cmd}")
        return False
    link(cmd, handler)
    return True


def desktop(src, enabled, bindir=SYSTEM_BIN, detected=()):
    target = applications / src.name
    if not src.is_file():
        return
    raw = src.read_text(errors="replace")
    if "Terminal=true" in raw or "DBusActivatable=true" in raw:
        return
    def replace(match):
        name = system_name(match, bindir)
        if name not in enabled:
            return match[0]
        # xdg-utils 1.2.1 passes quotes to command -v literally. Quote only
        # when the executable path requires it, leaving arguments untouched.
        path = str(commands / name)
        if re.fullmatch(r"[A-Za-z0-9_./+-]+", path):
            return f"Exec={path}"
        return f'Exec="{path}"'
    data = EXEC.sub(replace, raw)
    if data == raw:
        return
    if target.is_symlink() or (target.exists() and stamp not in target.read_text().splitlines()):
        print(f"keeping custom desktop file: {target}")
        return
    # Preserve actions, file/URL placeholders and translations from the vendor.
    fields = stamp + "\n"
    name = entry_command(src, bindir)
    if name in detected and not re.search(r"(?m)^TryExec=", raw):
        # Hide generated entries if the corresponding package is uninstalled.
        fields += f"TryExec={bindir / name}\n"
    data = data.replace("[Desktop Entry]\n", "[Desktop Entry]\n" + fields, 1)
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


def refresh(entries=APPLICATIONS, bindir=SYSTEM_BIN, *, install=False):
    """Register system applications. The login/package path never rebuilds IDEs."""
    detected = discover(entries, bindir)
    for name in list(detected):
        cmd = commands / name
        if ((os.path.lexists(cmd) and not (cmd.is_symlink() and cmd.readlink() == handler))
                or (Path('/usr/local/bin') / name).exists()):
            del detected[name]

    # Publish the lookup before linking any new names. No ELF probes at launch.
    target = index_path()
    data = json.dumps(detected, sort_keys=True, indent=2) + "\n"
    if not target.exists() or target.read_text() != data:
        target.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=target.parent) as tmp:
            new = Path(tmp) / target.name
            new.write_text(data)
            new.replace(target)
    enabled = {name for name in SYSTEM.keys() | detected.keys() if system_app(name, bindir=bindir)}
    system_app("chrome-h1", "google-chrome", bindir)
    for src in sorted(entries.glob("*.desktop")):
        if install or not os.path.lexists(applications / src.name):
            desktop(src, enabled, bindir, detected)
    if install:
        if not (entries / "spotify.desktop").exists():
            desktop(Path("/usr/share/spotify/spotify.desktop"), enabled, bindir)
        extra_entries(enabled)


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--refresh"]):
        raise SystemExit("usage: install-app-scale.py [--refresh]")
    if not os.access(handler, os.X_OK):
        raise SystemExit(f"missing executable {handler}")
    if not sys.argv[1:]:
        for app in LOCAL:
            local_app(app)
        install_jbr_scale(runpy.run_path(str(handler)))
    refresh(install=not sys.argv[1:])
