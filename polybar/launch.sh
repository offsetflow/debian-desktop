#!/bin/sh
# dwm 在 X11 初始化后调用一次。两屏共用外观，只有主屏注册全局手势。
set -eu
export DESKTOP_BAR
DESKTOP_BAR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
export FONTCONFIG_FILE="$DESKTOP_BAR/fonts/meter.conf"
export BAR_LOG_DIR="${XDG_CACHE_HOME:-$HOME/.cache}/polybar"
mkdir -p "$BAR_LOG_DIR"
# The native module disables itself if the sound server is not ready at login.
# Probe only once. Keep a slower, usable volume control until the next bar reload.
audio=pulseaudio
if ! timeout 1 pamixer --get-volume >/dev/null 2>&1; then
    audio=volume-fallback
fi
monitors=$(polybar --list-monitors)
primary=$(printf '%s\n' "$monitors" | awk '/\(primary\)/ {sub(/:.*/, "", $1); print $1; exit}')
if [ -z "$primary" ]; then
    primary=$(printf '%s\n' "$monitors" | sed -n '1s/:.*//p')
fi
printf '%s\n' "$monitors" | while IFS= read -r line; do
    monitor=${line%%:*}
    [ -n "$monitor" ] || continue
    # 登录和重新接入外屏时各检查一次。校正不可用时照常启动顶栏。
    if [ "$monitor" = HDMI-0 ]; then
        "${DEBIAN_DESKTOP_PREFIX:-$HOME/.local}/lib/debian-desktop/hdmi-levels" apply || :
    fi
    # 重复运行时不叠加顶栏，也不结束其他 X 会话上的进程。
    if xwininfo -name "polybar-main_$monitor" >/dev/null 2>&1; then
        continue
    fi
    left_modules="system-mark floating xworkspaces"
    right_modules="input-method brightness $audio wlan battery notifications power"
    if [ "$monitor" = "$primary" ]; then
        left_modules="$left_modules spectrum"
        right_modules="tray $right_modules"
    fi
    # 每块屏幕独立启动。绝对像素字号让混合 DPI 不依赖全局 Xft.dpi。
    mode=$(printf '%s' "$line" | awk -F'[: +]+' '{print $2}')
    (
        export DESKTOP_SCALE=1
        case "$(/usr/bin/python3 -B "$DESKTOP_BAR/../x11/scale_policy.py" "$mode")" in
            2)
                export DESKTOP_SCALE=1.5 BAR_HEIGHT=54px BAR_BORDER_BOTTOM_SIZE=6px
                export BAR_LINE_SIZE=3px BAR_TRAY_SIZE=24px BAR_TRAY_SPACING=8px
                export BAR_FONT_0="JetBrains Mono:pixelsize=22;6"
                export BAR_FONT_1="Noto Sans CJK SC:pixelsize=22;6"
                export BAR_FONT_2="FontAwesome:pixelsize=22;6"
                export BAR_FONT_3="DejaVu Sans:pixelsize=22;6"
                export BAR_FONT_4="Symbols Nerd Font Mono:pixelsize=22;6"
                export BAR_FONT_5="Lumen Thin Meter:pixelsize=48;8"
                ;;
        esac
        export MONITOR="$monitor" POLYBAR_LEFT_MODULES="$left_modules" POLYBAR_RIGHT_MODULES="$right_modules"
        exec polybar --config="$DESKTOP_BAR/config.ini" main
    ) </dev/null >"$BAR_LOG_DIR/$monitor.log" 2>&1 &
done
