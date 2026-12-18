#!/bin/sh
# Use only a stub RandR event stream, private paths and a nonexistent display.
set -eu
repo=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
export HOME="$tmp" XDG_RUNTIME_DIR="$tmp" XDG_STATE_HOME="$tmp/state"
export DISPLAY=:lumen-fixture PATH="$tmp/bin:$PATH" LOG="$tmp/actions"
mkdir -p "$tmp/bin" "$tmp/x11" "$tmp/lockscreen" "$tmp/polybar" "$tmp/wallpapers"
cp "$repo"/x11/display-events.py "$repo"/x11/setup-monitors.sh "$tmp/x11/"
for f in lockscreen/lock.sh polybar/launch.sh wallpapers/set-wallpaper.sh; do
    printf '#!/bin/sh\necho "%s" >>"$LOG"\n' "$f" >"$tmp/$f"
    chmod +x "$tmp/$f"
done
cat >"$tmp/bin/xrandr" <<'XR'
#!/bin/sh
case "$1" in
    --current|--query)
        echo 'DP-2 connected 1920x1080+0+0'
        if [ -e "$HOME/plugged" ]; then
            echo 'HDMI-0 connected'
            echo '   3840x2160     60.00*+  59.94    29.97'
        else
            echo 'HDMI-0 disconnected'
        fi ;;
    *) echo "$*" >>"$LOG" ;;
esac
XR
cat >"$tmp/bin/xev" <<'EV'
#!/bin/sh
event='RRNotify event, subtype XRROutputChangeNotifyEvent'
echo "$event"
touch "$HOME/plugged"
echo "$event"
echo "$event"
for i in $(seq 1 90); do
    if grep -q lockscreen "$LOG" 2>/dev/null; then break; fi
    sleep .05
done
rm -f "$HOME/plugged"
echo "$event"
echo "$event"
EV
chmod +x "$tmp/bin/xrandr" "$tmp/bin/xev"
"$tmp/x11/display-events.py" right
grep -Fxq -- '--output HDMI-0 --primary --mode 3840x2160 --rate 59.94 --right-of DP-2 --output DP-2 --auto' "$LOG"
grep -Fxq -- '--auto --output DP-2 --primary --auto --pos 0x0' "$LOG"
test "$(grep -c '^polybar/' "$LOG")" -eq 2
test "$(grep -c '^lockscreen/' "$LOG")" -eq 2
echo 'PASS: connect once at 59.94, ignore repeated changes and return to the internal panel'
