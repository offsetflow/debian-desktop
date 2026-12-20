#!/usr/bin/env bash
# 只编译用户级 GTK3 模块。服务配置由 deploy.sh 管理，不触碰正在使用的对话框。
set -euo pipefail
repo=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
lib="$HOME/.local/lib/debian-desktop"
pkg-config --print-errors --exists gtk+-3.0 x11
mkdir -p "$lib"
out=$(mktemp "$lib/.portal-scale.XXXXXXXX")
trap 'rm -f -- "$out"' EXIT
cc -std=c11 -O2 -Wall -Wextra -Werror -shared -fPIC -Wl,-z,defs \
   -I"$repo/picom/vendor/lumen/include" "$repo/x11/portal-scale.c" \
   $(pkg-config --cflags --libs gtk+-3.0 x11) -o "$out"
chmod 644 "$out"
mv -fT "$out" "$lib/libportal-scale.so"
