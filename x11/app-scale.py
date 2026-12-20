#!/usr/bin/python3 -B
"""Use per-monitor scaling where supported, otherwise use the launch screen."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scale_policy import LONG_EDGE, SHORT_EDGE, snapshot
from scale_registry import IDE, LOCAL, SYSTEM, SYSTEM_BIN, adapter_for

HOME = Path.home()
NATIVE = HOME / ".local/lib/debian-desktop/native"
MONITOR_MODULE = HOME / ".local/lib/debian-desktop/libchromium-scale.so"
WINDOW_MODULE = MONITOR_MODULE.with_name("libgtk-window-scale.so")
VOLUME_MODULE = MONITOR_MODULE.parent / "pavucontrol/libpavucontrol-scale.so"
OPTIONS = Path(__file__).resolve().with_name("jetbrains-4k.vmoptions")
AGENT = NATIVE.parent / "dwm-jbr25.jar"


def screen_scale():
    return snapshot().scale


def supported_jbr(exe):
    release = exe.resolve().parent.parent / "jbr/release"
    if not release.is_file():
        return False
    return any(line.startswith(('IMPLEMENTOR_VERSION="JBR-25.0.3+9-329.124-',
                                'IMPLEMENTOR_VERSION="JBR-25.0.4+1-508.27-'))
               for line in release.read_text().splitlines())


def ide_options(name, exe, scale, x11):
    # The native JetBrains launcher combines the vendor defaults with one
    # extra .vmoptions file. Preserve any user-defined extras and overrides.
    home = exe.resolve().parent.parent
    custom = os.environ.get(IDE[name])
    candidates = [Path(custom)] if custom else []
    candidates.append(Path(str(home) + ".vmoptions"))
    product = home / "product-info.json"
    dynamic = x11 and AGENT.is_file() and supported_jbr(exe) and not os.getenv(name.upper() + "_JDK")
    if product.is_file():
        folder = json.loads(product.read_text())["dataDirectoryName"]
        config = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config")
        directory = config / "JetBrains" / folder
        candidates.append(directory / (name + "64.vmoptions"))
        if any((directory / (name + suffix)).exists() for suffix in (".jdk", "64.jdk")):
            dynamic = False
    if not dynamic and scale == 1:
        return None
    source = next((p for p in candidates if p.is_file()), None)
    if not source and not dynamic:
        return OPTIONS
    data = source.read_bytes() if source else b""
    if any(line.strip().startswith((b"-Dide.ui.scale=", b"-Dsun.java2d.uiScale=",
                                    b"-Dsun.java2d.uiScale.enabled=", b"-javaagent:" + bytes(AGENT)))
           for line in data.splitlines()):
        return source
    # User overrides stay private, outside the repository.
    runtime = Path(os.environ.get("XDG_RUNTIME_DIR") or HOME / ".cache") / "debian-desktop"
    runtime.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = runtime / (name + ("-monitors.vmoptions" if dynamic else "-4k.vmoptions"))
    with tempfile.NamedTemporaryFile(dir=runtime, delete=False) as f:
        if data:
            f.write(data.rstrip(b"\n") + b"\n")
        agent_option = b"-javaagent:" + bytes(AGENT) + f"={SHORT_EDGE},{LONG_EDGE}\n".encode()
        f.write(agent_option if dynamic else OPTIONS.read_bytes())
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


def chrome_h1_args(args):
    # A separate process keeps these switches out of the daily Chrome session.
    switches = {arg.partition("=")[0] for arg in args}
    if switches & {"--user-data-dir", "-user-data-dir"}:
        raise SystemExit("chrome-h1: --user-data-dir is reserved for the isolated profile")
    config = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config")
    profile = config / "google-chrome-h1"
    flags = [f"--user-data-dir={profile}", "--disable-http2",
             "--no-first-run", "--no-default-browser-check"]
    if not switches & {"--proxy-server", "--proxy-pac-url", "--proxy-auto-detect", "--no-proxy-server"}:
        flags.append("--proxy-server=socks5://127.0.0.1:7890")
    return [*flags, *args]


def monitor_module_available():
    # A missing module or a different GDK layout must keep the launch-scale fallback.
    import ctypes
    try:
        return bool(ctypes.CDLL(str(MONITOR_MODULE)).chromium_scale_supported())
    except (OSError, AttributeError):
        return False


DEFAULTS = {"GDK_SCALE": "2", "QT_SCALE_FACTOR": "2", "QT_AUTO_SCREEN_SCALE_FACTOR": "0"}


def launch_environment():
    env = os.environ.copy()
    # External commands can inherit the parent application's toolkit settings.
    if env.pop("DEBIAN_DESKTOP_SCALE_PID", None):
        for key, paths in (("GTK3_MODULES", (str(MONITOR_MODULE), str(WINDOW_MODULE))),
                           ("GIO_EXTRA_MODULES", (str(VOLUME_MODULE.parent),))):
            modules = [m for m in env.get(key, "").split(":") if m not in paths]
            if any(modules):
                env[key] = ":".join(modules)
            else:
                env.pop(key, None)
    factors = env.pop("DEBIAN_DESKTOP_QT_FACTORS", None)
    if factors and env.get("QT_SCREEN_SCALE_FACTORS") == factors:
        del env["QT_SCREEN_SCALE_FACTORS"]
    # A file manager on the other screen can be our parent. Discard only
    # values this launcher supplied, keeping user overrides intact.
    inherited = env.pop("DEBIAN_DESKTOP_SCALE_VARS", "").split()
    for key in inherited:
        if key in DEFAULTS and env.get(key) == DEFAULTS[key]:
            del env[key]
    return env


class Launch:
    """One launch, with private argv and environment. Toolkit changes stay local."""

    def __init__(self, name, args, scale, display=None):
        if name == "chrome-h1":
            name, args = "google-chrome", chrome_h1_args(args)
        self.name = name
        self.args = list(args)
        self.scale = scale
        self.display = display
        self.env = launch_environment()
        self.x11 = bool(self.env.get("DISPLAY")) and self.env.get("XDG_SESSION_TYPE") != "wayland"
        self.exe = (NATIVE / name).resolve(strict=True) if name in LOCAL else SYSTEM_BIN / name
        self.adapter = adapter_for(name)
        self.automatic = []

    def default(self, key):
        if key not in self.env:
            self.env[key] = DEFAULTS[key]
            self.automatic.append(key)

    def module(self, path, key="GTK3_MODULES"):
        self.env[key] = ":".join(filter(None, [self.env.get(key), str(path)]))
        self.env["DEBIAN_DESKTOP_SCALE_PID"] = str(os.getpid())

    def chromium(self):
        switches = {arg.partition("=")[0] for arg in self.args}
        if "--force-device-scale-factor" in switches or "GDK_SCALE" in self.env:
            return
        incompatible = {"--gtk-version", "--ui-toolkit", "--ozone-platform", "--headless"}
        if (self.adapter == "chromium-monitor" and self.x11
                and not switches & incompatible and monitor_module_available()):
            self.module(MONITOR_MODULE)
            self.args[:0] = ["--gtk-version=3", "--ui-toolkit=gtk"]
        elif self.scale > 1:
            self.args.insert(0, f"--force-device-scale-factor={self.scale}")

    def jetbrains(self):
        if "GDK_SCALE" not in self.env:
            options = ide_options(self.name, self.exe, self.scale, self.x11)
            if options:
                self.env[IDE[self.name]] = str(options)

    def gtk(self):
        if "GDK_SCALE" in self.env:
            return
        if self.x11:
            if self.adapter in ("gtk3-window", "swt") and WINDOW_MODULE.is_file():
                self.module(WINDOW_MODULE)
                if self.adapter == "swt":
                    self.env["DEBIAN_DESKTOP_SCALE_PID"] += ":swt"
            elif self.adapter == "pavucontrol" and VOLUME_MODULE.is_file():
                self.module(VOLUME_MODULE.parent, "GIO_EXTRA_MODULES")
        if self.scale > 1:
            self.default("GDK_SCALE")

    def qt(self):
        if self.adapter == "screenshot" and self.x11:
            # Flameshot captures the whole X screen in physical pixels.
            self.default("QT_AUTO_SCREEN_SCALE_FACTOR")
            return
        if any(key in self.env for key in ("QT_SCREEN_SCALE_FACTORS", "QT_SCALE_FACTOR",
                                            "QT_AUTO_SCREEN_SCALE_FACTOR", "QT_ENABLE_HIGHDPI_SCALING")):
            return
        factors = (self.display or snapshot()).qt_factors() if self.x11 else None
        if factors:
            self.env["QT_SCREEN_SCALE_FACTORS"] = self.env["DEBIAN_DESKTOP_QT_FACTORS"] = factors
            self.default("QT_AUTO_SCREEN_SCALE_FACTOR")
        elif self.scale > 1:
            self.default("QT_SCALE_FACTOR")
            self.default("QT_AUTO_SCREEN_SCALE_FACTOR")

    def zutty(self):
        font = Path("/usr/share/fonts/truetype/jetbrains-mono/JetBrainsMono-Regular.ttf")
        if "-font" not in self.args and font.is_file():
            self.args[:0] = ["-font", "JetBrainsMono"]
        if self.scale > 1 and "-fontsize" not in self.args:
            self.args[:0] = ["-fontsize", str(16 * self.scale)]

    def feh(self):
        skip = ("--bg-", "--font", "--menu-font", "-e", "-M", "-L")
        if self.scale > 1 and not any(a.startswith(skip) for a in self.args):
            self.args[:0] = ["--fontpath", "/usr/share/fonts/truetype/dejavu",
                             "--font", "DejaVuSans/24", "--menu-font", "DejaVuSans/24"]

    def build(self):
        adapter = ADAPTERS.get(self.adapter)
        if adapter:
            adapter(self)
        elif self.adapter == "nsxiv":
            image_viewer_font(self.scale)
        elif self.adapter != "native" and not managed(self.name):
            raise ValueError(f"unknown application: {self.name}")
        # A stale auto-generated link must still run the unmodified system app.
        if self.automatic:
            self.env["DEBIAN_DESKTOP_SCALE_VARS"] = " ".join(self.automatic)
        return [str(self.exe), *self.args], self.env


ADAPTERS = {
    "chromium-monitor": Launch.chromium, "chromium": Launch.chromium,
    "gtk3-window": Launch.gtk, "gtk": Launch.gtk, "swt": Launch.gtk,
    "pavucontrol": Launch.gtk, "qt": Launch.qt, "screenshot": Launch.qt,
    "jetbrains": Launch.jetbrains, "zutty": Launch.zutty, "feh": Launch.feh,
}


def managed(name):
    if not name or Path(name).name != name:
        return False
    path = HOME / ".local/bin" / name
    return path.is_symlink() and path.readlink() == Path(__file__).resolve()


def command(name, args, scale, display=None):
    return Launch(name, args, scale, display).build()


def explain(name, display):
    """Show configuration and geometry without invoking the app or changing files."""
    key = "google-chrome" if name == "chrome-h1" else name
    adapter = adapter_for(key)
    source = "registered" if key in SYSTEM or key in LOCAL else ("detected" if adapter else "unmanaged")
    return {
        "app": name, "adapter": adapter, "source": source, "managed": managed(name),
        "current": display.current.name if display.current else None, "scale": display.scale,
        "outputs": [{"name": out.name, "width": out.width * out.factor,
                     "height": out.height * out.factor, "scale": out.scale} for out in display.outputs],
    }


if __name__ == "__main__":
    app = Path(sys.argv[0]).name
    display = snapshot()
    if app == "app-scale.py":
        if sys.argv[1:] == ["--scale"]:
            print(display.scale)
        elif len(sys.argv) == 3 and sys.argv[1] == "--explain":
            print(json.dumps(explain(sys.argv[2], display), ensure_ascii=False, indent=2))
        else:
            sys.exit("usage: app-scale.py --scale | --explain COMMAND")
    else:
        argv, env = command(app, sys.argv[1:], display.scale, display)
        try:
            os.execve(argv[0], argv, env)
        except FileNotFoundError:
            sys.exit(f"{app}: executable not found: {argv[0]}")
