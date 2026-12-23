#!/usr/bin/env bash
set -euo pipefail

repo_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
launch_script="$repo_dir/picom/launch.sh"

tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
export HOME="$tmp/home" XDG_CACHE_HOME="$tmp/cache"
for prefix in "$HOME/.local" "$tmp/selected version/prefix"; do
    mkdir -p "$prefix/bin"
    cat >"$prefix/bin/lumen-dwm-compositor" <<'COMPOSITOR'
#!/bin/sh
printf '%s\n' "$0" "$@" > "$0.args"
COMPOSITOR
    chmod +x "$prefix/bin/lumen-dwm-compositor"
    if [[ $prefix == "$HOME/.local" ]]; then
        unset DEBIAN_DESKTOP_PREFIX
    else
        export DEBIAN_DESKTOP_PREFIX="$prefix"
    fi
    "$launch_script"
    output="$prefix/bin/lumen-dwm-compositor.args"
    for i in {1..50}; do [[ -s "$output" ]] && break; sleep .02; done
    printf '%s\n' "$prefix/bin/lumen-dwm-compositor" --config "$repo_dir/picom/picom.conf" | diff -u - "$output"
done
grep -Fq "pointing_to: 'lumen-dwm-compositor'" "$repo_dir/picom/meson.build"

if grep -Fq '/usr/local/bin/picom' "$launch_script"; then
    echo "picom launcher still uses /usr/local/bin" >&2
    exit 1
fi

printf '%s\n' "picom launch tests passed"
