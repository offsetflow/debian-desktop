#!/bin/sh
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
DEFAULT_WALLPAPER="$SCRIPT_DIR/wallhaven-o5zmwm_1920x1080.png"
STATE_DIR=${XDG_STATE_HOME:-"$HOME/.local/state"}/debian-desktop
STATE_FILE="$STATE_DIR/wallpaper"
wallpaper=${1:-}

# 只在登录或刷新显示器时恢复上次选择，图片丢失则回退到默认壁纸。
if [ "$#" -eq 0 ]; then
    if [ -r "$STATE_DIR/wallpaper-mode" ] && [ "$(cat "$STATE_DIR/wallpaper-mode")" = live ]; then
        "$SCRIPT_DIR/live-wallpaper.sh" start || printf 'wallpaper: live playback unavailable; using static background\n' >&2
    fi
    if [ -r "$STATE_FILE" ]; then
        IFS= read -r wallpaper <"$STATE_FILE" || true
    fi
    if [ ! -f "$wallpaper" ]; then
        wallpaper=$DEFAULT_WALLPAPER
    fi
else
    # 状态文件一行保存一个路径，带换行的文件名无法正确恢复。
    case "$wallpaper" in
        *'
'*) printf 'wallpaper: invalid filename\n' >&2; exit 1 ;;
    esac
fi

if ! command -v feh >/dev/null 2>&1 || [ ! -f "$wallpaper" ] || [ ! -r "$wallpaper" ]; then
    [ "$#" -eq 0 ] && exit 0
    printf 'wallpaper: feh or selected image unavailable\n' >&2
    exit 1
fi

# 先在视频层下方分别填充每个显示器。feh 失败时保留视频和上次选择。
feh --no-fehbg --bg-fill "$wallpaper"

if [ "$#" -gt 0 ]; then
    mkdir -p "$STATE_DIR"
    "$SCRIPT_DIR/live-wallpaper.sh" stop
    printf '%s\n' "$wallpaper" >"$STATE_FILE"
    printf 'static\n' >"$STATE_DIR/wallpaper-mode"
fi
