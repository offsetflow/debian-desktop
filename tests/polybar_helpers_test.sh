#!/bin/sh
set -eu

repo_root="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
brightness="$repo_root/polybar/brightness.sh"
level="$repo_root/polybar/level.sh"
input_method="$repo_root/polybar/input-method.sh"
power_menu="$repo_root/polybar/power-menu.sh"

fail() {
    printf '%s\n' "FAIL: $*" >&2
    exit 1
}

for script in "$brightness" "$level" "$input_method" "$power_menu"; do
    [ -x "$script" ] || fail "missing executable helper: $script"
    sh -n "$script" || fail "invalid shell syntax: $script"
done

tmpdir="$(mktemp -d)"
trap 'rm -rf "$tmpdir"' EXIT HUP INT TERM
log="$tmpdir/actions.log"
: >"$log"

cat >"$tmpdir/xrandr" <<'FAKE_XRANDR'
#!/bin/sh
if [ "$*" = "--current --verbose" ]; then
    printf '%s\n' "HDMI-0 connected primary 1920x1080+0+0"
    printf '\tBrightness: %s\n' "${XRANDR_BRIGHTNESS:-0.75}"
    printf '%s\n' "DP-2 connected 1920x1080+1920+0"
    printf '\tBrightness: 1.0\n'
    exit 0
fi
printf '%s\n' "$*" >>"$ACTION_LOG"
FAKE_XRANDR
chmod +x "$tmpdir/xrandr"

output="$(MONITOR=HDMI-0 XRANDR_BIN="$tmpdir/xrandr" ACTION_LOG="$log" "$brightness" get)"
[ "$output" = "☀ 75%" ] || fail "unexpected brightness label: $output"

MONITOR=HDMI-0 XRANDR_BIN="$tmpdir/xrandr" ACTION_LOG="$log" "$brightness" up
grep -Fq -- '--output HDMI-0 --brightness 0.80' "$log"     || fail "brightness up should add five percent"

: >"$log"
MONITOR=HDMI-0 XRANDR_BIN="$tmpdir/xrandr" XRANDR_BRIGHTNESS=1.0 ACTION_LOG="$log" "$brightness" up
grep -Fq -- '--output HDMI-0 --brightness 1.00' "$log"     || fail "brightness should clamp at one hundred percent"

: >"$log"
MONITOR=HDMI-0 XRANDR_BIN="$tmpdir/xrandr" XRANDR_BRIGHTNESS=0.4 ACTION_LOG="$log" "$brightness" down
grep -Fq -- '--output HDMI-0 --brightness 0.40' "$log"     || fail "brightness should clamp at forty percent"

# A failed native read/write on the protected HDMI output must never fall
# through to the generic gamma command. Only an identified other model may.
mkdir -p "$tmpdir/.local/lib/debian-desktop"
cat >"$tmpdir/.local/lib/debian-desktop/hdmi-levels" <<'FAKE_HDMI'
#!/bin/sh
if [ "$RESULT" = 0 ]; then printf '☀ 95%%\n'; fi
exit "$RESULT"
FAKE_HDMI
chmod +x "$tmpdir/.local/lib/debian-desktop/hdmi-levels"
native_brightness() {
    env -u XRANDR_BIN HOME="$tmpdir" PATH="$tmpdir:$PATH" MONITOR=HDMI-0 ACTION_LOG="$log" \
        RESULT="$1" "$brightness" "$2"
}
: >"$log"
if native_brightness 1 down; then fail "unknown HDMI output must reject adjustment"; fi
[ ! -s "$log" ] || fail "failed HDMI guard overwrote calibration"
[ "$(native_brightness 0 up)" = "☀ 95%" ] || fail "use the native readback"
[ ! -s "$log" ] || fail "native adjustment also ran generic brightness"
native_brightness 3 down
grep -Fq -- '--output HDMI-0 --brightness 0.70' "$log" || fail "other HDMI model must retain its control"

cat >"$tmpdir/pamixer" <<'FAKE_PAMIXER'
#!/bin/sh
case "$*" in
    --get-volume-human) printf '%s\n' "$VOLUME" ;;
    --increase\ 5|--decrease\ 5|--toggle-mute) printf '%s\n' "$*" >>"$ACTION_LOG" ;;
    *) exit 1 ;;
esac
FAKE_PAMIXER
chmod +x "$tmpdir/pamixer"
audio() {
    PATH="$tmpdir:$PATH" ACTION_LOG="$log" VOLUME="$1" "$repo_root/polybar/audio.sh" "$2"
}
[ "$(audio 62% get)" = "  62%" ] || fail "volume should preserve its percentage and glyph"
[ "$(audio muted get)" = "  muted" ] || fail "muted volume should keep its glyph"
[ "$(audio '' get)" = "  unavailable" ] || fail "missing sound service should remain visible"
: >"$log"
for action in up down toggle; do audio '' "$action"; done
[ "$(cat "$log")" = "$(printf '%s\n' '--increase 5' '--decrease 5' '--toggle-mute')" ] || fail "changed volume actions"

