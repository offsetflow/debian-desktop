#!/usr/bin/python3 -B
"""Honor just the user's FlClash autostart entry in a bare startx session."""
import fcntl
import os
from pathlib import Path
import shutil
import subprocess
import time

from gi.repository import Gio, GLib


def already_running():
    display = os.fsencode("DISPLAY=" + os.environ["DISPLAY"])
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            if proc.stat().st_uid != os.getuid() or (proc / "exe").readlink().name != "FlClash":
                continue
            if display in (proc / "environ").read_bytes().split(b"\0"):
                return True
        except OSError:
            continue
    return False


def main():
    home = Path.home()
    config = Path(os.getenv("XDG_CONFIG_HOME") or home / ".config")
    path = config / "autostart/FlClash.desktop"
    if not os.getenv("DISPLAY") or not path.is_file():
        return
    try:
        entry = Gio.DesktopAppInfo.new_from_filename(str(path))
    except (TypeError, GLib.Error):
        return
    if not entry or entry.get_is_hidden() or not entry.get_show_in("dwm"):
        return
    enabled = "X-GNOME-Autostart-enabled"
    if entry.has_key(enabled) and not entry.get_boolean(enabled):
        return

    # FlClash may recreate its entry with a vendor path. Keep the user's
    # switches and prefer the same scaled launcher used by dmenu.
    _, argv = GLib.shell_parse_argv(entry.get_commandline())
    if not argv or Path(argv[0]).name != "FlClash":
        return
    launcher = shutil.which("FlClash") or shutil.which(argv[0])
    if not launcher:
        return

    runtime = Path(os.getenv("XDG_RUNTIME_DIR") or home / ".cache")
    runtime.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (runtime / "dwm-flclash.lock").open("a") as lock:
        try:
            # A process lock survives exec, but a forked core cannot keep it
            # after the client exits and block the next X11 login.
            fcntl.lockf(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        # Let the WM register its panel first. A missing panel must never
        # prevent the proxy from starting or block the foreground X session.
        for _ in range(30):
            try:
                tree = subprocess.run(["xwininfo", "-root", "-tree"], timeout=1,
                                      stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            except (OSError, subprocess.TimeoutExpired):
                break
            if b"polybar-main_" in tree.stdout:
                break
            time.sleep(.1)
        if already_running():
            return
        os.set_inheritable(lock.fileno(), True)
        os.execv(launcher, [launcher, *argv[1:]])


if __name__ == "__main__":
    main()
