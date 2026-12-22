#!/bin/sh
# Reuse the existing device controls. Only an explicit user action raises an OSD.
set -eu
base=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
kind=${1:?audio or brightness}
action=${2:-get}
case "$kind" in
    audio) label=音量 ;;
    brightness) label=亮度 ;;
    *) exit 2 ;;
esac
control="$base/$kind.sh"
case "$action" in
    get) exec "$control" get ;;
    up|down) ;;
    toggle) [ "$kind" = audio ] || exit 2 ;;
    *) exit 2 ;;
esac
# Native HDMI adjustments return the verified level. Other providers need a readback.
if [ "$kind" = brightness ]; then
    status=$("$control" "$action") || exec "$control" get
    [ -n "$status" ] || status=$("$control" get) || exit 0
    printf '%s\n' "$status"
else
    "$control" "$action"
    status=$("$control" get) || exit 0
fi
case "$status" in
    *muted*) label=静音; value=0 ;;
    *%) value=${status##* }; value=${value%\%} ;;
    *) exit 0 ;;
esac
case "$value" in ''|*[!0-9]*) exit 0;; esac
level=$value
[ "$level" -le 100 ] || level=100
dunstify -a LumenControl -u normal -t 1100 \
    -h "string:x-dunst-stack-tag:lumen-$kind" -h "int:value:$level" \
    "$label    $value%" >/dev/null 2>&1 || :
