#!/usr/bin/python3 -B
"""Select an application scale once, when the first process starts."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HOME = Path.home()
NATIVE = HOME / ".local/lib/debian-desktop/native"
IDE = {"idea": "IDEA_VM_OPTIONS", "clion": "CLION_VM_OPTIONS"}
CHROME = ("google-chrome", "google-chrome-stable")
CHROMIUM = {*CHROME, "spotify", "marktext", "chatgpt", "chromium", "code", "codium",
            "discord", "obsidian", "slack", "brave-browser"}
GTK = {"thunar", "Thunar", "thunar-settings", "pavucontrol", "zathura", "FlClash",
       "localsend_app", "nvidia-settings", "firefox", "firefox-esr", "gimp", "inkscape"}
QT = {"fcitx5-configtool", "fcitx5-config-qt", "fcitx5-migrator", "kbd-layout-viewer5",
      "flameshot", "vlc", "telegram-desktop", "qpdfview"}
EXTRAS = {"mpv", "zutty", "feh", "nsxiv"}
SYSTEM_APPS = CHROMIUM | GTK | QT | EXTRAS
OPTIONS = Path(__file__).resolve().with_name("jetbrains-4k.vmoptions")


def screen_scale():
    # GTK's monitor geometry is logical. Undo any existing integer scale.
    if not os.environ.get("DISPLAY"):
        return 1
    try:
        import gi
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gdk
        display = Gdk.Display.get_default()
        if not display:
            return 1
        _, x, y = display.get_default_seat().get_pointer().get_position()
        monitor = display.get_monitor_at_point(x, y)
        rect = monitor.get_geometry()
        factor = monitor.get_scale_factor()
        w, h = sorted((rect.width * factor, rect.height * factor))
        return 2 if w >= 2160 and h >= 3840 else 1
    except (ImportError, ValueError, AttributeError):
        return 1


def ide_options(name, exe):
    # The native JetBrains launcher combines the vendor defaults with one
    # extra .vmoptions file. Preserve any user-defined extras and overrides.
    home = exe.resolve().parent.parent
    custom = os.environ.get(IDE[name])
    candidates = [Path(custom)] if custom else []
    candidates.append(Path(str(home) + ".vmoptions"))
    product = home / "product-info.json"
    if product.is_file():
        folder = json.loads(product.read_text())["dataDirectoryName"]
        config = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config")
        candidates.append(config / "JetBrains" / folder / (name + "64.vmoptions"))
    source = next((p for p in candidates if p.is_file()), None)
    if not source:
        return OPTIONS
    data = source.read_bytes()
    if any(line.strip().startswith((b"-Dide.ui.scale=", b"-Dsun.java2d.uiScale="))
           for line in data.splitlines()):
        return source
    # User overrides stay private, outside the repository.
    runtime = Path(os.environ.get("XDG_RUNTIME_DIR") or HOME / ".cache") / "debian-desktop"
    runtime.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = runtime / (name + "-4k.vmoptions")
    with tempfile.NamedTemporaryFile(dir=runtime, delete=False) as f:
        f.write(data.rstrip(b"\n") + b"\n" + OPTIONS.read_bytes())
    os.replace(f.name, target)
    return target


def image_viewer_font(scale):
    # nsxiv reads just this class-specific resource when it starts. It does
    # not expose a font option. Never replace an existing custom font.
    if not os.environ.get("DISPLAY"):
        return
    try:
        query = subprocess.check_output(["xrdb", "-query"], text=True, timeout=2)
        current = next((s.split(":", 1)[1].strip() for s in query.splitlines()
                        if s.startswith("Nsxiv.bar.font:")), "")
        font = f"monospace-{8 * scale}"
        if current == font or current not in ("", "monospace-8", "monospace-16"):
            return
        if scale > 1 or current:
            subprocess.run(["xrdb", "-merge", "-"], timeout=2, text=True,
                           input=f"Nsxiv.bar.font: {font}\n", check=False)
    except (OSError, subprocess.SubprocessError):
        pass


def command(name, args, scale):
    env = os.environ.copy()
    # A file manager on the other screen can be our parent. Discard only
    # values this launcher supplied, keeping user overrides intact.
    defaults = {"GDK_SCALE": "2", "QT_SCALE_FACTOR": "2", "QT_AUTO_SCREEN_SCALE_FACTOR": "0"}
    inherited = env.pop("DEBIAN_DESKTOP_SCALE_VARS", "").split()
    for key in inherited:
        if key in defaults and env.get(key) == defaults[key]:
            del env[key]
    automatic = []

    def set_default(key):
        if key not in env:
            env[key] = defaults[key]
            automatic.append(key)

    exe = Path("/usr/bin") / name
    if name in CHROMIUM:
        if scale > 1 and not any(a.startswith("--force-device-scale-factor") for a in args):
            args = [f"--force-device-scale-factor={scale}", *args]
    elif name in IDE:
        exe = (NATIVE / name).resolve(strict=True)
        if scale > 1:
            env[IDE[name]] = str(ide_options(name, exe))
    elif name in GTK or name == "MemoryAnalyzer":
        if name == "MemoryAnalyzer":
            exe = (NATIVE / name).resolve(strict=True)
        if scale > 1:
            set_default("GDK_SCALE")
    elif name in QT:
        if scale > 1 and not (env.get("QT_SCREEN_SCALE_FACTORS") or env.get("QT_SCALE_FACTOR")):
            set_default("QT_SCALE_FACTOR")
            set_default("QT_AUTO_SCREEN_SCALE_FACTOR")
    elif name in EXTRAS:
        # Preserve video/image resolution and wallpaper jobs. Only scale labels.
        if name == "mpv" and scale > 1:
            skip = ("--osd-scale=", "--wid=", "-wid", "--no-video", "--vo=null", "--no-config")
            if not any(a.startswith(skip) for a in args):
                args = [f"--osd-scale={scale}", *args]
        elif name == "zutty":
            # Use a scalable face on Debian minimal systems without X11 9x18.
            if "-font" not in args and Path("/usr/share/fonts/truetype/jetbrains-mono/JetBrainsMono-Regular.ttf").is_file():
                args = ["-font", "JetBrainsMono", *args]
            if scale > 1 and "-fontsize" not in args:
                args = ["-fontsize", str(16 * scale), *args]
        elif name == "feh" and scale > 1:
            skip = ("--bg-", "--font", "--menu-font", "-e", "-M", "-L")
            if not any(a.startswith(skip) for a in args):
                args = ["--fontpath", "/usr/share/fonts/truetype/dejavu",
                        "--font", "DejaVuSans/24", "--menu-font", "DejaVuSans/24", *args]
    else:
        raise ValueError("unknown application")
    if automatic:
        env["DEBIAN_DESKTOP_SCALE_VARS"] = " ".join(automatic)
    return [str(exe), *args], env


if __name__ == "__main__":
    app = Path(sys.argv[0]).name
    if app == "app-scale.py" and sys.argv[1:] == ["--scale"]:
        print(screen_scale())
    else:
        scale = screen_scale()
        if app == "nsxiv":
            image_viewer_font(scale)
        argv, env = command(app, sys.argv[1:], scale)
        os.execve(argv[0], argv, env)
