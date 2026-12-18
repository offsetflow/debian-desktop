#!/bin/sh

set -eu

position=${1:-right}

case "$position" in
    left|right) ;;
    *)
        echo "usage: $0 [left|right]" >&2
        exit 2
        ;;
esac

if ! command -v xrandr >/dev/null 2>&1; then
    echo "setup-monitors: xrandr is not installed" >&2
    exit 1
fi

snapshot=$(xrandr --query)
connected_outputs=$(printf '%s\n' "$snapshot" | awk '$2 == "connected" { print $1 }')
internal_output=
external_output=

# 优先使用标准的笔记本面板名称，避免把 DisplayPort 外屏误判为内屏。
for output in $connected_outputs; do
    case "$output" in
        eDP*|LVDS*|DSI*)
            internal_output=$output
            break
            ;;
    esac
done

# NVIDIA 驱动可能把笔记本内屏命名为 DP-*；仅在没有标准名称时回退。
if [ -z "$internal_output" ]; then
    for output in $connected_outputs; do
        case "$output" in
            DP-*)
                internal_output=$output
                break
                ;;
        esac
    done
fi

if [ -z "$internal_output" ]; then
    echo "setup-monitors: no connected laptop display found" >&2
    exit 1
fi

for output in $connected_outputs; do
    if [ "$output" != "$internal_output" ]; then
        external_output=$output
        break
    fi
done

if [ -z "$external_output" ]; then
    xrandr --auto --output "$internal_output" --primary --auto --pos 0x0
    exit 0
fi

# On the VX2479 the preferred 60.00 Hz timing can produce a black screen.
# Select the independently verified CTA timing only if HDMI advertises it.
set -- --auto
case "$external_output" in
    HDMI-*)
        if printf '%s\n' "$snapshot" | awk -v output="$external_output" '
            /^[^[:space:]]/ { selected = ($1 == output && $2 == "connected") }
            selected && $1 == "3840x2160" {
                for (i = 2; i <= NF; i++)
                    if ($i ~ /^59[.]94[*+]*$/) found = 1
            }
            END { exit !found }
        '; then
            set -- --mode 3840x2160 --rate 59.94
        fi
        ;;
esac

xrandr --output "$external_output" --primary "$@" "--$position-of" "$internal_output" \
       --output "$internal_output" --auto
