#!/bin/sh
# Keep xss-lock's sleep descriptor in this process through exec. Only the
# installed i3lock-color reads keystrokes and performs authentication.
set -eu
umask 077
here=$(dirname "$(readlink -f "$0")")
locker="${DEBIAN_DESKTOP_PREFIX:-$HOME/.local}/bin/i3lock-color"
case "$#:$*" in
    0:) ;;
    1:--prepare) exec /usr/bin/python3 -B "$here/background.py" ;;
    2:--preview\ *) exec /usr/bin/python3 -B "$here/background.py" --preview "$2" ;;
    *) printf '%s\n' 'lock-screen [--preview OUTPUT.png]' >&2; exit 2 ;;
esac
if [ ! -x "$locker" ]; then
    exec /usr/bin/i3lock --nofork --ignore-empty-password --color=0d1c31
fi

# A suspend request must not wait on wallpaper processing. Cold manual
# launches can materialize a new wallpaper, falling back to solid navy.
set --
if [ -n "${XSS_SLEEP_LOCK_FD:-}" ]; then set -- --cached; fi
info=$(/usr/bin/timeout 3 /usr/bin/python3 -B "$here/background.py" "$@" 2>/dev/null) || info="1080 -"
unit=${info%% *}
image=${info#* }
case "$unit" in ''|*[!0-9]*) unit=1080 ;; esac
set -- --color=0d1c31
if [ "$image" != "-" ] && [ -s "$image" ]; then set -- "$@" --image="$image"; fi
clock_size=$((unit * 132 / 1000))
date_size=$((unit * 27 / 1000))
status_size=$((unit * 20 / 1000))
radius=$((unit * 48 / 1000))
ring=$((unit * 3 / 1080))
[ "$date_size" -ge 14 ] || date_size=14
[ "$status_size" -ge 13 ] || status_size=13
[ "$ring" -ge 2 ] || ring=2
export LC_ALL=zh_CN.UTF-8
export DWM_LOCK_MOTION=1
# The pinned lock uses a wall-clock periodic timer with offset zero. Align
# the minute-only clock to each minute boundary. Input and motion redraw separately.
exec "$locker" "$@" \
    --nofork --ignore-empty-password --force-clock --indicator \
    --show-failed-attempts --refresh-rate=60 \
    --time-str="%H:%M" --date-str="%Y年%m月%d日   %A" \
    --time-pos="x+w/2:y+h*0.365" --date-pos="x+w/2:y+h*0.435" \
    --time-font="Comfortaa:style=Bold" --date-font="Noto Sans CJK SC:style=Regular" \
    --time-size="$clock_size" --date-size="$date_size" \
    --time-color=F4FAFFFF --date-color=C7E7FFFF \
    --timeoutline-color=06122540 --timeoutline-width=1.15 \
    --ind-pos="x+w/2:y+h*0.59" --radius="$radius" --ring-width="$ring" \
    --inside-color=092B427A --ring-color=6EDEFFF0 \
    --line-color=00000000 --separator-color=00000000 \
    --keyhl-color=EDFAFFFF --bshl-color=FFB688FF \
    --insidever-color=0A84FF40 --ringver-color=9AE5FFFF \
    --insidewrong-color=F144613B --ringwrong-color=FF7488FF \
    --verif-text="正在验证" --wrong-text="密码错误，请重试" --noinput-text="尚未输入" \
    --verif-pos="x+w/2:y+h*0.734" --wrong-pos="x+w/2:y+h*0.734" \
    --modif-pos="x+w/2:y+h*0.78" \
    --greeter-text="输入密码解锁" --greeter-pos="x+w/2:y+h*0.695" \
    --verif-font="Noto Sans CJK SC:style=Regular" \
    --wrong-font="Noto Sans CJK SC:style=Regular" \
    --greeter-font="Noto Sans CJK SC:style=Regular" \
    --verif-size="$status_size" --wrong-size="$status_size" --greeter-size="$status_size" \
    --greeter-color=D2E9FFF2 --verif-color=95DFFFFF \
    --wrong-color=FF9DABFF --modif-color=FFC493FF
