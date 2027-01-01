#!/usr/bin/env bash
set -euo pipefail

# X11 会话运行依赖：提供 X Server、输入设备、startx、显示器配置和
# 最小桌面环境中缺失的 D-Bus 会话启动工具。
x11_runtime=(
    xserver-xorg-core
    xserver-xorg-input-libinput
    xinit
    x11-xserver-utils
    # xprop 用于检查窗口和还原 CAVA 全屏状态。
    x11-utils
    dbus-x11
    # 浏览器和 FlClash 等应用通过 GTK Portal 选择文件和目录。
    xdg-desktop-portal
    xdg-desktop-portal-gtk
)

# 桌面运行依赖：状态栏、中文输入法、现代音频栈、蓝牙与蓝牙音频、音量控制、
# 截图、壁纸设置与预览、带模糊背景渲染和挂起联动的 i3lock 锁屏、GTK
# 面板日历弹窗、通知守护进程与通知中心、带回收站和图片缩略图支持的文件
# 管理器，以及 OMZ 所需的 Zsh、模糊搜索、文件与文本搜索和 Lua，以及支持
# Markdown 浏览器预览的 xdg-open 和通用 Neovim 编辑环境。
desktop_runtime=(
    polybar
    network-manager
    dunst
    gsimplecal
    python3-gi
    python3-gi-cairo
    gir1.2-gtk-3.0
    fcitx5
    fcitx5-chinese-addons
    # Polybar 输入法状态的右键设置入口。
    fcitx5-config-qt
    pipewire
    pipewire-pulse
    # 通过 GTK 已有的 GLib 主循环向所有顶栏推送默认输出音量。
    libpulse0
    libpulse-mainloop-glib0
    wireplumber
    bluez
    libspa-0.2-bluetooth
    pavucontrol
    # CAVA：在终端显示实时音乐频谱，通过 PipeWire 的 PulseAudio 兼容层取音。
    cava
    pamixer
    flameshot
    feh
    ffmpeg
    # 锁屏用 FFmpeg 合成 SVG 图层，中文时间由 i3lock-color 实时绘制。
    librsvg2-2
    # 动态壁纸视频播放。
    mpv
    # python3 用于通过 mpv IPC 精确停止壁纸，不影响其他视频播放器。
    python3
    # flock 保护动态壁纸进程，setsid 隔离顶栏重启时发出的信号，避免误关保持唤醒。
    util-linux
    # KVM 切回时用 pgrep 查找本会话的锁屏进程，解锁后再交接外屏焦点。
    procps
    # 用户级瞬态服务让视频在启动命令退出后持续播放。
    systemd
    # 保留 Debian i3lock 包提供的 /etc/pam.d/i3lock；实际界面由用户级
    # i3lock-color 二进制负责。
    i3lock
    xss-lock
    # 控制中心按 X11 连接临时暂停屏保和显示器节能计时。
    libxss1
    nsxiv
    thunar
    gvfs
    tumbler
    zsh
    fzf
    fd-find
    ripgrep
    lua5.4
    xdg-utils
    neovim
)

# 桌面字体：终端与界面字体、CJK 与 Emoji 回退字体和 Polybar 图标字体。
fonts=(
    # 用户级 Nerd Symbols 图标字体由下方 install-symbols-font.sh 安装。
    fontconfig
    fonts-comfortaa
    fonts-jetbrains-mono
    fonts-noto-cjk
    fonts-noto-color-emoji
    fonts-font-awesome
)

# 通用编译工具：用于构建 suckless 项目和仓库内 Picom。
build_tools=(
    autoconf
    automake
    build-essential
    # readelf 在安装或刷新桌面入口时辨认 GTK 和 Qt，不执行被检测的程序。
    binutils
    git
    curl
    ca-certificates
    pkg-config
    meson
    ninja-build
)

# 内核与显卡驱动：同时跟踪最新内核和对应头文件，让 NVIDIA DKMS 驱动在
# 内核升级后自动重建；NVIDIA 元包提供 Xorg 驱动、用户态库和 DKMS 模块。
kernel_graphics=(
    linux-image-amd64
    linux-headers-amd64
    nvidia-driver
    # 外屏高亮校正前查询 NVIDIA 实际输出的色彩格式和范围。
    nvidia-settings
)

# i3lock-color 源码编译依赖；上游不在 Debian 官方仓库中，由固定版本的
# scripts/install-i3lock-color.sh 编译并安装为 ~/.local/bin/i3lock-color。
i3lock_color_headers=(
    libpam0g-dev
    libcairo2-dev
    libxcb-xkb-dev
    libxcb-xinerama0-dev
    libxcb-xrm-dev
    libxkbcommon-dev
    libxkbcommon-x11-dev
    libjpeg-dev
    libgif-dev
)

