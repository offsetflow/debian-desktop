#!/usr/bin/python3 -B
"""Build the checked-out desktop with its existing installers and a private HOME."""
from contextlib import contextmanager
import fcntl
from hashlib import sha256
import json
import os
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile

import build_cache as cache

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / '.build'
PREFIX = OUT / 'prefix'
MANIFEST = OUT / 'manifest.json'
TOOLS = ('dwm', 'st', 'dmenu', 'dmenu_run', 'dmenu_path', 'stest', 'lumen-dwm-compositor',
         'picom', 'i3lock-color', 'xwinwrap')
MODULES = ('libdetails.so', 'libchromium-scale.so', 'libgtk-window-scale.so',
           'libportal-scale.so', 'pavucontrol/libpavucontrol-scale.so')
LIB = Path('lib/debian-desktop')
FONT = Path('share/fonts/NerdFontsSymbolsOnly/SymbolsNerdFontMono-Regular.ttf')
DESKTOP = Path('share/debian-desktop')
LOGIN = DESKTOP/'x11/xinitrc'
# Only tracked session files belong in a release. Personal launchers, caches,
# the application index and the wallpaper collection stay outside the prefix.
RUNTIME = ('x11/xinitrc', 'x11/*.sh', 'x11/*.py', 'x11/*.vmoptions',
           'picom/launch.sh', 'picom/picom.conf', 'picom/chatgpt.glsl', 'dunst/launch.sh', 'dunst/dunstrc',
           'polybar/*.sh', 'polybar/*.py', 'polybar/config.ini', 'polybar/fonts/meter.conf',
           'polybar/fonts/meter-fonts/*.ttf', 'fcitx5/launch.sh', 'cava/config', 'cava/start',
           'lockscreen/lock.sh', 'lockscreen/background.py', 'wallpapers/set-wallpaper.sh',
           'wallpapers/select-wallpaper.sh', 'wallpapers/live-wallpaper.sh',
           'wallpapers/wallhaven-o5zmwm_1920x1080.png')
# Tests cover the catalog. Only the default image ships in a desktop release.
INPUTS = ('Makefile', 'prepare.sh', 'scripts', 'suckless', 'picom', 'x11', 'polybar',
          'fcitx5', 'cava', 'dunst', 'lockscreen', 'tests', 'fontconfig', 'shell', 'neovim',
          'mihomo', 'wallpapers/*.sh', 'wallpapers/gallery.sha256',
          'wallpapers/wallhaven-o5zmwm_1920x1080.png')


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)


def inputs():
    files = git('ls-files', '-z', '--cached', '--others', '--exclude-standard', '--', *INPUTS)
    result = {}
    for name in sorted(set(files.split(b'\0')) - {b''}):
        path = ROOT / os.fsdecode(name)
        if path.is_symlink():
            data = b'link:' + os.readlink(os.fsencode(path))
        elif path.is_file():
            data = (b'x:' if path.stat().st_mode & 0o111 else b'f:') + path.read_bytes()
        else:
            data = b'missing'
        result[os.fsdecode(name)] = sha256(data).hexdigest()
    return result


def source(files=None):
    digest = sha256()
    for name, value in (inputs() if files is None else files).items():
        digest.update(os.fsencode(name) + b'\0' + bytes.fromhex(value))
    # A newly tracked session script enters the release even when its bytes
    # are identical to the untracked file seen on the previous build.
    digest.update(git('ls-files', '-z', '--', *RUNTIME))
    return digest.hexdigest()


def install_runtime(prefix):
    for name in git('ls-files', '-z', '--', *RUNTIME).split(b'\0'):
        if not name:
            continue
        rel = Path(os.fsdecode(name))
        src = ROOT/rel
        if src.resolve(strict=True) != src or not src.is_file():
            raise ValueError(f'无效的会话文件 {rel}')
        target = prefix/DESKTOP/rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(src, target)
    for name, script in [('lock-screen', 'lockscreen/lock.sh'), ('cava-music', 'cava/start')]:
        (prefix/'bin'/name).symlink_to(Path('..')/DESKTOP/script)
    # Fontconfig scans this directory relative to the bar's own meter.conf.
    fonts = prefix/DESKTOP/'polybar/fonts/meter-fonts'
    (fonts/FONT.name).symlink_to(os.path.relpath(prefix/FONT, fonts))


