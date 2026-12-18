#!/bin/sh

set -eu

repo_dir=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
script="$repo_dir/x11/setup-monitors.sh"
tmp_dir=$(mktemp -d)
trap 'rm -rf "$tmp_dir"' EXIT HUP INT TERM

cat >"$tmp_dir/xrandr" <<'EOF'
#!/bin/sh
if [ "${1:-}" = "--query" ]; then
    if [ "${XRANDR_SCENARIO:-dual}" = "internal" ]; then
        cat <<'OUTPUT'
Screen 0: minimum 8 x 8, current 2560 x 1600, maximum 32767 x 32767
eDP-1 connected primary 2560x1600+0+0 (normal left inverted right x axis y axis) 344mm x 194mm
OUTPUT
        exit 0
    fi
    if [ "${XRANDR_SCENARIO:-dual}" = "hdmi" ]; then
        cat <<'OUTPUT'
Screen 0: minimum 8 x 8, current 4480 x 1440, maximum 32767 x 32767
eDP-1 connected 2560x1600+1920+0 (normal left inverted right x axis y axis) 344mm x 194mm
HDMI-0 connected 1920x1080+0+0 (normal left inverted right x axis y axis) 527mm x 296mm
OUTPUT
        exit 0
    fi
    if [ "${XRANDR_SCENARIO:-dual}" = "viewsonic" ]; then
        cat <<'OUTPUT'
Screen 0: minimum 8 x 8, current 5760 x 2160, maximum 32767 x 32767
HDMI-0 connected primary 3840x2160+1920+0 (normal left inverted right x axis y axis) 530mm x 290mm
   3840x2160     60.00 +  59.94*   50.00    29.97
DP-2 connected 1920x1080+0+0 (normal left inverted right x axis y axis) 344mm x 194mm
   1920x1080     60.00*+
OUTPUT
        exit 0
    fi
    if [ "${XRANDR_SCENARIO:-dual}" = "nvidia" ]; then
        cat <<'OUTPUT'
Screen 0: minimum 8 x 8, current 4480 x 1440, maximum 32767 x 32767
DP-2 connected 2560x1600+1920+0 (normal left inverted right x axis y axis) 344mm x 194mm
HDMI-0 connected 1920x1080+0+0 (normal left inverted right x axis y axis) 527mm x 296mm
OUTPUT
        exit 0
    fi
    cat <<'OUTPUT'
Screen 0: minimum 8 x 8, current 4480 x 1440, maximum 32767 x 32767
eDP-1 connected 2560x1600+1920+0 (normal left inverted right x axis y axis) 344mm x 194mm
DP-1 connected 1920x1080+0+0 (normal left inverted right x axis y axis) 527mm x 296mm
OUTPUT
    exit 0
fi

printf '%s\n' "$*" >>"$XRANDR_LOG"
EOF
chmod +x "$tmp_dir/xrandr"

export PATH="$tmp_dir:$PATH"
export XRANDR_LOG="$tmp_dir/xrandr.log"
export XRANDR_SCENARIO=dual

: >"$XRANDR_LOG"
"$script" left
grep -Fx -- '--output DP-1 --primary --auto --left-of eDP-1 --output eDP-1 --auto' "$XRANDR_LOG" >/dev/null

: >"$XRANDR_LOG"
"$script" right
grep -Fx -- '--output DP-1 --primary --auto --right-of eDP-1 --output eDP-1 --auto' "$XRANDR_LOG" >/dev/null

: >"$XRANDR_LOG"
XRANDR_SCENARIO=hdmi "$script" left
grep -Fx -- '--output HDMI-0 --primary --auto --left-of eDP-1 --output eDP-1 --auto' "$XRANDR_LOG" >/dev/null

: >"$XRANDR_LOG"
XRANDR_SCENARIO=internal "$script" left
grep -Fx -- '--auto --output eDP-1 --primary --auto --pos 0x0' "$XRANDR_LOG" >/dev/null

: >"$XRANDR_LOG"
XRANDR_SCENARIO=nvidia "$script" left
grep -Fx -- '--output HDMI-0 --primary --auto --left-of DP-2 --output DP-2 --auto' "$XRANDR_LOG" >/dev/null

: >"$XRANDR_LOG"
XRANDR_SCENARIO=viewsonic "$script" right
grep -Fx -- '--output HDMI-0 --primary --mode 3840x2160 --rate 59.94 --right-of DP-2 --output DP-2 --auto' "$XRANDR_LOG" >/dev/null

if "$script" top >/dev/null 2>&1; then
    echo "invalid position unexpectedly succeeded" >&2
    exit 1
fi

echo "setup-monitors tests passed"
