#!/usr/bin/python3 -B
"""Install the optional wallpaper collection outside the working tree."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

ROOT = Path(__file__).resolve().parents[1]
# Last complete gallery. Missing files are fetched in a temporary repository
# so a shallow or partial clone of the code stays small.
SNAPSHOT = 'f243ccff6f84d0d5af763f2ef810e33e54050177'
UPSTREAM = 'https://github.com/offsetflow/debian-desktop.git'
CATALOG = ROOT/'wallpapers/gallery.sha256'


def gallery_dir():
    folder = Path(os.getenv('XDG_DATA_HOME') or Path.home()/'.local/share')/'debian-desktop/wallpapers'
    if not folder.is_absolute():
        raise ValueError('XDG_DATA_HOME 必须是绝对路径')
    return folder


def catalog(path):
    items = {}
    for line in path.read_text().splitlines():
        match = re.fullmatch(r'([0-9a-f]{64})  ([A-Za-z0-9][A-Za-z0-9_.-]*\.(?:png|jpg))', line)
        if not match or match[2] in items:
            raise ValueError(f'壁纸清单格式错误或文件名重复 {line!r}')
        items[match[2]] = match[1]
    if not items:
        raise ValueError('壁纸清单为空')
    return items


def matches(path, digest):
    return (not path.is_symlink() and path.is_file()
            and sha256(path.read_bytes()).hexdigest() == digest)


def git(repo, *args, **kwargs):
    # Never let a partial clone lazily fetch into its own object database.
    env = dict(os.environ, GIT_TERMINAL_PROMPT='0')
    for key in ('GIT_DIR', 'GIT_COMMON_DIR', 'GIT_OBJECT_DIRECTORY', 'GIT_WORK_TREE',
                'GIT_INDEX_FILE', 'GIT_ALTERNATE_OBJECT_DIRECTORIES'):
        env.pop(key, None)
    options = ['--no-lazy-fetch'] if repo == ROOT else [
        '-c', 'http.version=HTTP/1.1', '-c', 'http.lowSpeedLimit=512', '-c', 'http.lowSpeedTime=45']
    return subprocess.run(['git', *options, '-C', repo, *args], env=env, **kwargs)


def transfer(stage, *args):
    # In a partial clone both fetch and restore may contact the server.
    try:
        git(stage, *args, check=True)
    except subprocess.CalledProcessError as exc:
        if exc.returncode != 128:
            raise
        print('Git 获取图库失败，2 秒后重试一次', file=sys.stderr, flush=True)
        time.sleep(2)
        git(stage, *args, check=True)


def fetch(stage, paths):
    print(f'从固定版本补齐 {len(paths)} 张原图，完整图库约 283 MiB', flush=True)
    git(stage, 'init', '--quiet', stage, check=True)
    git(stage, 'remote', 'add', 'origin', UPSTREAM, check=True)
    transfer(stage, 'fetch', '--depth=1', '--no-tags', '--filter=blob:none', 'origin', SNAPSHOT)
    transfer(stage, 'restore', '--source='+SNAPSHOT, '--worktree', '--', *paths)


def restore(folder, missing, offline):
    folder.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder, prefix='.gallery-') as temp:
        stage = Path(temp)
        images = stage/'wallpapers'
        images.mkdir()
        remote = []
        for name in missing:
            path = 'wallpapers/'+name
            with (images/name).open('wb') as stream:
                result = git(ROOT, 'cat-file', 'blob', SNAPSHOT+':'+path,
                             stdout=stream, stderr=subprocess.DEVNULL)
            if result.returncode:
                if offline:
                    raise ValueError(f'缺少原始壁纸 {name}，请检查快照或联网运行 make wallpapers')
                remote.append(path)
        if remote:
            fetch(stage, remote)
        for name, digest in missing.items():
            if not matches(images/name, digest):
                raise ValueError(f'原图校验失败 {name}')
        # Publish only after the entire batch passes. A concurrent user file
        # must never be overwritten, even if created after the preflight.
        for name, digest in missing.items():
            try:
                os.link(images/name, folder/name)
            except FileExistsError:
                if not matches(folder/name, digest):
                    raise ValueError(f'保留已有文件 {folder/name}')


def migrate_selection(folder, items):
    state = Path(os.getenv('XDG_STATE_HOME') or Path.home()/'.local/state')/'debian-desktop/wallpaper'
    if state.is_symlink() or not state.is_file():
        return
    saved = state.read_bytes()
    old = Path(os.fsdecode(saved.rstrip(b'\n')))
    if old.parent not in (ROOT/'wallpapers', Path.home()/'workspace/personal/debian-desktop/wallpapers'):
        return
    if old.name not in items or (os.path.lexists(old) and not matches(old, items[old.name])):
        return
    with TemporaryDirectory(dir=state.parent) as tmp:
        new = Path(tmp)/'wallpaper'
        new.write_bytes(os.fsencode(folder/old.name) + b'\n')
        if not state.is_symlink() and state.read_bytes() == saved:
            new.replace(state)
            print(f'已保留当前壁纸 {old.name}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument('--check', action='store_true', help='仅校验用户图库，离线只读')
    options.add_argument('--offline', action='store_true', help='仅使用本地 Git 中已有的原图')
    args = parser.parse_args()
    folder = gallery_dir()
    items = catalog(CATALOG)
    missing = {}
    for name, digest in items.items():
        path = folder/name
        if not os.path.lexists(path):
            missing[name] = digest
        elif not matches(path, digest):
            raise ValueError(f'同名文件内容不同或不是普通文件，已保留 {path}')
    if missing:
        if args.check:
            raise ValueError(f'缺少 {len(missing)} 张壁纸，运行 make wallpapers 可补齐')
        restore(folder, missing, args.offline)
    if not args.check:
        migrate_selection(folder, items)
    print(f'图库校验通过 {len(items)} 张，本次补齐 {len(missing)} 张，目录 {folder}')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(f'wallpapers: {exc}')
