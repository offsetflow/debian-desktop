#!/usr/bin/env bash
# Build a private X11 UI. No changes to /usr or the user's input method data.
set -euo pipefail
repo=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
version=$(dpkg-query -W -f='${Version}' fcitx5-modules)
upstream=5.1.12
case "$version" in
    "$upstream"-*) ;;
    *) echo "Fcitx5 $version 暂无匹配的候选框补丁，保留系统组件。" >&2; exit 0 ;;
esac
pkg-config --exact-version="$upstream" Fcitx5Core || {
    echo "需要与 Fcitx5 $upstream 匹配的 libfcitx5core-dev。" >&2
    exit 1
}

dest="$HOME/.local/lib/debian-desktop/fcitx5/$version"
mkdir -p "$dest"
build=$(mktemp -d "$dest/.build.XXXXXXXX")
trap 'rm -rf -- "$build"' EXIT
tarball="${FCITX5_TARBALL:-$build/fcitx5.tar.xz}"
if [[ -z ${FCITX5_TARBALL:-} ]]; then
    curl -fsSL --retry 2 --proto '=https' \
        "https://deb.debian.org/debian/pool/main/f/fcitx5/fcitx5_${upstream}.orig.tar.xz" \
        -o "$tarball"
fi
printf '%s  %s\n' '09d7e98a6498136839983caa4b8c1df752deb6933a984e6390557602cab357a0' "$tarball" | sha256sum -c -
tar -xJf "$tarball" --strip-components=1 -C "$build"
patch -s --fuzz=0 -d "$build" -p1 <"$repo/fcitx5/candidates-4k.patch"
patch -s --fuzz=0 -d "$build" -p1 <"$repo/fcitx5/polybar-tray.patch"
/usr/bin/python3 -B "$repo/x11/scale_policy.py" --header >"$build/desktop-scale.h"
make -s -j2 -C "$build" -f "$repo/fcitx5/Makefile" libclassicui.so
install -m 755 "$build/libclassicui.so" "$build/checked.so"
mv -fT "$build/checked.so" "$dest/libclassicui.so"
printf '%s\n' "已安装 Fcitx5 $version 的 X11 候选框组件，下次启动输入法时加载。"
