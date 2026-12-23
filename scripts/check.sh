#!/bin/sh
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
REPO_DIR=$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)
OMZ_VERSION_FILE=${OMZ_VERSION_FILE:-"$REPO_DIR/shell/omz-version"}
OMZ_REPOSITORY=${OMZ_REPOSITORY:-https://github.com/yaocccc/omz.git}
GETENT_BIN=${GETENT_BIN:-getent}
TARGET_USER=${TARGET_USER:-${SUDO_USER:-$USER}}
failed=0
prefix="$HOME/.local"
mise_bin="$HOME/.local/bin/mise"
python_bin=${PYTHON_BIN:-/usr/bin/python3}

case "${1:-}" in
    --desktop|'') ;;
    *) echo "usage: $0 [--desktop]" >&2; exit 2 ;;
esac

current="$HOME/.local/share/debian-desktop/releases/current"
if [ -L "$current" ] || [ -e "$current" ]; then
    prefix=$(/usr/bin/python3 -B "$SCRIPT_DIR/release.py" prefix) || exit 1
    export PATH="$prefix/bin:$PATH" DEBIAN_DESKTOP_PREFIX="$prefix"
    export DEBIAN_DESKTOP_ROOT="$prefix/share/debian-desktop"
    printf 'check: selected prefix %s\n' "$prefix"
fi
picom_bin="$prefix/bin/picom"

check_commands() {
    for command_name do
        if ! command -v "$command_name" >/dev/null 2>&1; then
            printf 'check: missing command: %s\n' "$command_name" >&2
            failed=1
        fi
    done
}

check_commands dwm st dmenu picom lumen-dwm-compositor cava xprop xwininfo xrandr polybar-msg \
    polybar dunst dunstify dunstctl startx fcitx5 pipewire wireplumber \
    flameshot feh ffmpeg i3lock-color xss-lock

if [ ! -x "$python_bin" ] \
    || ! "$python_bin" -c 'import cairo, gi; gi.require_version("Gtk", "3.0"); gi.require_version("PangoCairo", "1.0"); from gi.repository import Gtk, PangoCairo' \
        >/dev/null 2>&1
then
    printf 'check: missing Python GTK3 bindings for desktop popups\n' >&2
    failed=1
fi

if [ ! -x "$picom_bin" ]; then
    printf 'check: missing executable: %s\n' "$picom_bin" >&2
    failed=1
fi

check_link() {
    source=$1
    target=$2

    if [ ! -L "$target" ] || [ "$(readlink "$target" 2>/dev/null || true)" != "$source" ]; then
        printf 'check: incorrect link: %s (expected %s)\n' "$target" "$source" >&2
        failed=1
    fi
}

check_executable() {
    path=$1

    if [ ! -x "$path" ]; then
        printf 'check: script is not executable: %s\n' "$path" >&2
        failed=1
    fi
}

check_link "$REPO_DIR/x11/xinitrc" "$HOME/.xinitrc"
check_link "$REPO_DIR/picom/picom.conf" "$HOME/.config/picom/picom.conf"
check_link "$REPO_DIR/polybar/config.ini" "$HOME/.config/polybar/config.ini"
check_link "$REPO_DIR/dunst/dunstrc" "$HOME/.config/dunst/dunstrc"
check_link "$REPO_DIR/lockscreen/lock.sh" "$HOME/.local/bin/lock-screen"
check_link "$REPO_DIR/cava/start" "$HOME/.local/bin/cava-music"
check_link "$REPO_DIR/cava/config" "$HOME/.config/cava/config"
check_link "$REPO_DIR/x11/start-dwm.sh" "$HOME/.local/bin/dwm-left"
check_link "$REPO_DIR/x11/start-dwm.sh" "$HOME/.local/bin/dwm-right"
check_link lumen-dwm-compositor "$picom_bin"

if ! "$python_bin" -c 'import ctypes, sys; ctypes.CDLL(sys.argv[1]).panel_open' \
    "$prefix/lib/debian-desktop/libdetails.so" >/dev/null 2>&1; then
    printf 'check: cannot load libdetails.so, run scripts/install-polybar.sh\n' >&2
    failed=1
fi
if [ ! -s "$REPO_DIR/polybar/fonts/meter-fonts/LumenThinMeter.ttf" ]; then
    printf 'check: missing Polybar spectrum font\n' >&2
    failed=1
fi

check_executable "$REPO_DIR/x11/start-dwm.sh"
check_executable "$REPO_DIR/x11/start-flclash.py"
check_executable "$REPO_DIR/x11/app-scale.py"
check_commands readelf
for unit in debian-desktop-scale.path debian-desktop-scale.service; do
    check_link "$REPO_DIR/x11/$unit" "$HOME/.config/systemd/user/$unit"
done
if ! "$python_bin" -B "$REPO_DIR/x11/app-scale.py" --scale >/dev/null 2>&1; then
    echo 'check: cannot load desktop scale policy and registry' >&2
    failed=1
fi
check_executable "$REPO_DIR/x11/display-events.py"
check_executable "$REPO_DIR/scripts/install-randr.sh"
check_executable "$prefix/lib/debian-desktop/desktop-randr"
check_executable "$prefix/lib/debian-desktop/hdmi-levels"
check_executable "$REPO_DIR/scripts/install-app-scale.py"
for app in clion idea MemoryAnalyzer; do
    if [ -L "$HOME/.local/lib/debian-desktop/native/$app" ]; then
        check_link "$REPO_DIR/x11/app-scale.py" "$HOME/.local/bin/$app"
        check_executable "$HOME/.local/lib/debian-desktop/native/$app"
    fi
