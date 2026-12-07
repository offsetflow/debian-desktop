#!/usr/bin/env bash
set -euo pipefail
# 固定上游源码版本；源码与编译产物仅存放在用户缓存中。
revision=391519d3bb53e981218de41a37d1f0f95aef3d17
source_dir="${XDG_CACHE_HOME:-$HOME/.cache}/debian-desktop/xwinwrap-$revision"
mkdir -p "$source_dir"
curl --fail --location --retry 3 \
    "https://raw.githubusercontent.com/mmhobi7/xwinwrap/$revision/xwinwrap.c" \
    -o "$source_dir/xwinwrap.c"
printf '%s  %s\n' 00b7ec706bad901a3d224653575d8d05e878e3b4535844a624f73ceff29e04e8 "$source_dir/xwinwrap.c" | sha256sum -c -
cc -O2 -Wall "$source_dir/xwinwrap.c" -o "$source_dir/xwinwrap" -lX11 -lXext -lXrender
install -Dm755 "$source_dir/xwinwrap" "$HOME/.local/bin/xwinwrap"