# dwm、st、dmenu 的 X11 与字体开发头文件。
suckless_headers=(
    libx11-dev
    libxft-dev
    libxinerama-dev
    # 顶栏通过 XInput2 的鼠标移动通知识别跨屏，不在空闲时轮询。
    libxi-dev
    # GTK3 Portal 和应用分屏缩放模块的编译头文件，包含音量面板所需的 GLib、GIO。
    libgtk-3-dev
    libxrender-dev
    # dwm 总览四角高亮与 xwinwrap 使用 X Shape 扩展。
    libxext-dev
    # HDMI 校色只通过 RandR Gamma 写入，NV-CONTROL 读取实际色彩格式。
    libxrandr-dev
    libxnvctrl-dev
)

# 仅编译用户级 Fcitx5 X11 候选框，复用系统输入引擎和词库。
fcitx_headers=(
    patch
    xz-utils
    libfcitx5core-dev
    fcitx5-modules-dev
    libfmt-dev
    libpango1.0-dev
    libgdk-pixbuf-2.0-dev
    libxcb-icccm4-dev
    libxcb-ewmh-dev
    libxcb-keysyms1-dev
)

# Lumen、顶栏和显示器事件监听共用的 XCB、OpenGL 与字体开发依赖。
picom_headers=(
    libx11-xcb-dev
    libxcb1-dev
    libxcb-composite0-dev
    libxcb-damage0-dev
    libxcb-glx0-dev
    libxcb-image0-dev
    libxcb-present-dev
    libxcb-randr0-dev
    libxcb-render0-dev
    libxcb-render-util0-dev
    libxcb-shape0-dev
    libxcb-sync-dev
    libxcb-util-dev
    libxcb-xfixes0-dev
    libpixman-1-dev
    libconfig-dev
    libdbus-1-dev
    libegl-dev
    libgl-dev
    libepoxy-dev
    libpcre2-dev
    libev-dev
    uthash-dev
    libfontconfig1-dev
    libfreetype-dev
)

# CI 使用与实机相同的编译依赖。只列包名，不启动服务或部署用户配置。
case "${1:-}" in
    --test-packages|--ci-packages)
        # 脚本测试、原生校色、XTEST 与隔离的 RandR 输出测试。
        packages=(
            build-essential ca-certificates git curl pkg-config jq ripgrep lua5.4
            python3 python3-gi python3-gi-cairo gir1.2-gtk-3.0 neovim zsh
            dbus-x11 cava xvfb xauth libxtst6 x11-xserver-utils x11-utils
            # 文件关联、锁屏背景和光圈逐帧测试，以及合成器的 Pixman 几何测试。
            xdg-utils ffmpeg librsvg2-2 libcairo2-dev libpixman-1-dev
            libx11-dev libxrandr-dev libxext-dev libxnvctrl-dev libxcb-randr0-dev
            # 自动识别测试需要真实的 GTK4、Qt5、Qt6 ELF 依赖。
            libgtk-4-1 libqt5gui5t64 libqt6gui6 procps file util-linux dbus-daemon
        )
        if [[ $1 == --ci-packages ]]; then
            # 无 GPU 的双屏会话，使用软件渲染、真实顶栏和临时桌面。
            packages+=(
                "${build_tools[@]}" "${fonts[@]}" "${suckless_headers[@]}"
                "${fcitx_headers[@]}" "${picom_headers[@]}" "${i3lock_color_headers[@]}"
                libgl1-mesa-dri libglx-mesa0 polybar dunst pamixer libpulse-mainloop-glib0 fcitx5-modules
                # 在隔离的 X11 会话中检查保持唤醒和屏保恢复。
                libxss1
                xdg-desktop-portal-gtk adwaita-icon-theme feh
                # 检查拖动换区时无关窗口缩略图是否收到重绘事件。
                libxdamage1
                # dunstctl rules 通过 busctl 检查通知配置。
                systemd libnotify-bin
            )
        fi
        printf '%s\n' "${packages[@]}" | LC_ALL=C sort -u
        exit 0 ;;
    '') ;;
    *) echo 'usage: prepare-desktop.sh [--test-packages|--ci-packages]' >&2; exit 2 ;;
esac

for required_command in sudo apt-get; do
    if ! command -v "$required_command" >/dev/null 2>&1; then
        printf 'prepare-desktop: missing command: %s\n' "$required_command" >&2
        exit 1
    fi
done

printf '%s\n' "==> 更新 Debian 软件包索引"
sudo apt-get update

printf '%s\n' "==> 安装基础 dwm 桌面依赖"
sudo apt-get install --no-install-recommends -y \
    "${x11_runtime[@]}" \
    "${desktop_runtime[@]}" \
    "${fonts[@]}" \
    "${build_tools[@]}" \
    "${kernel_graphics[@]}" \
    "${suckless_headers[@]}" \
    "${fcitx_headers[@]}" \
    "${picom_headers[@]}" \
    "${i3lock_color_headers[@]}"

# Debian 默认应用图标所需的 Symbols Nerd Font Mono，不安装整套补丁字体。
"$(dirname "${BASH_SOURCE[0]}")/install-symbols-font.sh"
