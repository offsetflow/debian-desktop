#!/usr/bin/env bash
set -euo pipefail

repo_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
launch_script="$repo_dir/picom/launch.sh"

grep -Fq '"$HOME/.local/bin/lumen-dwm-compositor" --config "$dir/picom.conf"' "$launch_script"
grep -Fq "pointing_to: 'lumen-dwm-compositor'" "$repo_dir/picom/meson.build"

if grep -Fq '/usr/local/bin/picom' "$launch_script"; then
    echo "picom launcher still uses /usr/local/bin" >&2
    exit 1
fi

printf '%s\n' "picom launch tests passed"
