#!/bin/sh
set -eu

case "${1:-get}" in
    get)
        value=$(pamixer --get-volume-human 2>/dev/null) || value=
        case "$value" in
            muted) printf '%s\n' "  muted" ;;
            *%) printf '  %s%%\n' "${value%?}" ;;
            *) printf '%s\n' "  unavailable" ;;
        esac
        ;;
    toggle)
        pamixer --toggle-mute
        ;;
    up)
        pamixer --increase 5
        ;;
    down)
        pamixer --decrease 5
        ;;
    *)
        printf 'usage: %s {get|toggle|up|down}\n' "$0" >&2
        exit 2
        ;;
esac
