#!/usr/bin/env bash
set -euo pipefail

repo_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

if ! command -v apt-get >/dev/null 2>&1; then
    echo "prepare: this bootstrap requires Debian with apt-get" >&2
    exit 1
fi

printf '%s\n' "==> 1/9 安装基础桌面依赖"
"$repo_dir/scripts/prepare-desktop.sh"

printf '%s\n' "==> 2/9 编译并安装 i3lock-color"
"$repo_dir/scripts/install-i3lock-color.sh"

printf '%s\n' "==> 3/9 安装 mise"
"$repo_dir/scripts/prepare-mise.sh"

printf '%s\n' "==> 4/9 编译并安装 dwm、st、dmenu"
"$repo_dir/scripts/install-suckless.sh"

printf '%s\n' "==> 5/9 编译并安装 Lumen、顶栏、应用缩放、GTK Portal 和 Fcitx5 组件"
"$repo_dir/scripts/install-picom.sh"
"$repo_dir/scripts/install-polybar.sh"
"$repo_dir/scripts/install-randr.sh"
"$repo_dir/scripts/install-portal-scale.sh"
"$repo_dir/scripts/install-app-scale-modules.sh"
"$repo_dir/scripts/install-fcitx5-scale.sh"

# 视频动态壁纸所需的轻量 X11 窗口包装器。
"$repo_dir/scripts/install-xwinwrap.sh"

printf '%s\n' "==> 6/9 安装固定版本 OMZ"
"$repo_dir/scripts/install-omz.sh"

printf '%s\n' "==> 7/9 部署桌面配置"
"$repo_dir/scripts/deploy.sh"

printf '%s\n' "==> 8/9 设置默认 Zsh"
"$repo_dir/scripts/set-default-shell.sh"

printf '%s\n' "==> 9/9 检查安装结果"
"$repo_dir/scripts/check.sh"

printf '\n%s\n' "基础桌面安装完成。运行 startx 进入 dwm。"
