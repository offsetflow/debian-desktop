#!/bin/sh
set -eu
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
STATE_DIR=${XDG_STATE_HOME:-"$HOME/.local/state"}/debian-desktop
RUNTIME_DIR=${XDG_RUNTIME_DIR:-"$STATE_DIR"}/debian-desktop-wallpaper
# 旧版选择器在 stop 前也检查第一行，保留上次内置壁纸供旧会话和回滚使用。
preset=los-angeles-night
custom=
if [ -r "$STATE_DIR/live-wallpaper" ]; then
    {
        IFS= read -r preset || true
        IFS= read -r custom || true
    } <"$STATE_DIR/live-wallpaper"
fi
case "$preset" in
    los-angeles-night|new-york-night) ;;
    *) preset=los-angeles-night ;;
esac
mkdir -p "$STATE_DIR" "$RUNTIME_DIR"
# flock 保证重复启动时只保留一个播放器；锁随进程退出自动释放。
case "${1:-start}" in
    stop)
        for socket in "$RUNTIME_DIR"/*.sock; do
            [ -S "$socket" ] || continue
            python3 - "$socket" <<'PY'
import socket, sys
try:
    with socket.socket(socket.AF_UNIX) as s:
        s.connect(sys.argv[1])
        s.sendall(b'{"command":["quit"]}\n')
except OSError:
    pass
PY
        done
        # 等待旧播放器释放锁，确保紧接着 on 时可以立即重新启动。
        for lock in "$RUNTIME_DIR"/*.lock; do
            [ -f "$lock" ] || continue
            flock -w 5 "$lock" true || exit 1
        done
        ;;
    off)
        "$0" stop
        printf 'static\n' >"$STATE_DIR/wallpaper-mode"
        "$SCRIPT_DIR/set-wallpaper.sh"
        ;;
    start|on)
        wallpaper=${2:-${custom:-$preset}}
        case "$wallpaper" in
            *[!a-zA-Z0-9_-]*) printf 'live-wallpaper: invalid video name\n' >&2; exit 2 ;;
        esac
        VIDEO=${XDG_DATA_HOME:-"$HOME/.local/share"}/debian-desktop/wallpapers/$wallpaper.mp4
        if [ -z "${DISPLAY:-}" ] || [ ! -f "$VIDEO" ]; then
            if [ "${1:-start}" = on ]; then
                printf 'live-wallpaper: requires DISPLAY and video: %s\n' "$VIDEO" >&2
                exit 1
            fi
            exit 0
        fi
        command -v mpv >/dev/null
        XWINWRAP="${DEBIAN_DESKTOP_PREFIX:-$HOME/.local}/bin/xwinwrap"
        if [ ! -x "$XWINWRAP" ]; then
            printf 'live-wallpaper: missing %s\n' "$XWINWRAP" >&2
            exit 1
        fi
        if [ "${1:-start}" = on ]; then
            case "$wallpaper" in
                los-angeles-night|new-york-night) printf '%s\n' "$wallpaper" ;;
                *) printf '%s\n' "$preset" "$wallpaper" ;;
            esac >"$STATE_DIR/live-wallpaper"
            printf 'live\n' >"$STATE_DIR/wallpaper-mode"
        fi
        # 每个显示器单独填充，避免双屏把视频裁切成狭长画面。
        xrandr --listmonitors | awk 'NR > 1 {gsub(/\/[0-9]+/, "", $3); print $3}' |
        while IFS= read -r geometry; do
            # 有匹配分辨率的副本时，避免小屏也解码 4K 视频。
            video=${VIDEO%.mp4}.${geometry%%[+-]*}.mp4
            [ -s "$video" ] || video=$VIDEO
            # 子进程继承锁，直到 xwinwrap 与 mpv 完全退出。
            unit=$(systemd-escape "debian-desktop-wallpaper-$geometry")
            if systemctl --user is-active --quiet "$unit"; then
                if [ -n "${2:-}" ]; then
                    systemctl --user stop "$unit"
                else
                    continue
                fi
            fi
            systemd-run --user --quiet --collect --unit="$unit" \
                --setenv="DISPLAY=$DISPLAY" --setenv="XAUTHORITY=${XAUTHORITY:-$HOME/.Xauthority}" \
                --property="StandardOutput=append:$RUNTIME_DIR/$geometry.log" \
                --property="StandardError=append:$RUNTIME_DIR/$geometry.log" \
                flock -n "$RUNTIME_DIR/$geometry.lock" "$XWINWRAP" -ov -ni -b -nf -g "$geometry" -- \
                mpv --no-config -wid WID --no-audio --loop-file=inf \
                --gpu-api=opengl --hwdec=auto --hwdec-extra-frames=1 --swapchain-depth=2 \
                --panscan=1 --no-osc --no-input-default-bindings --quiet \
                --input-ipc-server="$RUNTIME_DIR/$geometry.sock" "$video" \
                </dev/null
        done
        ;;
    *) printf 'Usage: %s [on|off|start|stop] [video-name]\n' "$0" >&2; exit 2 ;;
esac
