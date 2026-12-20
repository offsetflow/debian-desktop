"""Address only this desktop's bars in the same X11 session."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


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
