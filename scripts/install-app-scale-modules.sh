#!/usr/bin/env bash
# 分别编译 Chromium 和普通 GTK3 窗口的缩放模块，只由应用入口启用。
set -euo pipefail
repo=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
lib="$HOME/.local/lib/debian-desktop"
pkg-config --print-errors --exists gtk+-3.0 x11
mkdir -p "$lib"
build=$(mktemp -d "$lib/.app-scale.XXXXXXXX")
trap 'rm -rf -- "$build"' EXIT
out="$build/module.so"
/usr/bin/python3 -B "$repo/x11/scale_policy.py" --header >"$build/desktop-scale.h"
for module in chromium-scale gtk-window-scale; do
    cc -std=c11 -O2 -Wall -Wextra -Werror -shared -fPIC -Wl,-z,defs \
        -include "$build/desktop-scale.h" -I"$repo/picom/vendor/lumen/include" "$repo/x11/$module.c" \
        $(pkg-config --cflags --libs gtk+-3.0 x11) -o "$out"
    chmod 644 "$out"
    mv -fT "$out" "$lib/lib$module.so"
done
# GTK4 的音量控制面板使用独立的 GIO 模块目录，避免加载 GTK3 模块。
mkdir -p "$lib/pavucontrol"
cc -std=c11 -O2 -Wall -Wextra -Werror -shared -fPIC -Wl,-z,defs \
    -I"$repo/picom/vendor/lumen/include" "$repo/x11/pavucontrol-scale.c" \
    $(pkg-config --cflags --libs gio-2.0 gmodule-2.0 x11) -o "$out"
chmod 644 "$out"
mv -fT "$out" "$lib/pavucontrol/libpavucontrol-scale.so"
