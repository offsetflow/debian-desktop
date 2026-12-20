#!/usr/bin/env bash
set -euo pipefail

repo_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
test_home=$(mktemp -d)
trap 'rm -rf "$test_home"' EXIT

mkdir -p "$test_home/.local/lib/debian-desktop"
printf 'stub' >"$test_home/.local/lib/debian-desktop/libportal-scale.so"
HOME="$test_home" "$repo_dir/scripts/deploy.sh"

assert_link() {
    target=$1
    expected=$2

    if [[ ! -L "$target" ]]; then
        printf 'expected symlink: %s\n' "$target" >&2
        exit 1
    fi
    if [[ $(readlink "$target") != "$expected" ]]; then
        printf 'wrong link target: %s\n' "$target" >&2
        exit 1
    fi
}

assert_link "$test_home/.config/systemd/user/xdg-desktop-portal-gtk.service.d/50-desktop-scale.conf" "$repo_dir/x11/portal-scale.conf"
assert_link "$test_home/.xinitrc" "$repo_dir/x11/xinitrc"
assert_link "$test_home/.local/bin/dwm-left" "$repo_dir/x11/start-dwm.sh"
assert_link "$test_home/.local/bin/dwm-right" "$repo_dir/x11/start-dwm.sh"
assert_link "$test_home/.local/bin/cava-music" "$repo_dir/cava/start"
assert_link "$test_home/.config/cava/config" "$repo_dir/cava/config"
assert_link "$test_home/.config/picom/picom.conf" "$repo_dir/picom/picom.conf"
assert_link "$test_home/.config/polybar/config.ini" "$repo_dir/polybar/config.ini"
assert_link "$test_home/.config/dunst/dunstrc" "$repo_dir/dunst/dunstrc"
assert_link "$test_home/.config/gsimplecal/config" "$repo_dir/gsimplecal/config"
assert_link "$test_home/.config/fontconfig/fonts.conf" "$repo_dir/fontconfig/fonts.conf"
assert_link "$test_home/.config/nvim/init.lua" "$repo_dir/neovim/init.lua"
assert_link "$test_home/.config/mimeapps.list" "$repo_dir/x11/mimeapps.list"
assert_link "$test_home/.zshrc" "$repo_dir/shell/zshrc"
assert_link "$test_home/.local/bin/lock-screen" "$repo_dir/lockscreen/lock.sh"
assert_link "$test_home/.local/bin/update-system" "$repo_dir/scripts/update-system.sh"

# A second run must leave already-correct links untouched.
HOME="$test_home" "$repo_dir/scripts/deploy.sh"

# Desktop-only deployment leaves unrelated settings alone.
desktop_home="$test_home/desktop"
mkdir -p "$desktop_home/.config"
printf 'custom\n' >"$desktop_home/.config/mimeapps.list"
HOME="$desktop_home" "$repo_dir/scripts/deploy.sh" --desktop
HOME="$desktop_home" "$repo_dir/scripts/deploy.sh" --desktop
for unit in debian-desktop-scale.path debian-desktop-scale.service; do
    assert_link "$desktop_home/.config/systemd/user/$unit" "$repo_dir/x11/$unit"
done
assert_link "$desktop_home/.local/bin/lock-screen" "$repo_dir/lockscreen/lock.sh"
assert_link "$desktop_home/.local/bin/cava-music" "$repo_dir/cava/start"
[[ $(cat "$desktop_home/.config/mimeapps.list") == custom && ! -e "$desktop_home/.zshrc" ]]

# The exact repository-generated legacy entry must migrate to the managed link.
legacy_home=$(mktemp -d)
cat >"$legacy_home/.xinitrc" <<'EOF'
#!/bin/sh

exec "$HOME/workspace/personal/debian-desktop/x11/xinitrc" "$@"
EOF
HOME="$legacy_home" "$repo_dir/scripts/deploy.sh"
assert_link "$legacy_home/.xinitrc" "$repo_dir/x11/xinitrc"
rm -rf "$legacy_home"

# The current unmanaged MIME defaults must migrate without losing associations.
mime_home=$(mktemp -d)
mkdir -p "$mime_home/.config"
cp "$repo_dir/x11/mimeapps.list.legacy" "$mime_home/.config/mimeapps.list"
HOME="$mime_home" "$repo_dir/scripts/deploy.sh"
assert_link "$mime_home/.config/mimeapps.list" "$repo_dir/x11/mimeapps.list"
rm -rf "$mime_home"

# An existing user-owned file must never be overwritten.
rm "$test_home/.xinitrc"
printf 'personal config\n' >"$test_home/.xinitrc"
if HOME="$test_home" "$repo_dir/scripts/deploy.sh" >"$test_home/deploy.out" 2>&1; then
    echo "expected an existing-file conflict to fail" >&2
    exit 1
fi
grep -Fq "deploy: conflict: $test_home/.xinitrc already exists" "$test_home/deploy.out"
[[ $(cat "$test_home/.xinitrc") == "personal config" ]]

# A user-owned .zshrc must be preserved as well.
zsh_home=$(mktemp -d)
printf 'personal zsh config\n' >"$zsh_home/.zshrc"
if HOME="$zsh_home" "$repo_dir/scripts/deploy.sh" >"$zsh_home/deploy.out" 2>&1; then
    echo "expected an existing .zshrc conflict to fail" >&2
    exit 1
fi
grep -Fq "deploy: conflict: $zsh_home/.zshrc already exists" "$zsh_home/deploy.out"
[[ $(cat "$zsh_home/.zshrc") == "personal zsh config" ]]
rm -rf "$zsh_home"

printf '%s\n' "deploy tests passed"
