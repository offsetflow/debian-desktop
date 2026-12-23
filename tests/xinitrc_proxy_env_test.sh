#!/usr/bin/env bash
set -euo pipefail

repo_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
test_root=$(mktemp -d)
trap 'rm -rf "$test_root"' EXIT

test_home="$test_root/home"
test_repo="$test_home/workspace/personal/debian-desktop"
test_bin="$test_root/bin"
captured_env="$test_root/dwm.env"
xrdb_log="$test_root/xrdb.log"
fcitx_log="$test_root/fcitx.log"

mkdir -p \
    "$test_repo/x11" \
    "$test_repo/mihomo" \
    "$test_repo/wallpapers" \
    "$test_repo/dunst" \
    "$test_repo/picom" \
    "$test_home/.local/bin" \
    "$test_bin"

cp "$repo_dir/x11/"{xinitrc,start-flclash.py} "$test_repo/x11/"
mkdir -p "$test_repo/fcitx5" "$test_root/system-ui"
cp "$repo_dir/fcitx5/launch.sh" "$test_repo/fcitx5/"
touch "$test_root/system-ui/libclassicui.so"
cat >"$test_bin/dpkg-query" <<'EOF'
#!/bin/sh
case "$1" in
    -W) echo 5.1.12-2 ;;
    -L) echo "$HOME/../system-ui/libclassicui.so" ;;
    *) exit 1 ;;
esac
EOF
chmod +x "$test_bin/dpkg-query"
unset FCITX_ADDON_DIRS
unset DWM_FCITX_NO_TRAY
export XDG_CONFIG_HOME="$test_home/.config" XDG_RUNTIME_DIR="$test_root/runtime"
export DISPLAY=:flclash-fixture
mkdir -p "$XDG_CONFIG_HOME/autostart" "$XDG_RUNTIME_DIR" "$XDG_CONFIG_HOME/systemd/user"
touch "$XDG_CONFIG_HOME/systemd/user/debian-desktop-scale.path"

for script in \
    "$test_repo/x11/setup-monitors.sh" \
    "$test_repo/mihomo/start.sh" \
    "$test_repo/wallpapers/set-wallpaper.sh" \
    "$test_repo/picom/launch.sh" \
    "$test_repo/dunst/launch.sh" \
    "$test_bin/flameshot"; do
    printf '#!/bin/sh\nexit 0\n' >"$script"
    chmod +x "$script"
done

cat >"$test_bin/xrdb" <<'EOF'
#!/bin/sh
printf '%s\n' "$*" >>"$XRDB_LOG"
EOF
chmod +x "$test_bin/xrdb"

cat >"$test_bin/dbus-update-activation-environment" <<'EOF'
#!/bin/sh
printf 'environment\n' >>"$HOME/portal.log"
exit 0
EOF
chmod +x "$test_bin/dbus-update-activation-environment"

cat >"$test_bin/systemctl" <<'EOF'
#!/bin/sh
case "$*" in
    '--user --no-block start debian-desktop-scale.path debian-desktop-scale.service')
        printf 'scale\n' >>"$HOME/scale.log" ;;
    '--user --quiet is-failed xdg-desktop-portal-gtk.service')
        printf 'check\n' >>"$HOME/portal.log"
        test -e "$HOME/portal-failed" ;;
    '--user --no-block start xdg-desktop-portal-gtk.service')
        printf 'recover\n' >>"$HOME/portal.log" ;;
    *) printf 'unexpected\n' >>"$HOME/portal.log"; exit 1 ;;
esac
EOF
chmod +x "$test_bin/systemctl"

cat >"$test_bin/fcitx5" <<'EOF'
#!/bin/sh
printf '%s\n' "$*" >>"$FCITX_LOG"
printf '%s\n' "${FCITX_ADDON_DIRS:-system}" >>"$HOME/ime-paths"
printf '%s\n' "${DWM_FCITX_NO_TRAY:-0}" >>"$HOME/ime-tray"
EOF
chmod +x "$test_bin/fcitx5"

cat >"$test_home/.local/bin/dwm" <<'EOF'
#!/bin/sh
env >"$CAPTURED_ENV"
EOF
chmod +x "$test_home/.local/bin/dwm"

# A private stand-in must receive the login switches exactly once. Never
# start the real proxy or inspect the real X session from this test.
cat >"$test_home/.local/bin/FlClash" <<'EOF'
#!/bin/sh
printf '%s|%s\n' "$1" "$2" >>"$HOME/flclash.log"
exec /bin/sleep 2
EOF
printf '#!/bin/sh\necho polybar-main_stub\n' >"$test_bin/xwininfo"
chmod +x "$test_home/.local/bin/FlClash" "$test_bin/xwininfo"
entry="$XDG_CONFIG_HOME/autostart/FlClash.desktop"
run_client() {
    HOME="$test_home" PATH="$test_home/.local/bin:$test_bin:/usr/bin:/bin" \
        "$test_repo/x11/start-flclash.py"
}
run_client
for disabled in 'Hidden=true' 'X-GNOME-Autostart-enabled=false' 'NotShowIn=dwm;'; do
    printf '[Desktop Entry]\nType=Application\nName=FlClash\nExec=FlClash\n%s\n' "$disabled" >"$entry"
    run_client
