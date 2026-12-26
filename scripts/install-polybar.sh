#!/usr/bin/env bash
# 顶栏和 dwm 共用事件协议，XCB 组件放在用户级库目录。
set -euo pipefail
repo=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
lib="$HOME/.local/lib/debian-desktop"
mkdir -p "$lib"
out=$(mktemp "$lib/.libdetails.XXXXXXXX")
trap 'rm -f -- "$out"' EXIT
cc -std=c11 -O2 -Wall -Wextra -Werror -shared -fPIC -Wl,-z,defs \
   -I"$repo/suckless/dwm" "$repo/polybar/widgets/xpanel.c" "$repo/polybar/widgets/motion.c" \
   $(pkg-config --cflags --libs xcb xcb-composite xcb-render xcb-renderutil x11 xi) -o "$out"
chmod 644 "$out"
mv -fT "$out" "$lib/libdetails.so"
