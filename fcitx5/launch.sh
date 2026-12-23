#!/bin/sh
# Keep the override local to this X11 input method. Never replace the system UI.
set -eu
version=$(dpkg-query -W -f='${Version}' fcitx5-modules 2>/dev/null || :)
dir="${DEBIAN_DESKTOP_PREFIX:-$HOME/.local}/lib/debian-desktop/fcitx5/$version"
if [ -n "$version" ] && [ -r "$dir/libclassicui.so" ] && [ -z "${FCITX_ADDON_DIRS:-}" ]; then
    system=$(dpkg-query -L fcitx5-modules | sed -n 's|/libclassicui\.so$||p')
    if [ -r "$system/libclassicui.so" ]; then
        export FCITX_ADDON_DIRS="$dir:$system"
        if [ "${XDG_CURRENT_DESKTOP:-}" = dwm ]; then
            export DWM_FCITX_NO_TRAY=1
        fi
    fi
fi
exec fcitx5 -rd
