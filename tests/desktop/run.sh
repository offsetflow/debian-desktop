#!/usr/bin/env bash
# Run only verified build artifacts in a private X11 session, HOME and D-Bus.
set -euo pipefail
cd "$(dirname "$0")/../.."
mode=${1:-details}
case $mode in
    release|hidpi|lock-hidpi|apps|portal|quit|transfer|brightness|hub|chrome|benchmark) size=5760x2160 ;;
    dual|lock-dual) size=2560x800 ;;
    motion|details|stress|glow|opening|meter|panels|island|hub_motion|lock|sleep|fallback|grid|cava) size=1280x800 ;;
    *) echo 'unknown test mode' >&2;exit 2 ;;
esac
if [[ ${2:-} != isolated ]]; then
    export LAB_DISPLAY=1
    if [[ $mode == chrome && ! -x /usr/bin/google-chrome ]]; then
        echo 'SKIP chrome  未安装 Google Chrome'
        exit 77
    fi
    exec xvfb-run -a -s "-screen 0 ${size}x24 -nolisten tcp -noreset" \
        dbus-run-session --config-file="$PWD/tests/desktop/session.conf" -- \
        bash tests/desktop/run.sh "$mode" isolated
fi
[[ $DISPLAY =~ ^:[1-9][0-9]+$ && $XAUTHORITY == */xvfb-run.*/Xauthority &&
   $LAB_DISPLAY == 1 && $DBUS_SESSION_BUS_ADDRESS == unix:path=/tmp/dbus-* ]]
