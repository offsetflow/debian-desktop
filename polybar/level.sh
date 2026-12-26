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
event=$kind
case "$status" in
    *muted*) label=静音; value=0; event=muted ;;
    *%) value=${status##* }; value=${value%\%} ;;
    *) exit 0 ;;
esac
case "$value" in ''|*[!0-9]*) exit 0;; esac
# Send the verified value to the primary panel for this X session. The
# monitor is the originating bar, even if the pointer has moved since then.
display=${DISPLAY:-}
display=${display##*:}
if busctl --user --auto-start=no --timeout=350ms call \
    "org.lumen.Levels.d${display%%.*}" /org/lumen/Levels org.lumen.Levels Show \
    ssu "${MONITOR:-}" "$event" "$value" >/dev/null 2>&1; then
    exit 0
fi
# Preserve feedback if the panel or compositor is unavailable.
level=$value
[ "$level" -le 100 ] || level=100
dunstify -a LumenControl -u normal -t 1100 \
    -h "string:x-dunst-stack-tag:lumen-$kind" -h "int:value:$level" \
    "$label    $value%" >/dev/null 2>&1 || :
