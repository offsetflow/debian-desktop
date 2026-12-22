#!/usr/bin/env bash
# Run the installed dwm/Lumen pair in a disposable X11 session with a private HOME and D-Bus.
set -euo pipefail
cd "$(dirname "$0")/../.."
mode=${1:-details}
case $mode in
    hidpi|lock-hidpi|apps|portal|quit|transfer|brightness) size=5760x2160 ;;
    dual|lock-dual) size=2560x800 ;;
    details|stress|glow|opening|meter|panels|lock|sleep|fallback|grid|cava) size=1280x800 ;;
    *) echo 'unknown test mode' >&2;exit 2 ;;
esac
if [[ ${2:-} != isolated ]]; then
    export LAB_DISPLAY=1
    exec xvfb-run -a -s "-screen 0 ${size}x24 -nolisten tcp -noreset" \
        dbus-run-session -- bash tests/desktop/run.sh "$mode" isolated
fi
[[ $DISPLAY =~ ^:[1-9][0-9]+$ && $XAUTHORITY == */xvfb-run.*/Xauthority &&
   $LAB_DISPLAY == 1 && $DBUS_SESSION_BUS_ADDRESS == unix:path=/tmp/dbus-* ]]
unset WAYLAND_DISPLAY XSS_SLEEP_LOCK_FD PULSE_SERVER PIPEWIRE_REMOTE
export LIBGL_ALWAYS_SOFTWARE=1 __GLX_VENDOR_LIBRARY_NAME=mesa LP_NUM_THREADS=5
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
    fi
    if [[ -n ${LAB_OUTPUT:-} ]]; then
        cp -p "$tmp"/.cache/{polybar/*.log,picom/picom.log,dunst/dunst.log} "$OUT/" 2>/dev/null || :
    fi
    if [[ -n $wm ]];then kill "$wm" 2>/dev/null || :;fi
    rm -rf -- "$tmp"
    exit "$rc"
}
trap cleanup EXIT
src="$PWD"
export FIXTURE_REPO="$tmp/workspace/personal/debian-desktop"
r="$FIXTURE_REPO"
mkdir -p "$r"/{wallpapers,picom,x11} "$tmp"/{.local/bin,.local/lib/debian-desktop,.runtime,.cache,.config}
cp -p "$HOME"/.local/bin/{dwm,lumen-dwm-compositor,st,dmenu,dmenu_run,dmenu_path,stest} "$tmp/.local/bin/"
cp -p "$HOME"/.local/lib/debian-desktop/{libdetails.so,desktop-randr,hdmi-levels} "$tmp/.local/lib/debian-desktop/"
# Match the installed symbol font while keeping the test's HOME private.
symbols="$HOME/.local/share/fonts/NerdFontsSymbolsOnly/SymbolsNerdFontMono-Regular.ttf"
if [[ -f $symbols ]]; then
    mkdir -p "$tmp/.local/share/fonts"
    ln -s "$symbols" "$tmp/.local/share/fonts/"
fi
ln -s "$HOME/.local/bin/i3lock-color" "$tmp/.local/bin/i3lock-color"
if [[ $mode == portal ]]; then
    cp -p "$HOME/.local/lib/debian-desktop/libportal-scale.so" "$tmp/.local/lib/debian-desktop/"
fi
if [[ $mode == apps ]]; then
    cp -p "$HOME"/.local/lib/debian-desktop/lib{chromium,gtk-window}-scale.so "$tmp/.local/lib/debian-desktop/"
    cp -a "$HOME/.local/lib/debian-desktop/pavucontrol" "$tmp/.local/lib/debian-desktop/"
fi
cp -a polybar dunst lockscreen cava "$r/"
cp -p x11/{xinitrc,confirm-quit.sh} "$r/x11/"
cp -p x11/{display-events,monitors,scale_policy}.py "$r/x11/"
cp -p picom/{picom.conf,launch.sh} "$r/picom/"
# Only Xvfb lacks the hardware vblank source. Keep every production animation.
sed -i -e 's/^vsync = true;/vsync = false;/' -e '1i log-level = "debug";' "$r/picom/picom.conf"
ln -s "$src/wallpapers/wallhaven-o5zmwm_1920x1080.png" "$r/wallpapers/"
ln -s "$r/dunst" "$tmp/.config/dunst"
ln -s "$r/lockscreen/lock.sh" "$tmp/.local/bin/lock-screen"
ln -s "$r/cava/start" "$tmp/.local/bin/cava-music"
ln -s "$r/x11/xinitrc" "$tmp/.xinitrc"
# Nothing here may change real displays, device levels, DBus activation or input methods.
for f in "$r/x11/setup-monitors.sh" "$r/wallpapers/set-wallpaper.sh" \
    "$tmp"/.local/bin/{dbus-update-activation-environment,fcitx5,flameshot,xss-lock}; do
    printf '#!/bin/sh\nexit 0\n' >"$f"
    chmod +x "$f"
done
for f in "$tmp"/.local/bin/{systemctl,wpctl}; do
    printf '#!/bin/sh\nexit 1\n' >"$f"
    chmod +x "$f"
done
printf '#!/bin/sh\n[ "$1" != get ] || echo "  64%%"\n' >"$r/polybar/audio.sh"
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
export HOME="$tmp" SHELL=/bin/sh XDG_RUNTIME_DIR="$tmp/.runtime" XDG_CONFIG_HOME="$tmp/.config"
export XDG_CACHE_HOME="$tmp/.cache" XDG_STATE_HOME="$tmp/.local/state" XDG_DATA_HOME="$tmp/.local/share"
export MONITOR=screen
if [[ $size == 2560x800 || $size == 5760x2160 ]]; then
    if [[ $size == 5760x2160 ]]; then
        xrandr --setmonitor left 1920/344x1080/194+0+0 none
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
export PATH="$HOME/.local/bin:$PATH"
"$HOME/.xinitrc" >"$tmp/init.log" 2>&1 & wm=$!
for i in {1..90};do
    if xprop -name "polybar-main_$MONITOR" _DWM_LUMEN_DETAILS 2>/dev/null|grep -q 'CARDINAL) = ';then break;fi
    sleep .09
done
[[ $(readlink "/proc/$wm/exe") == "$HOME/.local/bin/dwm" ]]
xprop -name "polybar-main_$MONITOR" _DWM_LUMEN_DETAILS | grep -F 'CARDINAL) = '
if [[ $MONITOR == right ]];then
    xwininfo -name polybar-main_left |grep -F 'IsViewable'
    ! xprop -name polybar-main_left _DWM_LUMEN_DETAILS |grep -q 'CARDINAL) = '
fi
dunstctl rules |grep -F '[lumen-controls]'
case $mode in
    details|dual|stress|grid) python3 tests/desktop/details.py ;;
    lock|lock-dual|lock-hidpi|sleep|fallback) python3 tests/desktop/lock.py ;;
    *) python3 "tests/desktop/$mode.py" ;;
esac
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