def file_records(prefix):
    records = {}
    if prefix.is_symlink() or not prefix.is_dir():
        raise ValueError(f'无效构建目录 {prefix}')
    for path in sorted(prefix.rglob('*')):
        name = path.relative_to(prefix).as_posix()
        if path.is_symlink():
            target = path.readlink()
            if target.is_absolute() or not path.resolve(strict=True).is_relative_to(prefix):
                raise ValueError(f'构建链接指向外部 {name}')
            records[name] = {'link': str(target)}
        elif path.is_file():
            records[name] = {'sha256': sha256(path.read_bytes()).hexdigest(),
                             'mode': path.stat().st_mode & 0o777}
        elif not path.is_dir():
            raise ValueError(f'不支持的构建产物 {name}')
    return records


def inventory(prefix):
    records = file_records(prefix)
    for rel in [*(Path('bin')/name for name in TOOLS), LIB/'desktop-randr', LIB/'hdmi-levels']:
        if not (prefix/rel).is_file() or not os.access(prefix/rel, os.X_OK):
            raise ValueError(f'缺少可执行文件 {rel}')
    for rel in [FONT, *(LIB/name for name in MODULES)]:
        if not (prefix/rel).is_file() or not (prefix/rel).stat().st_size:
            raise ValueError(f'缺少构建产物 {rel}')
    return records


def check_records(actual, expected, message):
    if not isinstance(expected, dict):
        raise ValueError(f'{message}，文件清单无效')
    for name in sorted(set(actual) | set(expected)):
        if actual.get(name) != expected.get(name):
            raise ValueError(f'{message} {name}')


def versions(prefix):
    versions = {}
    for name in ('dwm', 'st', 'dmenu'):
        config = (ROOT/'suckless'/name/'config.mk').read_text().splitlines()
        versions[name] = next(line.split('=', 1)[1].strip() for line in config
                              if line.startswith('VERSION ='))
    revision = (ROOT/'picom/SOURCE_VERSION').read_text().splitlines()
    versions['lumen'] = next(line.split()[1] for line in revision if line.startswith('Revision:'))
    wrapper = (ROOT/'scripts/install-xwinwrap.sh').read_text().splitlines()
    versions['xwinwrap'] = next(line.split('=', 1)[1] for line in wrapper if line.startswith('revision='))
    versions['i3lock-color'] = (ROOT/'lockscreen/i3lock-color-version').read_text().strip()
    ui = next((prefix/LIB/'fcitx5').glob('*/libclassicui.so'), None)
    versions['fcitx5'] = ui.parent.name if ui else None
    if not ui:
        print('SKIP fcitx5  当前版本沿用系统组件')
    return versions


@contextmanager
def locked(name='build.lock'):
    if OUT.is_symlink():
        raise ValueError('构建目录不能是软链接')
    OUT.mkdir(exist_ok=True)
    with (OUT/name).open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def previous_outputs():
    if not MANIFEST.is_file() or MANIFEST.is_symlink():
        return {}
    try:
        prior = json.loads(MANIFEST.read_text())
        actual = file_records(PREFIX)
        if not isinstance(prior, dict) or not isinstance(prior.get('units'), dict):
            return {}
        # A changed binary disables only the unit that produced it. The other
        # units must still pass their own input and output checks.
        valid = {p: v for p, v in actual.items() if prior['artifacts'].get(p) == v}
        return dict(units=prior['units'], artifacts=valid)
    except (OSError, KeyError, ValueError, AttributeError, RuntimeError):
        return {}


def native(stage, env, keys, previous):
    units, expected = {}, {}
    for name, key in keys.items():
        restored = cache.restore(previous, name, key, PREFIX, stage)
        if restored is None:
            print(f'BUILD {name}', flush=True)
            # Use a private output tree per installer so new/optional files
            # are discovered automatically and stale files never carry over.
            home = stage.parent/name
            output = home/'.local'
            output.mkdir(parents=True)
            script, *args = cache.installer(name)
            subprocess.run([ROOT/script, *args], cwd=ROOT, env=dict(env, HOME=str(home)), check=True)
            restored = file_records(output)
            shutil.copytree(output, stage, symlinks=True, dirs_exist_ok=True)
        else:
            print(f'REUSE {name}', flush=True)
        if expected.keys() & restored.keys():
            raise ValueError(f'构建产物归属重复 {name}')
        expected.update(restored)
        units[name] = {'key': key, 'files': sorted(restored)}
    check_records(file_records(stage), expected, '暂存的编译产物发生变化')
    return units


