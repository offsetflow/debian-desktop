#!/usr/bin/python3 -B
"""React to physical output changes in this X session, never to focus or tag changes."""
import fcntl
import os
from pathlib import Path
import subprocess
import sys
import time

from monitors import configure, snapshot

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"polybar/widgets"))
from instances import panels


def refresh():
    # A changed primary needs different tray/gesture ownership even when the
    # dimensions of the surviving bar stayed the same.
    for pid in list(panels()):
        subprocess.run(["polybar-msg", "-p", pid, "cmd", "quit"], timeout=3,
                       stdout=subprocess.DEVNULL, check=False)
    for _ in range(30):
        if not any(panels()):
            break
        time.sleep(.05)
    # The bar is essential. A slow wallpaper or lock cache must not leave it down.
    subprocess.run([ROOT/"polybar/launch.sh"], check=True, timeout=6)
    state = Path(os.getenv("XDG_STATE_HOME") or Path.home()/".local/state")/"debian-desktop"
    mode = state/"wallpaper-mode"
    try:
        if not mode.exists() or mode.read_text().strip() == "static":
            subprocess.run([ROOT/"wallpapers/set-wallpaper.sh"], timeout=10, check=True)
    except (subprocess.SubprocessError, OSError) as exc:
        print(f"display wallpaper: {exc}", file=sys.stderr, flush=True)
    try:
        subprocess.run([ROOT/"lockscreen/lock.sh", "--prepare"], timeout=6, check=True,
                       stdout=subprocess.DEVNULL)
    except (subprocess.SubprocessError, OSError) as exc:
        print(f"display lock cache: {exc}", file=sys.stderr, flush=True)


def watch(position):
    runtime = Path(os.getenv("XDG_RUNTIME_DIR") or Path.home()/".cache")
    runtime.mkdir(parents=True, exist_ok=True)
    display = os.environ["DISPLAY"].replace("/", "_")
    with (runtime/f"dwm-display-{display}.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        previous = snapshot()
        # xev exits when this X server goes away. No periodic hardware polling.
        cmd = ["stdbuf", "-oL", "xev", "-root", "-event", "randr", "-1"]
        with subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True,
                              env=dict(os.environ, LC_ALL="C")) as source:
            for line in source.stdout:
                if "XRROutputChangeNotifyEvent" not in line:
                    continue
                try:
                    now = snapshot()
                    if now == previous:
                        continue
                    time.sleep(.45)
                    now = snapshot()
                    if not now or now == previous:
                        continue
                    # A mode list can arrive after the cable event. Commit only
                    # a verified layout, so failed changes remain retryable.
                    applied = configure(position)
                    if applied != previous:
                        refresh()
                    previous = applied
                except (subprocess.SubprocessError, OSError, RuntimeError) as exc:
                    print(f"display change: {exc}", file=sys.stderr, flush=True)


if __name__ == "__main__":
    if sys.argv[1:] not in (["right"], ["left"]):
        raise SystemExit("usage: display-events.py left|right")
    watch(sys.argv[1])
