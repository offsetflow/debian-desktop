#!/bin/sh
# Simulate a missing EDID, a later mode on the same connector, duplicated
# notifications and unplug. No X connection or real display commands.
set -eu
repo=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
export HOME="$tmp" XDG_RUNTIME_DIR="$tmp" XDG_STATE_HOME="$tmp/state"
export DISPLAY=:lumen-fixture PATH="$tmp/bin:$PATH" LOG="$tmp/actions"
mkdir -p "$tmp/bin" "$tmp/x11" "$tmp/lockscreen" "$tmp/polybar/widgets" "$tmp/wallpapers"
cp "$repo"/polybar/widgets/instances.py "$tmp/polybar/widgets/"
cp "$repo"/x11/display-events.py "$repo"/x11/monitors.py "$tmp/x11/"
for f in lockscreen/lock.sh polybar/launch.sh wallpapers/set-wallpaper.sh; do
    printf '#!/bin/sh\necho "%s" >>"$LOG"\n' "$f" >"$tmp/$f"
    chmod +x "$tmp/$f"
done
# A wallpaper failure must not prevent the next essential component.
echo 'exit 1' >>"$tmp/wallpapers/set-wallpaper.sh"
cat >"$tmp/bin/xrandr" <<'XR'
#!/bin/sh
case "$1" in
    --current|--query)
        if [ -f "$HOME/external" ]; then
            echo 'DP-2 connected 1920x1080+0+0 (0x11) normal'
        else
            echo 'DP-2 connected primary 1920x1080+0+0 (0x11) normal'
        fi
        if [ -e "$HOME/plugged" ]; then
            if [ -f "$HOME/external" ]; then
                echo 'HDMI-0 connected primary 3840x2160+1920+0 (0x1c0) normal'
            else
                echo 'HDMI-0 connected'
            fi
            if [ -e "$HOME/ready" ]; then
                echo '  3840x2160 (0x1bf) 533.280MHz +preferred'
                echo '        v: height 2160 clock 60.00Hz'
                echo '  3840x2160 (0x1c0) 593.410MHz'
                echo '        v: height 2160 clock 59.94Hz'
            fi
        fi ;;
    *)
        echo "$*" >>"$LOG"
        if [ "$2" = HDMI-0 ]; then touch "$HOME/external"; else rm -f "$HOME/external"; fi ;;
esac
XR
cat >"$tmp/bin/xev" <<'EV'
#!/bin/sh
event='RRNotify event, subtype XRROutputChangeNotifyEvent'
wait_for_refresh() {
    for i in $(seq 1 130); do
        if [ "$(grep -c lockscreen "$LOG" 2>/dev/null || :)" = "$1" ]; then return; fi
        sleep .05
    done
    exit 1
}
echo "$event"
touch "$HOME/plugged"
echo "$event"
wait_for_refresh 1
touch "$HOME/ready"
echo "$event"
echo "$event"
wait_for_refresh 2
rm -f "$HOME/plugged"
echo "$event"
echo "$event"
EV
chmod +x "$tmp/bin/xrandr" "$tmp/bin/xev"
"$tmp/x11/display-events.py" right 2>"$tmp/log"
grep -Fxq -- '--output HDMI-0 --primary --mode 0x1c0 --right-of DP-2 --output DP-2 --auto' "$LOG"
grep -Fxq -- '--output DP-2 --primary --auto --pos 0x0' "$LOG"
test "$(grep -c '^--output' "$LOG")" -eq 2
test "$(grep -c '^polybar/' "$LOG")" -eq 3
test "$(grep -c '^lockscreen/' "$LOG")" -eq 3
grep -q 'display wallpaper:' "$tmp/log"
echo 'PASS: missing EDID, same-output recovery, duplicate events, wallpaper failure and unplug'