def build(*, force=False):
    files = inputs()
    initial = source(files)
    env_id = cache.environment(ROOT)
    keys = cache.keys(files, env_id)
    commit = git('rev-parse', 'HEAD').decode().strip()
    changes = git('status', '--porcelain', '--untracked-files=all').decode().splitlines()
    with tempfile.TemporaryDirectory(dir=OUT, prefix='stage-') as tmp:
        home = Path(tmp)
        env = {**os.environ, 'HOME': str(home), 'XDG_CACHE_HOME': str(OUT/'cache'),
               'PICOM_BUILD_DIR': str(home/'meson'), 'PYTHONDONTWRITEBYTECODE': '1',
               'GIT_CEILING_DIRECTORIES': str(OUT)}
        for key in ('DISPLAY', 'WAYLAND_DISPLAY', 'DBUS_SESSION_BUS_ADDRESS', 'XAUTHORITY',
                    'XDG_CONFIG_HOME', 'XDG_DATA_HOME', 'XDG_RUNTIME_DIR', 'XDG_STATE_HOME',
                    'DEBIAN_DESKTOP_ROOT', 'DEBIAN_DESKTOP_PREFIX',
                    'I3LOCK_COLOR_VERSION_FILE', 'MAKEFLAGS', 'MFLAGS', 'MAKELEVEL'):
            env.pop(key, None)
        stage = home/'.local'
        units = native(stage, env, keys, {} if force else previous_outputs())
        install_runtime(stage)
        abi = cache.digest([files[cache.MOTION], files[cache.PANEL]])
        metadata = dict(commit=commit, changes=changes, source_sha256=initial, units=units,
                        environment=env_id, versions=dict(versions(stage), protocol=abi),
                        artifacts=inventory(stage))
        if (initial != source() or commit != git('rev-parse', 'HEAD').decode().strip()
                or keys != cache.keys(files, cache.environment(ROOT))):
            raise ValueError('构建期间源码或环境发生变化，请重新运行 make build')
        manifest = home/'manifest.json'
        manifest.write_text(json.dumps(metadata, indent=2, ensure_ascii=False) + '\n')
        previous = home/'previous'
        if PREFIX.exists() or PREFIX.is_symlink():
            if not MANIFEST.is_file() or MANIFEST.is_symlink() or PREFIX.is_symlink() or not PREFIX.is_dir():
                raise ValueError(f'保留未受管理的目录 {PREFIX}')
            PREFIX.rename(previous)
        try:
            stage.rename(PREFIX)
            manifest.replace(MANIFEST)
        except OSError:
            if PREFIX.exists():
                PREFIX.rename(stage)
            if previous.exists():
                previous.rename(PREFIX)
            raise
    print(f'PASS build  {commit[:10]}  source={initial[:12]}  {MANIFEST}', flush=True)


def check_environment(manifest):
    env_id = cache.environment(ROOT)
    if (manifest.get('environment') != env_id or
            {k: v['key'] for k, v in manifest['units'].items()} != cache.keys(inputs(), env_id)):
        raise ValueError('工具链或构建输入有变化，请重新验证')


def verified_prefix():
    if not MANIFEST.is_file() or MANIFEST.is_symlink():
        raise ValueError('未找到构建清单，请先运行 make build')
    manifest = MANIFEST.read_bytes()
    expected_id = os.getenv('DESKTOP_TEST_BUILD')
    if expected_id and sha256(manifest).hexdigest() != expected_id:
        raise ValueError('验证期间构建已被替换，请重新运行 make verify')
    data = json.loads(manifest)
    if data['source_sha256'] != source():
        raise ValueError('源码与构建清单不一致，请重新运行 make build')
    check_records(inventory(PREFIX), data['artifacts'], '构建产物校验失败，请重新运行 make build，文件')
    return PREFIX


if __name__ == '__main__':
    try:
        with locked():
            if sys.argv[1:] in (['build'], ['rebuild']):
                build(force=sys.argv[1] == 'rebuild')
            elif sys.argv[1:] == ['prefix']:
                print(verified_prefix())
            elif len(sys.argv) == 3 and sys.argv[1] == 'stage':
                # Hold the same lock until the fixture has its own private copy.
                shutil.copytree(verified_prefix(), sys.argv[2], symlinks=True)
            else:
                sys.exit('usage: build.py build|rebuild|prefix|stage DEST')
    except (OSError, KeyError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(f'build: {exc}')
