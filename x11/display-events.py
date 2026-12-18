#!/usr/bin/python3 -B
"""React to physical output changes in this X session, never to focus or tag changes."""
import fcntl
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]


def connected():
    output = subprocess.check_output(["xrandr", "--current"], text=True, timeout=4)
    return {fields[0] for line in output.splitlines()
            if len(fields := line.split()) > 1 and fields[1] == "connected"}


def panels():
    # Restrict IPC to this repository's Polybar instances on our X server.
    config = "--config=" + str(ROOT / "polybar/config.ini")
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            if proc.stat().st_uid != os.getuid() or (proc/"comm").read_text().strip() != "polybar":
                continue
            if (proc/"exe").resolve() != Path("/usr/bin/polybar"):
                continue
            args = (proc/"cmdline").read_bytes().split(b"\0")
            if os.fsencode(config) not in args or b"main" not in args:
                continue
            env = (proc/"environ").read_bytes().split(b"\0")
            if os.fsencode("DISPLAY=" + os.environ["DISPLAY"]) in env:
                yield proc.name
        except OSError:
            continue


def refresh(position):
    subprocess.run([ROOT/"x11/setup-monitors.sh", position], check=True, timeout=15)
    # A changed primary needs different tray/gesture ownership even when the
    # dimensions of the surviving bar stayed the same.
    for pid in list(panels()):
        subprocess.run(["polybar-msg", "-p", pid, "cmd", "quit"], timeout=3,
                       stdout=subprocess.DEVNULL, check=False)
    for _ in range(30):
        if not any(panels()):
            break
        time.sleep(.05)
    state = Path(os.getenv("XDG_STATE_HOME") or Path.home()/".local/state")/"debian-desktop"
    mode = state/"wallpaper-mode"
    if not mode.exists() or mode.read_text().strip() == "static":
        subprocess.run([ROOT/"wallpapers/set-wallpaper.sh"], check=False, timeout=10)
    subprocess.run([ROOT/"polybar/launch.sh"], check=True, timeout=6)
    subprocess.run([ROOT/"lockscreen/lock.sh", "--prepare"], timeout=6, check=False,
                   stdout=subprocess.DEVNULL)


def watch(position):
    runtime = Path(os.getenv("XDG_RUNTIME_DIR") or Path.home()/".cache")
    runtime.mkdir(parents=True, exist_ok=True)
    display = os.environ["DISPLAY"].replace("/", "_")
    with (runtime/f"dwm-display-{display}.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        previous = connected()
        # xev exits when this X server goes away. No periodic hardware polling.
        cmd = ["stdbuf", "-oL", "xev", "-root", "-event", "randr", "-1"]
        with subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True,
                              env=dict(os.environ, LC_ALL="C")) as source:
            for line in source.stdout:
                if "XRROutputChangeNotifyEvent" not in line:
                    continue
                try:
                    now = connected()
                    if now == previous:
                        continue
                    time.sleep(.45)
                    now = connected()
                    if not now or now == previous:
                        continue
                    previous = now
                    refresh(position)
                except (subprocess.SubprocessError, OSError) as exc:
                    print(f"display change: {exc}", file=sys.stderr, flush=True)


if __name__ == "__main__":
    if sys.argv[1:] not in (["right"], ["left"]):
        raise SystemExit("usage: display-events.py left|right")
    watch(sys.argv[1])
