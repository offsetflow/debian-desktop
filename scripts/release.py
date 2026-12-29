#!/usr/bin/python3 -B
"""Publish a tested desktop, then change only the next login's version selector."""
from contextlib import contextmanager
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

import build

STORE = Path.home()/'.local/share/debian-desktop/releases'
CHECKOUT = 'checkout'
VERSION = re.compile(r'[0-9a-f]{12}-[0-9a-f]{16}')


def validate(name):
    if not isinstance(name, str) or not VERSION.fullmatch(name):
        raise ValueError(f'无效的桌面版本 {name!r}')
    return name


def check_entry():
    entry = Path.home()/'.xinitrc'
    if not entry.is_symlink() or entry.resolve() != build.ROOT/'x11/xinitrc':
        raise ValueError(f'保留现有登录入口 {entry}，请核对 scripts/deploy.sh --desktop')


def selected():
    if STORE.is_symlink():
        raise ValueError(f'版本目录不能是软链接 {STORE}')
    current = STORE/'current'
    if current.is_symlink():
        return validate(os.readlink(current))
    if current.exists():
        raise ValueError(f'保留未受管理的路径 {current}')
    return CHECKOUT


@contextmanager
def exclusive():
    STORE.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(STORE, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def version_id(data):
    commit = data['commit']
    if not isinstance(commit, str) or not re.fullmatch(r'(?:[0-9a-f]{40}|[0-9a-f]{64})', commit):
        raise ValueError('无效的 Git 提交')
    encoded = json.dumps(data, sort_keys=True).encode()
    return f'{commit[:12]}-{sha256(encoded).hexdigest()[:16]}'


def metadata(name):
    directory = STORE/validate(name)
    manifest = directory/'manifest.json'
    if directory.is_symlink() or manifest.is_symlink():
        raise ValueError(f'无效的版本目录或清单 {name}')
    data = json.loads(manifest.read_text())
    if not isinstance(data, dict) or version_id(data) != name or data['format'] != 1:
        raise ValueError(f'版本清单校验失败 {name}')
    if data['previous'] != CHECKOUT:
        validate(data['previous'])
    return data


def verified(name):
    """Rollback and login must not need Git, a compiler or a matching checkout."""
    data = metadata(name)
    prefix = STORE/name/'prefix'
    build.check_records(build.file_records(prefix), data['artifacts'], f'版本文件校验失败 {name}')
    for rel in (build.LOGIN, 'bin/dwm', 'bin/lock-screen', 'bin/i3lock-color'):
        if not (prefix/rel).is_file() or not os.access(prefix/rel, os.X_OK):
            raise ValueError(f'版本缺少可执行文件 {rel}')
    return prefix


def select(name):
    if name == CHECKOUT:
        # Only our own selector may be removed. Original ~/.local files and
        # the checkout-backed ~/.xinitrc have never been replaced.
        if selected() != CHECKOUT:
            original = Path.home()/'.local/bin/dwm'
            if not original.is_file() or not os.access(original, os.X_OK):
                raise ValueError(f'原安装缺少可执行文件 {original}，保留已选版本')
            (STORE/'current').unlink()
        return
    verified(name)
    with TemporaryDirectory(dir=STORE, prefix='.switch-') as tmp:
        link = Path(tmp)/'current'
        link.symlink_to(name)
        link.replace(STORE/'current')


def publish(prefix, manifest, previous):
    """Caller holds the build lock. A failed or interrupted copy is never live."""
    data = {k: manifest[k] for k in ('commit', 'source_sha256', 'versions', 'artifacts')}
    data.update(format=1, dirty=bool(manifest['changes']), previous=previous)
    with exclusive():
        if selected() != previous:
            raise ValueError('验证期间已切换桌面版本，请重新检查 make versions')
        if previous != CHECKOUT:
            old = metadata(previous)
            if old == dict(data, previous=old['previous']):
                verified(previous)
                return previous
        name = version_id(data)
        dest = STORE/name
        if not os.path.lexists(dest):
            with TemporaryDirectory(dir=STORE, prefix='.stage-') as tmp:
                stage = Path(tmp)/'release'
                stage.mkdir(mode=0o700)
                shutil.copytree(prefix, stage/'prefix', symlinks=True)
                build.check_records(build.file_records(stage/'prefix'), data['artifacts'],
                                    '复制后的版本与已测试的构建不一致')
                (stage/'manifest.json').write_text(json.dumps(data, indent=2) + '\n')
                stage.rename(dest)
        select(name)
    return name


def rollback(target):
    with exclusive():
        check_entry()
        current = selected()
        if not target:
            if current == CHECKOUT:
                raise ValueError('已在原安装模式，没有更早的默认版本')
            # Only read the current manifest. Damaged binaries must not trap us.
            target = metadata(current)['previous']
        select(target)
        print(f'下次登录 {current} -> {target}')


def versions():
    current = selected()
    print(f'下次登录 {current}')
    if not STORE.exists():
        return
    if current != CHECKOUT and not (STORE/current).is_dir():
        print('所选版本缺失，请通过 make rollback VERSION=版本号 选择可用版本')
    for path in sorted(STORE.iterdir()):
        if VERSION.fullmatch(path.name):
            try:
                info = metadata(path.name)
                verified(path.name)
                suffix = '（含工作区改动）' if info['dirty'] else ''
                print(f"  {path.name}  上一版 {info['previous']} {suffix}")
            except (OSError, ValueError, KeyError, RuntimeError) as exc:
                print(f'  {path.name}  不可用 {exc}')


def test(suite, **extra):
    env = dict(os.environ, DESKTOP_TESTS='', **extra)
    subprocess.run([sys.executable, '-B', build.ROOT/'tests/run.py', suite],
                   cwd=build.ROOT, env=env, check=True)


def receipt(raw):
    # The manifest binds HEAD, all source inputs (including tests and their
    # runner), the toolchain and every output. Subset runs never issue this.
    return dict(format=1, suites=['unit', 'desktop'], manifest_sha256=sha256(raw).hexdigest())


def record(result):
    with TemporaryDirectory(dir=build.OUT) as tmp:
        staged = Path(tmp)/'verified.json'
        staged.write_text(json.dumps(result, sort_keys=True)+'\n')
        staged.replace(build.OUT/'verified.json')


def reusable(start):
    proof = build.OUT/'verified.json'
    if (build.OUT.is_symlink() or not proof.is_file() or proof.is_symlink()
            or build.MANIFEST.is_symlink()):
        return None
    try:
        raw = build.MANIFEST.read_bytes()
        if json.loads(proof.read_bytes()) != receipt(raw):
            return None
        manifest = json.loads(raw)
        if (manifest['commit'], manifest['source_sha256']) != start:
            return None
        build.check_environment(manifest)
        build.verified_prefix()
        return raw
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError):
        return None


