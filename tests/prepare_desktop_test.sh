#!/usr/bin/env bash
set -euo pipefail

repo_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
tmp_dir=$(mktemp -d)
trap 'rm -rf "$tmp_dir"' EXIT

command_log="$tmp_dir/commands.log"
stub_dir="$tmp_dir/bin"
mkdir -p "$stub_dir"

# Run the real package stage with a stubbed font installer, without touching
# the user's fonts or downloading files during this test.
fixture_scripts="$tmp_dir/repo/scripts"
mkdir -p "$fixture_scripts"
cp "$repo_dir/scripts/prepare-desktop.sh" "$fixture_scripts/prepare-desktop.sh"
cat >"$fixture_scripts/install-symbols-font.sh" <<'EOF'
#!/bin/sh
printf 'install-symbols-font.sh\n' >>"$COMMAND_LOG"
EOF
chmod +x "$fixture_scripts/install-symbols-font.sh"

cat >"$stub_dir/sudo" <<'EOF'
#!/bin/sh
printf 'sudo' >>"$COMMAND_LOG"
printf ' %s' "$@" >>"$COMMAND_LOG"
printf '\n' >>"$COMMAND_LOG"
exec "$@"
EOF

cat >"$stub_dir/apt-get" <<'EOF'
#!/bin/sh
printf 'apt-get' >>"$COMMAND_LOG"
printf ' %s' "$@" >>"$COMMAND_LOG"
printf '\n' >>"$COMMAND_LOG"
EOF

chmod +x "$stub_dir/sudo" "$stub_dir/apt-get"

# Listing CI dependencies must also work as an ordinary user with no sudo.
for mode in --test-packages --ci-packages; do
    PATH="$stub_dir:$PATH" COMMAND_LOG="$command_log" \
        "$fixture_scripts/prepare-desktop.sh" "$mode" >"$tmp_dir/$mode"
    test ! -s "$command_log"
    grep -Fxq xvfb "$tmp_dir/$mode"
    grep -Fxq libxnvctrl-dev "$tmp_dir/$mode"
    if grep -Eq '^(linux-(image|headers)|nvidia-driver|nvidia-settings|network-manager)' "$tmp_dir/$mode"; then
        echo 'CI must not install hardware drivers or network services' >&2
        exit 1
    fi
done
grep -Fxq polybar "$tmp_dir/--ci-packages"
grep -Fxq libxss1 "$tmp_dir/--ci-packages"
test -z "$(LC_ALL=C comm -23 "$tmp_dir/--test-packages" "$tmp_dir/--ci-packages")"

PATH="$stub_dir:$PATH" COMMAND_LOG="$command_log" \
    "$fixture_scripts/prepare-desktop.sh"

grep -Fqx 'sudo apt-get update' "$command_log"
grep -Fqx 'apt-get update' "$command_log"
grep -Fq 'sudo apt-get install --no-install-recommends -y' "$command_log"
grep -Fqx 'install-symbols-font.sh' "$command_log"

for package_name in \
    xserver-xorg-core \
    x11-utils \
    dbus-x11 \
    libgtk-3-dev \
    xdg-desktop-portal \
    xdg-desktop-portal-gtk \
    libx11-dev \
    libxi-dev \
    libxcb-sync-dev \
    librsvg2-2 \
    polybar \
    dunst \
    gsimplecal \
    binutils \
    python3-gi \
    python3-gi-cairo \
    procps \
    gir1.2-gtk-3.0 \
    fcitx5-chinese-addons \
    fcitx5-config-qt \
    libfcitx5core-dev \
    fcitx5-modules-dev \
    libpango1.0-dev \
    libgdk-pixbuf-2.0-dev \
    libxcb-icccm4-dev \
    libxcb-ewmh-dev \
    libxcb-keysyms1-dev \
    libpulse-mainloop-glib0 \
    pipewire-pulse \
    cava \
    fontconfig \
    fonts-font-awesome \
    fonts-comfortaa \
    fonts-noto-color-emoji \
    feh \
    ffmpeg \
    mpv \
    python3 \
    util-linux \
    systemd \
    libxext-dev \
    libxrandr-dev \
    libxnvctrl-dev \
    libxcb-randr0-dev \
    i3lock \
    xss-lock \
    libxss1 \
    nsxiv \
    thunar \
    gvfs \
    tumbler \
    git \
    curl \
    ca-certificates \
    zsh \
    fzf \
    fd-find \
    ripgrep \
    neovim \
    lua5.4 \
    meson \
    autoconf \
    automake \
    linux-image-amd64 \
    linux-headers-amd64 \
    nvidia-driver \
    nvidia-settings \
    libpam0g-dev \
    libcairo2-dev \
    libxcb-xkb-dev \
    libxcb-xinerama0-dev \
    libxcb-xrm-dev \
    libxkbcommon-dev \
    libxkbcommon-x11-dev \
    libjpeg-dev \
    libgif-dev \
    libdbus-1-dev \
    libepoxy-dev
do
    grep -Fq " $package_name" "$command_log"
done

if grep -Eqi 'mise|docker|mihomo|mysql|redis' "$command_log"; then
    echo "optional software leaked into the base desktop install" >&2
    exit 1
fi

printf '%s\n' "prepare-desktop tests passed"