done
[[ ! -e "$test_home/flclash.log" ]]
printf '[Desktop Entry]\nType=Application\nName=FlClash\nExec="%s" --test "one argument"\n' \
    "$test_home/.local/bin/FlClash" >"$entry"
: >"$test_home/portal-failed"

env \
    -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY \
    -u all_proxy -u ALL_PROXY -u no_proxy -u NO_PROXY \
    HOME="$test_home" \
    PATH="$test_bin:/usr/bin:/bin" \
    DBUS_SESSION_BUS_ADDRESS="unix:path=$test_root/dbus" \
    CAPTURED_ENV="$captured_env" \
    FCITX_LOG="$fcitx_log" \
    XRDB_LOG="$xrdb_log" \
    "$test_repo/x11/xinitrc"

if [[ -e "$xrdb_log" ]]; then
    echo "xinitrc loaded missing .Xresources" >&2
    exit 1
fi

for _ in {1..80}; do
    [[ -s "$test_home/flclash.log" ]] && break
    sleep .025
done
run_client
[[ $(cat "$test_home/flclash.log") == '--test|one argument' ]]

rm "$test_home/portal-failed"
ime_dir="$test_home/.local/lib/debian-desktop/fcitx5/5.1.12-2"
mkdir -p "$ime_dir"
touch "$ime_dir/libclassicui.so"
: >"$test_home/.Xresources"
env \
    HOME="$test_home" \
    PATH="$test_bin:/usr/bin:/bin" \
    DBUS_SESSION_BUS_ADDRESS="unix:path=$test_root/dbus" \
    CAPTURED_ENV="$captured_env" \
    FCITX_LOG="$fcitx_log" \
    XRDB_LOG="$xrdb_log" \
    "$test_repo/x11/xinitrc"
grep -Fqx -- "-merge $test_home/.Xresources" "$xrdb_log"
[[ $(cat "$test_home/portal.log") == $'environment\ncheck\nrecover\nenvironment\ncheck' ]]

if [[ $(grep -Fxc -- "-rd" "$fcitx_log") -ne 2 ]]; then
    echo "xinitrc did not replace stale fcitx5 for every X session" >&2
    exit 1
fi
[[ $(head -1 "$test_home/ime-paths") == system ]]
[[ $(tail -1 "$test_home/ime-paths") == "$ime_dir:$test_home/../system-ui" ]]
! grep -q '^FCITX_ADDON_DIRS=' "$captured_env"
[[ $(cat "$test_home/ime-tray") == $'0\n1' ]]
! grep -q '^DWM_FCITX_NO_TRAY=' "$captured_env"

[[ $(cat "$test_home/scale.log") == $'scale\nscale' ]]

assert_env() {
    expected=$1
    if ! grep -Fxq "$expected" "$captured_env"; then
        printf 'missing dwm environment: %s\n' "$expected" >&2
        exit 1
    fi
}

assert_env 'http_proxy=http://127.0.0.1:7890'
assert_env 'https_proxy=http://127.0.0.1:7890'
assert_env 'HTTP_PROXY=http://127.0.0.1:7890'
assert_env 'HTTPS_PROXY=http://127.0.0.1:7890'
assert_env 'all_proxy=socks5://127.0.0.1:7890'
assert_env 'ALL_PROXY=socks5://127.0.0.1:7890'
assert_env 'no_proxy=127.0.0.1,localhost,::1'
assert_env 'NO_PROXY=127.0.0.1,localhost,::1'
assert_env "DEBIAN_DESKTOP_ROOT=$test_repo"
assert_env "DEBIAN_DESKTOP_PREFIX=$test_home/.local"
grep -Fxq "GTK3_MODULES=$test_home/.local/lib/debian-desktop/libportal-scale.so" \
    "$XDG_RUNTIME_DIR/debian-desktop-portal.env"

env \
    -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY \
    -u all_proxy -u ALL_PROXY -u no_proxy -u NO_PROXY \
    HOME="$test_root/zsh-home" \
    zsh -c '
        source "$1" 2>/dev/null
        for name in \
            http_proxy https_proxy HTTP_PROXY HTTPS_PROXY \
            all_proxy ALL_PROXY no_proxy NO_PROXY; do
            if [[ -n ${(P)name+x} ]]; then
                print -u2 "zshrc unexpectedly sets proxy variable: $name"
                exit 1
            fi
        done
    ' zsh "$repo_dir/shell/zshrc"

printf '%s\n' "xinitrc proxy environment tests passed"