def activate(previous, raw):
    manifest = json.loads(raw)
    check_entry()
    if (build.MANIFEST.read_bytes() != raw or
            manifest['commit'] != build.git('rev-parse', 'HEAD').decode().strip()):
        raise ValueError('发布前 Git 提交或构建已被替换')
    name = publish(build.verified_prefix(), manifest, previous)
    print(f'已校验并选择 {name}，下次登录生效。当前会话保持不变。')


def verify(upgrade=False):
    previous = None
    if upgrade:
        check_entry()
        previous = selected()
        if previous != CHECKOUT:
            verified(previous)
    # The build lock is released for Xvfb fixtures, which take private copies.
    # Serialize receipt writers independently so a failed run cannot inherit a pass.
    with build.locked('verify.lock'):
        validate_build(previous)


def validate_build(previous):
    start = build.git('rev-parse', 'HEAD').decode().strip(), build.source()
    with build.locked():
        tested = reusable(start) if previous else None
        if tested:
            print('REUSE verify 复用本机完整验证结果')
            activate(previous, tested)
            return
        record(None)
    test('unit')
    with build.locked():
        build.build()
        raw = build.MANIFEST.read_bytes()
        manifest = json.loads(raw)
        if (manifest['commit'], manifest['source_sha256']) != start:
            raise ValueError('测试期间源码发生变化，请重新验证')
    # Each Xvfb fixture checks the same digest while taking its private copy.
    test('desktop', DESKTOP_TEST_BUILD=sha256(raw).hexdigest())
    with build.locked():
        if build.MANIFEST.read_bytes() != raw or build.git('rev-parse', 'HEAD').decode().strip() != start[0]:
            raise ValueError('验证期间 Git 提交或构建已被替换')
        build.check_environment(manifest)
        build.verified_prefix()
        record(receipt(raw))
        if previous:
            activate(previous, raw)


def main(args):
    if args in (['verify'], ['upgrade']):
        verify(upgrade=args == ['upgrade'])
    elif args == ['versions']:
        versions()
    elif args == ['rollback']:
        rollback(os.getenv('DESKTOP_VERSION'))
    elif args == ['prefix']:
        print(verified(selected()))
    elif args[:1] == ['start']:
        # A rollback may have finished while the shared xinitrc was starting.
        name = selected()
        login = build.ROOT/'x11/xinitrc' if name == CHECKOUT else verified(name)/build.LOGIN
        os.execv(login, [login, *args[1:]])
    else:
        sys.exit('usage: release.py verify|upgrade|versions|rollback|prefix|start')


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.CalledProcessError) as exc:
        sys.exit(f'desktop: {exc}')
