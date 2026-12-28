#!/usr/bin/env bash
set -euo pipefail

repo_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
tmp_dir=$(mktemp -d)
trap 'rm -rf "$tmp_dir"' EXIT

lock_script="$repo_dir/lockscreen/lock.sh"
renderer="$repo_dir/lockscreen/background.py"
dwm_config="$repo_dir/suckless/dwm/config.def.h"
xinitrc="$repo_dir/x11/xinitrc"
installer="$repo_dir/scripts/install-i3lock-color.sh"
version_file="$repo_dir/lockscreen/i3lock-color-version"

[[ -x "$lock_script" ]]
[[ -x "$renderer" ]]
[[ -x "$installer" ]]
grep -Eq '^[0-9a-f]{40}$' "$version_file"
grep -Fq 'XK_l,      spawn,          {.v = lockcmd }' "$dwm_config"
grep -Fq 'xss-lock --transfer-sleep-lock -- "$prefix/bin/lock-screen"' "$xinitrc"
grep -Fq 'locker="${DEBIAN_DESKTOP_PREFIX:-$HOME/.local}/bin/i3lock-color"' "$lock_script"
grep -Fq 'XSS_SLEEP_LOCK_FD' "$lock_script"
grep -Fq -- '--cached' "$lock_script"
grep -Fq -- '--prepare' "$xinitrc"
grep -Fq -- '--force-clock' "$lock_script"
grep -Fq -- '--refresh-rate=60 ' "$lock_script"
grep -Fq -- '--time-str="%H:%M"' "$lock_script"
grep -Fq -- '--date-str="%Y年%m月%d日   %A"' "$lock_script"
grep -Fq -- '--time-font="Comfortaa:style=Bold"' "$lock_script"
grep -Fq -- '--date-font="Noto Sans CJK SC:style=Regular"' "$lock_script"
grep -Fq -- '--indicator' "$lock_script"
grep -Fq -- '--keyhl-color=EDFAFFFF' "$lock_script"
grep -Fq -- '--bshl-color=FFB688FF' "$lock_script"
grep -Fq -- '--verif-text="正在验证"' "$lock_script"
grep -Fq -- '--wrong-text="密码错误，请重试"' "$lock_script"
grep -Fq -- '--noinput-text="尚未输入"' "$lock_script"
grep -Fq -- '--greeter-text="输入密码解锁"' "$lock_script"
grep -Fq -- '--show-failed-attempts' "$lock_script"
if grep -Fq -- '--no-unlock-indicator' "$lock_script"; then
    echo "unlock indicator is disabled in the lock script" >&2
    exit 1
fi
if grep -Eq -- 'avatar|username|LOCKSCREEN_(AVATAR|DISPLAY_NAME)' "$lock_script"; then
    echo "avatar or username configuration remains in the lock script" >&2
    exit 1
fi
if grep -Eq -- 'avatar|username|user_pill' "$renderer"; then
    echo "avatar or username rendering remains in the background renderer" >&2
    exit 1
fi
if grep -Fq 'strftime' "$renderer"; then
    echo "static clock rendering remains in the background renderer" >&2
    exit 1
fi
grep -Fq 'gblur=sigma=' "$renderer"
grep -Fq 'os.umask(0o077)' "$renderer"
grep -Fxq 'export DWM_LOCK_MOTION=1' "$lock_script"

# Pure Cairo: exercise the same success artwork without a lock window or PAM.
cc -std=gnu11 -O2 -Wall -Wextra -Werror "$repo_dir/tests/lock_motion_test.c" \
    $(pkg-config --cflags --libs cairo) -lm -o "$tmp_dir/lock-motion"
"$tmp_dir/lock-motion"

preview="$tmp_dir/preview.png"
mkdir -p "$tmp_dir/bin"
ln -s "$lock_script" "$tmp_dir/bin/lock-screen"
LOCKSCREEN_WALLPAPER="$repo_dir/wallpapers/wallhaven-o5zmwm_1920x1080.png" \
LOCKSCREEN_MONITORS='640x360+0+0' \
XDG_RUNTIME_DIR="$tmp_dir" \
    "$tmp_dir/bin/lock-screen" --preview "$preview" >/dev/null

[[ -s "$preview" && $(stat -c %a "$preview") == 600 ]]
dimensions=$(ffprobe -v error -select_streams v:0 \
    -show_entries stream=width,height -of csv=s=x:p=0 "$preview")
[[ "$dimensions" == "640x360" ]]

printf '%s\n' "lockscreen source tests passed"
