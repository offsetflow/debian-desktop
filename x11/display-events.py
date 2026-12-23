#!/usr/bin/python3 -B
"""React to physical output changes in this X session, never to focus or tag changes."""
import fcntl
import json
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


def signature(outputs):
    return json.dumps({name: vars(output) for name, output in outputs.items()}, sort_keys=True)


def remember(lock, state):
    lock.seek(0)
    lock.truncate()
    lock.write(state)
    lock.flush()


def apply_change(position, lock):
    lock.seek(0)
    previous = lock.read()
    now = snapshot()
    if not now or signature(now) == previous:
        return
    # configure() re-probes in a bounded loop and verifies the applied layout.
    applied = signature(configure(position))
    if applied != previous:
        refresh()
        remember(lock, applied)


def watch(position):
    runtime = Path(os.getenv("XDG_RUNTIME_DIR") or Path.home()/".cache")
    runtime.mkdir(parents=True, exist_ok=True)
    display = os.environ["DISPLAY"].replace("/", "_")
    with (runtime/f"dwm-display-{display}.lock").open("a+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        # Replace this process. The listener holds the per-display lock and passes
        # the last verified snapshot only to its short-lived change handler.
        remember(lock, signature(snapshot()))
        os.set_inheritable(lock.fileno(), True)
        listener = Path(os.getenv('DEBIAN_DESKTOP_PREFIX') or Path.home()/'.local') / 'lib/debian-desktop/desktop-randr'
        os.execv(listener, [listener, "--watch", Path(__file__).resolve(), "--change",
                            position, str(lock.fileno())])


if __name__ == "__main__":
    if sys.argv[1:] in (["right"], ["left"]):
        watch(sys.argv[1])
    elif len(sys.argv) == 4 and sys.argv[1] == "--change" and sys.argv[2] in ("left", "right"):
        try:
            with os.fdopen(int(sys.argv[3]), "r+") as lock:
                apply_change(sys.argv[2], lock)
        except (subprocess.SubprocessError, OSError, RuntimeError, ValueError) as exc:
            sys.exit(f"display change: {exc}")
    else:
        sys.exit("usage: display-events.py left|right")
