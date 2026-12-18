#!/bin/sh
set -eu
dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
logdir=${XDG_CACHE_HOME:-"$HOME/.cache"}/dunst
mkdir -p "$logdir"
# Dunst 经 D-Bus 自动启动时，优先重载已有实例以保留通知历史。
if dunstctl is-paused >/dev/null 2>&1; then
    dunstctl reload "$dir/dunstrc"
else
    /usr/bin/dunst -config "$dir/dunstrc" >"$logdir/dunst.log" 2>&1 &
fi
