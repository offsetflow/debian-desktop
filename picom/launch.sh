#!/bin/sh
# X11 会话只启动一次 Lumen。选择权由 X Server 仲裁，不向其他显示发送信号。
set -eu
dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
logdir=${XDG_CACHE_HOME:-"$HOME/.cache"}/picom
mkdir -p "$logdir"
"${DEBIAN_DESKTOP_PREFIX:-$HOME/.local}/bin/lumen-dwm-compositor" --config "$dir/picom.conf" \
    >"$logdir/picom.log" 2>&1 &
