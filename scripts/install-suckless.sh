#!/usr/bin/env bash
# 在临时目录编译，以免覆盖正在运行的文件或将生成的 config.h 留在源码中。
set -euo pipefail
repo=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
prefix="$HOME/.local"
mkdir -p "$prefix/bin" "$prefix/share/man/man1"
build=$(mktemp -d "$prefix/.suckless.XXXXXXXX")
trap 'rm -rf -- "$build"' EXIT
if (( $# == 0 )); then set -- dwm st dmenu; fi
for name in "$@"; do
    case "$name" in
        dwm|st|dmenu) ;;
        *) echo 'usage: install-suckless.sh [dwm|st|dmenu ...]' >&2; exit 2 ;;
    esac
    target="$build/$name"
    cp -R "$repo/suckless/$name" "$target"
    cp "$target/config.def.h" "$target/config.h"
    make -C "$target" clean
    make -C "$target" PREFIX="$build/install" MANPREFIX="$build/install/share/man" \
        LUMEN_INCLUDE="$repo/picom/vendor/lumen/include" install
done
# staging 和目标都在 ~/.local 中。重命名只替换入口，不会写穿软链接。
for path in "$build"/install/bin/*; do
    mv -fT "$path" "$prefix/bin/${path##*/}"
done
for path in "$build"/install/share/man/man1/*; do
    mv -fT "$path" "$prefix/share/man/man1/${path##*/}"
done
printf '已安装 %s。st 和 dmenu 在下次打开时生效，dwm 在下次正常登录时生效。\n' "$*"
