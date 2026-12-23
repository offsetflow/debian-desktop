#!/bin/sh

xrandr_bin="${XRANDR_BIN:-xrandr}"
monitor="${MONITOR:-}"
action="${1:-get}"

# 保留外屏的高亮校正。直接使用 --brightness 会替换整张曲线并引起偏色。
if [ "$monitor" = HDMI-0 ] && [ -z "${XRANDR_BIN:-}" ]; then
    "${DEBIAN_DESKTOP_PREFIX:-$HOME/.local}/lib/debian-desktop/hdmi-levels" "$action"
    case $? in
        0) exit 0 ;;
        3) : ;;  # EDID 明确属于另一型号，沿用通用控制。
        *) [ "$action" = get ] || exit 1 ;;  # 识别不完整时只读，不能覆盖校色。
    esac
fi

current_brightness() {
    [ -n "$monitor" ] || return 1
    "$xrandr_bin" --current --verbose 2>/dev/null | awk -v target="$monitor" '
        $1 == target && $2 == "connected" {
            active = 1
            next
        }
        active && /^[[:space:]]+Brightness:/ {
            print $2
            exit
        }
        active && /^[^[:space:]]/ {
            active = 0
        }
    '
}

current="$(current_brightness)"
case "$current" in
    ''|*[!0-9.]*)
        [ "$action" = "get" ] && printf '%s\n' "☀ --"
        exit 0
        ;;
esac
case "$action" in
    get)
        percentage="$(awk -v value="$current" 'BEGIN { printf "%d", value * 100 + 0.5 }')"
        printf '☀ %s%%\n' "$percentage"
        ;;
    up|down)
        if [ "$action" = "up" ]; then
            delta="0.05"
        else
            delta="-0.05"
        fi
        next="$(awk -v value="$current" -v delta="$delta" 'BEGIN {
            value += delta
            if (value > 1.0) value = 1.0
            if (value < 0.4) value = 0.4
            printf "%.2f", value
        }')"
        "$xrandr_bin" --output "$monitor" --brightness "$next" >/dev/null 2>&1 || true
        ;;
esac