done
check_executable "$REPO_DIR/picom/launch.sh"
check_executable "$REPO_DIR/polybar/launch.sh"
check_executable "$REPO_DIR/polybar/calendar-popup.sh"
check_executable "$REPO_DIR/polybar/calendar-popup.py"
check_executable "$REPO_DIR/polybar/notification-center.sh"
check_executable "$REPO_DIR/polybar/notification-center.py"
check_executable "$REPO_DIR/dunst/launch.sh"
check_executable "$REPO_DIR/wallpapers/set-wallpaper.sh"
check_executable "$REPO_DIR/wallpapers/select-wallpaper.sh"
check_executable "$REPO_DIR/lockscreen/lock.sh"
check_executable "$REPO_DIR/lockscreen/background.py"
check_executable "$REPO_DIR/scripts/install-polybar.sh"
check_executable "$REPO_DIR/scripts/install-portal-scale.sh"
check_executable "$REPO_DIR/scripts/install-app-scale-modules.sh"
check_executable "$REPO_DIR/scripts/install-fcitx5-scale.sh"
check_executable "$REPO_DIR/fcitx5/launch.sh"
check_link "$REPO_DIR/x11/portal-scale.conf" "$HOME/.config/systemd/user/xdg-desktop-portal-gtk.service.d/50-desktop-scale.conf"
for module in portal-scale chromium-scale gtk-window-scale; do
    if ! "$python_bin" -c 'import ctypes, sys; ctypes.CDLL(sys.argv[1]).gtk_module_init' \
        "$prefix/lib/debian-desktop/lib$module.so" >/dev/null 2>&1; then
        printf 'check: cannot load GTK module lib%s.so\n' "$module" >&2
        failed=1
    fi
done
if ! "$python_bin" -c 'import ctypes, sys; ctypes.CDLL(sys.argv[1]).g_io_module_load' \
    "$prefix/lib/debian-desktop/pavucontrol/libpavucontrol-scale.so" >/dev/null 2>&1; then
    printf 'check: cannot load pavucontrol module, run scripts/install-app-scale-modules.sh\n' >&2
    failed=1
fi
check_executable "$REPO_DIR/polybar/widgets/details.py"
check_executable "$REPO_DIR/polybar/level.sh"
check_executable "$REPO_DIR/scripts/install-i3lock-color.sh"

if [ "${1:-}" = "--desktop" ]; then
    if [ "$failed" -eq 0 ]; then
        printf '%s\n' 'check: dwm and Lumen desktop installation is ready'
    fi
    exit "$failed"
fi

check_commands gsimplecal mpv flock systemd-run nsxiv thunar git zsh fzf fd fdfind rg nvim lua
if [ ! -x "$mise_bin" ]; then
    printf 'check: missing executable: %s\n' "$mise_bin" >&2
    failed=1
fi

check_link "$REPO_DIR/gsimplecal/config" "$HOME/.config/gsimplecal/config"
check_link "$REPO_DIR/fontconfig/fonts.conf" "$HOME/.config/fontconfig/fonts.conf"
check_link "$REPO_DIR/neovim/init.lua" "$HOME/.config/nvim/init.lua"
check_link "$REPO_DIR/x11/mimeapps.list" "$HOME/.config/mimeapps.list"
check_link "$REPO_DIR/shell/zshrc" "$HOME/.zshrc"
fdfind_path=$(command -v fdfind 2>/dev/null || true)
if [ -n "$fdfind_path" ]; then
    check_link "$fdfind_path" "$HOME/.local/bin/fd"
fi

check_executable "$prefix/bin/xwinwrap"
check_executable "$REPO_DIR/wallpapers/live-wallpaper.sh"
check_executable "$REPO_DIR/wallpapers/download-los-angeles-night.sh"
check_executable "$REPO_DIR/wallpapers/download-new-york-night.sh"
check_executable "$REPO_DIR/scripts/install-xwinwrap.sh"
check_executable "$REPO_DIR/scripts/install-omz.sh"
check_executable "$REPO_DIR/scripts/set-default-shell.sh"
check_executable "$REPO_DIR/scripts/update-system.sh"

omz_dir="$HOME/.local/share/omz"
if ! git -C "$omz_dir" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    printf 'check: OMZ is not a Git checkout: %s\n' "$omz_dir" >&2
    failed=1
else
    expected_origin=$OMZ_REPOSITORY
    installed_origin=$(git -C "$omz_dir" remote get-url origin 2>/dev/null || true)
    if [ "$installed_origin" != "$expected_origin" ]; then
        printf 'check: OMZ origin mismatch: expected %s, got %s\n' \
            "$expected_origin" "${installed_origin:-<missing>}" >&2
        failed=1
    fi

    expected_version=
    if [ -r "$OMZ_VERSION_FILE" ]; then
        IFS= read -r expected_version <"$OMZ_VERSION_FILE" || true
    fi
    installed_version=$(git -C "$omz_dir" rev-parse HEAD 2>/dev/null || true)
    if [ -z "$expected_version" ] || [ "$installed_version" != "$expected_version" ]; then
        printf 'check: OMZ version mismatch: expected %s, got %s\n' \
            "${expected_version:-<missing>}" "${installed_version:-<missing>}" >&2
        failed=1
    fi
fi

zsh_path=${ZSH_PATH:-$(command -v zsh 2>/dev/null || true)}
passwd_record=$("$GETENT_BIN" passwd "$TARGET_USER" 2>/dev/null || true)
current_shell=${passwd_record##*:}
if [ -z "$zsh_path" ] || [ "$current_shell" != "$zsh_path" ]; then
    printf 'check: default shell is not Zsh: expected %s, got %s\n' \
        "${zsh_path:-<missing>}" "${current_shell:-<missing>}" >&2
    failed=1
fi

if [ "$failed" -eq 0 ]; then
    printf '%s\n' "check: base desktop installation is ready"
fi

exit "$failed"
