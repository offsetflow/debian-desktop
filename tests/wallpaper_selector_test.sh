#!/usr/bin/env bash
set -euo pipefail

repo_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
tmp_dir=$(mktemp -d)
trap 'rm -rf "$tmp_dir"' EXIT

grep -Fq 'XK_w,      spawn,          {.v = wallpaperselectcmd }' \
    "$repo_dir/suckless/dwm/config.def.h"
grep -Fq '| `Alt + Shift + W` | 预览并选择桌面壁纸 |' \
    "$repo_dir/KEYBINDINGS.md"

stub_dir="$tmp_dir/bin"
state_dir="$tmp_dir/state"
command_log="$tmp_dir/commands.log"
selected_wallpaper="$repo_dir/wallpapers/wallhaven-o5zmwm_1920x1080.png"
mkdir -p "$stub_dir"
export HOME="$tmp_dir/home" XDG_RUNTIME_DIR="$tmp_dir/runtime" XDG_DATA_HOME="$tmp_dir/user data"
export DEBIAN_DESKTOP_ROOT="$repo_dir"
mkdir -p "$HOME/workspace/personal/debian-desktop/wallpapers"
touch "$HOME/workspace/personal/debian-desktop/wallpapers/not-in-gallery.png"

cat >"$stub_dir/feh" <<'EOF'
#!/bin/sh
printf 'feh' >>"$COMMAND_LOG"
printf ' %s' "$@" >>"$COMMAND_LOG"
printf '\n' >>"$COMMAND_LOG"
EOF

cat >"$stub_dir/nsxiv" <<'EOF'
#!/bin/sh
printf 'nsxiv' >>"$COMMAND_LOG"
printf ' %s' "$@" >>"$COMMAND_LOG"
printf '\n' >>"$COMMAND_LOG"
cat >"$NSXIV_INPUT_LOG"
printf '%s\n' "$SELECTED_WALLPAPER"
EOF

chmod +x "$stub_dir/feh" "$stub_dir/nsxiv"

PATH="$stub_dir:$PATH" \
COMMAND_LOG="$command_log" \
NSXIV_INPUT_LOG="$tmp_dir/nsxiv-input.log" \
SELECTED_WALLPAPER="$selected_wallpaper" \
XDG_STATE_HOME="$state_dir" \
    "$repo_dir/wallpapers/select-wallpaper.sh"

grep -Fqx 'nsxiv -t -o -i' "$command_log"
grep -Fqx "feh --no-fehbg --bg-fill $selected_wallpaper" "$command_log"
grep -Fqx "$selected_wallpaper" "$state_dir/debian-desktop/wallpaper"
grep -Fqx "$selected_wallpaper" "$tmp_dir/nsxiv-input.log"
[[ $(wc -l <"$tmp_dir/nsxiv-input.log") -eq 1 ]]
[[ ! -e "$XDG_DATA_HOME" ]]
if grep -Fq "$repo_dir/wallpapers/1.sh" "$tmp_dir/nsxiv-input.log"; then
    printf '%s\n' "non-image file was sent to nsxiv" >&2
    exit 1
fi

: >"$command_log"
PATH="$stub_dir:$PATH" \
COMMAND_LOG="$command_log" \
XDG_STATE_HOME="$state_dir" \
    "$repo_dir/wallpapers/set-wallpaper.sh"

grep -Fqx "feh --no-fehbg --bg-fill $selected_wallpaper" "$command_log"

# A release reads the shared images, including personal files with spaces.
gallery="$XDG_DATA_HOME/debian-desktop/wallpapers"
mkdir -p "$gallery"
custom="$gallery/我的 壁纸.JPG"
touch "$custom" "$gallery/image.webp" "$gallery/clip.mp4" "$gallery/source.mov" "$gallery/readme.txt"
touch "$gallery/"$'bad\nname.png'
export PATH="$stub_dir:$PATH" COMMAND_LOG="$command_log" XDG_STATE_HOME="$state_dir"
export NSXIV_INPUT_LOG="$tmp_dir/nsxiv-input.log" SELECTED_WALLPAPER="$custom"
"$repo_dir/wallpapers/select-wallpaper.sh"
printf '%s\n' "$selected_wallpaper" "$gallery/image.webp" "$custom" | LC_ALL=C sort | diff -u - "$NSXIV_INPUT_LOG"
grep -Fqx "$custom" "$state_dir/debian-desktop/wallpaper"
: >"$command_log"
"$repo_dir/wallpapers/set-wallpaper.sh"
grep -Fqx "feh --no-fehbg --bg-fill $custom" "$command_log"

# Cancelling the picker leaves the selection and any active video alone.
printf 'live\n' >"$state_dir/debian-desktop/wallpaper-mode"
SELECTED_WALLPAPER='' "$repo_dir/wallpapers/select-wallpaper.sh"
grep -Fqx live "$state_dir/debian-desktop/wallpaper-mode"
grep -Fqx "$custom" "$state_dir/debian-desktop/wallpaper"

# Use an isolated launcher to check video selection and login restoration.
export DISPLAY=:99 DEBIAN_DESKTOP_PREFIX="$tmp_dir"
cat >"$stub_dir/xrandr" <<'EOF'
#!/bin/sh
echo 'Monitors: 2'
echo ' 0: +*HDMI-0 3840/530x2160/290+1920+0 HDMI-0'
echo ' 1: +DP-2 1920/344x1080/194+0+0 DP-2'
EOF
printf '#!/bin/sh\nexit 1\n' >"$stub_dir/systemctl"
printf '#!/bin/sh\nfor arg do :; done\necho "$arg" >>"$COMMAND_LOG"\n' >"$stub_dir/systemd-run"
for cmd in xwinwrap mpv; do ln -s /bin/true "$stub_dir/$cmd"; done
chmod +x "$stub_dir/"{xrandr,systemctl,systemd-run}
live="$repo_dir/wallpapers/live-wallpaper.sh"
choice="$state_dir/debian-desktop/live-wallpaper"
printf 'new-york-night\n' >"$choice"
printf video >"$gallery/clip.1920x1080.mp4"
printf video >"$gallery/new-york-night.mp4"
printf video >"$gallery/clip.mp4"
: >"$command_log"
"$live" on clip
printf 'new-york-night\nclip\n' | diff -u - "$choice"
"$live" start
for run in 1 2; do printf '%s\n' "$gallery/clip.mp4" "$gallery/clip.1920x1080.mp4"; done | diff -u - "$command_log"
printf video >"$gallery/../outside.mp4"
if "$live" on ../outside 2>/dev/null; then exit 1; fi
printf 'new-york-night\nclip\n' | diff -u - "$choice"
"$live" on new-york-night
printf 'new-york-night\n' | diff -u - "$choice"

printf '%s\n' "wallpaper selector tests passed"
