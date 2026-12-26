#!/bin/sh
set -eu

repo_root="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
config="$repo_root/polybar/config.ini"
launch="$repo_root/polybar/launch.sh"
audio="$repo_root/polybar/audio.sh"
prepare="$repo_root/scripts/prepare-desktop.sh"

fail() {
    printf '%s\n' "FAIL: $*" >&2
    exit 1
}

grep -Fq 'height = ${env:BAR_HEIGHT:36px}' "$config"     || fail "bar should match the approved 36px visual height"
grep -Fq 'modules-left = ${env:POLYBAR_LEFT_MODULES:system-mark floating xworkspaces}' "$config"     || fail "use per-monitor left modules"
grep -Eq '^[[:space:]]*modules-center[[:space:]]*=[[:space:]]*date[[:space:]]*$' "$config"     || fail "date should remain centered"
grep -Fq 'modules-right = ${env:POLYBAR_RIGHT_MODULES:input-method brightness pulseaudio wlan battery notifications power}' "$config"     || fail "right modules should be injected per monitor"
! grep -Eq '^[[:space:]]*modules-left.*xwindow' "$config"     || fail "window title module should not duplicate dynamic workspace names"

for module in system-mark floating xworkspaces spectrum date tray input-method brightness pulseaudio wlan battery notifications power; do
    grep -Fq "[module/$module]" "$config" || fail "missing module: $module"
done

! grep -Fq 'type = internal/pulseaudio' "$config" || fail "do not poll per screen for audio events"
grep -Fq 'pa_context_subscribe' "$repo_root/polybar/widgets/volume.py" || fail "subscribe to volume changes"
grep -Fq 'hook-0 = "$DESKTOP_BAR/level.sh" audio get' "$config" || fail "initial audio read"
grep -Fq 'audio toggle:' "$config" || fail "preserve the volume menu"
grep -Fq 'audio up:' "$config" && grep -Fq 'audio down:' "$config" || fail "preserve volume scrolling"
grep -Fq 'type = custom/ipc' "$config" || fail "input method must not poll per monitor"
grep -Fq 'type = internal/tray' "$config"     || fail "primary bar should use the native tray"
grep -Fq 'pin-workspaces = true' "$config"     || fail "workspaces must remain monitor-local"
grep -Fq "class_g = 'LumenSelection'" "$repo_root/picom/picom.conf" || fail "active highlight must not get a compositor shadow or a second fade"
grep -Fq 'hook-0 = "$DESKTOP_BAR/level.sh" brightness get' "$config"     || fail "brightness module should use the helper"
grep -Fq '$DESKTOP_BAR/input-method.sh status' "$config"     || fail "input module should use the helper"
grep -Fq '%{A1:$DESKTOP_BAR/input-method.sh toggle:}%{A3:fcitx5-config-qt:} <output> %{A}%{A}' "$config" \
    || fail "input label must support left-click toggle and right-click settings"
grep -Fq '$DESKTOP_BAR/power-menu.sh' "$config"     || fail "power module should open the dmenu helper"

grep -Fq ';%{O0}' "$config" \
    || fail "empty dwm tags should be hidden"
grep -Fq 'FontAwesome' "$config" \
    || fail "status icons should use Font Awesome instead of text abbreviations"
if grep -Fq '${env:HOME}' "$config"; then
    fail "module shell commands must not contain unexpanded Polybar HOME expressions"
fi
grep -Fq '  %s%%' "$audio" \
    || fail "volume should use an icon"
grep -Fq 'label-connected =   %signal%%' "$config" \
    || fail "Wi-Fi should use an icon"
grep -Fq 'label-discharging =   %percentage%%' "$config" \
    || fail "battery should use an icon"

grep -Fq 'primary=' "$launch"     || fail "launcher should choose a deterministic primary monitor"
grep -Fq 'left_modules="$left_modules spectrum"' "$launch" || fail "missing primary spectrum"
grep -Fq 'right_modules="tray $right_modules"' "$launch"     || fail "only the primary monitor should receive the tray"
grep -Fq 'POLYBAR_RIGHT_MODULES="$right_modules"' "$launch"     || fail "launcher should pass right modules to each bar"

grep -Fq 'x11-xserver-utils' "$prepare"     || fail "bootstrap should install xrandr"
grep -Fq 'fcitx5-chinese-addons' "$prepare"     || fail "bootstrap should install the managed Chinese input method"

printf '%s\n' "OK: polybar matches the approved compact app-tab design"