cat >"$tmpdir/busctl" <<'FAKE_BUS'
#!/bin/sh
echo "busctl $*" >>"$ACTION_LOG"
exit "${BUS_RESULT:-0}"
FAKE_BUS
cat >"$tmpdir/dunstify" <<'FAKE_NOTIFY'
#!/bin/sh
echo "dunstify $*" >>"$ACTION_LOG"
FAKE_NOTIFY
chmod +x "$tmpdir/busctl" "$tmpdir/dunstify"
levels() {
    env -u XRANDR_BIN HOME="$tmpdir" DEBIAN_DESKTOP_PREFIX="$tmpdir/.local" PATH="$tmpdir:$PATH" \
        MONITOR=HDMI-0 DISPLAY=:123.0 ACTION_LOG="$log" VOLUME="$1" RESULT="$2" BUS_RESULT="$3" \
        "$level" "$4" "$5"
}
: >"$log"
[ "$(levels '64%' 0 0 audio get)" = "  64%" ] || fail "initial volume label"
[ "$(levels '' 0 0 brightness get)" = "☀ 95%" ] || fail "initial brightness label"
levels '' 1 0 brightness up >/dev/null
[ ! -s "$log" ] || fail "reads and failed HDMI changes must not display an OSD"
[ "$(levels '' 0 0 brightness down)" = "☀ 95%" ] || fail "preserve native label"
levels muted 0 0 audio toggle
levels '125%' 0 0 audio up
for event in 'brightness 95' 'muted 0' 'audio 125'; do
    grep -Fq "org.lumen.Levels.d123 /org/lumen/Levels org.lumen.Levels Show ssu HDMI-0 $event" "$log" \
        || fail "wrong OSD destination or payload: $event"
done
! grep -q dunstify "$log" || fail "a successful capsule must not duplicate a notification"
levels '125%' 0 1 audio up
grep -Eq 'dunstify .*lumen-audio .*int:value:100 .*125%' "$log" || fail "missing fallback OSD"

cat >"$tmpdir/fcitx5-remote" <<'FAKE_FCITX'
#!/bin/sh
if [ "${1:-}" = "-t" ]; then
    printf '%s\n' "toggle" >>"$ACTION_LOG"
    exit 0
fi
printf '%s\n' "${FCITX_STATE:-1}"
FAKE_FCITX
chmod +x "$tmpdir/fcitx5-remote"

output="$(FCITX_REMOTE_BIN="$tmpdir/fcitx5-remote" FCITX_STATE=0 ACTION_LOG="$log" "$input_method" status)"
[ "$output" = "" ] || fail "no input context should show the keyboard icon"
output="$(FCITX_REMOTE_BIN="$tmpdir/fcitx5-remote" FCITX_STATE=1 ACTION_LOG="$log" "$input_method" status)"
[ "$output" = "EN" ] || fail "inactive fcitx should show EN"
output="$(FCITX_REMOTE_BIN="$tmpdir/fcitx5-remote" FCITX_STATE=2 ACTION_LOG="$log" "$input_method" status)"
[ "$output" = "中" ] || fail "active fcitx should show Chinese indicator"
FCITX_REMOTE_BIN="$tmpdir/fcitx5-remote" ACTION_LOG="$log" "$input_method" toggle
grep -Fq 'toggle' "$log" || fail "input-method toggle should call fcitx5-remote -t"

cat >"$tmpdir/dmenu" <<'FAKE_DMENU'
#!/bin/sh
printf '%s\n' "${POWER_CHOICE:-}"
FAKE_DMENU
cat >"$tmpdir/systemctl" <<'FAKE_SYSTEMCTL'
#!/bin/sh
printf 'systemctl %s\n' "$*" >>"$ACTION_LOG"
FAKE_SYSTEMCTL
cat >"$tmpdir/pkill" <<'FAKE_PKILL'
#!/bin/sh
printf 'pkill %s\n' "$*" >>"$ACTION_LOG"
FAKE_PKILL
chmod +x "$tmpdir/dmenu" "$tmpdir/systemctl" "$tmpdir/pkill"

: >"$log"
POWER_CHOICE=Reboot DMENU_BIN="$tmpdir/dmenu" SYSTEMCTL_BIN="$tmpdir/systemctl" PKILL_BIN="$tmpdir/pkill" ACTION_LOG="$log" "$power_menu"
grep -Fq 'systemctl reboot' "$log" || fail "Reboot should call systemctl reboot"

: >"$log"
POWER_CHOICE=Logout DMENU_BIN="$tmpdir/dmenu" SYSTEMCTL_BIN="$tmpdir/systemctl" PKILL_BIN="$tmpdir/pkill" ACTION_LOG="$log" "$power_menu"
grep -Fq 'pkill -TERM -x dwm' "$log" || fail "Logout should terminate dwm"

: >"$log"
POWER_CHOICE= DMENU_BIN="$tmpdir/dmenu" SYSTEMCTL_BIN="$tmpdir/systemctl" PKILL_BIN="$tmpdir/pkill" ACTION_LOG="$log" "$power_menu"
[ ! -s "$log" ] || fail "cancelled power menu should not execute an action"

printf '%s\n' "OK: polybar helper scripts behave correctly"
