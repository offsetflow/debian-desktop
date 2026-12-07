#!/usr/bin/env bash
set -euo pipefail
# 相同素材 UUID 44166C39-8566-4ECA-BD16-43159429B52F 的 Apple 原生
# 1080p H.264 版本，避免下载及解码 macOS 的 4K/240fps 版本。
data_dir="${XDG_DATA_HOME:-$HOME/.local/share}/debian-desktop/wallpapers"
url=https://sylvan.apple.com/Videos/comp_N013_C004_PS_v01_SDR_PS_20180925_F1970F7193_SDR_2K_AVC.mov
mkdir -p "$data_dir"
if [[ ! -s "$data_dir/new-york-night.mp4" ]]; then
    curl --fail --location --retry 3 --continue-at - "$url" -o "$data_dir/new-york-night-original.mov"
    # 无损换容器，不重新编码；完整下载并处理成功后才替换最终文件。
    ffmpeg -nostdin -y -i "$data_dir/new-york-night-original.mov" \
        -an -c:v copy -movflags +faststart "$data_dir/new-york-night.part.mp4"
    mv "$data_dir/new-york-night.part.mp4" "$data_dir/new-york-night.mp4"
fi
