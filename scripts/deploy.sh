#!/bin/sh
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
REPO_DIR=$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)

link_config() {
    source=$1
    target=$2
    legacy_file=${3:-}

    if [ -L "$target" ]; then
        current=$(readlink "$target")
        if [ "$current" = "$source" ]; then
            printf 'deploy: already linked: %s\n' "$target"
            return 0
        fi
        printf 'deploy: conflict: %s is a symlink to %s\n' "$target" "$current" >&2
        return 1
    fi

    if [ -e "$target" ]; then
        if [ -n "$legacy_file" ] && [ -f "$target" ] && cmp -s "$legacy_file" "$target"; then
            rm "$target"
            printf 'deploy: migrated legacy file: %s\n' "$target"
        else
            printf 'deploy: conflict: %s already exists\n' "$target" >&2
            return 1
        fi
    fi

    mkdir -p "$(dirname -- "$target")"
    ln -s "$source" "$target"
    printf 'deploy: linked: %s -> %s\n' "$target" "$source"
}

deploy_cava() {
    link_config "$REPO_DIR/cava/config" "$HOME/.config/cava/config"
    link_config "$REPO_DIR/cava/start" "$HOME/.local/bin/cava-music"
}

case "${1:-}" in
    --cava) deploy_cava; exit 0 ;;
    --desktop|'') ;;
    *) echo "usage: $0 [--desktop|--cava]" >&2; exit 2 ;;
esac

link_config "$REPO_DIR/x11/xinitrc" "$HOME/.xinitrc" "$REPO_DIR/x11/xinitrc.legacy"
link_config "$REPO_DIR/x11/start-dwm.sh" "$HOME/.local/bin/dwm-left"
link_config "$REPO_DIR/x11/start-dwm.sh" "$HOME/.local/bin/dwm-right"
link_config "$REPO_DIR/picom/picom.conf" "$HOME/.config/picom/picom.conf"
link_config "$REPO_DIR/polybar/config.ini" "$HOME/.config/polybar/config.ini"
link_config "$REPO_DIR/dunst/dunstrc" "$HOME/.config/dunst/dunstrc"
link_config "$REPO_DIR/lockscreen/lock.sh" "$HOME/.local/bin/lock-screen"
deploy_cava
if [ -s "$HOME/.local/lib/debian-desktop/libportal-scale.so" ]; then
    link_config "$REPO_DIR/x11/portal-scale.conf" \
        "$HOME/.config/systemd/user/xdg-desktop-portal-gtk.service.d/50-desktop-scale.conf"
fi
for unit in debian-desktop-scale.path debian-desktop-scale.service; do
    link_config "$REPO_DIR/x11/$unit" "$HOME/.config/systemd/user/$unit"
done
"$REPO_DIR/scripts/install-app-scale.py"
# 单独维护桌面时不处理文件关联、终端环境和编辑器的个人设置。
if [ "${1:-}" = "--desktop" ]; then exit 0; fi

link_config "$REPO_DIR/gsimplecal/config" "$HOME/.config/gsimplecal/config"
link_config "$REPO_DIR/fontconfig/fonts.conf" "$HOME/.config/fontconfig/fonts.conf"
link_config "$REPO_DIR/neovim/init.lua" "$HOME/.config/nvim/init.lua"
link_config "$REPO_DIR/x11/mimeapps.list" "$HOME/.config/mimeapps.list" \
    "$REPO_DIR/x11/mimeapps.list.legacy"
link_config "$REPO_DIR/shell/zshrc" "$HOME/.zshrc"
link_config "$REPO_DIR/scripts/update-system.sh" "$HOME/.local/bin/update-system"
