#!/usr/bin/env bash
# Build the session listener and the launcher's one-shot queries in the same binary.
set -euo pipefail
repo=$(cd "$(dirname "$0")/.." && pwd)
lib="$HOME/.local/lib/debian-desktop"
mkdir -p "$lib"
build=$(mktemp -d "$lib/.randr.XXXXXXXX")
trap 'rm -rf -- "$build"' EXIT
/usr/bin/python3 -B "$repo/x11/scale_policy.py" --header >"$build/desktop-scale.h"
cc -std=c11 -O2 -Wall -Wextra -Werror -I"$build" "$repo/x11/desktop-randr.c" \
    $(pkg-config --cflags --libs xcb xcb-randr) -o "$build/desktop-randr"
cc -std=c11 -O2 -Wall -Wextra -Werror "$repo/x11/hdmi-levels.c" \
    -lXrandr -lXNVCtrl -lXext -lX11 -lm -o "$build/hdmi-levels"
mv -fT "$build/desktop-randr" "$lib/desktop-randr"
mv -fT "$build/hdmi-levels" "$lib/hdmi-levels"