unset WAYLAND_DISPLAY XSS_SLEEP_LOCK_FD PULSE_SERVER PIPEWIRE_REMOTE XDG_SESSION_ID
export LIBGL_ALWAYS_SOFTWARE=1 __GLX_VENDOR_LIBRARY_NAME=mesa LP_NUM_THREADS=5
# The compositor can still be compiling shaders as this disposable HOME is removed.
export MESA_SHADER_CACHE_DISABLE=true
export GDK_BACKEND=x11 NO_AT_BRIDGE=1 GSETTINGS_BACKEND=memory GTK_USE_PORTAL=0
export PYTHONDONTWRITEBYTECODE=1 GTK_IM_MODULE=gtk-im-context-simple LAB_DETAILS="$mode"
umask 077
tmp=$(mktemp -d /tmp/lumen-desktop.XXXXXXXX)
export OUT="${LAB_OUTPUT:-$tmp/frames}"
mkdir -p "$OUT"
wm=
cleanup() {
    rc=$?
    trap - EXIT
    if [[ $rc != 0 ]]; then
        tail -n 9 "$tmp"/{init.log,.cache/polybar/*.log,.cache/dunst/dunst.log,.cache/picom/picom.log} 2>/dev/null || :
        # This trap runs only after the private Xvfb and D-Bus guards above.
        # Keep a bounded log tail and the isolated failure frame, never HOME.
        if [[ -n ${LAB_FAILURE_DIR:-} ]] && mkdir -p "$LAB_FAILURE_DIR"; then
            for f in "$tmp"/{init.log,.cache/polybar/*.log,.cache/dunst/dunst.log,.cache/picom/picom.log}; do
                [[ -f $f && ! -L $f ]] || continue
                tail -c 262144 "$f" >"$LAB_FAILURE_DIR/${f##*/}" || :
            done
            OUT="$LAB_FAILURE_DIR" PYTHONPATH=tests/desktop timeout 5s /usr/bin/python3 -B \
                -c 'from input import shot; shot("failure")' || :
        fi
    fi
    if [[ -n ${LAB_OUTPUT:-} ]]; then
        cp -p "$tmp"/.cache/{polybar/*.log,picom/picom.log,dunst/dunst.log} "$OUT/" 2>/dev/null || :
    fi
    if [[ -n $wm ]];then kill "$wm" 2>/dev/null || :;fi
    rm -rf -- "$tmp"
    exit "$rc"
}
trap cleanup EXIT
mkdir -p "$tmp"/{.runtime,.cache,.config,.local/bin}
export HOME="$tmp" SHELL=/bin/sh XDG_RUNTIME_DIR="$tmp/.runtime" XDG_CONFIG_HOME="$tmp/.config"
export XDG_CACHE_HOME="$tmp/.cache" XDG_STATE_HOME="$tmp/.local/state" XDG_DATA_HOME="$tmp/.local/share"
if [[ $mode == island ]]; then
    export DBUS_SYSTEM_BUS_ADDRESS="unix:path=$tmp/no-system-bus" PULSE_SERVER="unix:$tmp/no-pulse"
fi
# Nothing here may change real displays, device levels, DBus activation or input methods.
for f in "$tmp"/.local/bin/{dbus-update-activation-environment,fcitx5,fcitx5-remote,flameshot,xss-lock}; do
    printf '#!/bin/sh\nexit 0\n' >"$f"
    chmod +x "$f"
done
for f in "$tmp"/.local/bin/{systemctl,wpctl}; do
    printf '#!/bin/sh\nexit 1\n' >"$f"
    chmod +x "$f"
done
export MONITOR=screen
if [[ $size == 2560x800 || $size == 5760x2160 ]]; then
    if [[ $size == 5760x2160 ]]; then
        left=left
        if [[ $mode == release ]]; then left=eDP-1; fi
        xrandr --setmonitor "$left" 1920/344x1080/194+0+0 none
        xrandr --setmonitor right 3840/526x2160/296+1920+0 screen
        export LOCKSCREEN_MONITORS="1920x1080+0+0 3840x2160+1920+0"
    else
        xrandr --setmonitor left 1280/300x800/192+0+0 none
        xrandr --setmonitor right 1280/300x800/192+1280+0 screen
        export LOCKSCREEN_MONITORS="1280x800+0+0 1280x800+1280+0"
    fi
    [[ $(xrandr --listactivemonitors | head -1) == "Monitors: 2" ]]
    export MONITOR=right
    cat >"$tmp/.local/bin/polybar" <<'POLY'
#!/bin/sh
if [ "$1" = --list-monitors ];then
    /usr/bin/polybar --list-monitors | sed '/^right:/s/$/ (primary)/'
else
    exec /usr/bin/polybar "$@"
fi
POLY
    chmod +x "$tmp/.local/bin/polybar"
fi
if [[ $mode == release ]]; then
    ln -s /usr/bin/true "$tmp/.local/bin/feh"
    /usr/bin/python3 -B tests/desktop/release_login.py
    exit
fi
# Exercise the packaged scripts, configs and libraries. Leave legacy paths
# empty so a component accidentally reading the installed desktop fails here.
prefix="$tmp/verified/prefix"
r="$prefix/share/debian-desktop"
export FIXTURE_REPO="$r" DEBIAN_DESKTOP_ROOT="$r" DEBIAN_DESKTOP_PREFIX="$prefix"
/usr/bin/python3 -B scripts/build.py stage "$prefix"
# Only Xvfb lacks the hardware vblank source. Keep every production animation.
level=debug
if [[ $mode == benchmark ]]; then level=verbose; fi
sed -i -e 's/^vsync = true;/vsync = false;/' -e "1i log-level = \"$level\";" "$r/picom/picom.conf"
ln -s "$r/dunst" "$tmp/.config/dunst"
ln -s "$r/x11/xinitrc" "$tmp/.xinitrc"
for f in "$r/x11/setup-monitors.sh" "$r/wallpapers/set-wallpaper.sh"; do
    printf '#!/bin/sh\nexit 0\n' >"$f"
    chmod +x "$f"
done
if [[ $mode == hub || $mode == hub_motion || $mode == benchmark ]]; then
    # No system bus or real sound server. Dunst runs on the private session bus.
    export DBUS_SYSTEM_BUS_ADDRESS="unix:path=$tmp/no-system-bus" PULSE_SERVER="unix:$tmp/no-pulse"
    ln -s /usr/bin/true "$tmp/.local/bin/feh"
    ln -s /usr/bin/false "$tmp/.local/bin/nmtui"
    cat >"$tmp/.local/bin/hub-device" <<'DEVICE'
#!/bin/sh
set -eu
cd "$HOME"
cmd="$(basename "$0") $*"
echo "$cmd" >>hub-devices.log
case "$cmd" in
    'nmcli radio wifi') cat hub-wifi ;;
    'nmcli radio wifi on') echo enabled >hub-wifi ;;
    'nmcli radio wifi off') echo disabled >hub-wifi ;;
    'nmcli -t -f UUID,TYPE,DEVICE,NAME connection show')
        echo '12345678-1234-4321-a987-123456789abc:wifi:wlan0:Lumen Lab' ;;
    'bluetoothctl show') echo "Powered: $(cat hub-bluetooth)" ;;
    'bluetoothctl --timeout 2 power on') echo yes >hub-bluetooth ;;
    'bluetoothctl --timeout 2 power off') echo no >hub-bluetooth ;;
    'bluetoothctl devices Paired') echo 'Device 02:00:00:00:00:01 Headphones' ;;
    'bluetoothctl devices Connected') ;;
    'pamixer --get-volume-human')
        if [ "$(cat hub-mute)" = yes ]; then echo muted; else echo "$(cat hub-audio)%"; fi ;;
    'pamixer --get-volume') cat hub-audio ;;
    'pamixer --set-volume '*) echo "$2" >hub-audio ;;
    'pamixer --increase '*|'pamixer --decrease '*)
        read -r level <hub-audio
        if [ "$1" = --increase ]; then level=$((level+$2)); else level=$((level-$2)); fi
        [ "$level" -gt 0 ] || level=0
        [ "$level" -lt 100 ] || level=100
        echo "$level" >hub-audio ;;
    'pamixer --mute') echo yes >hub-mute ;;
    'pamixer --unmute') echo no >hub-mute ;;
    'systemd-inhibit --what=idle '*)
        echo on >hub-awake
        cat >/dev/null
        echo off >hub-awake ;;
    *) echo "$cmd" >>hub-unexpected.log; exit 2 ;;
esac
DEVICE
    chmod +x "$tmp/.local/bin/hub-device"
    for f in nmcli bluetoothctl pamixer systemd-inhibit; do
        ln -s hub-device "$tmp/.local/bin/$f"
    done
    echo enabled >"$tmp/hub-wifi"
    echo yes >"$tmp/hub-bluetooth"
    echo 65 >"$tmp/hub-audio"
    echo no >"$tmp/hub-mute"
    cat >"$r/wallpapers/set-wallpaper.sh" <<'WALL'
#!/bin/sh
set -eu
[ "$#" -gt 0 ] || exit 0
[ -f "$1" ] || exit 1
state="$XDG_STATE_HOME/debian-desktop"
mkdir -p "$state"
printf '%s\n' "$1" >>"$HOME/hub-applied.log"
printf 'static\n' >"$state/wallpaper-mode"
printf '%s\n' "$1" >"$state/wallpaper"
WALL
else
    printf '#!/bin/sh\n[ "$1" != get ] || echo "  64%%"\n' >"$r/polybar/audio.sh"
fi
cat >"$r/polybar/brightness.sh" <<'LIGHT'
#!/bin/sh
state="$HOME/light-$MONITOR"
echo "$1" >>"$state.log"
value=80
if [ -f "$state" ]; then read -r value <"$state"; fi
case "$1" in
    get) printf '☀ %s%%\n' "$value" ;;
    up) echo "$((value + 5))" >"$state" ;;
    down) echo "$((value - 5))" >"$state" ;;
esac
LIGHT
printf '#!/bin/sh\necho "EN"\n' >"$r/polybar/input-method.sh"
printf 'firefox\nmpv\nnvim\nst\nthunar\n' >"$tmp/.cache/dmenu_run"
if [[ $mode == meter || $mode == hidpi ]]; then
    sed -i 's/super().show(line or NOTE)/from spectrum import meter; super().show(meter([2,6,12,18,22,26,19,13,16,10,7,12,16,21,17,12,8,11,6,2]))/' "$r/polybar/widgets/details.py"
fi
if [[ $mode == fallback ]];then export LOCKSCREEN_WALLPAPER="$r/x11/xinitrc";fi
if [[ $mode == cava ]];then
    # Keep the installed CAVA renderer, replace audio capture with a private test FIFO.
    mkfifo "$tmp/stereo.monitor"
    sed -i 's/^method = pulse/method = fifo\nsample_rate = 44100\nsample_bits = 16/' "$r/cava/config"
    cat >"$tmp/.local/bin/pw-dump" <<'AUDIO'
#!/bin/sh
cat <<NODES
[{"id":1,"type":"Node","info":{"props":{"media.class":"Stream/Output/Audio","application.name":"Spotify"}}},
 {"id":2,"type":"Node","info":{"props":{"media.class":"Audio/Sink","node.name":"$HOME/stereo"}}},
 {"id":3,"type":"PipeWire:Interface:Link","info":{"output-node-id":1,"input-node-id":2}}]
NODES
AUDIO
    chmod +x "$tmp/.local/bin/pw-dump"
fi
export PATH="$prefix/bin:$HOME/.local/bin:$PATH"
"$HOME/.xinitrc" >"$tmp/init.log" 2>&1 & wm=$!
for i in {1..90};do
    if xprop -name "polybar-main_$MONITOR" _DWM_LUMEN_DETAILS 2>/dev/null|grep -q 'CARDINAL) = ';then break;fi
    sleep .09
done
[[ $(readlink "/proc/$wm/exe") == "$prefix/bin/dwm" ]]
xprop -name "polybar-main_$MONITOR" _DWM_LUMEN_DETAILS | grep -F 'CARDINAL) = '
if [[ $MONITOR == right ]];then
    xwininfo -name polybar-main_left |grep -F 'IsViewable'
    ! xprop -name polybar-main_left _DWM_LUMEN_DETAILS |grep -q 'CARDINAL) = '
fi
dunstctl rules |grep -F '[lumen-controls]'
case $mode in
    details|dual|stress|grid) scenario=details ;;
    lock|lock-dual|lock-hidpi|sleep|fallback) scenario=lock ;;
    *) scenario=$mode ;;
esac
# Leave time to capture the failure before the runner stops the X server.
LAB_DWM_PID="$wm" timeout --kill-after=3s 150s python3 "tests/desktop/$scenario.py"
if [[ $mode == quit ]]; then
    # The affirmative case must stop this dwm normally, not via a signal.
    for i in {1..50}; do
        if ! kill -0 "$wm" 2>/dev/null; then break; fi
        sleep .05
    done
    ! kill -0 "$wm" 2>/dev/null || { echo "dwm did not exit after confirmation" >&2; exit 1; }
    wait "$wm"
    wm=
else
    kill -0 "$wm"
fi
if grep -Em3 ' (ERROR|FATAL) ' "$tmp/.cache/picom/picom.log";then exit 1;fi
if [[ -s "$tmp/.cache/polybar/details.log" ]]; then cat "$tmp/.cache/polybar/details.log";exit 1;fi
printf 'PASS: %s, standalone desktop login\n' "$mode"
